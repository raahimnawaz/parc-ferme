"""Fresh Barcelona FP2 transfer test using the frozen Sunday training fits."""
import argparse

import numpy as np
import pandas as pd

from ..core.car import G
from ..core.track import Registration
from ..laps import LAP_KEY, lap_table
from ..models import grip
from ..models.state import MAX_GAP_S, max_travel_m
from ..paths import REPORTS
from ..session import Session
from ..sim.barcelona_backtest import split_laps
from ..sim.barcelona_hybrid import STATE_COLUMNS, course, interval, qss_trace
from ..sim.barcelona_sections import section_gates
from ..sim.ggv import TwoTrack
from ..sim.lapsim import BRAKE_FORCE_G, kernel_args, qss_speed, simulate
from ..sim.turn2_mpcc import entry_state, horizon, turn2_gates
from ..telemetry import moving_fixes
from .fp2_stint_scores import summarise_stints
from .ggv import refitted_field_car
from .t1_braking import braking_metrics, qss_predictor
from .t1_diagnosis import apex_from_crossing

FP2, RACE = 11301, 11307
ROOT = REPORTS/str(RACE)/"paired_draws"


def eligible_stints(session):
    raw = lap_table(session.laps, session.stints, session.pit, session.race_control, reconcile=False)
    # Practice has no pit-stop table. Exclude both boundary laps of every recorded tyre set.
    bounds = session.stints[["driver_number", "stint_number", "lap_start", "lap_end"]]
    green = raw.merge(bounds, on=["driver_number", "stint_number"], validate="many_to_one")
    green = green[green.green & (green.lap_start < green.lap_number) & (green.lap_number < green.lap_end)]
    sets = green.groupby(["driver_number", "stint_number"])
    counts = sets.size().sort_values(ascending=False, kind="stable")
    return green[sets.lap_number.transform("size") >= 4], counts.index[0]


def gate_crossings(t, d, gate):
    delta = np.diff(d)
    dt = np.diff(t)
    i = np.flatnonzero((d[:-1] <= gate) & (gate < d[1:]) & (dt > 0) &
                       (dt <= MAX_GAP_S) & (delta <= max_travel_m(dt)))
    return t[i] + dt[i]*(gate-d[i])/delta[i]


def supported_steps(t, d):
    dt, delta = np.diff(t), np.diff(d)
    return (dt > 0) & (dt <= MAX_GAP_S) & (delta > 0) & (delta <= max_travel_m(dt))


def pedal_intervals(distance, location_t, car_t, brake, nodes, exit_m):
    """Constrain only intervals fully bracketed by a constant binary reading."""
    result = np.full(len(nodes)-1, np.nan)
    valid = (nodes[:-1] >= distance[0]) & (nodes[1:] <= min(distance[-1], exit_m+1e-7))
    ticks = np.interp(nodes, distance, location_t)
    position_ok = supported_steps(location_t, distance)
    for i in np.flatnonzero(valid):
        lo = max(distance.searchsorted(nodes[i], side="right")-1, 0)
        hi = distance.searchsorted(nodes[i+1])
        if not position_ok[lo:hi].all():
            continue
        a = car_t.searchsorted(ticks[i], side="right")-1
        b = car_t.searchsorted(ticks[i+1])
        if (a >= 0 and b < len(car_t) and np.all(np.diff(car_t[a:b+1]) <= MAX_GAP_S)
                and np.all(brake[a:b+1] == brake[a]) and brake[a] in (0, 100)):
            result[i] = brake[a]
    return result


