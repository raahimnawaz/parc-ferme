"""Barcelona FP2 conditional, forward-in-session line replay. Run with python -m parc_ferme.bench.driver_lines."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from ..models import grip
from ..models.state import MAX_GAP_S, max_travel_m
from ..models.track_traffic import corner_gaps
from ..paths import REPORTS, ROOT
from ..session import Session
from ..sim.barcelona_backtest import split_laps
from ..sim.barcelona_hybrid import course, interval, qss_trace
from ..sim.barcelona_sections import section_gates, section_observations
from ..sim.driver_line import History, coordinates, projected_distance, solve_line
from ..sim.ggv import TwoTrack
from ..sim.lapsim import simulate, zone_mask
from ..sim.race_conditions import exposure
from ..telemetry import placed_samples
from .barcelona_fp2 import FP2, RACE, eligible_stints
from .ggv import refitted_field_car

OUT = REPORTS / str(FP2) / "driver-lines"
VARIANTS = {"driver_traffic": (True, True), "driver": (True, False), "field_traffic": (False, True)}
# A common conservative share of the QSS motor allowances. Check actual rear recovery on every run.
BUDGET_SHARE = .35


def profile(samples, stations, length):
    """Place telemetry on physical stations, leaving unsupported spans missing."""
    result = np.full((3, len(stations)), np.nan)
    t = samples.t.to_numpy()
    s = samples.s.to_numpy()
    values = samples[["v", "throttle", "brake"]].to_numpy().T / np.array([[1.], [100.], [100.]])
    valid = (np.isfinite(s) & np.isfinite(values).all(axis=0) & (values[0] > 0)
             & (values[1:] >= 0).all(axis=0) & (values[1:] <= 1).all(axis=0))
    if valid.sum() < 2:
        return result
    s = np.unwrap(s[valid], period=length)
    s -= np.round(s[0]/length)*length
    dt, ds = np.diff(t[valid]), np.diff(s)
    ok = (dt > 0) & (dt <= MAX_GAP_S) & (ds > 0) & (ds <= max_travel_m(dt))
    for i in np.flatnonzero(ok):
        a, b = stations.searchsorted(s[i:i+2])
        if b > a:
            w = (stations[a:b]-s[i])/ds[i]
            result[:, a:b] = (1-w)*values[:, valid][:, i, None] + w*values[:, valid][:, i+1, None]
    return result


def prepare(session, model):
    ref = model.reference
    laps = eligible_stints(session)[0].sort_values("date_start").reset_index(drop=True)
    starts = (laps.date_start-pd.Timestamp(session.meta["date_start"])).dt.total_seconds()
    # Consecutive timing stamps can differ from the published duration by tenths of a second.
    # Truncate the earlier lap at the next actual start so a speed sample is never counted twice.
    next_start = starts.groupby(laps.driver_number).shift(-1)
    finish = np.minimum(starts+laps.lap_time, next_start.fillna(np.inf))
    samples = placed_samples(session.car_data, session.location, laps, ref, max_location_gap_s=MAX_GAP_S)
    groups = dict(tuple(samples.groupby(LAP_KEY)))
    stations = np.linspace(0., ref.length, int(np.ceil(ref.length/5)), endpoint=False)
    controls = []
    for i, lap in enumerate(laps.itertuples()):
        raw = groups[(lap.driver_number, lap.lap_number)]
        controls.append(profile(raw[raw.t < finish.iloc[i]-starts.iloc[i]], stations, ref.length))
    # A gap at the approach and marker of every turn. All cars count, including those off the lead lap.
    markers = np.sort(np.array(list(model.corner_fraction.values()))*ref.length)
    locations = np.sort(np.r_[markers-80., markers] % ref.length)
    fractions = dict(enumerate(locations/ref.length))
    gaps = corner_gaps(session.location, laps, ref, fractions)
    wide = gaps.pivot(index=LAP_KEY, columns="corner", values="corner_gap").reindex(
        index=pd.MultiIndex.from_frame(laps[LAP_KEY]), columns=list(fractions))
    proximity = np.array([np.interp(stations, locations, exposure(row), period=ref.length)
                          for row in wide.to_numpy()])
    hist = History(laps.driver_number.to_numpy(), starts.to_numpy(), finish.to_numpy(), laps.tyre_age.to_numpy(),
                   laps.compound.to_numpy(), np.array(controls), proximity)
    frozen = pd.read_csv(ROOT/"docs/barcelona-paired/fp2-t9-laps.csv")
    ref_model = replace(model, line=ref, corner_s={k: v*ref.length for k, v in model.corner_fraction.items()})
    gates = section_gates(ref_model)
    targets = laps.reset_index(names="i").merge(frozen[LAP_KEY+["driver"]], on=LAP_KEY, validate="one_to_one")
    obs = section_observations(session, ref_model, targets, gates, controls=True)
    answer = targets.merge(obs.query("section == 'T9'"), on=LAP_KEY, validate="one_to_one")
    check = answer.merge(frozen, on=LAP_KEY, validate="one_to_one")
    if len(answer) != len(frozen) or not np.allclose(check.observed_s_x, check.observed_s_y, atol=1e-6, rtol=0):
        raise ValueError("frozen T9 clocks differ")
    t9 = gates[gates.section == "T9"].iloc[0]
    answer["gap_t9_s"] = wide.iloc[answer.i, np.argmin(abs(locations-markers[8]))].to_numpy()
    answer["earlier"] = [int(((hist.finish <= hist.start[i]) & (hist.driver == hist.driver[i])).sum())
                         for i in answer.i]
    return hist, stations, answer, obs, gates, t9


def grid_for(model, car, spacing):
    line, ref = model.line, model.reference
    # Hold the aero switches at the same physical locations as in the earlier FP2 benchmark.
    positions = projected_distance(ref, np.r_[line.x, line.x[0]], np.r_[line.y, line.y[0]])[:-1]
    corners = {k: f*ref.length for k, f in model.corner_fraction.items()}
    mask = zone_mask(ref, corners, car.rules["active_aero"]["zones"]["15"])
    zones = np.interp(positions, ref.s, mask.astype(float), period=ref.length) >= .5
    lap = simulate(line, car, zones, two_track=TwoTrack())
    if abs(lap.deploy_mj - lap.harvest_mj) > .01:
        raise ValueError("QSS energy balance failed")
    grid, _ = course(model, lap, spacing, full=True)
    grid.electric_budget_kj *= BUDGET_SHARE
    d = projected_distance(ref, *coordinates(line, grid.distance, 0.))
    # Constrain both endpoints by the narrowest track width along each interval.
    from scipy.ndimage import minimum_filter1d
    band = 2*int(np.ceil(spacing/line.ds))+3
    for side, widths in (("left", line.width_left), ("right", line.width_right)):
        room = minimum_filter1d(widths, size=band, mode="wrap")
        grid[side] = np.interp(grid.distance, line.lap_distance(line.s), room, period=line.length)-.1
    return grid, d, lap


def read_trace(tr, ref, gates):
    """Use actual MPCC XY plane crossings for scoring, even when trajectory and guide diverge."""
    d = projected_distance(ref, tr.x_m.to_numpy(), tr.y_m.to_numpy())
    s = tr.distance.to_numpy()
    edges = np.r_[0., gates.end]
    turns, local = np.divmod(edges-d[0], ref.length)
    bounds = np.interp(local+d[0], d, s)+turns*(s[-1]-s[0])
    stats = [interval(tr, a, b, s[-1]-s[0]) for a, b in zip(bounds[:-1], bounds[1:], strict=True)]
    if abs(sum(r["time_s"] for r in stats)-tr.dt_s.sum()) > 1e-6:
        raise ValueError("section clocks do not close")
    result = pd.DataFrame(stats)
    result["section"] = gates.section.to_numpy()
    return result


def fit_car(seed):
    race = Session(RACE)
    fit = grip.analyse(race, split_laps(race).query("split == 'train'"), seed=seed)
    return fit.model, refitted_field_car(fit)


def save_prediction(folder, name, tr, ref, gates, *, pace=None):
    sections = read_trace(tr, ref, gates)
    if pace is not None:
        tr[["target_ms", "target_throttle", "target_brake"]] = pace.T
    tr["ref_m"] = projected_distance(ref, tr.x_m.to_numpy(), tr.y_m.to_numpy()) % ref.length
    tr.to_parquet(folder/f"{name}.parquet", index=False)
    sections.to_csv(folder/f"{name}.csv", index=False)


def replay_one(job):
    folder, model, car, gates, grid, previous, key, priors = job
    errors = []
    # Start all comparisons at the same unconditioned optimum to avoid order-dependent warm starts.
    for name, pace in priors.items():
        stem = f"{key}-{name}"
        try:
            try:
                tr, _ = solve_line(grid, car, model.line, previous, pace=pace)
            except (RuntimeError, ValueError):
                tr, _ = solve_line(grid, car, model.line, pace=pace)
            save_prediction(folder, stem, tr, model.reference, gates, pace=pace)
        except (RuntimeError, ValueError) as exc:
            errors.append((stem, str(exc)))
    return key, errors


def run(model, car, folder, *, spacing=12., workers=1, last_only=False):
    folder.mkdir(exist_ok=True, parents=True)
    hist, stations, answer, obs, gates, _ = prepare(Session(FP2), model)
    grid, d, qss = grid_for(model, car, spacing)
    ref, line = model.reference, model.line
    optimised = qss_trace(qss, line.length)
    optimised["offset_m"] = 0.
    optimised["x_m"], optimised["y_m"] = coordinates(line, optimised.distance, 0.)
    save_prediction(folder, "qss", optimised, ref, gates)
    baseline, previous = solve_line(grid, car, line)
    save_prediction(folder, "mpcc", baseline, ref, gates)
    answer.to_csv(folder/"observations.csv", index=False)
    obs.to_csv(folder/"sections.csv", index=False)
    chosen = answer[answer.earlier > 0].sort_values("date_start")
    if last_only:
        chosen = chosen.groupby(["driver_number", "stint_number"]).tail(1)
    chosen[LAP_KEY].to_csv(folder/"assigned.csv", index=False)
    print(f"Using {len(chosen)} test laps from {chosen.driver.nunique()} drivers on {len(grid)-1} intervals",
          flush=True)
    jobs = []
    for lap in chosen.itertuples():
        key = f"{lap.driver_number}-{lap.lap_number}"
        priors = {}
        for name, (individual, traffic) in VARIANTS.items():
            prior = hist.prior(lap.i, individual=individual, traffic=traffic)
            priors[name] = np.array([np.interp(d, stations, values, period=ref.length) for values in prior])
        jobs.append((folder, model, car, gates, grid, previous, key, priors))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        failures = []
        for j, (key, errors) in enumerate(pool.map(replay_one, jobs), 1):
            print(f"{j}/{len(jobs)}  {key}  {len(errors)} failures", flush=True)
            failures.extend(errors)
    pd.DataFrame(failures, columns=["run", "error"]).to_csv(folder/"failures.csv", index=False)
    return failures


def score(folder):
    """Score only preassigned laps with paired results. Report every missing prediction."""
    assigned = pd.read_csv(folder/"assigned.csv")
    main = assigned.merge(pd.read_csv(folder/"observations.csv"), on=LAP_KEY, validate="one_to_one")
    if len(main) != len(assigned) or not len(main):
        raise ValueError("missing assigned observations")
    rows, section_rows = [], []
    observed = pd.read_csv(folder/"sections.csv").set_index(LAP_KEY+["section"])
    for lap in main.itertuples():
        key = f"{lap.driver_number}-{lap.lap_number}"
        for variant in ("qss", "mpcc", *VARIANTS):
            stem = f"{key}-{variant}" if variant in VARIANTS else variant
            prediction = pd.read_csv(folder/f"{stem}.csv")
            tr = pd.read_parquet(folder/f"{stem}.parquet")
            if abs(prediction.time_s.sum()-tr.dt_s.sum()) > 1e-6:
                raise ValueError(f"section clock mismatch in {stem}")
            if variant != "qss":
                if not np.allclose(tr.iloc[0][["offset_m", "speed_ms"]].to_numpy(float),
                                   tr.iloc[-1][["offset_m", "speed_ms"]].to_numpy(float), atol=1e-5):
                    raise ValueError(f"trajectory seam mismatch in {stem}")
            result = prediction.query("section=='T9'").iloc[0]
            row = dict(driver=lap.driver, driver_number=lap.driver_number, lap_number=lap.lap_number,
                       variant=variant, gap_t9_s=lap.gap_t9_s, earlier=lap.earlier,
                       lap_s=tr.dt_s.sum(), t9_s=result.time_s, observed_lap_s=lap.lap_time,
                       observed_t9_s=lap.observed_s, lap_error_s=tr.dt_s.sum()-lap.lap_time,
                       t9_error_s=result.time_s-lap.observed_s, max_offset_m=tr.offset_m.abs().max())
            for col in ("entry_kph", "min_kph", "exit_kph"):
                row[col] = result[col]
                row[col+"_error"] = result[col]-getattr(lap, col)
            rows.append(row)
            for section in prediction.itertuples():
                truth = observed.loc[(lap.driver_number, lap.lap_number, section.section)]
                section_rows.append(dict(driver=lap.driver, lap_number=lap.lap_number, variant=variant,
                                         section=section.section, error_s=section.time_s-truth.observed_s))
    detail = pd.DataFrame(rows)
    metrics = ["lap_error_s", "t9_error_s", "entry_kph_error", "min_kph_error", "exit_kph_error"]
    detail.to_csv(folder/"paired.csv", index=False)
    sections = pd.DataFrame(section_rows)
    sections["abs_error_s"] = sections.error_s.abs()
    sections.groupby(["variant", "section"]).agg(n=("error_s", "count"), bias_s=("error_s", "mean"),
                                                  mae_s=("abs_error_s", "mean")).to_csv(folder/"section-scores.csv")
    scores = []
    for group, sub in (("all", detail), ("traffic", detail[detail.gap_t9_s <= 1.5]),
                       ("clear", detail[detail.gap_t9_s > 1.5])):
        for name, frame in sub.groupby("variant"):
            result = dict(group=group, variant=name, n=len(frame), drivers=frame.driver.nunique())
            result.update({col+"_mae": frame[col].abs().mean() for col in metrics})
            scores.append(result)
    summary = pd.DataFrame(scores)
    summary.to_csv(folder/"scores.csv", index=False)
    print(summary.round(4).to_string(index=False))
    return detail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--spacing", type=float, default=12.)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--last-only", action="store_true", help="Test the last eligible pass per tyre set")
    parser.add_argument("--score-only", action="store_true")
    args = parser.parse_args()
    folder = OUT/f"seed-{args.seed}-{args.spacing:g}m{'-last' if args.last_only else ''}"
    if not args.score_only:
        failures = run(*fit_car(args.seed), folder, spacing=args.spacing,
                       workers=args.workers, last_only=args.last_only)
        if failures:
            raise RuntimeError(f"{len(failures)} missing predictions, see {folder/'failures.csv'}")
    score(folder)


if __name__ == "__main__":
    main()

