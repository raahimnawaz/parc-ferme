"""T9 action distributions from frozen FP2 histories and lap-start traffic scenarios."""

import json

import numpy as np
import pandas as pd

from ..core.track import Registration
from ..laps import LAP_KEY
from ..models.pace import CLEAR_AIR_S
from ..session import Session
from ..telemetry import moving_fixes
from .barcelona_fp2 import FP2
from .sensors import t9_edges
from .turn9_controls import key, overlap
from .turn9_stint import STINT, action_features, brake_probability, trace_path


def traffic_at_start(track, driver, start, fixes, station, pace, marker, rng):
    """Advance other cars from their last two fixes strictly before the forecast cutoff."""
    order = np.argsort(station)
    s = station[order]
    speed = pace[order]
    clock = np.r_[0., np.cumsum(2*np.diff(s)/(speed[1:]+speed[:-1]))]
    eta = np.interp(marker, s, clock)
    candidates = []
    for number, frame in fixes.items():
        if number == driver:
            continue
        j = frame.date.searchsorted(start)
        if j < 2:
            continue
        pair = frame.iloc[j-2:j]
        age = (start-pair.date.iloc[-1]).total_seconds()
        dt = (pair.date.iloc[-1]-pair.date.iloc[0]).total_seconds()
        if not (0 < dt <= 1.5 and 0 <= age <= 1.5):
            continue
        diff = (pair.s.iloc[-1]-pair.s.iloc[0]+track/2) % track-track/2
        if not 5 < diff/dt < 110:
            continue
        here = (pair.s.iloc[-1]+age*diff/dt) % track
        # Include cars just behind, as well as traffic already on the approach.
        if here > track-500:
            here -= track
        if here > marker:
            continue
        headway = np.interp(here, s, clock) if here >= 0 else here/speed[0]
        closing = np.interp(here % track, s, speed)-diff/dt
        # Let current relative speed decay over the next few seconds.
        delay = 4*np.clip(closing/max(10., diff/dt), -.5, 2.)
        candidates.append((headway-delay, closing))
    if not candidates:
        return (0., 0., 0)
    gap, closing = np.array(candidates).T
    spread = np.clip(.04*(eta-gap), .4, 2.)
    draws = rng.normal(gap, spread, (512, len(gap)))
    near = (draws >= 0) & (draws < CLEAR_AIR_S)
    probability = near.any(axis=1).mean()
    approach = (near*np.clip(closing, -15, 15)).sum()/max(1, near.sum())
    return (probability, probability*approach, len(gap))


def traffic_features(model, grid, laps, histories):
    loc = moving_fixes(Session(FP2).location).copy()
    s, _ = Registration.identity().project(model.reference, loc.x, loc.y, feed=True)
    loc["s"] = model.reference.lap_distance(s)
    fixes = {n: df.sort_values("date").reset_index(drop=True) for n, df in loc.groupby("driver_number")}
    length = model.reference.length
    rows = []
    for lap in laps.itertuples():
        rng = np.random.default_rng([lap.driver_number, lap.lap_number])
        rows.append(traffic_at_start(length, lap.driver_number, lap.date_start, fixes, grid.ref_m.to_numpy(),
                                     histories[key(lap)][0][0], model.corner_fraction[9]*length, rng))
    return np.array(rows)


def action_label(lap, obs, seed, edges):
    """Infer effective braking from kinetic loss less modelled resistance during the flag."""
    a, b = edges[[20, 40]]
    segments = json.loads(lap.intervals)
    pressed = [(x, y, dt) for x, y, dt, brake, _ in segments if brake and y > x]
    released = [x for x, y, _, brake, throttle in segments if (brake or throttle < 95) and y > x]
    off = min(released, default=b)
    if not pressed:
        return (off-a, b-a, 0., 0.)
    station = seed.ref_m.to_numpy()
    velocity = seed.speed_ms.to_numpy()
    path = .5*(velocity[1:]+velocity[:-1])*seed.dt_s.to_numpy()[:-1]
    mass = seed.mass_kg.to_numpy()[:-1]
    resistance = seed.net_kn.to_numpy()[:-1]*path-.0005*mass*np.diff(velocity**2)
    marks = np.r_[a, obs.ref_m, b]
    values = np.r_[lap.observed_20_kph, obs.kph, lap.observed_40_kph]/3.6
    work = distance = 0.
    for x, y, _ in pressed:
        weights = overlap(station, x, y)
        v0, v1 = np.interp([x, y], marks, values)
        kg = np.average(mass, weights=weights)
        work += .0005*kg*(v0*v0-v1*v1)-weights@resistance
        distance += weights@path
    return (off-a, pressed[0][0]-a, sum(seg[2] for seg in pressed), np.maximum(0., work/distance))


