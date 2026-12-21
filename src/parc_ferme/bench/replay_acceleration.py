"""Check the Barcelona acceleration substitution against hidden speed samples on held-out laps.

Run after the Barcelona lap backtest. This is a reconstruction check. Both methods can
use later observations. Neither the grip nor the acceleration of the real car is known.
"""
import json

import numpy as np
import pandas as pd

from ..core.car import G
from ..debrief.barcelona import longitudinal_g
from ..debrief.channels import distance_clock
from ..models import state
from ..paths import REPORTS
from ..session import Session
from ..sim.barcelona import fuel, load_setup
from ..sim.barcelona_backtest import split_laps
from ..sim.race_conditions import load_inputs


def sample_errors(t, speed, brake, duration, replay, phase=0):
    """Hide every seventh sample before fitting either the clock or the acceleration."""
    hidden = np.arange(3+phase, len(t)-2, 7)
    keep = np.ones(len(t), dtype=bool)
    keep[hidden] = False
    clock, v = t[keep], speed[keep]
    dist, tt = distance_clock(clock, v, duration)
    _, accel = state.smooth(clock, v)
    prev = hidden-1
    dt = t[hidden]-t[prev]
    ok = (dt > 0) & (t[hidden+1] > t[hidden]) & (t[hidden+1]-t[prev] <= state.MAX_GAP_S)
    # Average over the previous-to-hidden interval using the same quadrature for both sources.
    times = t[prev, None]+dt[:, None]*(np.arange(8)+.5)/8
    fraction = np.interp(times, tt, dist)/dist[-1]
    telemetry = np.interp(times, clock, accel).mean(axis=1)
    sim = longitudinal_g(replay, fraction).mean(axis=1)
    ok &= np.isfinite(telemetry) & np.isfinite(sim)
    delta = speed[hidden]-speed[prev]
    return pd.DataFrame({"sample": hidden, "braking": brake[prev] >= 50,
                         "linear": np.interp(t[hidden], clock, v)-speed[hidden],
                         "telemetry": telemetry*G*3.6*dt-delta,
                         "sim": sim*G*3.6*dt-delta}).loc[ok]


def summarize(rows):
    result = {}
    for split, group in rows.groupby("split"):
        result[split] = {}
        for label, selected in (("all", group), ("braking", group[group.braking])):
            errors = selected[["linear", "telemetry", "sim"]].abs()
            result[split][label] = {"laps": selected.lap_id.nunique(), "samples": len(selected),
                                    "mae_kph": errors.mean().to_dict(), "p95_kph": errors.quantile(.95).to_dict()}
    return result


def run(session, folder):
    cal, line, zones = load_setup(folder / "setup.npz")
    conditions = load_inputs(folder)
    laps = split_laps(session)
    by_driver = {d: g.sort_values("date") for d, g in session.car_data.groupby("driver_number")}
    results = []
    for r in laps[laps.split.isin(["driver", "stint"])].itertuples():
        car = by_driver[r.driver_number]
        start = r.date_start
        a, b = car.date.searchsorted([start, start+pd.Timedelta(seconds=r.lap_time)])
        data = car.iloc[a:b]
        if len(data) < 12:
            continue
        t = (data.date-start).dt.total_seconds().to_numpy()
        replay = cal.lap(line, zones, r.team, r.tyre_age, fuel(r.lap_number), revision="calibrated",
                         conditions=conditions.loc[r.driver_number, r.lap_number])
        errors = sample_errors(t, data.speed.to_numpy(float), data.brake.to_numpy(), r.lap_time, replay,
                               phase=int(r.lap_number) % 7)
        results.append(errors.assign(split=r.split, lap_id=r.Index))
    rows = pd.concat(results, ignore_index=True)
    return summarize(pd.concat([rows, rows.assign(split="pooled")]))


if __name__ == "__main__":
    out = REPORTS / "11307"
    report = run(Session(11307), out / "lap_backtest")
    text = json.dumps(report, indent=2, allow_nan=False)
    (out / "replay_acceleration.json").write_text(text+"\n")
    print(text)
