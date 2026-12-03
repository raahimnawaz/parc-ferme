"""Retrospective corner phases on a confirmed tyre set, measured at fixed track locations."""

import numpy as np
import pandas as pd

from .. import warmup
from ..laps import thirds
from ..sim.stint import green_stint_laps
from ..telemetry import corner_samples
from . import track_traffic
from .grip import FLAT_OUT_THROTTLE
from .state import MAX_GAP_S, max_travel_m

PHASE_METRICS = ["corner_time_s", "entry_to_apex_s", "apex_kph", "apex_to_exit_s"]


def phase_window(samples, marker, length, entry_m, exit_m):
    """Time from the entry gate to the sampled speed minimum and from there to the exit gate."""
    t, s, v, throttle = (samples[k].to_numpy(float) for k in ("t", "s", "v", "throttle"))
    d = (s - marker + length/2) % length - length/2

    # Locate unique forward crossings. The signed distance wraps half a lap away from the corner.
    steps = np.diff(d)

    def crossing(gate):
        hits = np.flatnonzero((d[:-1] <= gate) & (d[1:] > gate) & (steps < length/2))
        return hits[0] if len(hits) == 1 else None

    left, right = crossing(-entry_m), crossing(exit_m)
    if left is None or right is None or left >= right:
        return {"status": "missing_or_ambiguous_crossing"}
    window = slice(left, right+2)
    dt, ds = np.diff(t[window]), np.diff(d[window])
    if (not np.isfinite(d[window]).all() or not np.isfinite(v[window]).all() or np.any(v[window] <= 0)
            or not np.all((dt > 0) & (dt <= MAX_GAP_S)) or not np.all((ds >= 0) & (ds < max_travel_m(dt)))):
        return {"status": "unsupported_telemetry"}

    def at(gate, i, values):
        return np.interp(gate, d[i:i+2], values[i:i+2])

    start, end = at(-entry_m, left, t), at(exit_m, right, t)
    entry, exit_speed = at(-entry_m, left, v), at(exit_m, right, v)
    measured = {"entry_kph": 3.6*entry, "exit_kph": 3.6*exit_speed, "corner_time_s": end-start}
    inner = (t > start) & (t < end)
    measured["samples_inside"] = int(inner.sum())
    if not inner.any():
        return {**measured, "status": "no_interior_sample"}
    pedals = throttle[inner]
    if not np.all((pedals >= 0) & (pedals <= 100)):
        return {**measured, "status": "unsupported_pedals"}
    if np.min(pedals) >= FLAT_OUT_THROTTLE:
        return {**measured, "status": "flat_out"}
    minimum = v[inner].min()
    bottom = np.flatnonzero(inner & (v == minimum))
    if minimum >= min(entry, exit_speed) or np.any(np.diff(bottom) != 1):
        return {**measured, "status": "no_unique_interior_minimum"}
    apex = (t[bottom[0]] + t[bottom[-1]]) / 2
    return {**measured, "status": "measured", "apex_kph": 3.6*minimum,
            "entry_to_apex_s": apex-start, "apex_to_exit_s": end-apex}


def corner_gates(positions, length):
    """Entry and exit gates up to 100 m from each sorted marker. Neighbouring corners share at most a
    midpoint, including across the timing line."""
    gaps = (positions.to_numpy() - np.roll(positions, 1)) % length
    return np.minimum(100., gaps/2), np.minimum(100., np.roll(gaps, -1)/2)


def field_passages(session, selected):
    """Corner passages of the selected laps on the reference line of the session's green laps."""
    laps = warmup.laps(session)
    ref, corners, samples = corner_samples(session, laps[laps.green], selected, MAX_GAP_S)
    fractions = {n: ref.lap_distance(s)/ref.length for n, s in corners.items()}
    traffic = track_traffic.corner_gaps(session.location, selected, ref, fractions)
    return ref, corners, samples, passages(selected, ref, corners, samples, traffic)


def analyse(session, driver, stint):
    return field_passages(session, green_stint_laps(session, driver, stint))[-1]


def passages(selected, ref, corners, samples, traffic):
    """Measure each selected driver-lap against the same gates and observed traffic."""
    positions = corners.sort_values()
    entries, exits = corner_gates(positions, ref.length)
    by_lap = {key: group for key, group in samples.groupby(["driver_number", "lap_number"], sort=False)}
    rows = []
    for lap in selected.itertuples():
        trace = by_lap.get((lap.driver_number, lap.lap_number))
        for (n, marker), entry, exit_m in zip(positions.items(), entries, exits, strict=True):
            phase = (phase_window(trace, marker, ref.length, entry, exit_m)
                     if trace is not None else {"status": "missing_lap_telemetry"})
            rows.append({"driver": lap.driver, "driver_number": lap.driver_number, "lap_number": lap.lap_number,
                         "stint": lap.stint_number, "compound": lap.compound, "tyre_age": lap.tyre_age, "corner": n,
                         "entry_before_marker_m": entry, "exit_after_marker_m": exit_m, **phase})
    columns = ["driver", "driver_number", "lap_number", "stint", "compound", "tyre_age", "corner",
               "entry_before_marker_m", "exit_after_marker_m", "status", "corner_time_s",
               "entry_kph", "apex_kph", "exit_kph", "entry_to_apex_s", "apex_to_exit_s", "samples_inside"]
    return pd.DataFrame.from_records(rows, columns=columns).merge(
        traffic, on=["driver_number", "lap_number", "corner"], how="left", validate="one_to_one")


def stint_change(rows):
    """Compare the first and last third of green laps, with the same lap selection at every corner."""
    laps = np.unique(rows.lap_number)
    early, late = thirds(laps)
    summaries = []
    for corner, group in rows.groupby("corner"):
        record = {"corner": corner, "green_laps": len(laps), "laps_per_group": len(early)}
        medians = {}
        for label, numbers in (("early", early), ("late", late)):
            part = group[group.lap_number.isin(numbers)]
            record[f"{label}_timed"] = int(part.corner_time_s.count())
            record[f"{label}_split"] = int(part.apex_kph.count())
            medians[label] = part[PHASE_METRICS].median().where(part[PHASE_METRICS].count() >= 3)
        record.update((medians["late"] - medians["early"]).add_prefix("change_").to_dict())
        summaries.append(record)
    return pd.DataFrame(summaries)
