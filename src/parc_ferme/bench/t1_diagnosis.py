"""Paired Barcelona T1 diagnostics. Each intervention holds the draw's field car and reference line fixed."""

import numpy as np
import pandas as pd

from ..core.car import G
from ..laps import LAP_KEY
from ..sim.barcelona_hybrid import STATE_COLUMNS, course, interval
from ..sim.barcelona_sections import section_gates
from ..sim.lapsim import BRAKE_FORCE_G
from ..sim.turn2_mpcc import horizon
from .t1_braking import braking_metrics, downcross, measured, qss_predictor

KEYS = [*LAP_KEY, "split"]
# Gates before the training-derived apex. Freeze these across models, draws and holdouts.
GATES = (190, 160, 130, 100, 75, 55, 35, 15, 0)


def profile_metrics(distance, speed, time, brake, start, apex, *, telemetry):
    out = braking_metrics(distance, speed, time, brake, start, apex, telemetry=telemetry)
    for offset in GATES:
        out[f"v_{offset}"] = 3.6*np.interp(apex-offset, distance, speed)
    t180 = downcross(speed[distance <= apex], 50., time[distance <= apex])
    ta = np.interp(apex, distance, time)
    if np.isfinite(t180) and ta > t180:
        knots = np.r_[t180, time[(time > t180) & (time < ta)], ta]
        v = np.interp(knots, time, speed)
        out["distance_integral_m"] = np.sum(np.diff(knots) * (v[1:]+v[:-1])/2)
        out["late_time_s"] = ta-t180
    return out


def corridor_runs(model, car, lap, source, held, start, apex, out):
    guide = pd.read_csv(source/"hybrid_lap.csv").iloc[:-1]
    fraction = pd.read_csv(source/"mesh_checks.csv").query("model == 'hybrid_replay'").budget_fraction.item()
    inputs = np.sort(held.input_kph.unique())
    sample = np.unique(np.quantile(inputs, [0., .25, .5, .75, 1.], method="nearest"))
    records = []
    for spacing in (4., 2.):
        grid, gates = course(model, lap, spacing, full=True, upstream_m=section_gates(model).end.iloc[0]-start)
        grid = grid.loc[grid.distance <= apex+230].copy()
        grid["electric_budget_kj"] *= fraction
        d = grid.distance.to_numpy()
        states = np.array([np.interp(d, guide.distance, guide[k], period=model.line.length) for k in STATE_COLUMNS])
        window = (d >= apex-65) & (d <= apex+40)
        for width in (None, .10, .02):
            bounded = grid.copy()
            if width is not None:
                half_width = car.rules["dimensions"]["width_m"]/2 + width
                bounded.loc[window, ["left", "right"]] = bounded.loc[window, ["left", "right"]].clip(upper=half_width)
            solver = horizon(bounded, car, states[:, 0], False, terminal=states[:, -1],
                             reusable=True, state_guess=states)
            name = "free" if width is None else f"{width:.2f}m"
            for kph in (inputs if spacing == 4. and width != .10 else sample):
                state = states[:, 0].copy()
                state[0] = kph/3.6
                row = {"spacing_m": spacing, "corridor": name, "input_kph": kph}
                try:
                    x, u, dt = solver(state)
                except RuntimeError as exc:
                    if "return_status is" not in str(exc):
                        raise
                    row["status"] = str(exc).split("return_status is")[-1].strip(" '\n")
                else:
                    v = x[0]
                    frame = pd.DataFrame({"distance": d, "speed_ms": v, "dt_s": np.r_[dt, 0.]})
                    brake = np.r_[u[2] < -car.mass*G*BRAKE_FORCE_G/1000, False]
                    row.update(profile_metrics(d, v, np.r_[0., dt.cumsum()], brake, start, apex, telemetry=False))
                    row.update(interval(frame, *gates, model.line.length), status="solved",
                               peak_offset_m=np.max(np.abs(x[1, window])))
                records.append(row)
    pd.DataFrame(records).to_csv(out/"corridor.csv", index=False)


def onset_fit(residual):
    """Match location by varying available wheel braking. Return the closest visited feasible setting."""
    lo, hi = .45, 1.
    candidates = {u: residual(u) for u in (lo, hi)}
    if candidates[lo] < 0 < candidates[hi]:
        for _ in range(8):
            u = (hi+lo)/2
            candidates[u] = residual(u)
            if candidates[u] < 0:
                lo = u
            else:
                hi = u
    return min(candidates, key=lambda u: abs(candidates[u]))


def late_rate(apex_speed, remaining):
    """Net loss of squared speed per twice the remaining projected distance, in m/s²."""
    if np.any(np.asarray(remaining) <= 0):
        raise ValueError("the 180 km/h crossing must precede the apex")
    return (50.**2-(apex_speed/3.6)**2)/(2*remaining)


def apex_from_crossing(rate, remaining):
    squared = 50.**2-2*rate*remaining
    if np.any(np.asarray(squared) <= 0):
        raise ValueError("late deceleration would stop the car before the apex")
    return 3.6*np.sqrt(squared)