def observations(session, line, laps, nodes, apex, t2, *, include_pedal=True):
    t0 = pd.Timestamp(session.meta["date_start"])
    def clock(dates):
        return (dates-t0).dt.total_seconds().to_numpy()

    gates = [nodes[0], apex, t2[1]]
    crossings, channels = {}, {}
    for driver, loc in moving_fixes(session.location).groupby("driver_number"):
        loc = loc.sort_values("date")
        s, _ = Registration.identity().project(line, loc.x, loc.y, feed=True)
        t, d = clock(loc.date), line.lap_distance(s)
        crossings[driver] = [gate_crossings(t, d, gate) for gate in gates]
        cd = session.car_data[session.car_data.driver_number.eq(driver)].sort_values("date")
        channels[driver] = (t, d, clock(cd.date), cd.speed.to_numpy(float), cd.brake.to_numpy())
    rows, pedals = [], {}
    for lap in laps.itertuples():
        driver, number = lap.driver_number, lap.lap_number
        record = {k: getattr(lap, k) for k in [*LAP_KEY, "stint_number", "compound"]}
        rows.append(record)
        if driver not in channels:
            continue
        t, d, tc, v, brake = channels[driver]
        start = (lap.date_start-t0).total_seconds()
        left, right = t.searchsorted([start-1, start+lap.lap_time+1])
        indices = []
        for gate in (nodes[0], t2[1]):
            hits = np.flatnonzero((d[left:right-1] <= gate) & (d[left+1:right] > gate))
            if len(hits) == 1:
                indices.append(left+hits[0])
        if len(indices) != 2 or indices[1] < indices[0]:
            continue
        sl = slice(indices[0], indices[1]+2)
        dist, pos_t = d[sl], t[sl]
        points = [nodes[0], apex, *t2]
        if (np.diff(dist) <= 0).any() or (np.diff(pos_t) <= 0).any():
            continue
        at = dist.searchsorted(points, side="right")-1
        if not supported_steps(pos_t, dist)[at].all():
            continue
        begin, at_apex, entry, end = np.interp([nodes[0], apex, *t2], dist, pos_t)
        a, b = tc.searchsorted(begin, side="right")-1, tc.searchsorted(end)
        if a < 0 or b >= len(v):
            continue
        cv, ct, cb = v[a:b+1], tc[a:b+1], brake[a:b+1]
        steps = np.diff(ct)
        needed = (ct[:-1] < end) & (ct[1:] > entry)
        needed[ct.searchsorted([begin, at_apex], side="right")-1] = True
        if (not np.all(steps > 0) or not np.all(steps[needed] <= MAX_GAP_S) or
                not np.all((cv > 0) & np.isfinite(cv))):
            continue
        measured = np.interp([begin, at_apex, entry, end], ct, cv)
        if cb[ct.searchsorted(begin)] or cb[0]:
            continue
        record.update(input_kph=measured[0], apex_kph=measured[1], entry_kph=measured[2],
                      min_kph=min(measured[2:].min(), cv[(ct > entry) & (ct < end)].min(initial=np.inf)),
                      time_s=end-entry)
        if include_pedal:
            mask = pedal_intervals(dist, pos_t, ct, cb, nodes, t2[1])
            pedals[(driver, number)] = mask
            record["pedal_distance_pct"] = 100*np.diff(nodes)[np.isfinite(mask)].sum()/(t2[1]-nodes[0])
        count = 0
        for j, our_time in enumerate((begin, at_apex, end)):
            gaps = [our_time-other[j] for car, other in crossings.items() if car != driver]
            gaps = np.concatenate(gaps)
            gap = gaps[gaps > 0].min(initial=np.inf)
            record[f"gap_{j}_s"] = gap if np.isfinite(gap) else np.nan
            count += gap <= 1.5
        record["observed_nearby"] = bool(count)
    return pd.DataFrame(rows), pedals


def reference_corridor(model, nodes, exit_m):
    line, ref = model.line, model.reference
    along, offset = Registration.identity().project(line, ref.x, ref.y)
    centre = np.interp(nodes, line.lap_distance(along), offset, period=line.length)
    centre[(nodes < nodes[0]+75) | (nodes > exit_m+1e-6)] = np.nan
    return centre, .10


def reference_stations(model, nodes):
    """Reference arc lengths at the gates normal to the searched line."""
    line, ref = model.line, model.reference
    along, _ = Registration.identity().project(line, ref.x, ref.y)
    mapped = line.lap_distance(along)
    keep = (mapped > min(nodes)-20) & (mapped < max(nodes)+20)
    ordered = np.argsort(mapped[keep])
    return np.interp(nodes, mapped[keep][ordered], ref.s[keep][ordered])


