"""Validate fixed-lag reconstruction on simulated paths and unseen Barcelona FP2 brake channels."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np
import pandas as pd

from ..core.car import G
from ..core.track import Registration
from ..laps import LAP_KEY
from ..models.state import MAX_GAP_S
from ..session import Session
from ..sim.barcelona_hybrid import STATE_COLUMNS
from ..sim.driver_line import clearance, solve_line
from ..sim.lapsim import BRAKE_FORCE_G
from ..sim.trajectory import calibrated_radius, rolling_estimate
from ..telemetry import moving_fixes, placed_samples
from .barcelona_fp2 import FP2, eligible_stints, gate_crossings
from .driver_lines import OUT, fit_car, grid_for, prepare

SENSOR = ["obs_ms", "obs_throttle", "obs_brake"]


def timing_order(grid, line):
    """Rotate the prediction seam onto the timing line, keeping each segment's own energy."""
    n = len(grid)-1
    first = np.argmin(abs(grid.distance.to_numpy()-line.length))
    if abs(grid.distance.iloc[first]-line.length) > 1e-6:
        raise ValueError("missing timing-line node")
    idx = (np.arange(n+1)+first) % n
    frame = grid.iloc[idx].reset_index(drop=True)
    frame["distance"] = np.r_[0., np.cumsum(np.diff(grid.distance)[idx[:-1]])]
    frame.loc[n, "electric_budget_kj"] = 0.
    return frame, idx


def synthetic_observations(job):
    """Generate a feasible trajectory with hidden line preference, then corrupt its sensor data."""
    out, number, model, car, grid, base = job
    rng = np.random.default_rng(83000+number)
    phase = (grid.distance.to_numpy()-grid.distance.iloc[0])/model.line.length
    def variation(frequencies):
        terms = 2*np.pi*phase[None, :]*frequencies[:, None]+rng.uniform(0, 2*np.pi, (len(frequencies), 1))
        return np.mean(np.sin(terms), axis=0)*np.sqrt(2*len(frequencies))
    # The forward model is given line and speed preferences hidden from reconstruction.
    intended = rng.uniform(.35, 1.15)*variation(np.arange(6, 23))
    v = grid.qss_ms.to_numpy() * np.clip(.96+.025*variation(np.arange(3, 12)), .86, 1.02)
    speed_prior = np.array([v, np.ones_like(v), np.zeros_like(v)])
    simulated, (x, u) = solve_line(grid, car, model.line, pace=speed_prior, preferred_offset=intended)
    dt = simulated.dt_s.to_numpy()[:-1]
    frame, idx = timing_order(grid, model.line)
    # Sample at 4 Hz, round speed to km/h and corrupt speed and longitudinal registration.
    t = np.r_[0., np.cumsum(dt[idx[:-1]])]
    ticks = np.arange(0., t[-1], .25)
    measured = np.interp(ticks, t, x[0, idx])+rng.normal(0., .4, len(ticks))
    net = u[2, idx[:-1]]
    at = np.clip(t[:-1].searchsorted(ticks, side="right")-1, 0, len(net)-1)
    brake = (net[at] < -BRAKE_FORCE_G*car.mass*G/1000).astype(float)
    throttle = np.clip(net[at]*measured/(car.ice_w/1000*car.driveline_eff), 0., 1.)
    distance = np.interp(ticks, t, frame.distance)+rng.normal(0, 1., len(ticks))
    order = np.argsort(distance)
    for name, values in zip(SENSOR, [np.rint(measured*3.6)/3.6, throttle, brake], strict=True):
        frame[name] = np.interp(frame.distance, distance[order], values[order], left=np.nan, right=np.nan)
    frame["prior_m"] = base[1, idx]
    frame["prior_sd_m"] = .55
    return frame, idx, simulated, x, u, dt


def synthetic(job):
    out, number, model, car, grid, base = job
    frame, idx, simulated, x, _, _ = synthetic_observations(job)
    truth = x[1, idx]
    tr = rolling_estimate(frame, car, model.line, base[:, idx])
    tr["truth_clearance_m"] = clearance(model.line, car, simulated)
    tr["truth_m"], tr["prior_m"], tr["prior_sd_m"] = truth, frame.prior_m, frame.prior_sd_m
    tr["ref_m"] = grid.ref_m.to_numpy()[idx]
    tr.to_parquet(out/f"synthetic-{number}.parquet", index=False)
    return number, float(abs(tr.offset_m-truth).mean())


