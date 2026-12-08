"""Barcelona T1 braking, conditioning only on each held-out lap's upstream speed."""

import numpy as np
import pandas as pd

from ..core.car import G
from ..laps import LAP_KEY
from ..models import grip
from ..models.state import MAX_GAP_S, max_travel_m
from ..sim.barcelona import RACE
from ..sim.barcelona_backtest import split_laps
from ..sim.barcelona_hybrid import STATE_COLUMNS, course, qss_trace
from ..sim.barcelona_sections import section_gates
from ..sim.ggv import TwoTrack
from ..sim.lapsim import BRAKE_FORCE_G, kernel_args, qss_speed, simulate
from ..sim.turn2_mpcc import ControllerFailure, horizon
from ..telemetry import placed_samples
from .ggv import refitted_field_car


def downcross(speed, target, time):
    idx = np.flatnonzero((speed[:-1] >= target) & (speed[1:] < target))
    if len(idx) != 1:
        return np.nan
    i = idx[0]
    return time[i]+(time[i+1]-time[i])*(speed[i]-target)/(speed[i]-speed[i+1])


def braking_metrics(distance, speed, time, brake, start, apex, *, telemetry):
    """Measured onset is interval-censored. Model controls apply at segment start."""
    speed = np.asarray(speed)
    hits = np.flatnonzero((brake[:-2] == 0) & (brake[1:-1] == 1) & (brake[2:] == 1)) + 1
    hits = hits[(distance[hits] > start) & (distance[hits] < apex)]
    i = hits[0] if len(hits) else None
    lo = distance[i-1] if i is not None and telemetry else (distance[i] if i is not None else np.nan)
    hi = distance[i] if i is not None else np.nan
    before = distance <= apex
    a, b = (downcross(speed[before], v/3.6, time[before]) for v in (280., 180.))
    return {"brake_m": .5*(lo+hi), "bracket_lo_m": lo, "bracket_hi_m": hi,
            "decel_ms2": (100/3.6)/(b-a) if b > a else np.nan,
            "at_180_m": np.interp(b, time, distance) if np.isfinite(b) else np.nan,
            "apex_kph": 3.6*np.interp(apex, distance, speed)}


def measured(session, model, held, start, apex, *, metrics=braking_metrics):
    samples = placed_samples(session.car_data, session.location, held, model.line, max_location_gap_s=MAX_GAP_S)
    samples["d"] = model.line.lap_distance(samples.s.to_numpy())
    rows = []
    for key, lap in samples.groupby(LAP_KEY):
        near = lap[lap.d.between(start-75, apex+70)]
        if near.empty:
            continue
        # Keep original sample order and gaps, including missing positions between valid ones.
        window = lap.loc[near.index[0]:near.index[-1]]
        d, v, t, pedal = (window[k].to_numpy() for k in ("d", "v", "t", "brake"))
        left = np.flatnonzero((d[:-1] <= start) & (d[1:] > start))
        right = np.flatnonzero((d[:-1] < apex) & (d[1:] >= apex))
        if len(left) != 1:
            continue
        i = left[0]
        if not (0 < t[i+1]-t[i] <= MAX_GAP_S and d[i+1]-d[i] <= max_travel_m(t[i+1]-t[i])):
            continue
        row = dict(zip(LAP_KEY, key, strict=True))
        row["input_kph"] = 3.6*np.interp(start, d[i:i+2], v[i:i+2])
        rows.append(row)
        if len(right) != 1 or right[0] <= i:
            continue
        sl = slice(i, right[0]+2)
        dist, vel, clock, brake = d[sl], v[sl], t[sl], pedal[sl]
        dt, delta = np.diff(clock), np.diff(dist)
        if (not np.isfinite(dist+vel+clock).all() or not np.isin(brake, [0, 100]).all() or
            not ((dt > 0) & (dt <= MAX_GAP_S) & (delta > 0) & (delta <= max_travel_m(dt))).all()
            or brake[0] or brake[1]):
            continue
        row.update(metrics(dist, vel, clock, brake/100, start, apex, telemetry=True))
    records = pd.DataFrame(rows)
    base = [*LAP_KEY, "input_kph", "bracket_lo_m", "bracket_hi_m", *METRICS]
    records = records.reindex(columns=list(dict.fromkeys([*base, *records.columns])))
    return held[[*LAP_KEY, "split"]].merge(records, on=LAP_KEY, how="left", validate="one_to_one")


