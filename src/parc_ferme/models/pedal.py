"""How drivers bring the power back after a corner, measured from the pedal channel.

`exits` collects the pedal from a corner's slowest sample until the car slows again. `law` fits one line to all of them,
clipped at full pedal:

    pedal = min(1, start + per_ms * slowest speed + per_s * seconds since)

The clip matters. Fitted only to samples short of full pedal, the rate reads low, because the quick exits drop out.
"""

from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from ..session import Session
from ..sim.pedal import Pedal
from ..telemetry import lost_rows

UNTIL_S = 3.0  # the pedal is followed this long
CLEAR_S = 2.5  # exits that end sooner lead straight into another corner and are left out
SLOWED_KPH, SLOWEST_KPH = 25, 270  # a corner takes this much speed off and gets below this
BEFORE, AFTER = 14, 20  # samples searched on each side of the slowest one
PUSH = {"Race": 1.03, "Qualifying": 1.02}  # laps kept, as a share of the driver's best


def exits(car_data: pd.DataFrame, laps: pd.DataFrame) -> pd.DataFrame:
    """Pedal samples after every corner of the given laps: driver, exit, slowest speed [m/s], seconds since, pedal.
    Samples over 100% are left out: the feed writes 104 where it has no pedal. So are samples that repeat an older one,
    and corners whose slowest point is next to one (`telemetry.lost_rows`)."""
    parts = []
    for driver, d in car_data.sort_values("date").groupby("driver_number"):
        begins = laps[laps.driver_number == driver].sort_values("date_start")
        if len(d) < BEFORE + AFTER or begins.empty:
            continue
        t = (d.date - d.date.iloc[0]).dt.total_seconds().to_numpy()
        v, pedal, lost = d.speed.to_numpy(float), d.throttle.to_numpy(float) / 100, lost_rows(d)
        i = np.arange(BEFORE, len(v) - AFTER)
        i = i[(v[i] < SLOWEST_KPH) & (v[i] <= v[i - 1]) & (v[i] < v[i + 1])]
        i = i[v[i[:, None] - np.arange(1, BEFORE + 1)].max(axis=1) > v[i] + SLOWED_KPH]
        i = i[~lost[i[:, None] + np.arange(-1, 2)].any(axis=1)]

        start = (begins.date_start - d.date.iloc[0]).dt.total_seconds().to_numpy()
        lap = np.searchsorted(start, t[i], side="right") - 1
        i = i[(lap >= 0) & (t[i] < start[lap] + begins.lap_duration.to_numpy()[lap])]

        after = i[:, None] + np.arange(AFTER)
        since = t[after] - t[i][:, None]
        speeding = np.cumprod(np.c_[np.ones(len(i), bool), np.diff(v[after]) >= -1], axis=1).astype(bool)
        clear = np.where(speeding, since, 0).max(axis=1) >= CLEAR_S
        keep = speeding & (since <= UNTIL_S) & clear[:, None] & (pedal[after] <= 1) & ~lost[after]
        row, col = np.nonzero(keep)
        parts.append(pd.DataFrame({"driver_number": driver, "exit": i[row], "slowest_ms": v[i[row]] / 3.6,
                                   "t": since[row, col], "pedal": pedal[after[row, col]]}))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def law(found: pd.DataFrame) -> Pedal:
    """The clipped line with the smallest mean absolute miss."""
    v, t, pedal = (found[c].to_numpy() for c in ("slowest_ms", "t", "pedal"))

    def miss(x):
        return np.abs(pedal - np.minimum(1.0, x[0] + x[1] * v + x[2] * t)).mean()

    best = minimize(miss, (0.1, 0.008, 0.3), method="Nelder-Mead", options={"xatol": 1e-4, "fatol": 1e-7})
    return Pedal(*(float(x) for x in best.x))


def by_circuit(found: pd.DataFrame) -> pd.DataFrame:
    """The law at each circuit, in races and in qualifying."""
    rows = {key: {**law(d)._asdict(), "exits": len(d.drop_duplicates(["session_key", "driver_number", "exit"]))}
            for key, d in found.groupby(["kind", "circuit"])}
    return pd.DataFrame.from_dict(rows, orient="index")


def measure(session_key: int) -> pd.DataFrame:
    """Exits on the push laps of a dry race or qualifying session. Empty for any other session."""
    s = Session(session_key)
    kind = s.meta["session_name"]
    if kind not in PUSH or s.weather.rainfall.max() > 0:
        return pd.DataFrame()
    laps = s.laps.dropna(subset=["date_start", "lap_duration"])
    laps = laps[laps.lap_duration < PUSH[kind] * laps.groupby("driver_number").lap_duration.transform("min")]
    found = exits(s.car_data, laps)
    return found.assign(session_key=session_key, kind=kind, circuit=s.meta["circuit_short_name"])


def season(session_keys) -> pd.DataFrame:
    with ProcessPoolExecutor() as pool:
        return pd.concat(pool.map(measure, session_keys), ignore_index=True)