def simulate_trials(folder, model, car, spacing, workers, count=24):
    out = folder/"mhe"
    out.mkdir(exist_ok=True)
    grid, d, _ = grid_for(model, car, spacing)
    grid["ref_m"] = d % model.reference.length
    base = pd.read_parquet(folder/"mpcc.parquet")[STATE_COLUMNS].to_numpy().T
    jobs = [(out, n, model, car, grid, base) for n in range(count)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(synthetic, jobs):
            print("Synthetic", result, flush=True)


def tyre_factor(hist, i, stations, corner_m):
    """Regularised low-speed corner proxy for grip, with driver effects and age/compound."""
    past = hist.finish <= hist.start[i]
    age = hist.age[past]
    compounds = hist.compound[past]
    cols = sorted(set(compounds))
    drivers = hist.driver[past]
    # Group nuisance effects by car. Pool three slow corners and remove corner means.
    X = np.column_stack([age-age.mean(), *(compounds == c for c in cols),
                         *(drivers == n for n in np.unique(drivers))])
    controls = hist.controls[past, 0]
    signals = []
    for marker in corner_m:
        selection = controls[:, abs(stations-marker) < 95.]
        supported = np.isfinite(selection).mean(axis=1) > .8
        v = np.min(np.where(np.isfinite(selection), selection, np.inf), axis=1)
        signals.append(np.where(supported, 2*np.log(v/np.median(v[supported])), np.nan))
    y = np.nanmedian(signals, axis=0)
    ok = np.isfinite(y)
    if ok.sum() < 10:
        return 1.
    # Shrink compound effects when tyre allocation and drivers are hard to separate.
    penalty = np.diag([300., *([25.]*len(cols)), *([3.]*len(np.unique(drivers)))])
    beta = np.linalg.solve(X[ok].T@X[ok]+penalty, X[ok].T@np.clip(y[ok], -.15, .15))
    shift = beta[0]*(hist.age[i]-age.mean())
    shift += sum(b*((hist.compound[i] == c)-np.mean(compounds == c))
                 for b, c in zip(beta[1:1+len(cols)], cols, strict=True))
    return float(np.exp(np.clip(shift, -.04, .04)))


def closing_rates(session, ref, laps, corners, nodes):
    """Closing speed over 80 m, only when the same car was ahead at both gates."""
    origin = pd.Timestamp(session.meta["date_start"])
    crossings = []
    for driver, group in moving_fixes(session.location).groupby("driver_number"):
        group = group.sort_values("date")
        t = (group.date-origin).dt.total_seconds().to_numpy()
        along, _ = Registration.identity().project(ref, group.x, group.y, feed=True)
        d = ref.lap_distance(along)
        for j, marker in enumerate(corners):
            for side in (0, 1):
                for clock in gate_crossings(t, d, marker-80*(1-side)):
                    crossings.append((driver, j, side, clock))
    data = pd.DataFrame(crossings, columns=["driver", "corner", "gate", "time"])
    by_gate = {k: group.sort_values("time") for k, group in data.groupby(["corner", "gate"])}
    result = {}
    for lap in laps.itertuples():
        start = (lap.date_start-origin).total_seconds()
        rates = np.zeros(len(corners))
        for j in range(len(corners)):
            pairs = []
            for side in (0, 1):
                group = by_gate[j, side]
                own = group[(group.driver == lap.driver_number) & group.time.between(start, start+lap.lap_time)]
                if len(own) != 1:
                    continue
                now = own.time.iloc[0]
                prior = group[(group.driver != lap.driver_number) & (group.time < now)]
                if len(prior) and now-prior.time.iloc[-1] <= 2.5:
                    pairs.append((prior.driver.iloc[-1], now, prior.time.iloc[-1]))
            if len(pairs) == 2 and pairs[0][0] == pairs[1][0]:
                _, ours, theirs = np.subtract(pairs[1], pairs[0])
                if .65 < min(ours, theirs) and max(ours, theirs) < 6:
                    rates[j] = 80/ours-80/theirs
        result[lap.i] = np.interp(nodes, corners, rates, period=ref.length)
    return result


def reconstruct_one(job):
    folder, driver, key, grid, car, line, idx, signals, strength, closing, grip_scale = job
    prior = pd.read_parquet(folder/f"{key}-driver_traffic.parquet").iloc[idx].reset_index(drop=True)
    grid["prior_m"] = prior.offset_m
    # Allow more line variation in close traffic without guessing a passing side.
    grid["prior_sd_m"] = .55 + .25*strength + .15*np.clip(closing/10., 0, 1)
    grid[SENSOR] = signals.T
    car = replace(car, mu=car.mu*grip_scale)
    runs = []
    for mode in ("full", "blind"):
        local = grid.copy()
        if mode == "blind":
            local["obs_brake"] = np.nan
        states = prior[STATE_COLUMNS].to_numpy().T
        try:
            tr = rolling_estimate(local, car, line, states)
            tr["window_m"] = 480.
        except RuntimeError:
            # If a revised far boundary still fails, repeat the complete lap with more overlap.
            tr = rolling_estimate(local, car, line, states, window_m=600., advance_m=180.)
            tr["window_m"] = 600.
        tr["driver"], tr["key"], tr["mode"] = driver, key, mode
        tr["prior_m"], tr["prior_sd_m"] = grid.prior_m, grid.prior_sd_m
        tr["prior_brake"] = prior.target_brake
        tr["ref_m"] = grid.ref_m
        tr["traffic"] = strength
        tr["closing_ms"] = closing
        tr["grip_scale"] = grip_scale
        # Ground truth for the brake check is attached after inference.
        tr[SENSOR] = grid[SENSOR]
        tr.to_parquet(folder/"mhe"/f"{key}-{mode}.parquet", index=False)
        runs.append((driver, mode, tr.window.max(), tr.offset_m.abs().max()))
    return runs


def reconstruct(folder, model, car, spacing, workers):
    out = folder/"mhe"
    out.mkdir(exist_ok=True)
    session = Session(FP2)
    hist, stations, answer, _, _, _ = prepare(session, model)
    grid, d, _ = grid_for(model, car, spacing)
    grid["ref_m"] = d % model.reference.length
    frame, idx = timing_order(grid, model.line)
    nodes = frame.ref_m.to_numpy()
    selected = answer.query("earlier > 0").sort_values("date_start").groupby("driver").tail(1)
    markers = {k: v*model.reference.length for k, v in model.corner_fraction.items()}
    rates = closing_rates(session, model.reference, selected, np.array(sorted(markers.values())), nodes)
    jobs = []
    for lap in selected.itertuples():
        key = f"{lap.driver_number}-{lap.lap_number}"
        signals = np.array([np.interp(nodes, stations, row, left=np.nan, right=np.nan)
                            for row in hist.controls[lap.i]])
        # This is an observed lap. The first telemetry sample is not also a finish observation.
        signals[:, -1] = np.nan
        strength = np.nan_to_num(np.interp(nodes, stations, hist.exposure[lap.i], period=model.reference.length))
        grip_scale = tyre_factor(hist, lap.i, stations, [markers[k] for k in (5, 10, 12)])
        jobs.append((folder, lap.driver, key, frame, car, model.line, idx, signals, strength, rates[lap.i], grip_scale))
    selected[["driver", *LAP_KEY, "compound", "tyre_age", "earlier"]].to_csv(out/"selected.csv", index=False)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(reconstruct_one, jobs):
            print("Reconstruction", result, flush=True)


def brake_counts(tr, car):
    """Distance-weighted brake classification for sustained, supported binary readings only."""
    observed = tr.obs_brake.to_numpy()
    supported = (observed[:-1] == observed[1:]) & np.isin(observed[1:], [0., 1.])
    truth = observed[:-1] == 1
    prior = tr.prior_brake.to_numpy()
    predicted = tr.net_kn.to_numpy()[:-1] < -car.mass*G*BRAKE_FORCE_G/1000
    prior_on = .5*(prior[:-1]+prior[1:]) >= .5
    weights = np.diff(tr.distance)*supported
    rows = []
    for name, guess in (("prior", prior_on), ("brake_hidden", predicted)):
        rows.append(dict(method=name, supported_m=weights.sum(), tp_m=weights[truth & guess].sum(),
                         fp_m=weights[~truth & guess].sum(), fn_m=weights[truth & ~guess].sum()))
    return rows


def add_f1(table):
    tp, fp, fn = table.tp_m, table.fp_m, table.fn_m
    return table.assign(precision=tp/(tp+fp), recall=tp/(tp+fn), f1=2*tp/(2*tp+fp+fn))


def sample_check(out, ref, car, selected):
    """Include brake transitions. Match force and the earlier pedal prior to the raw sensor stations."""
    session = Session(FP2)
    laps = selected[LAP_KEY].merge(eligible_stints(session)[0], on=LAP_KEY, validate="one_to_one")
    samples = placed_samples(session.car_data, session.location, laps, ref, max_location_gap_s=MAX_GAP_S)
    records = []
    for (num, n), group in samples.groupby(LAP_KEY):
        tr = pd.read_parquet(out/f"{num}-{n}-blind.parquet")
        supported = group[np.isfinite(group.s) & group.brake.isin([0, 100])]
        stations = supported.s.to_numpy()
        observed = supported.brake.to_numpy() == 100
        nodes = np.unwrap(tr.ref_m.to_numpy(), period=ref.length)
        mid = .5*(nodes[1:]+nodes[:-1])
        effort = np.interp(stations, mid, tr.net_kn.to_numpy()[:-1], period=ref.length)
        prior = np.interp(stations, nodes[:-1], tr.prior_brake.to_numpy()[:-1], period=ref.length)
        for name, predicted in (("prior", prior >= .5), ("brake_hidden", effort < -car.mass*G*BRAKE_FORCE_G/1000)):
            records.append(dict(method=name, driver_number=num, lap_number=n, n=len(observed),
                                tp=(predicted & observed).sum(), fp=(predicted & ~observed).sum(),
                                fn=(~predicted & observed).sum()))
    counts = pd.DataFrame(records)
    if len(counts) != 2*len(selected):
        raise ValueError("missing blind brake check")
    counts.to_csv(out/"raw-brake-by-driver.csv", index=False)
    pooled = counts.groupby("method")[["n", "tp", "fp", "fn"]].sum()
    pooled["f1"] = 2*pooled.tp/(2*pooled.tp+pooled.fp+pooled.fn)
    pooled.to_csv(out/"raw-brake-check.csv")
    return pooled


def evaluate(folder, car, ref, count=24):
    out = folder/"mhe"
    synthetic = [pd.read_parquet(out/f"synthetic-{i}.parquet") for i in range(count)]
    errors = np.array([(tr.offset_m-tr.truth_m).to_numpy() for tr in synthetic])
    scales = np.array([tr.prior_sd_m.to_numpy() for tr in synthetic])
    split = count//2
    radius = calibrated_radius(errors[:split], scales[:split])
    trials = []
    for i, tr in enumerate(synthetic):
        # Use reference-distance weighting so extra mesh points at boundaries do not inflate accuracy.
        weight = np.diff(tr.distance)
        def mean(array, weights=weight):
            return float(np.average(np.asarray(array)[:-1], weights=weights))
        inside = abs(errors[i]) <= radius*scales[i]+1e-8
        trials.append(dict(trial=i, split="calibration" if i < split else "test",
                           prior_mae_m=mean(abs(tr.prior_m-tr.truth_m)), mae_m=mean(abs(errors[i])),
                           prior_rmse_m=np.sqrt(mean((tr.prior_m-tr.truth_m)**2)),
                           rmse_m=np.sqrt(mean(errors[i]**2)), max_error_m=abs(errors[i]).max(),
                           half_width_m=mean(radius*scales[i]), point_coverage=mean(inside),
                           full_lap_covered=inside.all()))
    scores = pd.DataFrame(trials)
    scores.to_csv(out/"synthetic-scores.csv", index=False)
    print(scores.groupby("split").mean().round(4).to_string())
    laps = pd.read_csv(out/"selected.csv")
    print(sample_check(out, ref, car, laps).round(4).to_string())
    checks, lines = [], []
    for lap in laps.itertuples():
        key = f"{lap.driver_number}-{lap.lap_number}"
        full = pd.read_parquet(out/f"{key}-full.parquet")
        blind = pd.read_parquet(out/f"{key}-blind.parquet")
        for row in brake_counts(blind, car):
            checks.append(dict(driver=lap.driver, lap_number=lap.lap_number, **row))
        full["lap_number"] = lap.lap_number
        full["driver_number"] = lap.driver_number
        # Calibration applies to the specified synthetic distribution only.
        width = radius*full.prior_sd_m
        full["synthetic_low_m"] = full.offset_m-width
        full["synthetic_high_m"] = full.offset_m+width
        lines.append(full)
    check = pd.DataFrame(checks)
    add_f1(check).to_csv(out/"brake-by-driver.csv", index=False)
    result = add_f1(check.groupby("method")[["supported_m", "tp_m", "fp_m", "fn_m"]].sum())
    result.to_csv(out/"brake-check.csv")
    print(result.round(4).to_string())
    full = pd.concat(lines, ignore_index=True)
    full.to_parquet(out/"trajectories.parquet", index=False)
    full[["driver", "driver_number", "lap_number", "ref_m", "distance", "x_m", "y_m", "prior_m", "offset_m",
          "synthetic_low_m", "synthetic_high_m", "speed_ms", "traffic", "closing_ms",
          "grip_scale", "window"]].to_csv(out/"trajectories.csv", index=False, float_format="%.6f")
    return scores, result, full


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--spacing", type=float, default=12.)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--score-only", action="store_true")
    args = parser.parse_args()
    folder = OUT/f"seed-{args.seed}-{args.spacing:g}m"
    model, car = fit_car(args.seed)
    if not args.score_only:
        simulate_trials(folder, model, car, args.spacing, args.workers)
        reconstruct(folder, model, car, args.spacing, args.workers)
    evaluate(folder, car, model.reference)


if __name__ == "__main__":
    main()

