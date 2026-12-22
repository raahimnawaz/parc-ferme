"""Report model offsets at native position intervals and test hidden along-track fixes."""

import numpy as np
import pandas as pd
from scipy.integrate import cumulative_trapezoid

from ..core.track import Registration
from ..session import Session
from ..telemetry import moving_fixes
from .barcelona_fp2 import FP2, supported_steps
from .driver_lines import MAX_GAP_S
from .driver_replay import DEST
from .turn9_stint import STINT, key


def hidden_fixes(t, station, valid, clock, speed):
    """Skip alternate position fixes. Score progression between retained neighbours."""
    idx = np.arange(1, len(t) - 1, 2)
    left, right = idx - 1, idx + 1
    a, b = clock.searchsorted(t[left], side="right") - 1, clock.searchsorted(t[right])
    ok = valid[left] & valid[idx] & (a >= 0) & (b < len(clock))
    gaps = np.r_[0, np.cumsum((np.diff(clock) > MAX_GAP_S) | (np.diff(clock) <= 0))]
    ok[ok] &= gaps[a[ok]] == gaps[b[ok]]
    idx = idx[ok]
    time = np.union1d(t, clock)
    integral = cumulative_trapezoid(np.interp(time, clock, speed), time, initial=0.0)
    arc = np.interp(t, time, integral)
    lo, hi = idx - 1, idx + 1
    span = station[hi] - station[lo]
    x = station[idx] - station[lo]
    interp = span * (t[idx] - t[lo]) / (t[hi] - t[lo])
    weighted = span * (arc[idx] - arc[lo]) / (arc[hi] - arc[lo])
    return pd.DataFrame(dict(t_s=t[idx], station_m=station[idx], linear_m=interp - x, speed_m=weighted - x))


def locations(model, test, folder=DEST):
    """Each supported pair defines a section. Positive offset is left of the optimised guide."""
    ref = model.reference
    session = Session(FP2)
    data = dict(tuple(session.car_data.sort_values("date").groupby("driver_number")))
    fixes = dict(tuple(moving_fixes(session.location).sort_values("date").groupby("driver_number")))
    native, hidden = [], []
    for lap in test.itertuples():
        loc, cd = fixes[lap.driver_number], data[lap.driver_number]
        start = lap.date_start
        end = start + pd.Timedelta(seconds=lap.lap_time)
        loc = loc[loc.date.between(start, end)]
        cd = cd[cd.date.between(start, end)]
        t = (loc.date - start).dt.total_seconds().to_numpy()
        s, _ = Registration.identity().project(ref, loc.x, loc.y, feed=True)
        d = np.unwrap(ref.lap_distance(s), period=ref.length)
        d -= np.round(d[0] / ref.length) * ref.length
        ok = supported_steps(t, d)
        clock = (cd.date - start).dt.total_seconds().to_numpy()
        check = hidden_fixes(t, d, ok, clock, cd.speed.to_numpy() / 3.6)
        hidden.append(check.assign(driver=lap.driver, lap=lap.lap_number))
        mid = 0.5 * (d[1:] + d[:-1])[ok]
        path = pd.read_parquet(folder / f"{key(lap)}.parquet")
        base = pd.read_parquet(STINT / "closing" / f"{key(lap)}-traffic.parquet")
        dt = np.diff(t)[ok]
        values = dict(
            driver=lap.driver,
            lap=lap.lap_number,
            interval=np.flatnonzero(ok) + 1,
            start_s=t[:-1][ok],
            end_s=t[1:][ok],
            dt_s=dt,
            from_m=d[:-1][ok],
            to_m=d[1:][ok],
            span_m=np.diff(d)[ok],
            station_m=mid,
        )
        for name, tr in [("replay", path), ("forecast", base)]:
            for col in ("offset_m", "steer_rad", "speed_ms"):
                values[name + "_" + col] = np.interp(mid, tr.ref_m, tr[col], period=ref.length)
        native.append(pd.DataFrame(values))
    rows = pd.concat(native, ignore_index=True)
    errors = pd.concat(hidden, ignore_index=True)
    rows.to_csv(folder / "positions.csv", index=False)
    errors.to_csv(folder / "hidden-positions.csv", index=False)
    print(rows.groupby(["driver", "lap"]).size().describe())
    print(rows[["dt_s", "span_m", "replay_offset_m"]].describe(percentiles=[0.1, 0.5, 0.9]))
    print("offset difference", abs(rows.replay_offset_m - rows.forecast_offset_m).describe())
    print("hidden errors", errors[["linear_m", "speed_m"]].abs().describe(percentiles=[0.5, 0.9, 0.95]))
    return rows, errors