def native_reference_grid(model, grid, states, car, exit_m):
    """Drive the native public curvature and arc length with zero lateral offset through T2."""
    line, ref = model.line, model.reference
    nodes = grid.distance.to_numpy()
    s = reference_stations(model, nodes)
    ref_grid = grid.assign(distance=s, kappa=np.interp(s, ref.s, ref.kappa), grade=np.interp(s, ref.s, ref.grade()),
                           left=np.interp(s, ref.s, ref.width_left), right=np.interp(s, ref.s, ref.width_right))
    # Express the Sunday guide and its downstream boundary in the public reference frame.
    ls = nodes+line.start_s
    nx, ny = [np.interp(ls, line.s, v, period=line.length) for v in line.normals()]
    rx, ry = [np.interp(s, ref.s, v) for v in ref.normals()]
    x = np.interp(ls, line.s, line.x, period=line.length)+nx*states[1]
    y = np.interp(ls, line.s, line.y, period=line.length)+ny*states[1]
    guess = states.copy()
    guess[1] = (x-np.interp(s, ref.s, ref.x))*rx+(y-np.interp(s, ref.s, ref.y))*ry
    guess[2] += np.arctan2(rx*ny-ry*nx, rx*nx+ry*ny)
    guess[:, 0] = entry_state(ref_grid.iloc[0], car)
    # The upstream boundary already pins the first offset. Free the path beyond the scoring exit.
    target = np.where((nodes > nodes[0]) & (nodes <= exit_m+1e-6), 0., np.nan)
    return ref_grid, guess, (target, 0.)


def feed_qss_predictor(model, car, lap, start, apex):
    """Drive the same public path as the constrained hybrid, with the original QSS car."""
    line, ref = model.line, model.reference
    d = line.lap_distance(line.s)
    idx = np.flatnonzero((d >= start-1e-7) & (d <= apex+220))
    idx = idx[np.argsort(d[idx])]
    s = reference_stations(model, d[idx])
    if not np.all(np.diff(s) > 0):
        raise ValueError("public path must advance through the Barcelona gates")
    ds = np.r_[np.diff(s), s[-1]-s[-2]]
    k = abs(np.interp(s, ref.s, ref.kappa))
    grade = np.interp(s, ref.s, ref.grade())
    args = kernel_args(car, model.zones[idx])
    cap = np.interp(d[idx[-1]], lap.trace.distance, lap.trace.v_kph)/3.6
    entry, exit_m, at = reference_stations(model, [*turn2_gates(model), apex])

    def predict(kph):
        v = qss_speed(k, grade, ds, *args, lap.deploy_below_kph/3.6,
                      two_track=TwoTrack(), boundaries=(kph/3.6, cap))
        dt = 2*np.diff(s)/(v[1:]+v[:-1])
        trace = pd.DataFrame({"distance": s, "speed_ms": v, "dt_s": np.r_[dt, 0.]})
        return dict(interval(trace, entry, exit_m, ref.length), apex_kph=3.6*np.interp(at, s, v))
    return predict


