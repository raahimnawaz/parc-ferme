"""Time and speed-integrated path length between physical gates around the Barcelona race lap."""

import numpy as np
import pandas as pd
from scipy.integrate import cumulative_trapezoid
from scipy.spatial import cKDTree

from ..core.track import FEED_UNITS_PER_M
from ..laps import LAP_KEY as LAP
from ..laps import thirds
from ..models.state import MAX_GAP_S, max_travel_m
from ..telemetry import moving_fixes
from .barcelona import SHOWCASE

SET = ["driver_number", "stint_number"]

# Intermediates lie on either side of complexes. The timing line closes the partition.
BOUNDARIES = (("Start to T1 braking", 1, -150), ("T1–T3", 3, 155), ("Approach to T4", 4, -105),
              ("T4", 4, 120), ("T5–T6", 6, 75), ("T7–T8", 8, 95), ("T9", 9, 100),
              ("Back straight", 10, -150), ("T10–T12", 12, 120), ("T13–T14", 14, 125))


def segment_sums(trace, length, increments, starts, ends):
    """Integrate piecewise-uniform simulated segment totals between projected physical gates."""
    x = np.r_[trace.distance.to_numpy(), trace.distance.iloc[0] + length]
    y = np.r_[0., np.cumsum(increments)]
    a, b = ((np.asarray(values) - x[0]) % length + x[0] for values in (starts, ends))
    return np.interp(b, x, y) - np.interp(a, x, y) + (b < a) * y[-1]


def gate_times(model, trace, gates):
    return segment_sums(trace, model.line.length, trace.t_step, gates.start, gates.end)


def brake_work(model, trace, windows):
    """Simulated wheel braking work [MJ] between each window's projected start and end."""
    return segment_sums(trace, model.line.length, trace.wheel_brake_kw * trace.t_step / 1000,
                        windows.start, windows.end)


def section_gates(model):
    line = model.line
    interior = [line.lap_distance(model.corner_s[n] + offset) for _, n, offset in BOUNDARIES]
    gates = np.r_[0., interior, line.length]
    if np.any(np.diff(gates) <= 0):
        raise ValueError("Barcelona section gates are out of order")
    return pd.DataFrame({"section": [name for name, _, _ in BOUNDARIES] + ["Run to finish"],
                         "start": gates[:-1], "end": gates[1:]})


def crossing_times(t, distance, gates, duration):
    """Accept a unique forward crossing bracketed by two supported location samples."""
    left, right = distance[:-1], distance[1:]
    times = np.full(len(gates), np.nan)
    times[0], times[-1] = 0., duration
    for j, gate in enumerate(gates[1:-1], start=1):
        hits = np.flatnonzero((left <= gate) & (right > gate))
        if len(hits) == 1:
            i = hits[0]
            dt = t[i+1] - t[i]
            if 0 < dt <= MAX_GAP_S and right[i]-left[i] <= max_travel_m(dt):
                times[j] = t[i] + dt * (gate-left[i]) / (right[i]-left[i])
    return times


CONTROL_FIELDS = ["entry_kph", "min_kph", "exit_kph", "full_throttle_pct", "brake_on_pct"]


def driving_controls(tc, speed, throttle, brake, lo, hi):
    """Interpolate gate speeds and time-weight nearest pedal samples inside supported sections."""
    missing = (np.nan,) * len(CONTROL_FIELDS)
    if not lo < hi or len(tc) < 2 or lo < tc[0] or hi > tc[-1]:
        return missing
    a = max(0, tc.searchsorted(lo, side="right") - 1)
    b = tc.searchsorted(hi, side="left") + 1
    tc, speed, throttle, brake = (v[a:b] for v in (tc, speed, throttle, brake))
    if np.any((np.diff(tc) <= 0) | (np.diff(tc) > MAX_GAP_S)) or not np.isfinite(speed).all() or (speed <= 0).any():
        return missing
    ends = np.interp([lo, hi], tc, speed)
    minimum = np.min(np.r_[ends, speed[(tc > lo) & (tc < hi)]])
    nearest = np.clip((tc[1:] + tc[:-1]) / 2., lo, hi)
    weights = np.diff(np.r_[lo, nearest, hi])
    valid = (throttle >= 0) & (throttle <= 100) & np.isin(brake, [0, 100])
    support = weights[valid].sum()
    full = on = np.nan
    if support >= .8 * (hi - lo):
        full = 100 * weights[valid & (throttle >= 95)].sum() / support
        on = 100 * weights[valid & (brake == 100)].sum() / support
    return ends[0], minimum, ends[1], full, on