def predict_actions(features, train, labels, field, traffic):
    """Separate phase prediction and conditional timing. Use similar earlier laps as scenarios."""
    if not train.split.eq("train").all() or len(labels) != len(train):
        raise ValueError("invalid training rows")
    early = field.split.eq("train").to_numpy()
    if not train[LAP_KEY].reset_index(drop=True).equals(field.loc[early, LAP_KEY].reset_index(drop=True)):
        raise ValueError("training rows are misaligned")
    x = np.column_stack([features, traffic]) if traffic is not None else features
    # Labels for later rows are deliberately absent, including when updating driver history.
    y = np.full(len(x), "", dtype=object)
    y[early] = train.phase
    probability = brake_probability(x, early, y)
    base = x[early]
    scale = np.maximum(base.std(axis=0), 1.e-6)
    if traffic is not None:
        scale[-2:] = np.maximum(scale[-2:], [.25, 2.])
    plans = {}
    for i in np.flatnonzero(~early):
        lap = field.iloc[i]
        out = dict(prob=probability[i], choice="brake" if probability[i] >= .5 else "lift")
        similarity = np.exp(-.5*np.mean(np.clip((base-x[i])/scale, -3., 3.)**2, axis=1))
        similarity *= np.where(train.driver_number.to_numpy() == lap.driver_number, 2., 1.)
        for phase in ("brake", "lift"):
            mask = train.phase.eq(phase).to_numpy()
            weights = similarity[mask]
            weights /= weights.sum()
            draws = labels[mask]
            centre = weights@draws
            spread = np.sqrt(weights@(draws-centre)**2)
            for k, name in enumerate(("off_m", "onset_m", "duration_s", "force_kn")):
                out[phase+"_"+name] = centre[k]
                out[phase+"_"+name+"_sd"] = spread[k]
        plans[key(lap)] = out
    return plans


def target_profile(plan, seed, edges, car, recorded=None):
    """Map a predicted brake or lift schedule onto partial MPCC control intervals."""
    s = seed.ref_m.to_numpy()
    a, b = edges[[20, 40]]
    weight = overlap(s, a, b)
    speed = .5*(seed.speed_ms.to_numpy()[1:]+seed.speed_ms.to_numpy()[:-1])
    drive = car.driveline_eff*car.ice_w/1000/speed
    effort = np.zeros_like(weight)
    if recorded is None:
        action = plan["choice"]
        off = a+plan[action+"_off_m"]
        if off > a:
            effort += drive*overlap(s, a, min(b, off))
        if action == "brake":
            start = a+plan["brake_onset_m"]
            clock = np.r_[0., np.cumsum(seed.dt_s.to_numpy()[:-1])]
            end = min(b, np.interp(np.interp(start, s, clock)+plan["brake_duration_s"], clock, s))
            effort -= plan["brake_force_kn"]*overlap(s, start, end)
    else:
        # Recorded timing is for replay only. Never reveal a held-out force or speed.
        for x, y, _, brake, throttle in json.loads(recorded):
            if y > x:
                signed = -plan["brake_force_kn"] if brake else drive*throttle/100
                effort += signed*overlap(s, x, y)
    force = np.divide(effort, weight, out=np.zeros_like(effort), where=weight > 0)
    return np.r_[force, 0.], np.r_[weight, 0.]


def control_plans(model, car, grid, laps, histories, destination):
    """Build forecasts first. Only the separate replay receives measured pedal intervals."""
    train = laps[laps.split == "train"]
    edges = t9_edges(model)
    obs = pd.read_parquet(STINT/"sections/observed.parquet")
    windows = obs[(obs.section == "T9") & obs.bin.between(21, 40)].groupby(LAP_KEY)
    labels = []
    for lap in train.itertuples():
        seed = pd.read_parquet(trace_path(lap, "train"))
        labels.append(action_label(lap, windows.get_group((lap.driver_number, lap.lap_number)), seed, edges))
    labels = np.asarray(labels)
    if not np.isfinite(labels).all():
        raise ValueError("incomplete calibration observations")
    field = laps[[*LAP_KEY, "date_start", "split"]].copy()
    x = action_features(model, grid, histories, field)
    traffic = traffic_features(model, grid, field, histories)
    base = predict_actions(x, train, labels, field, None)
    adjusted = predict_actions(x, train, labels, field, traffic[:, :2])
    plans = {mode: {} for mode in ("pedal", "both", "traffic", "replay")}
    rows = []
    for lap in field[field.split == "test"].itertuples():
        code = key(lap)
        seed = pd.read_parquet(trace_path(lap, "state"))
        plans["pedal"][code] = plans["both"][code] = target_profile(base[code], seed, edges, car)
        plans["traffic"][code] = target_profile(adjusted[code], seed, edges, car)
        for mode, fit in (("both", base), ("traffic", adjusted)):
            rows.append(dict(mode=mode, driver_number=lap.driver_number, lap_number=lap.lap_number, **fit[code]))
    for lap in laps[laps.split == "test"].itertuples():
        seed = pd.read_parquet(trace_path(lap, "state"))
        plans["replay"][key(lap)] = target_profile(adjusted[key(lap)], seed, edges, car, lap.intervals)
    field[["p_close", "weighted_closing_ms", "candidates"]] = traffic
    field.to_csv(destination/"traffic.csv", index=False)
    pd.DataFrame(rows).to_csv(destination/"plans.csv", index=False)
    return plans