def run(seed, fitted=None, spacing=4., *, other_stints=False, exact_line=False):
    source = ROOT/f"seed-{seed}"
    session = Session(FP2)
    laps, primary = eligible_stints(session)
    if fitted is None:
        race = Session(RACE)
        train = split_laps(race).query("split == 'train'")
        fit = grip.analyse(race, train, seed=seed)
        car = refitted_field_car(fit)
        lap = simulate(fit.model.line, car, fit.model.zones, two_track=TwoTrack())
    else:
        fit, car, lap = fitted
    model = fit.model
    line = model.line
    expected = qss_trace(lap, line.length)
    archived = pd.read_csv(source/"hybrid/qss_lap.csv")[expected.columns]
    if archived.shape != expected.shape or not np.allclose(expected, archived, atol=1e-7, rtol=0):
        raise ValueError("regenerate the Sunday hybrid and training reports for this fit")
    start = pd.read_csv(source/"braking/lap_predictions.csv", nrows=1).start_m.item()
    apex = fit.line_windows[1]*line.length
    t2 = turn2_gates(model)
    grid, _ = course(model, lap, spacing, full=True, upstream_m=section_gates(model).end.iloc[0]-start)
    grid = grid[grid.distance <= apex+230].copy()
    nodes = grid.distance.to_numpy()
    checks = pd.read_csv(source/"hybrid/mesh_checks.csv").query("model == 'hybrid_replay'").iloc[0]
    grid["electric_budget_kj"] *= checks.budget_fraction
    guide = pd.read_csv(source/"hybrid/hybrid_lap.csv").iloc[:-1]
    states = np.array([np.interp(nodes, guide.distance, guide[k], period=line.length) for k in STATE_COLUMNS])
    obs, pedals = observations(session, line, laps, nodes, apex, t2, include_pedal=not other_stints)
    obs["primary"] = obs.driver_number.eq(primary[0]) & obs.stint_number.eq(primary[1])
    if other_stints:
        obs = obs.loc[~obs.primary].copy()
        obs["driver"] = obs.driver_number.map(session.acronyms)
    else:
        train = pd.read_csv(source/"diagnosis/training.csv").iloc[0]

    def metrics(d, v, t, brake, start, apex, *, telemetry):
        result = braking_metrics(d, v, t, brake, start, apex, telemetry=telemetry)
        trace = pd.DataFrame({"distance": d, "speed_ms": v, "dt_s": np.r_[np.diff(t), 0.]})
        result.update(interval(trace, *t2, line.length))
        return result

    qss = qss_predictor(model, car, lap, start, apex, metrics=metrics)
    feed_qss = feed_qss_predictor(model, car, lap, start, apex)
    corridor = reference_corridor(model, nodes, t2[1])
    score_apex, score_t2, score_length = apex, t2, line.length
    if exact_line:
        grid, states, corridor = native_reference_grid(model, grid, states, car, t2[1])
        entry, exit_m, score_apex = reference_stations(model, [*t2, apex])
        score_t2, score_length = (entry, exit_m), model.reference.length
    score_nodes = grid.distance.to_numpy()
    # Let all variants choose downstream speed. Pinning the faster searched-line terminal speed
    # can make a slower reference path infeasible before it can recover on exit.
    bounds = [("feed", corridor)] if other_stints else [("free", None), ("feed", corridor)]
    solvers = {name: horizon(grid, car, states[:, 0], False, terminal=states[:, -1], reusable=True,
                             state_guess=states, corridor=bound, free_terminal_speed=True)
               for name, bound in bounds}
    records = []
    for r in obs.dropna(subset=["input_kph"]).itertuples():
        record = {k: getattr(r, k) for k in LAP_KEY}
        records.append(record)
        if not other_stints:
            pred = qss(r.input_kph)
            record.update({f"qss_{k}": pred[k] for k in ["time_s", "entry_kph", "min_kph", "apex_kph"]})
            at180 = qss(r.input_kph, train.utilisation)["at_180_m"]
            record["rate_apex_kph"] = apex_from_crossing(train.late_rate_ms2, apex-at180) if at180 < apex else np.nan
            record["median_apex_kph"] = train.apex_median_kph
            if not r.primary:
                continue
        record.update({f"qss_feed_{k}": v for k, v in feed_qss(r.input_kph).items()})
        state = states[:, 0].copy()
        state[0] = r.input_kph/3.6
        if not other_stints:
            mask = pedals[r.driver_number, r.lap_number]
            record.update(brake_on_segments=np.sum(mask == 100), brake_off_segments=np.sum(mask == 0))
        previous = None
        for name in (("feed",) if other_stints else ("free", "feed", "pedal", "no_deploy")):
            try:
                if name in ("pedal", "no_deploy"):
                    if not np.any(mask == 100) or not np.any(mask == 0):
                        record[f"{name}_status"] = "missing pedal state"
                        continue
                    replay = grid.assign(electric_budget_kj=0.) if name == "no_deploy" else grid
                    x, u, dt = horizon(replay, car, state, False, previous, terminal=states[:, -1],
                                       state_guess=states, corridor=corridor, pedal=mask, free_terminal_speed=True)
                else:
                    x, u, dt = solvers[name](state)
            except RuntimeError as exc:
                if "return_status is" not in str(exc):
                    raise
                record[f"{name}_status"] = str(exc).split("return_status is")[-1].strip(" '\n")
                continue
            if name != "free":
                centre, tolerance = corridor
                if np.nanmax(abs(x[1]-centre)) > tolerance+1e-5:
                    raise ValueError("hybrid left the reference corridor")
            if name in ("pedal", "no_deploy"):
                threshold = -car.mass*G*BRAKE_FORCE_G/1000
                if (np.any(u[2, mask == 100] > threshold+1e-5) or np.any(u[2, mask == 0] < threshold-1e-5)):
                    raise ValueError("hybrid violated the observed pedal state")
            if name in ("feed", "pedal"):
                previous = (x, u)
            trace = pd.DataFrame({"distance": score_nodes, "speed_ms": x[0], "dt_s": np.r_[dt, 0.]})
            values = interval(trace, *score_t2, score_length)
            record.update({f"{name}_{k}": v for k, v in values.items()})
            record[f"{name}_apex_kph"] = 3.6*np.interp(score_apex, score_nodes, x[0])
            record[f"{name}_status"] = "solved"
        print(seed, r.driver_number, r.lap_number, record["feed_status"], flush=True)
    out = REPORTS/str(FP2)/"transfer"
    if other_stints:
        out = out/"other-stints"
    if exact_line:
        out = out/"exact-line"
    out.mkdir(parents=True, exist_ok=True)
    obs.merge(pd.DataFrame(records), how="left", on=LAP_KEY, validate="one_to_one").assign(seed=seed).to_csv(
        out/(f"seed-{seed}.csv" if spacing == 4. else f"seed-{seed}-{spacing:g}m.csv"), index=False)