def qss_predictor(model, car, lap, start, apex, *, metrics=braking_metrics):
    line = model.line
    d = line.lap_distance(line.s)
    idx = np.flatnonzero((d >= start-1e-7) & (d <= apex+220))
    idx = idx[np.argsort(d[idx])]
    dist = d[idx]
    grade, k, zones = line.grade()[idx], abs(line.kappa[idx]), model.zones[idx]
    ds = np.full(len(idx), line.ds)
    cap = np.interp(dist[-1], lap.trace.distance, lap.trace.v_kph)/3.6
    args = kernel_args(car, zones)
    def predict(kph, utilisation=1.):
        v = qss_speed(k, grade, ds, *args, lap.deploy_below_kph/3.6,
                      two_track=TwoTrack(), boundaries=(kph/3.6, cap), brake_utilisation=utilisation)
        dt = 2*np.diff(dist)/(v[:-1]+v[1:])
        accel = np.diff(v)/dt
        cda, _ = car.aero(zones[:-1] & (accel > -.5))
        force = car.mass*(accel+G*(car.crr+grade[:-1])) + .5*car.rho*cda*((v[:-1]+v[1:])/2)**2
        brake = np.r_[force < -car.mass*G*BRAKE_FORCE_G, False]
        return metrics(dist, v, np.r_[0., dt.cumsum()], brake, start, apex, telemetry=False)
    return predict


def hybrid_predictor(model, car, lap, guide, fraction, start, apex, spacing):
    initial_gate = section_gates(model).end.iloc[0]
    grid, _ = course(model, lap, spacing, full=True, upstream_m=initial_gate-start)
    grid["electric_budget_kj"] *= fraction
    dist = grid.distance.to_numpy()
    # The six-state periodic plan is frozen; only upstream speed is replaced for each replay.
    states = np.stack([np.interp(dist, guide.distance.iloc[:-1], guide[k].iloc[:-1], period=model.line.length)
                       for k in STATE_COLUMNS])
    pieces = []
    i = 0
    while dist[i] <= apex:
        end = np.searchsorted(dist, dist[i]+240.)
        take = np.searchsorted(dist, dist[i]+80.)
        solver = horizon(grid.iloc[i:end+1], car, states[:, i], False, terminal=states[:, end],
                         reusable=True, state_guess=states[:, i:end+1])
        pieces.append((solver, take-i))
        i = take

    def predict(kph):
        state = states[:, 0].copy()
        state[0] = kph/3.6
        speeds, durations, braking = [], [], []
        for solver, count in pieces:
            try:
                x, u, dt = solver(state)
            except RuntimeError as exc:
                if "return_status is" not in str(exc):
                    raise
                raise ControllerFailure(str(exc).split("return_status is")[-1].strip(" '\n")) from exc
            if not np.allclose(x[:, 0], state, rtol=0, atol=1e-6):
                raise ValueError("hybrid initial state mismatch")
            speeds.extend(x[0, :count])
            durations.extend(dt[:count])
            braking.extend(u[2, :count] < -car.mass*G*BRAKE_FORCE_G/1000)
            state = x[:, count]
        vel = np.r_[speeds, state[0]]
        return braking_metrics(dist[:len(vel)], vel, np.r_[0., np.cumsum(durations)], np.r_[braking, False],
                               start, apex, telemetry=False)
    return predict


METRICS = ["brake_m", "decel_ms2", "apex_kph", "at_180_m"]


def evaluate(rows, qss, hybrid, qss_start, hybrid_start):
    # Sharing a solve for an identical input is exact: the field-car model has no lap-specific
    # inputs other than gate speed. Retain every lap independently in the resulting score.
    baseline = {"qss": qss(qss_start), "hybrid": hybrid(hybrid_start)}
    records = []
    for v in sorted(rows.input_kph.dropna().unique()):
        record = {"input_kph": v}
        for name, predictor in (("qss", qss), ("hybrid", hybrid)):
            try:
                values = predictor(v)
            except ControllerFailure as exc:
                record[f"{name}_status"] = str(exc)
                continue
            record[f"{name}_status"] = "solved"
            record.update({f"{name}_{k}": values[k] for k in METRICS})
        records.append(record)
    columns = ["input_kph", *(f"{name}_{k}" for name in baseline for k in [*METRICS, "status"])]
    results = rows.merge(pd.DataFrame(records, columns=columns), on="input_kph", how="left", validate="many_to_one")
    for name, result in baseline.items():
        for key in METRICS:
            results[f"{name}_nominal_{key}"] = result[key]
    return results


