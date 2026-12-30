"""Car systems on the race debrief's corrected-distance grid."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .. import warmup
from ..core.car import Car, G, rules
from ..models import brakes, discs, grip, loads
from ..sim.barcelona import fuel
from ..sim.lapsim import straight_zones
from ..telemetry import corner_samples
from . import channels
from .channels import integers as _pack

SCALE = {"load": 100, "grip": 1000, "heat": 1000, "g": 100}
MODES = ("fastest", "typical")
GAP_REACH_S = .6  # S5's acceleration isn't shown this close to a gap in the speed, where few readings hold it


@dataclass(frozen=True)
class Course:
    x: np.ndarray
    kappa: np.ndarray
    grade: np.ndarray
    in_zone: np.ndarray
    length_m: float
    dx: float


@dataclass(frozen=True)
class TeamCar:
    mu: tuple
    aero: loads.Aero
    crr: float
    rho: float
    radius_g: tuple


def course(line, zones_m, length_m, dx=channels.DX_M):
    x = channels.grid(length_m, dx)
    points = line.lap_distance(line.s)*length_m/line.length
    inside = np.zeros(len(x), bool)
    for a, b in zones_m:
        inside |= ((x >= a) & (x < b)) if a < b else ((x >= a) | (x < b))
    return Course(x, np.interp(x, points, line.kappa, period=length_m),
                  np.interp(x, points, line.grade(), period=length_m), inside, length_m, dx)


def team_car(field, row, rho, phases):
    def interval(value, key, se):
        mid = value*np.exp(row[key+"_pct"]/100)
        spread = np.sqrt(max(0., (row[key+"_se"] or 0.)**2 - (row[key+"_field_se"] or 0.)**2))/100
        spread += se if se is not None and np.isfinite(se) else 0.
        return mid*np.exp(-spread), mid, mid*np.exp(spread)

    car = field.car
    mu = interval(car.mu, "mech", field.se[0])
    cla = interval(car.cla_corner, "downforce", field.se[1])
    lo, hi = brakes.CORNER_CDA_RANGE_M2
    aero = loads.Aero(cla, car.cla_straight, (lo, car.cda_corner, hi), car.cda_corner-car.cda_straight)
    return TeamCar(mu, aero, car.crr, rho, tuple(phases[p]["radius_g"] for p in ("acceleration", "deceleration")))


def accel_on_grid(t_s, trace):
    if not trace or not trace["ms"]:
        return np.full_like(t_s, np.nan, dtype=float)
    return np.interp(t_s*1000, trace["ms"], np.asarray(trace["cg"], float)/100, left=np.nan, right=np.nan)


def braking(lap, accel_g, mass, course, car, *, interval=True, edges=True):
    """Recover work and stored heat, across a short gap in the speed from the readings either side. The switches
    reproduce the original and one-change checks."""
    dt, ds = np.diff(np.r_[lap["t"], lap["lap_time"]]), np.diff(np.r_[course.x, course.length_m])
    speed, slope, active = discs.braking_inputs(channels.bridged(lap["t"], lap["v"])/3.6, accel_g, lap["brk"], dt,
                                               interval=interval, edges=edges)
    forces = [loads.tyre_forces(speed, slope, course.kappa, course.grade, mass, car.rho, cd, car.crr)[0]
              for cd in car.aero.cda_corner]
    return {"brake_kw": discs.wheel_brake_kw(forces[1], speed, active),
            "heat_lo": discs.front_heat(forces[2], speed, active, dt, ds),
            "heat_hi": discs.front_heat(forces[0], speed, active, dt, ds)}


def motion(lap, accel_g, mass, course, car, *, simulated=False):
    """A substituted acceleration changes transfer and tyre demand only. No S5 radius on solver values."""
    radius = 0. if simulated else np.where(accel_g < 0, car.radius_g[1], car.radius_g[0])
    args = lap["v"], accel_g, radius, course.kappa, course.grade, course.in_zone, mass, car.rho
    lo, hi = loads.load_band(*args, car.aero, car.crr)
    lower, upper = loads.grip_band(*args, car.mu[1], car.aero, car.crr)
    return {"ax": accel_g, "load_lo": lo, "load_hi": hi, "grip_lo": lower, "grip_hi": upper}


def derive(lap, accel_g, mass, course, car):
    x, inner, outer = loads.ring(lap["v"], course.in_zone, mass, car.rho, car.mu, car.aero, car.crr, course.grade)
    t, gone = lap["t"], np.isnan(lap["v"])
    near = (abs(t[:, None] - t[gone]) < GAP_REACH_S).any(axis=1)
    seen = np.where(near, np.nan, accel_g)
    # beside a short gap the brake work needs only the speeds either side, elsewhere S5 must support it
    across = np.where(near & np.isfinite(channels.bridged(t, lap["v"])), 0., accel_g)
    return {**motion(lap, seen, mass, course, car), "ay": (lap["v"]/3.6)**2*course.kappa/G,
            "ring_x": x, "ring_lo": inner, "ring_hi": outer,
            **braking(lap, across, mass, course, car)}


def apexes(v_kph, corners, course):
    """The slowest point of each corner, left out beside a gap: the car may have gone slower in it."""
    result = {}
    for n, centre in corners.items():
        idx = np.flatnonzero(grip.lap_window(course.x/course.length_m, centre) & np.isfinite(v_kph))
        if idx.size:
            i = int(idx[np.argmin(v_kph[idx])])
            if np.isfinite(v_kph[[i-1, (i+1) % len(v_kph)]]).all():
                result[n] = i
    return result


def _zones(rows, lap, track):
    zones = []
    for row in rows:
        times = [row["brake_start_s"], row["brake_end_s"]]
        x0, x1 = np.rint(np.interp(times, lap["t"], track.x)).astype(int)
        zone = {"corner": None if pd.isna(row["corner"]) else int(row["corner"]), "x0": int(x0), "x1": int(x1)}
        for key, prefix in (("work", "brake_work"), ("friction", "conditional_friction")):
            zone[key] = [None if pd.isna(v) else round(float(v), 3)
                         for v in (row[prefix+"_low_mj"], row[prefix+"_high_mj"])]
        zones.append(zone)
    return zones


def _pack_motion(values):
    return {"ax": _pack(values["ax"], SCALE["g"]),
            "load": {k: _pack(values["load_"+k].T/1000, SCALE["load"]) for k in ("lo", "hi")},
            "grip": [_pack(values["grip_"+k], SCALE["grip"]) for k in ("lo", "hi")]}


def _view(number, lap, mass, values, zones):
    return {"lap": number, "time": lap["lap_time"], "fuel_kg": fuel(number), "mass_kg": mass,
            "ch": channels._pack({k: lap[k] for k in ("t", *channels.CHANNELS)}),
            **_pack_motion(values), "ay": _pack(values["ay"], SCALE["g"]),
            "ring": {k: _pack(values["ring_"+k], SCALE["g"]) for k in ("x", "lo", "hi")},
            "heat": [_pack(values["heat_"+k], SCALE["heat"]) for k in ("lo", "hi")],
            "zones": zones}


def study(grids, d, model, field, rho, brake_rows, *, acceleration=None):
    fit = d["state_fit"]
    teams = {r["team"]: team_car(field, r, rho, fit["audit"]["phases"]) for r in d["grip"]["teams"]}
    corners = {int(n): model.corner_fraction[n] for n in field.corners.corner}
    track = course(model.line, d["telemetry"]["zones"], model.stats["speed_integrated_lap_m"])
    windows = {} if brake_rows.empty else {k: v.to_dict("records")
                                            for k, v in brake_rows.groupby(["driver", "lap_number"])}
    drivers = {}
    minimum = field.car.rules["mass"]["minimum_kg"]
    for code, replay in d["barcelona"]["replays"].items():
        team = d["cars"][code]["team"]
        traces = {r["lap"]: r["trace"] for r in fit["drivers"].get(code, [])}
        if team not in teams or not traces or not all(replay.get(mode) for mode in MODES):
            continue
        views = {mode: replay[mode]["lap"] for mode in MODES}
        car, laps, stint, start = teams[team], {}, [], None
        for row in sorted(d["timeline"]["drivers"][code], key=lambda r: r["lap"]):
            n = row["lap"]
            lap = grids.get((code, n))
            if lap is None or not row["green"]:
                continue
            mass = minimum + fuel(n)
            values = derive(lap, accel_on_grid(lap["t"], traces.get(n)), mass, track, car)
            if not stint or stint[-1]["lap"] != n-1 or stint[-1]["stint"] != row["stint"]:
                start = None
            peaks, finish = [], []
            for j, key in enumerate(("heat_lo", "heat_hi")):
                values[key], peak, end = discs.carry(values[key], track.x, track.length_m,
                                                      None if start is None else start[j])
                peaks.append(peak)
                finish.append(end)
            valid = bool(np.isfinite(peaks).all())
            grip_at = {str(c): _pack([values["grip_lo"][i], values["grip_hi"][i]], SCALE["grip"])
                       for c, i in apexes(lap["v"], corners, track).items()}
            stint.append({"lap": n, "stint": row["stint"], "fuel_kg": round(fuel(n), 3), "grip": grip_at,
                          "heat": _pack(peaks, SCALE["heat"]) if valid else None,
                          "carry": valid and start is not None})
            start = finish if valid else None
            for mode, number in views.items():
                if n == number and traces.get(n):
                    zones = _zones(windows.get((code, n), []), lap, track)
                    laps[mode] = _view(n, lap, mass, values, zones)
                    if acceleration is not None:
                        alt = motion(lap, acceleration[code, n], mass, track, car, simulated=True)
                        laps[mode]["simMotion"] = _pack_motion(alt)
        if len(laps) == len(MODES):
            drivers[code] = {"team": team, "mu": car.mu, "cla": car.aero.cla_corner, "laps": laps, "stint": stint}
    if not drivers:
        return None
    return {"drivers": drivers, "corners": sorted(corners), "scale": SCALE, "dx": track.dx,
            "ranges": {**loads.CHASSIS_RANGES, "cda": brakes.CORNER_CDA_RANGE_M2, "crr": field.car.crr,
                       "radius": car.radius_g}}


def braking_zones(session, view_laps, rho):
    laps = warmup.laps(session)
    green = laps[laps.green]
    selected = green[green.set_index(["driver", "lap_number"]).index.isin(view_laps)]
    if selected.empty:
        return pd.DataFrame()
    ref, corners, samples = corner_samples(session, green, selected, brakes.MAX_GAP_S)
    key = str(session.meta["circuit_key"])
    zones = straight_zones(ref, corners.to_dict(), key) if key in rules()["active_aero"]["zones"] else None
    rows = []
    for (code, n), trace in samples.groupby(["driver", "lap_number"]):
        car = Car(fuel_kg=fuel(n), rho=rho)
        windows = brakes.windows(trace, ref, corners, car, zones, None)
        if not windows.empty:
            rows.append(windows.assign(driver=code, lap_number=n))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def build(session, d, g, laps, *, acceleration=None):
    from ..bench import systems as bench

    rho = d["conditions"]["air_density"]
    replays = d["barcelona"]["replays"]
    views = {(code, r[m]["lap"]) for code, r in replays.items() for m in MODES if r.get(m)}
    length = g.model.stats["speed_integrated_lap_m"]
    grids = channels.lap_grid(session.car_data, laps[laps.green], length, location=session.table("location"))
    result = study(grids, d, g.model, g.field, rho, braking_zones(session, views, rho), acceleration=acceleration)
    if result:
        result["hasSimMotion"] = acceleration is not None
        track = course(g.model.line, d["telemetry"]["zones"], length)
        phases, teams = d["state_fit"]["audit"]["phases"], d["grip"]["teams"]
        by_team = {r["team"]: team_car(g.field, r, rho, phases) for r in teams}
        cars = {k: by_team[v["team"]] for k, v in result["drivers"].items()}
        result["checks"] = {"sim": bench.sim_check(g.model, g.field, teams, track, rho, phases),
                            "replay": bench.replay_check(replays, track, cars, rho)}
    return result