def summarise(root):
    seeds = (0, 1, 2)
    runs = pd.concat([pd.read_csv(root/f"seed-{s}.csv") for s in seeds])
    if runs.duplicated([*LAP_KEY, "seed"]).any() or set(runs.seed.unique()) != set(seeds):
        raise ValueError("expected one record per lap and draw")
    metrics = ("apex_kph", "entry_kph", "min_kph", "time_s")
    models = ("qss", "qss_feed", "free", "feed", "pedal", "no_deploy")

    def common(frame, columns):
        supported = frame.dropna(subset=columns)
        return supported[supported.groupby(LAP_KEY).seed.transform("size") == len(seeds)]

    primary = common(runs[runs.primary], [f"{m}_{k}" for m in models for k in metrics])
    primary.to_csv(root/"stint.csv", index=False, float_format="%.6f")
    scores = []
    for seed, draw in primary.groupby("seed"):
        for model in models:
            row = {"seed": seed, "model": model, "laps": len(draw)}
            for metric in metrics:
                error = draw[f"{model}_{metric}"]-draw[metric]
                row[f"{metric}_mae"], row[f"{metric}_bias"] = error.abs().mean(), error.mean()
            scores.append(row)
    pd.DataFrame(scores).to_csv(root/"scores.csv", index=False, float_format="%.6f")
    field = common(runs, [f"{m}_apex_kph" for m in ("qss", "rate", "median")]).copy()
    for model in ("qss", "rate", "median"):
        field[model] = (field[f"{model}_apex_kph"]-field.apex_kph).abs()
    drivers = field.groupby("driver_number").agg(laps=("lap_number", "nunique"), qss=("qss", "mean"),
                                                rate=("rate", "mean"), median=("median", "mean"))
    drivers.to_csv(root/"drivers.csv", float_format="%.6f")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--seed", type=int)
    action.add_argument("--score", action="store_true")
    parser.add_argument("--spacing", type=float, choices=(2., 4.), default=4.)
    parser.add_argument("--other-stints", action="store_true", help="compare both public-path models on the other sets")
    parser.add_argument("--exact-line", action="store_true", help="pin hybrid nodes to the public path")
    args = parser.parse_args()
    if args.exact_line and not args.other_stints:
        parser.error("--exact-line applies to the other-stints comparison")
    if args.score:
        root = REPORTS/str(FP2)/"transfer"
        if args.other_stints:
            root = root/"other-stints"
            summarise_stints(root/"exact-line" if args.exact_line else root)
        else:
            summarise(root)
    else:
        run(args.seed, spacing=args.spacing, other_stints=args.other_stints, exact_line=args.exact_line)