def section_observations(session, model, laps, gates, *, controls=False):
    """Interpolate position gate crossings and integrate the independent speed channel between them."""
    line = model.line
    tree = cKDTree(np.c_[line.x, line.y])
    nx, ny = line.normals()
    edges = np.r_[0., gates.end]
    rows = []
    for driver, group in laps.groupby("driver_number"):
        loc = moving_fixes(session.location[session.location.driver_number.eq(driver)]).sort_values("date")
        cd = session.car_data[session.car_data.driver_number.eq(driver)].sort_values("date")
        x, y = loc.x.to_numpy()/FEED_UNITS_PER_M, loc.y.to_numpy()/FEED_UNITS_PER_M
        _, ix = tree.query(np.c_[x, y])
        along = (x-line.x[ix])*ny[ix] - (y-line.y[ix])*nx[ix]
        d = line.lap_distance(line.s[ix] + along)
        for lap in group.itertuples():
            start = lap.date_start
            bounds = [start-pd.Timedelta(seconds=1), start+pd.Timedelta(seconds=lap.lap_time+1)]
            a, b = loc.date.searchsorted(bounds)
            if b-a < 2:
                continue
            t = (loc.date.iloc[a:b]-start).dt.total_seconds().to_numpy()
            path = np.unwrap(d[a:b], period=line.length)
            path -= line.length * np.round(np.interp(0., t, path) / line.length)
            times = crossing_times(t, path, edges, lap.lap_time)
            a, b = cd.date.searchsorted(bounds)
            tc = (cd.date.iloc[a:b]-start).dt.total_seconds().to_numpy()
            v = cd.speed.iloc[a:b].to_numpy()/3.6
            lengths = np.full(len(gates), np.nan)
            if len(tc) >= 2 and np.all(np.diff(tc) > 0):
                # Insert the gates before trapezoidal integration so partial speed samples integrate exactly.
                ticks = np.unique(np.r_[tc, times[np.isfinite(times)]])
                cum = cumulative_trapezoid(np.interp(ticks, tc, v), ticks, initial=0.)
                lengths = np.diff(np.interp(times, ticks, cum))
                for j, (lo, hi) in enumerate(zip(times[:-1], times[1:], strict=True)):
                    inside = (tc[:-1] < hi) & (tc[1:] > lo)
                    if lo < tc[0] or hi > tc[-1] or np.any(np.diff(tc)[inside] > MAX_GAP_S):
                        lengths[j] = np.nan
            if controls:
                pedals = cd.iloc[a:b]
                throttle, brake = pedals.throttle.to_numpy(), pedals.brake.to_numpy()
            for j, name in enumerate(gates.section):
                lo, hi = times[j:j+2]
                row = (driver, lap.lap_number, name, hi-lo, lengths[j])
                if controls:
                    row += driving_controls(tc, v * 3.6, throttle, brake, lo, hi)
                rows.append(row)
    columns = [*LAP, "section", "observed_s", "driven_m"]
    return pd.DataFrame(rows, columns=columns + (CONTROL_FIELDS if controls else []))


def section_budget(laps, sections):
    """Include the residual over unobserved sections so each split adds to its actual mean lap error."""
    driver, lap = SHOWCASE
    tables = []
    subsets = {"held-out drivers": laps[laps.split.eq("driver")], "held-out stints": laps[laps.split.eq("stint")],
               "all held-out laps": laps, f"{driver} {lap}": laps[laps.driver.eq(driver) & laps.lap_number.eq(lap)]}
    for label, g in subsets.items():
        selection = sections.merge(g[LAP], on=LAP, validate="many_to_one")
        known = selection.dropna(subset=["observed_s"])
        table = known.groupby("section", sort=False).size().rename("timed_laps").to_frame()
        unresolved = {}
        for model in ("current", "combined", "blend", "distance", "fixed", "race", "calibrated"):
            table[model] = (known.observed_s-known[model]).groupby(known.section).sum()/len(g)
            unresolved[model] = (g.lap_time-g[model]).mean()-table[model].sum()
        # Count laps with at least one unsupported gate.
        unresolved["timed_laps"] = len(g)-int(known.groupby(LAP).size().eq(sections.section.nunique()).sum())
        table.loc["Unallocated", :] = unresolved
        tables.append(table.reset_index().assign(sample=label, laps=len(g)))
    return pd.concat(tables, ignore_index=True)


def final_section_errors(laps, sections):
    """Score supported gates and use the official green-lap thirds for each tyre set."""
    laps = laps[laps.split.eq("stint")]
    timed = sections[sections.split.eq("stint")].dropna(subset=["observed_s"]).copy()
    timed["bias_s"] = timed.calibrated - timed.observed_s
    timed["abs_s"] = timed.bias_s.abs()
    timed["path_abs_s"] = (timed.fixed - timed.observed_s).abs()
    changes = []
    for key, group in laps.groupby(SET):
        early_laps, late_laps = thirds(group.lap_number)
        if len(early_laps) < 3:
            continue
        same_set = timed[timed.driver_number.eq(key[0]) & timed.stint_number.eq(key[1])]
        for section, samples in same_set.groupby("section"):
            early = samples[samples.lap_number.isin(early_laps)]
            late = samples[samples.lap_number.isin(late_laps)]
            if min(len(early), len(late)) >= 3:
                delta = late[["calibrated", "observed_s"]].median() - early[["calibrated", "observed_s"]].median()
                changes.append((section, abs(delta.calibrated - delta.observed_s)))
    drift = pd.DataFrame(changes, columns=["section", "change_mae_s"]).groupby("section").change_mae_s
    summary = timed.groupby("section").agg(laps=("observed_s", "size"), mae_s=("abs_s", "mean"),
                                           bias_s=("bias_s", "mean"), path_mae_s=("path_abs_s", "mean"),
                                           speed_laps=("min_kph", "count"), pedal_laps=("brake_on_pct", "count"))
    summary = summary.join(timed.groupby("section")[CONTROL_FIELDS].median())
    return summary.join(drift.agg(["count", "mean"]).rename(columns={"count": "stints", "mean": "change_mae_s"})) \
                  .sort_values("mae_s", ascending=False).reset_index()
