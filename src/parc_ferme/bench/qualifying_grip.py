"""Set each circuit's field grip from FP3 corner speeds. Qualifying data are never read here.

Entries carry grip relative to the field, so one number per circuit fixes the field's own level.
Run after bench.qualifying has written its inputs, then rerun bench.qualifying to use the result.
"""

import json
import pickle
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from .qualifying import CACHE, DEST, GRIP, TRACKS, simulate

LEVELS = (1.0, 1.08, 1.16)
WINDOW_M = 50.0  # minimum speed within this distance of the mapped corner
LIFT = 95.0  # a corner counts when the field's median minimum throttle in the window is below this


def near(stations, corner, length):
    return np.abs((stations - corner + length / 2) % length - length / 2) <= WINDOW_M


def observed(samples, laps, markers, length):
    """Minimum speed and throttle at each corner on each driver's fastest supported FP3 lap."""
    rows = []
    best = laps.sort_values("lap_time").groupby("driver").head(1)
    for lap in best.itertuples():
        z = samples[(samples.driver == lap.driver) & (samples.lap_number == lap.lap_number)]
        for corner, station in markers.items():
            w = z[near(z.s.to_numpy(), station, length)]
            if len(w) >= 2:
                rows.append(dict(driver=lap.driver, corner=corner, stations=w.s.to_numpy(), fp3=w.v.min(),
                                 throttle=w.throttle.min()))
    frame = pd.DataFrame(rows)
    lifted = frame.groupby("corner").throttle.median()
    return frame[frame.corner.isin(lifted.index[lifted < LIFT])].drop(columns="throttle")


def solve(job):
    folder, code, level = job
    ctx = pickle.loads((folder / "inputs.pkl").read_bytes())
    entry = ctx[-1][code]["entry"]
    # Inputs saved before a calibration hold the relative grip alone.
    entry = replace(entry, grip=entry.grip * level)
    try:
        trace, _ = simulate(ctx, code, override=entry)
    except (RuntimeError, ValueError) as exc:
        return code, level, str(exc)[-80:]
    return code, level, trace[["distance", "speed_ms"]]


def crossing(levels, errors):
    """The first level where the median speed error rises through zero, or None outside the grid."""
    for a, b, low, high in zip(levels[:-1], levels[1:], errors[:-1], errors[1:], strict=True):
        if low <= 0 <= high and high > low:
            return float(a - low * (b - a) / (high - low))
    return None


def calibrate(name, pool, base=DEST):
    ctx = pickle.loads((base / name / "inputs.pkl").read_bytes())
    line, markers = ctx[0], ctx[3]
    session = TRACKS[name][1]
    laps = pd.read_csv(CACHE / f"{session}-laps.csv")
    if not laps.phase.eq("P").all():
        raise ValueError("grip must come from practice only")
    seen = observed(pd.read_parquet(CACHE / f"{session}-samples.parquet"), laps, markers, line.length)
    drivers = [d for d in seen.driver.unique() if d in ctx[-1]]
    errors, failed = {level: [] for level in LEVELS}, []
    for code, level, trace in pool.map(solve, [(base / name, d, g) for d in drivers for g in LEVELS]):
        if isinstance(trace, str):
            failed.append((code, level, trace))
            continue
        for r in seen[seen.driver == code].itertuples():
            # Sparse samples miss the true minimum, so read the simulated lap at the same stations.
            value = np.interp(r.stations, trace.distance, trace.speed_ms).min()
            errors[level].append(dict(driver=code, corner=r.corner, error=100 * (value / r.fp3 - 1)))
    # Compare every level on the same driver-corner pairs.
    table = pd.concat([pd.DataFrame(errors[g]).assign(level=g) for g in LEVELS])
    table = table.pivot_table(index=["driver", "corner"], columns="level", values="error").dropna()
    medians = table.median().to_numpy()
    return dict(level=crossing(LEVELS, medians), medians_pct=medians.round(3).tolist(), pairs=len(table),
                drivers=table.index.get_level_values("driver").nunique(),
                corners=sorted(table.index.get_level_values("corner").unique()), failed=failed)


def run(workers=6, base=DEST, out=GRIP):
    if Path(out).exists():
        raise ValueError("field grip already set. Remove the file and rebuild the inputs before refitting")
    with ProcessPoolExecutor(max_workers=workers) as pool:
        result = {name: calibrate(name, pool, base) for name in TRACKS}
    for name, row in result.items():
        print(name, row, flush=True)
    if any(row["level"] is None for row in result.values()):
        raise RuntimeError("FP3 corner speeds fall outside the grip grid")
    Path(out).write_text(json.dumps(dict(levels=LEVELS, circuits=result), indent=1) + "\n")
    return result


if __name__ == "__main__":
    run()