def error_terms(obs_apex, sim_apex, obs_left, sim_left):
    """Symmetric two-factor identity for signed apex-speed error in km/h."""
    obs_a, sim_a = late_rate(obs_apex, obs_left), late_rate(sim_apex, sim_left)
    factor = 3.6**2/(obs_apex+sim_apex)
    return factor*(obs_a+sim_a)*(obs_left-sim_left), factor*(obs_left+sim_left)*(obs_a-sim_a)


def braking_runs(session, laps, model, car, lap, held, out):
    start, apex = held.start_m.iloc[0], held.apex_m.iloc[0]
    obs = measured(session, model, laps, start, apex, metrics=profile_metrics)
    qualified = obs.dropna(subset=["input_kph", "brake_m", "at_180_m", "apex_kph", "distance_integral_m"])
    train = qualified[qualified.split.eq("train")]
    qss = qss_predictor(model, car, lap, start, apex, metrics=profile_metrics)
    speeds = np.sort(train.input_kph.unique())

    def training_error(u):
        marks = {v: qss(v, u)["brake_m"] for v in speeds}
        residual = train.input_kph.map(marks)-train.brake_m
        if residual.isna().any():
            raise ValueError("a training onset could not be reproduced")
        return residual.median()

    utilisation = onset_fit(training_error)
    trained_rate = np.median(late_rate(train.apex_kph, apex-train.at_180_m))
    trained_speed = train.apex_kph.median()
    pd.DataFrame([{"training_laps": len(train), "utilisation": utilisation, "late_rate_ms2": trained_rate,
                   "apex_median_kph": trained_speed}]).to_csv(out/"training.csv", index=False)
    rows = held.merge(qualified, on=KEYS, suffixes=("", "_observed"), validate="one_to_one")
    if len(rows) != len(held) or not np.allclose(rows.apex_kph, rows.apex_kph_observed):
        raise ValueError("the new measurement must reproduce the frozen T1 cohort")

    records = []
    for r in rows.itertuples():
        fixed = qss(r.input_kph, utilisation)
        oracle_u = onset_fit(lambda u, r=r: qss(r.input_kph, u)["brake_m"]-r.brake_m)
        oracle = qss(r.input_kph, oracle_u)
        original = qss(r.input_kph)
        row = {k: getattr(r, k) for k in KEYS}
        row.update(obs_apex=r.apex_kph, obs_onset=r.brake_m, obs_at180=r.at_180_m, obs_rate=late_rate(
            r.apex_kph, apex-r.at_180_m), projected_minus_integrated_m=apex-r.at_180_m-r.distance_integral_m,
            bracket_lo=r.bracket_lo_m, bracket_hi=r.bracket_hi_m, oracle_u=oracle_u, median_baseline=trained_speed,
            obs180_train_rate=apex_from_crossing(trained_rate, apex-r.at_180_m))
        for name, values in (("qss", original), ("early", fixed), ("oracle", oracle)):
            row.update({f"{name}_{k}": values[k] for k in ("brake_m", "apex_kph", "at_180_m", "decel_ms2")})
            row[f"{name}_train_rate"] = apex_from_crossing(trained_rate, apex-values["at_180_m"])
        for offset in GATES:
            row[f"obs_v_{offset}"] = getattr(r, f"v_{offset}")
            row[f"qss_v_{offset}"] = original[f"v_{offset}"]
        for name in ("qss", "hybrid"):
            predicted = getattr(r, f"{name}_apex_kph")
            sim_left = apex-getattr(r, f"{name}_at_180_m")
            terms = error_terms(r.apex_kph, predicted, apex-r.at_180_m, sim_left)
            row.update({f"{name}_crossing_term": terms[0], f"{name}_late_term": terms[1],
                        f"{name}_apex_kph": predicted, f"{name}_late_rate": late_rate(predicted, sim_left),
                        f"{name}_obs180": apex_from_crossing(late_rate(predicted, sim_left), apex-r.at_180_m),
                        f"{name}_train_rate": apex_from_crossing(trained_rate, sim_left)})
        records.append(row)
    pd.DataFrame(records).to_csv(out/"braking.csv", index=False)