def score(rows):
    stats = []
    required = [*METRICS, *(f"{model}_{k}" for model in ("qss", "hybrid") for k in METRICS)]
    for selection, eligible in (("supported T2 pairs", rows[rows.t2_pair]), ("all assigned", rows)):
        for split, group in eligible.groupby("split"):
            paired = group.dropna(subset=required)
            for name in ("qss", "hybrid"):
                record = {"selection": selection, "split": split, "model": name, "assigned": len(group),
                          "gate_supported": group.input_kph.count(), "scored": len(paired),
                          "past_brake_bracket": int((paired[f"{name}_brake_m"] > paired.bracket_hi_m).sum()),
                          "bracket_width_m": (paired.bracket_hi_m-paired.bracket_lo_m).median()}
                for key in METRICS:
                    pred = paired[f"{name}_{key}"]
                    diff = pred-paired[key]
                    record.update({f"observed_{key}": paired[key].median(), f"predicted_{key}": pred.median(),
                                   f"bias_{key}": diff.median(), f"mae_{key}": diff.abs().mean(),
                                   f"nominal_mae_{key}": (paired[f"{name}_nominal_{key}"]-paired[key]).abs().mean()})
                stats.append(record)
    return pd.DataFrame(stats)


def compare(session, model, car, lap, held, source, out, *, apex):
    # A stale guide can have exactly the same holdout keys but a different car or geometry.
    expected = qss_trace(lap, model.line.length)
    saved = pd.read_csv(source/"qss_lap.csv")[expected.columns]
    if saved.shape != expected.shape or not np.allclose(saved, expected, rtol=0., atol=1e-7):
        raise ValueError("rebuild the hybrid guide for this line draw and fitted car")
    guide = pd.read_csv(source/"hybrid_lap.csv")
    audit = pd.read_csv(source/"mesh_checks.csv").query("model == 'hybrid_replay'").iloc[0]
    prior = pd.read_csv(source/"heldout_sections.csv").query("section == 'T2 window'")
    assignments = pd.read_csv(source/"heldout_laps.csv")
    keys = [*LAP_KEY, "split"]
    if not assignments[keys].sort_values(keys).reset_index(drop=True).equals(
            held[keys].sort_values(keys).reset_index(drop=True)):
        raise ValueError("the hybrid guide and held-out lap assignments differ")
    line = model.line
    d = line.lap_distance(line.s)
    start = d[np.argmin(np.abs(d-505.))]
    rows = measured(session, model, held, start, apex)
    rows["start_m"] = start
    rows["apex_m"] = apex
    prior = prior.dropna(subset=["observed_s", "entry_kph", "min_kph", "observed_s2_min_kph"])
    rows = rows.merge(prior[keys].assign(t2_pair=True), on=keys, how="left", validate="one_to_one")
    rows["t2_pair"] = rows.t2_pair.eq(True)
    qss = qss_predictor(model, car, lap, start, apex)
    hybrid = hybrid_predictor(model, car, lap, guide, audit.budget_fraction, start, apex, 4.)
    qss_start = np.interp(start, lap.trace.distance, lap.trace.v_kph)
    hybrid_start = np.interp(start, guide.distance.iloc[:-1], 3.6*guide.speed_ms.iloc[:-1], period=line.length)
    results = evaluate(rows, qss, hybrid, qss_start, hybrid_start)
    stats = score(results)
    checks = []
    for spacing in (2., 1.):
        checks.extend(mesh_checks(model, car, lap, guide, audit.budget_fraction, start, apex, spacing, results))
    out.mkdir(parents=True, exist_ok=True)
    results.to_csv(out/"lap_predictions.csv", index=False)
    stats.to_csv(out/"scores.csv", index=False)
    pd.DataFrame(checks).to_csv(out/"mesh_checks.csv", index=False)
    return stats


def mesh_checks(model, car, lap, guide, fraction, start, apex, spacing, results):
    """Repeat five input speeds spanning the holdout range without consulting the braking outcomes."""
    checks = []
    fine = hybrid_predictor(model, car, lap, guide, fraction, start, apex, spacing)
    for v in np.unique(results.input_kph.dropna().quantile([0., .25, .5, .75, 1.], interpolation="nearest")):
        r = results[results.input_kph.eq(v)].iloc[0]
        try:
            values = fine(v)
        except ControllerFailure as exc:
            checks.append({"mesh_m": spacing, "input_kph": v, "status": str(exc)})
            continue
        checks.append({"mesh_m": spacing, "input_kph": v, **{f"fine_{k}": values[k] for k in METRICS},
                       **{f"coarse_{k}": r[f"hybrid_{k}"] for k in METRICS}})
    return checks


def run(session, source, out):
    if session.key != RACE:
        raise ValueError("Barcelona braking benchmark requires the Barcelona race")
    laps = split_laps(session)
    fit = grip.analyse(session, laps[laps.split.eq("train")])
    car = refitted_field_car(fit)
    lap = simulate(fit.model.line, car, fit.model.zones, two_track=TwoTrack())
    return compare(session, fit.model, car, lap, laps[~laps.split.eq("train")], source, out,
                   apex=fit.line_windows[1] * fit.model.line.length)
