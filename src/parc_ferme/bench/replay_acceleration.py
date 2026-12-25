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
from ..telemetry import lasting


def constrained_motion(clock, speed, query, duration, replay, *, offset=0.):
    """Return linear motion and the zero-integral replay correction at each query time.

    The prior is piecewise constant in 16 subintervals. Subtracting its mean from
    every step preserves the measured change in speed exactly, at any blend weight.
    The offset is a fraction of a lap, only used for the alignment stress test.
    """
    if len(clock) < 2 or np.any(np.diff(clock) <= 0):
        raise ValueError("Expected increasing sample timestamps")
    dist, tt = distance_clock(clock, speed, duration)
    i = np.clip(np.searchsorted(clock, query, side="right")-1, 0, len(clock)-2)
    step = clock[i+1]-clock[i]
    u = (query-clock[i])/step
    valid = (u >= 0) & (u <= 1) & (step <= state.MAX_GAP_S)
    n = 16
    mid = clock[i, None]+step[:, None]*(np.arange(n)+.5)/n
    prior = longitudinal_g(replay, np.interp(mid, tt, dist)/dist[-1]+offset)
    shape = prior-prior.mean(axis=1, keepdims=True)
    parts = np.clip(u[:, None]*n-np.arange(n), 0., 1.)
    dv = (parts*shape).sum(axis=1)*G*3.6*step/n
    cell = np.minimum((np.clip(u, 0, 1)*n).astype(int), n-1)
    da = shape[np.arange(len(i)), cell]
    linear_g = (speed[i+1]-speed[i])/(step*3.6*G)
    # Extrapolation and dropouts have no supported acceleration. Keep the usual
    # endpoint speeds there so adjacent supported intervals still have a boundary.
    return (np.interp(query, clock, speed), np.where(valid, linear_g, np.nan),
            np.where(valid, dv, 0.), np.where(valid, da, np.nan))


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
    linear, slope, correction, _ = constrained_motion(clock, v, t[hidden], duration, replay)
    ok &= np.isfinite(telemetry) & np.isfinite(sim) & np.isfinite(slope)
    delta = speed[hidden]-speed[prev]
    return pd.DataFrame({"sample": hidden, "braking": brake[prev] >= 50,
                         "linear": linear-speed[hidden], "constrained": linear+correction-speed[hidden],
                         "telemetry": telemetry*G*3.6*dt-delta,
                         "sim": sim*G*3.6*dt-delta}).loc[ok]


def fit_weight(training):
    """The weighted median minimizes absolute speed error for a single bounded coefficient."""
    if not training.split.eq("train").all():
        raise ValueError("Use training laps only")
    rows = training[training.braking]
    delta = rows.constrained-rows.linear
    keep = delta.abs() > 1e-9
    if not keep.any():
        return 0.
    candidates = (-rows.linear[keep]/delta[keep]).sort_values()
    weights = delta.abs().loc[candidates.index].cumsum()
    return float(np.clip(candidates.iloc[weights.searchsorted(weights.iloc[-1]/2)], 0, 1))


def summarize(rows):
    result = {}
    for split, group in rows.groupby("split"):
        result[split] = {}
        for label, selected in (("all", group), ("braking", group[group.braking])):
            errors = selected[["linear", "telemetry", "sim", "constrained", "weighted"]].abs()
            paired = errors[["constrained", "weighted"]].sub(errors.linear, axis=0).groupby(selected.lap_id).mean()
            result[split][label] = {"laps": selected.lap_id.nunique(), "samples": len(selected),
                                    "laps_improved": (paired < 0).sum().to_dict(),
                                    "mae_kph": errors.mean().to_dict(), "p95_kph": errors.quantile(.95).to_dict()}
    return result


def run(session, folder):
    cal, line, zones = load_setup(folder / "setup.npz")
    conditions = load_inputs(folder)
    laps = split_laps(session)
    by_driver = {d: g.sort_values("date") for d, g in session.car_data.groupby("driver_number")}
    results = []
    for r in laps.itertuples():
        car = by_driver[r.driver_number]
        start = r.date_start
        a, b = car.date.searchsorted([start, start+lasting(r.lap_time)])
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
    train = rows[rows.split.eq("train")]
    weight = fit_weight(train)
    held = rows[rows.split.isin(["driver", "stint"])].copy()
    held["weighted"] = held.linear+weight*(held.constrained-held.linear)
    result = summarize(pd.concat([held, held.assign(split="pooled")], ignore_index=True))
    result["fit"] = {"weight": weight, "laps": train.lap_id.nunique(), "braking_samples": int(train.braking.sum())}
    return result


if __name__ == "__main__":
    out = REPORTS / "11307"
    report = run(Session(11307), out / "lap_backtest")
    text = json.dumps(report, indent=2, allow_nan=False)
    (out / "replay_acceleration.json").write_text(text+"\n")
    print(text)