def line_runs(model, car, lap, held, start, apex, out):
    """Drive three reconstructed paths between identical physical gates with the same car and deployment threshold."""
    from ..core.track import Registration
    from ..sim.ggv import TwoTrack
    from ..sim.lapsim import kernel_args, qss_speed

    line = model.line
    distance = line.lap_distance(line.s)
    idx = np.flatnonzero((distance >= start-1e-7) & (distance <= apex+220))
    idx = idx[np.argsort(distance[idx])]
    end = distance[idx[-1]]
    frac = (apex-distance[idx][0]) / line.ds
    # Exact start and end nodes. The apex lies between nodes on the searched line.
    gates = np.array([start, apex, end]) + line.start_s
    xy = [np.interp(gates, line.s, coord, period=line.length) for coord in (line.x, line.y)]
    cap = np.interp(end, lap.trace.distance, lap.trace.v_kph)/3.6
    vstar = lap.deploy_below_kph/3.6
    rows = []
    for name, track in (("searched", line), ("minimum_curvature", model.min_curvature),
                        ("feed_reference", model.reference)):
        at, _ = Registration.identity().project(track, *xy)
        if name == "searched":
            at = gates
        # Keep the apex itself out of the kernel mesh. Sample at the same fractional grid position
        # as the original QSS trace, for a direct reproduction on the searched line.
        s = np.interp(np.arange(len(idx)), [0., frac, len(idx)-1.], at)
        if np.any(np.diff(s) <= 0):
            raise ValueError("the three Barcelona gates must be in increasing track order")
        ds = np.r_[np.diff(s), s[-1]-s[-2]]
        k = np.abs(np.interp(s, track.s, track.kappa, period=track.length))
        grade = np.interp(s, track.s, track.grade(), period=track.length)
        args = kernel_args(car, model.zones[idx])
        for speed in np.sort(held.input_kph.unique()):
            v = qss_speed(k, grade, ds, *args, vstar, two_track=TwoTrack(), boundaries=(speed/3.6, cap))
            rows.append({"line": name, "input_kph": speed, "apex_kph": 3.6*np.interp(at[1], s, v),
                         "distance_to_apex_m": at[1]-at[0], "min_radius_m": 1/k[np.abs(s-at[1]) <= 40].max()})
    pd.DataFrame(rows).to_csv(out/"lines.csv", index=False)


def turn2_clock(session, model, held_laps, source, out):
    """Split the gate clock into speed-integrated distance and time per metre on matched T2 laps."""
    from ..sim.barcelona_sections import section_observations
    from ..sim.turn2_mpcc import turn2_gates

    entry, exit_m = turn2_gates(model)
    gates = pd.DataFrame({"section": ["approach", "T2", "remainder"], "end": [entry, exit_m, model.line.length]})
    observations = section_observations(session, model, held_laps, gates, controls=True).query("section == 'T2'")
    rows = held_laps[KEYS].merge(observations, on=LAP_KEY, validate="one_to_one")
    if len(rows) != len(held_laps) or rows[["driven_m", "observed_s", "min_kph"]].isna().any().any():
        raise ValueError("the T2 clock requires supported gate times and an integrated speed trace for every lap")
    pred = pd.read_csv(source/"section_predictions.csv").query("section == 'T2 window'").set_index("model")
    tr = pd.read_csv(source/"hybrid_lap.csv")
    inside = tr.distance.between(entry-1e-6, exit_m+1e-6)
    section = tr.loc[inside]
    if not np.allclose(section.distance.iloc[[0, -1]], [entry, exit_m], rtol=0, atol=1e-6):
        raise ValueError("the T2 gates must be native hybrid trace nodes")
    v = section.speed_ms.to_numpy()
    hybrid_length = np.sum(.5*(v[1:]+v[:-1])*section.dt_s.iloc[:-1])
    for name, length in (("qss", exit_m-entry), ("hybrid", hybrid_length)):
        sim_t = pred.at[name, "time_s"]
        obs_length = rows.driven_m
        obs_pace, sim_pace = rows.observed_s/obs_length, sim_t/length
        rows[f"{name}_length_m"] = length
        rows[f"{name}_time_s"] = sim_t
        rows[f"{name}_length_term_s"] = .5*(obs_pace+sim_pace)*(obs_length-length)
        rows[f"{name}_speed_term_s"] = .5*(obs_length+length)*(obs_pace-sim_pace)
    rows.to_csv(out/"t2_clock.csv", index=False)


def run(session, root, seed):
    from ..models import grip
    from ..sim.barcelona_backtest import split_laps
    from ..sim.barcelona_hybrid import qss_trace
    from ..sim.ggv import TwoTrack
    from ..sim.lapsim import simulate
    from .ggv import refitted_field_car

    path = root/f"seed-{seed}"
    keys = pd.read_csv(root/"common_laps/braking_keys.csv")
    held = keys.merge(pd.read_csv(path/"braking/lap_predictions.csv"), on=KEYS, validate="one_to_one")
    if len(held) != len(keys):
        raise ValueError("missing frozen braking-test laps")
    laps = split_laps(session)
    fit = grip.analyse(session, laps[laps.split.eq("train")], seed=seed)
    car = refitted_field_car(fit)
    model = fit.model
    lap = simulate(model.line, car, model.zones, two_track=TwoTrack())
    expected = qss_trace(lap, model.line.length)
    archived = pd.read_csv(path/"hybrid/qss_lap.csv")[expected.columns]
    if archived.shape != expected.shape or not np.allclose(archived, expected, rtol=0., atol=1e-7):
        raise ValueError("the archived guide and this training fit differ")
    out = path/"diagnosis"
    out.mkdir(exist_ok=True)
    start, apex = held.start_m.iloc[0], held.apex_m.iloc[0]
    braking_runs(session, laps, model, car, lap, held, out)
    line_runs(model, car, lap, held, start, apex, out)
    corner = pd.read_csv(root/"common_laps/turn2_keys.csv").merge(laps, on=KEYS, validate="one_to_one")
    turn2_clock(session, model, corner, path/"hybrid", out)
    corridor_runs(model, car, lap, path/"hybrid", held, start, apex, out)
