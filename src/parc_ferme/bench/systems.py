"""Recovery tests for the car view. Thresholds fixed before the Barcelona run."""
from collections import defaultdict
from dataclasses import replace

import numpy as np
import pandas as pd

from ..core.car import G, Gearing
from ..debrief import channels, systems
from ..models import loads, state
from ..sim.lapsim import RaceLoads, simulate
from .fake import render

TOLERANCES = {"cornering": {"median": 3, "p95": 6}, "braking": {"median": 5, "p95": 10},
              "wheel_energy": {"median": 5, "max": 10}, "peak_heat": {"max": 10},
              "deposited": {"max": 5}, "mean_heat": {"max": 5}}
GEARING = Gearing((40., 52., 63., 72., 81., 90., 98., 106.), 11500.)


def _report(errors, names, hits=None):
    strata = {}
    for key in names:
        limits = TOLERANCES[key]
        values = np.asarray(errors[key])
        valid = values[np.isfinite(values)]
        row = {"n": len(valid), "missing": len(values)-len(valid), "tolerance": limits}
        for metric, pct in (("median", 50), ("p95", 95), ("max", 100)):
            if metric in limits or metric == "median":
                row[metric] = float(np.percentile(valid, pct)) if len(valid) else None
        if hits is not None and key in hits:
            row["coverage"] = float(np.mean(hits[key])) if hits[key] else None
        row["passed"] = bool(len(valid) and all(row[m] <= target for m, target in limits.items()))
        strata[key] = row
    return {"strata": strata, "passed": all(r["passed"] for r in strata.values())}


def _relative(predicted, truth):
    return abs(predicted/truth - 1)*100 if truth > 0 else np.nan


def _zones(brake):
    starts, stops = np.flatnonzero(np.diff(np.r_[False, brake >= 50, False])).reshape(-1, 2).T
    return [slice(a, b) for a, b in zip(starts, stops, strict=True)]


def _truth(lap, line, car, course):
    tr = lap.trace
    v = tr.v_kph.to_numpy()/3.6
    ax = (np.roll(v, -1)-v)/tr.t_step.to_numpy()/G
    straight = tr.straight_mode.to_numpy()
    cd = np.where(straight, car.cda_straight, car.cda_corner)
    cl = np.where(straight, car.cla_straight, car.cla_corner)
    k = np.interp(tr.s, line.s, line.kappa)
    slope = np.interp(tr.s, line.s, line.grade())
    forces = loads.tyre_forces(v, ax, k, slope, car.mass, car.rho, cd, car.crr)
    grip = loads.grip_used(*forces, v, car.mass, car.rho, car.mu, cl)
    x = tr.driven_distance_m.to_numpy()*course.length_m/tr.path_step_m.sum()
    return [np.interp(course.x, x, y, period=course.length_m)
            for y in (grip, ax, tr.wheel_brake_kw, tr.front_heat_mj)]


def sim_check(model, field, teams, course, rho, phases, *, seed=11307):
    errors, hits = defaultdict(list), defaultdict(list)
    rng = np.random.default_rng(seed)
    start = pd.Timestamp("2026-06-14T13:00:00Z")
    for row in teams:
        spec = systems.team_car(field, row, rho, phases)
        car = replace(field.car, mu=spec.mu[1], cla_corner=spec.aero.cla_corner[1],
                      fuel_kg=channels.SIM_FUEL_KG, rho=rho)
        lap = simulate(model.line, car, model.zones, loads=RaceLoads(np.full(len(model.line.s), car.mass)))
        cd, _ = render(lap, GEARING, start, 1, np.arange(.17, .38, .01), rng, dropout=.035)
        laps = pd.DataFrame([dict(driver_number=1, driver="SIM", lap_number=1, green=True, date_start=start,
                                  lap_time=lap.lap_time, s1=None, s2=None, s3=None, st_speed=None)])
        grid = channels.lap_grid(cd, laps, course.length_m, course.dx)["SIM", 1]
        t = (cd.date-start).dt.total_seconds().to_numpy()
        _, accel = state.smooth(t, cd.speed.to_numpy(float))
        ax = np.interp(grid["t"], t, accel, left=np.nan, right=np.nan)
        values = systems.derive(grid, ax, car.mass, course, spec)
        grip, truth_ax, wheel, heat = _truth(lap, model.line, car, course)
        low, high = values["grip_lo"], values["grip_hi"]
        for key, mask in (("cornering", (grip >= .99) & (abs(truth_ax) <= .2)), ("braking", truth_ax <= -2)):
            errors[key].extend(100*abs((low[mask]+high[mask])/2-grip[mask]))
            valid = mask & np.isfinite(low+high)
            hits[key].extend((low[valid] <= grip[valid]) & (high[valid] >= grip[valid]))
        dt = np.diff(np.r_[grid["t"], lap.lap_time])
        middle = (values["heat_lo"]+values["heat_hi"])/2
        for zone in _zones(grid["brk"]):
            errors["wheel_energy"].append(_relative(values["brake_kw"][zone] @ dt[zone], wheel[zone] @ dt[zone]))
            errors["peak_heat"].append(_relative(middle[zone].max(), heat[zone].max()))
        deposit = (lap.trace.front_brake_kw*lap.trace.t_step).sum()
        errors["deposited"].append(_relative(RaceLoads.front_share*(values["brake_kw"] @ dt), deposit))
    return _report(errors, ("cornering", "braking", "wheel_energy", "peak_heat", "deposited"), hits)


def replay_check(replays, course, cars, rho):
    errors = defaultdict(list)
    for code, spec in cars.items():
        for mode in systems.MODES:
            replay = replays[code][mode]
            ch = replay["ch"]
            grid = {"t": np.asarray(ch["t"])/1000, "v": np.asarray(ch["v"], float),
                    "brk": np.asarray(ch["brk"]), "lap_time": replay["time"]}
            _, accel = state.smooth(grid["t"], grid["v"])
            values = systems.derive(grid, accel, 768 + replay["fuel_kg"], course, replace(spec, rho=rho))
            middle = (values["heat_lo"]+values["heat_hi"])/2
            truth = np.asarray(ch["heat"])/100
            for zone in _zones(grid["brk"]):
                errors["peak_heat"].append(_relative(middle[zone].max(), truth[zone].max()))
            errors["mean_heat"].append(_relative(middle.mean(), truth.mean()))
    return _report(errors, ("peak_heat", "mean_heat"))
