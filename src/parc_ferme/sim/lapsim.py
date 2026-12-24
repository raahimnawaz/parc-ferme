"""S2 quasi-steady-state lap simulator for a 2026 car, with active aero zones and an electrical energy budget.

Ported from engine-map-pinn's QSS solver and extended for 2026: a power unit split into ICE and MGU-K with the
speed taper, braking-only harvesting capped by MGU-K power, a deployment threshold chosen so the lap is
energy-neutral, straight mode only inside FIA zones, and road grade.
"""

from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
import pandas as pd
from numba import njit

from ..core.car import Car, G, rules
from ..core.ers import deploy_fraction
from ..core.track import Track
from . import drivetrain, ggv
from .pedal import Pedal, press

VMAX = 120.0
VMIN = 5.0
BRAKE_FORCE_G = 0.1
WING_PASSES = 4


def inside(x: np.ndarray, spans) -> np.ndarray:
    """Whether each x lies in one of the (start, end) spans. A span that ends before it starts runs through the lap's
    start."""
    x, out = np.asarray(x, float), np.zeros(len(x), bool)
    for start, end in spans:
        out |= (x >= start) & (x < end) if start < end else (x >= start) | (x < end)
    return out


def fia_to_lap(fia_m, lap_length_m: float, circuit) -> np.ndarray:
    """Distances on the FIA's map of an OpenF1 circuit as distances along a lap of ours `lap_length_m` long. The map
    runs along the centreline from the control line. Our laps start a little past it."""
    fia = rules()["fia_map"][str(circuit)]
    return np.mod(np.asarray(fia_m, float) * lap_length_m / fia["length_m"] - fia["lap_start_m"], lap_length_m)


def straight_zones(line: Track, corner_s: dict[int, float], circuit, exit_m: float = 60.0,
                   entry_m: float = 150.0) -> list[tuple[list, float, float]]:
    """The straight-mode zones of an OpenF1 circuit: the corners each runs between, and its start and end along the
    line. A zone starts where the flaps are half open: `half_open_s` past the FIA's line, at the race field's speed
    there. Without the FIA's lines it starts `exit_m` past the first corner's apex, which was 4 to 138 m before them
    at Barcelona. It ends `entry_m` before the next corner's apex, or where the FIA's zone ends if that is earlier."""
    aero, numbers, out = rules()["active_aero"], sorted(corner_s), []
    lines = aero["lines"].get(str(circuit))
    for zone in aero["zones"][str(circuit)]:
        a, b = (numbers[-1], numbers[0]) if zone == ["start_finish"] else zone
        start, end = corner_s[a] + exit_m, corner_s[b] - entry_m
        if lines:
            at = lines[str(a)]
            opens = (corner_s[a] + at["opens_m"] if "opens_m" in at else
                     line.start_s + fia_to_lap(at["fia_m"], line.length, circuit))
            start = opens + aero["half_open_s"] * at["kph"] / 3.6
            end = corner_s[b] - max(entry_m, at.get("closes_m", 0.0))
        out.append((zone, start % line.length, end % line.length))
    return out


def zone_mask(line: Track, corner_s: dict[int, float], circuit) -> np.ndarray:
    """An OpenF1 circuit's straight-mode zones (`straight_zones`) as a mask along the line."""
    return inside(line.s, [(start, end) for _, start, end in straight_zones(line, corner_s, circuit)])


@dataclass(frozen=True)
class BrakingModel:
    """Longitudinal tyre-force utilisation and electrical recovery convention in the lap solver."""
    utilisation: float = 1.0
    dc_cap: bool = False

    def __post_init__(self):
        if not 0 < self.utilisation <= 1:
            raise ValueError("braking utilisation must be greater than zero and at most one")


@dataclass(frozen=True)
class RaceLoads:
    """Segment masses and assumed front-axle fraction of the total wheel braking demand. A `deploy_map` scales the
    MGU-K deployment limit segment by segment: 0 forbids deployment there, 1 leaves the limit as it is. A lap whose
    charge swings past the energy store is an error unless `hold_store` is off, as for one that replays battery use
    measured on cars that may recover more than this one."""
    mass_kg: np.ndarray
    front_share: float = .55
    cooling_half_distance_m: float = 500.
    rear_recovery: bool = True
    limit_deploy: bool = True
    cool_discs: bool = True
    deploy_map: np.ndarray | None = None
    hold_store: bool = True


@dataclass
class Lap:
    trace: pd.DataFrame
    lap_time: float
    deploy_mj: float
    harvest_mj: float
    soc_swing_mj: float
    deploy_below_kph: float


class RearAxle(NamedTuple):
    """Chassis for the rear-drive traction limit, which a lap runs only when given one. The rear axle's shares of the
    weight and of the downforce and the centre-of-gravity height are estimates, the S2 two-track car's shared
    assumptions; the wheelbase is from the rules."""
    weight: float = .54
    aero: float = .55
    cg_height_m: float = .28

    def kernel(self, car: Car) -> tuple:
        """Weight share, downforce share and pitch (CG height / wheelbase), as the speed kernel takes them."""
        return self.weight, self.aero, self.cg_height_m / car.rules["dimensions"]["wheelbase_m"]


@njit(cache=True)
def rear_drive_limit(vv, m, k, cla, mu, half_rho, weight, aero, pitch):
    """Largest drive force [N] the rear axle carries at speed vv. It holds its share of the weight and downforce plus
    the load the drive force itself moves rearward (pitch = CG height / wheelbase), and its friction circle also
    carries its share of the cornering force, which steady yaw balance sets at its share of the weight. Solves
    F^2 + side^2 = (mu (load + F pitch))^2 for F."""
    load = weight * m * G + aero * half_rho * cla * vv * vv
    side = weight * m * vv * vv * k
    a = 1.0 - (mu * pitch) ** 2
    reach = mu * mu * load * pitch
    disc = reach * reach + a * ((mu * load) ** 2 - side * side)
    return (reach + np.sqrt(disc)) / a if disc > 0.0 else 0.0


@njit(cache=True)
def _push(vv, deploy, m, k, grade, cla, cda, f_long, rolling, eff, ice_w, mguk_w, half_rho, rear, train, gear, shift,
          share):
    """Acceleration [m/s^2] on a `share` of the power, or at the grip `f_long` where that is less."""
    if train is not None:
        return drivetrain.powered_accel(vv, gear, shift, deploy, m, k, grade, cla, cda, f_long, ice_w, mguk_w, half_rho,
                                        rear, train, share)
    p = ice_w + mguk_w * deploy_fraction(vv) if deploy else ice_w
    f = min(share * eff * p / max(vv, VMIN), f_long)
    return (f - half_rho * cda * vv * vv - rolling - m * G * grade) / m


@njit(cache=True)
def _drive_accel(vv, deploy, m, k, grade, cla, cda, mu, rolling, eff, ice_w, mguk_w, half_rho, traction, rear,
                 two_track=None, train=None, gear=0, shift=0.0, share=1.0, lean=None):
    """Acceleration [m/s^2] at speed vv under power, with or without the MGU-K, limited by the grip cornering
    leaves and, with `traction`, by the rear axle's grip (`rear` = weight share, downforce share, pitch). A `train`
    in `gear` replaces the fixed driveline efficiency and the constant rolling resistance; `shift` [N] is the push
    of a gear change. A driver on a `share` of the power never asks for less than holds the speed. `lean` [m/s^2] is
    the cornering a banked road does for the tyres."""
    if lean is not None:
        k = k - lean / (vv * vv)
    f_grip = mu * (m * G + half_rho * cla * vv * vv)
    f_lat = m * vv * vv * k
    f_long = np.sqrt(max(f_grip * f_grip - f_lat * f_lat, 0.0))
    if two_track is not None:
        f_long = ggv.longitudinal(vv, k, m, half_rho * cla, mu, two_track, True)
    if traction:
        f_long = min(f_long, rear_drive_limit(vv, m, k, cla, mu, half_rho, rear[0], rear[1], rear[2]))
    args = (vv, deploy, m, k, grade, cla, cda, f_long, rolling, eff, ice_w, mguk_w, half_rho, rear, train, gear, shift)
    a = _push(*args, share)
    if share < 1.0 and a < 0.0:
        a = max(a, min(_push(*args, 1.0), 0.0))
    return a


@njit(cache=True)
def _drive_step(vv, ds, v_star, m, k, grade, cla, cda, mu, rolling, eff, ice_w, mguk_w, half_rho, traction, rear,
                two_track=None, train=None, gear=0, shift=0.0, share=1.0, lean=None):
    """Squared speed at the end of a powered segment entered at vv, with the MGU-K deploying below v_star. Where the
    speed reaches v_star inside the segment the step is split there, as an integrator splits a step at a switch, so
    deployment ends (or starts) where the speed crosses v_star rather than at a segment's end. Where the engine
    alone loses speed at v_star and the MGU-K gains it, the car holds v_star on part of the MGU-K's power."""
    args = (m, k, grade, cla, cda, mu, rolling, eff, ice_w, mguk_w, half_rho, traction, rear, two_track, train, gear,
            shift, share, lean)
    v2s = v_star * v_star
    on = vv < v_star
    a = _drive_accel(vv, on, *args)
    v2 = vv * vv + 2.0 * a * ds
    if on and v2 > v2s:  # reaches v_star while deploying
        rest = ds - (v2s - vv * vv) / (2.0 * a)
        a_off = _drive_accel(v_star, False, *args)
        if a_off >= 0.0:
            return v2s + 2.0 * a_off * rest
        a_on = _drive_accel(v_star, True, *args)
        return v2s + 2.0 * a_on * rest if a_on <= 0.0 else v2s
    if not on and v2 < v2s:  # falls to v_star with the MGU-K off
        rest = ds - (vv * vv - v2s) / (-2.0 * a)
        a_on = _drive_accel(v_star, True, *args)
        if a_on <= 0.0:
            return v2s + 2.0 * a_on * rest
        a_off = _drive_accel(v_star, False, *args)
        return v2s + 2.0 * a_off * rest if a_off >= 0.0 else v2s
    return v2


@njit(cache=True)
def qss_speed(k, grade, ds, cla_c, cda_c, cla_z, cda_z, mass, mu, rolling, eff, ice_w, mguk_w,
              half_rho, traction, rear, v_star, n_iter=3, brake_utilisation=1.0, two_track=None, boundaries=None,
              train=None, pedal=None, lean=None):
    """Quasi-steady speed on a periodic path, or between a fixed entry and a downstream speed cap.
    `lean` [m/s^2] is gravity's pull into the turn on a banked road, which the tyres don't have to supply.
    Segment i runs from point i to i+1 with length ds[i].
    Forward passes are power- and grip-limited (straight-mode aero where zoned; `cla_z` and `cda_z` may mix the two
    modes where a segment runs partly in a zone); backward passes are grip-limited braking in corner mode."""
    n = k.shape[0]
    v = np.empty(n)
    v_corner = np.empty(n)
    for i in range(n):
        m = mass[i]
        denom = m * k[i] - mu * half_rho * cla_c[i]
        v_corner[i] = VMAX if denom <= 0 else min(np.sqrt(mu * m * G / denom), VMAX)
        if lean is not None and denom > 0:
            v_corner[i] = min(np.sqrt(m * (mu * G + lean[i]) / denom), VMAX)
        if two_track is not None:
            v_corner[i] = ggv.corner_speed(k[i], m, half_rho*cla_c[i], mu, two_track, VMAX)
        v[i] = v_corner[i]
    first = 0
    last = n-1
    if boundaries is not None:
        # An open section starts at the supplied speed and looks ahead to a downstream cap.
        v[0] = boundaries[0]
        v_corner[-1] = min(v_corner[-1], boundaries[1])
        first, last = 1, n-2
    gear = 0
    share = 1.0  # the driver's pedal, which a lap hands on to the next pass
    for sweep in range(n_iter):
        if train is not None:
            gear = drivetrain.gear_at(v[first - 1], train)
        for i in range(first, n):
            j = i - 1 if i > 0 else n - 1
            pull = None if lean is None else lean[j]
            v2 = _drive_step(v[j], ds[j], v_star, mass[j], k[j], grade[j], cla_z[j], cda_z[j], mu, rolling[j], eff,
                             ice_w, mguk_w[j], half_rho, traction, rear, two_track, train, gear, 0.0, share, pull)
            if train is not None and v2 >= train.upshift_ms[gear] ** 2:
                crank = drivetrain.crank_w(v[j], gear, v[j] < v_star, ice_w, mguk_w[j], train)
                v2 = _drive_step(v[j], ds[j], v_star, mass[j], k[j], grade[j], cla_z[j], cda_z[j], mu, rolling[j], eff,
                                 ice_w, mguk_w[j], half_rho, traction, rear, two_track, train, gear,
                                 drivetrain.upshift_energy(gear, crank, train) / ds[j], share, pull)
                gear += 1
            reach = np.sqrt(max(v2, VMIN * VMIN))
            v[i] = min(v[i], reach, v_corner[i])
            if pedal is not None and sweep > 0:  # speeds only fall from pass to pass, so wait until braking is known
                gain = (v[i] * v[i] - v[j] * v[j]) / (2.0 * ds[j])
                asked = _drive_accel(v[j], v[j] < v_star, mass[j], k[j], grade[j], cla_z[j], cda_z[j], np.inf,
                                     rolling[j], eff, ice_w, mguk_w[j], half_rho, False, rear, None, train, gear, 0.0,
                                     share, pull)
                share = press(share, v[i], gain, asked, 2.0 * ds[j] / (v[j] + v[i]), pedal)
            if train is not None:
                gear = drivetrain.gear_at(v[i], train, gear)
        for i in range(last, first - 1, -1):
            j = i + 1 if i < n - 1 else 0
            vv = v[j]
            m = mass[i]
            f_grip = mu * (m * G + half_rho * cla_c[j] * vv * vv)
            f_lat = m * vv * vv * k[j]
            if lean is not None:
                f_lat -= m * lean[j]
            f_long = brake_utilisation * np.sqrt(max(f_grip * f_grip - f_lat * f_lat, 0.0))
            if two_track is not None:
                f_long = brake_utilisation * ggv.longitudinal(vv, k[j], m, half_rho*cla_c[j], mu, two_track, False)
            f = f_long + half_rho * cda_c[j] * vv * vv + rolling[i] + m * G * grade[j]
            v[i] = min(v[i], np.sqrt(vv * vv + 2.0 * f / m * ds[i]))
    return v


def mode_aero(car: Car, share: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Drag and downforce areas of segments that run a `share` of their length in straight mode (a mask is 0 or 1)."""
    share = np.asarray(share, float)
    return ((1.0 - share) * car.cda_corner + share * car.cda_straight,
            (1.0 - share) * car.cla_corner + share * car.cla_straight)


def road_press(mass, rise, rho: float):
    """The load a road of vertical curvature `rise` adds, m v^2 rise, as the downforce area that would add it."""
    return 0.0 if rise is None else 2 * mass * rise / rho


def kernel_args(car: Car, zones: np.ndarray, loads=None, axle: RearAxle | None = None, rise=None,
                train: drivetrain.Drivetrain | None = None) -> tuple:
    cda_c, cla_c = car.aero(np.zeros(len(zones), bool))
    cda_z, cla_z = mode_aero(car, zones)
    mass = np.full(len(zones), car.mass) if loads is None else loads.mass_kg
    mguk_w = np.full(len(zones), car.mguk_w)
    if loads is not None and loads.deploy_map is not None:
        mguk_w = mguk_w * np.asarray(loads.deploy_map, float)
    rear = tuple(float(x) for x in (axle or RearAxle()).kernel(car))
    press = road_press(mass, rise, car.rho)
    rolling = car.crr * mass * G if train is None else np.zeros(len(zones))  # a drivetrain brings its own
    return ((cla_c + press).astype(float), cda_c.astype(float), (cla_z + press).astype(float), cda_z.astype(float),
            mass, car.mu, rolling, car.driveline_eff, car.ice_w, mguk_w, 0.5 * car.rho, axle is not None, rear)


def banked(kappa, bank, rise=None):
    """What a cross-slope `bank` (the slope's tangent, rising to the right) does on a path of signed curvature `kappa`:
    gravity's pull into the turn [m/s^2], and `rise` with the load the turn presses into the slope added (`road_press`).
    Exact for the tyres at any slope. The wings' load should be divided by the slope's cosine, which would add 4% at
    Zandvoort's 30%. A flat road gives None and `rise` as it was."""
    if bank is None:
        return None, rise
    inward = np.asarray(bank, float) * np.sign(kappa)
    return G * inward, np.abs(kappa) * inward + (0.0 if rise is None else rise)


def _path_steps(line, step_m):
    if step_m is None:
        return np.full(len(line.s), line.ds), line.grade()
    ds = np.asarray(step_m, dtype=float)
    if ds.shape != line.s.shape or not np.all(np.isfinite(ds) & (ds > 0)):
        raise ValueError("driven distance must be finite and positive for every line segment")
    return ds, line.grade() * (line.ds / ds)


def wing_closing(zones, v, ds, close_s: float) -> np.ndarray:
    """How far open the wings still are at each point as they close out of straight mode: 1 where the car leaves it,
    at a zone's end or by braking inside a zone, falling linearly with time to 0 after `close_s` seconds, or until
    the car is back in straight mode, where they open at once. 0 at every other point, where the instant switch
    holds. Values are per point because the kernel reads its aero at points."""
    v_next = np.roll(v, -1)
    straight = np.asarray(zones, float) * ((v_next ** 2 - v ** 2) / (2 * ds) > -0.5) > 0.5
    opened = np.zeros(len(v))
    if close_s <= 0:
        return opened
    dt = 2 * ds / (v + v_next)
    for start in np.flatnonzero(np.roll(straight, 1) & ~straight):
        t, j = 0.0, start
        while t < close_s and not straight[j]:
            opened[j] = 1.0 - t / close_s
            t += dt[j]
            j = (j + 1) % len(v)
    return opened


def _speeds(line, car, zones, v_star, braking_model, ds, grade, loads, axle, wing_close_s, two_track=None,
            train=None, rise=None, pedal=None):
    """Speeds, and how far open the closing wings are at each point (None when they close at once). Braking moves
    where the wings start to close, and the closing changes the braking, so the two are solved together."""
    k = np.abs(line.kappa)
    lean, rise = banked(line.kappa, line.bank, rise)
    if lean is not None and two_track is not None:
        raise ValueError("the two-track car has no banking")
    args = kernel_args(car, zones, loads, axle, rise, train)
    v = qss_speed(k, grade, ds, *args, v_star, brake_utilisation=braking_model.utilisation, two_track=two_track,
                  train=train, pedal=pedal, lean=lean)
    if wing_close_s <= 0:
        return v, None
    for _ in range(WING_PASSES):
        opened = wing_closing(zones, v, ds, wing_close_s)
        cda_w, cla_w = mode_aero(car, opened)
        cla_w = cla_w + road_press(args[4], rise, car.rho)
        moving = opened > 0
        v = qss_speed(k, grade, ds, cla_w, cda_w, np.where(moving, cla_w, args[2]), np.where(moving, cda_w, args[3]),
                      *args[4:], v_star, brake_utilisation=braking_model.utilisation, two_track=two_track,
                      train=train, pedal=pedal, lean=lean)
    return v, opened


def _flows(line, car, zones, v_star, braking_model, ds, grade, loads=None, axle=None, wing_close_s=0.,
           two_track=None, train=None, rise=None, pedal=None) -> dict:
    """Speed profile and segment power flows at one deployment threshold, as trace columns."""
    v, closing = _speeds(line, car, zones, v_star, braking_model, ds, grade, loads, axle, wing_close_s, two_track,
                         train, rise, pedal)
    m = car.mass if loads is None else loads.mass_kg
    v_next = np.roll(v, -1)
    v_mid = 0.5 * (v + v_next)
    dt = ds / v_mid
    accel = (v_next ** 2 - v ** 2) / (2 * ds)
    share = np.asarray(zones, float) * (accel > -0.5)
    straight = share > 0.5
    if closing is not None:  # a segment the wings close over runs at the mean of its ends
        share = np.where((closing > 0) & ~straight, 0.5 * (closing + np.roll(closing, -1)), share)
    cda, cla = mode_aero(car, share)
    cap = car.mguk_limit_w(v_mid)
    mapped = loads is not None and loads.deploy_map is not None
    if mapped:
        cap = cap * np.asarray(loads.deploy_map, float)
    if train is None:
        f_req = m * accel + 0.5 * car.rho * cda * v_mid ** 2 + car.crr * m * G + m * G * grade
        crank = np.maximum(f_req, 0.0) * v_mid / car.driveline_eff
        engine, motor = car.ice_w, 1.0
        braking = np.maximum(-f_req, 0.0) * v_mid
    else:
        lean, rise = banked(line.kappa, line.bank, rise)
        *_, mass, _, _, _, ice_w, mguk_w, half_rho, _, rear = kernel_args(car, zones, loads, axle, rise, train)
        k = np.abs(line.kappa) - (0.0 if lean is None else lean / v_mid ** 2)
        crank, engine, braking = drivetrain.demand(v, ds, v_star, mass, k, grade,
                                                   cla + road_press(mass, rise, car.rho), cda, ice_w, mguk_w, half_rho,
                                                   rear, train)
        motor = train.motor
    deploy = np.maximum(crank - engine, 0.0) / motor
    if loads is not None and (loads.limit_deploy or mapped):
        deploy = np.minimum(deploy, cap)
    if loads is not None and loads.rear_recovery:
        regen = np.minimum(car.regen_eff * (1 - loads.front_share) * braking, car.mguk_w)
    elif braking_model.dc_cap:
        regen = np.minimum(car.regen_eff * braking, car.mguk_w)
    else:
        regen = car.regen_eff * np.minimum(braking, car.mguk_w)
    soc = np.cumsum((regen - deploy) * dt) / 1e6
    return {
        "s": line.s,
        "distance": line.lap_distance(line.s),
        "x": line.x, "y": line.y,
        "v_kph": v * 3.6,
        "t_step": dt,
        "path_step_m": ds,
        "throttle": np.clip(crank / (engine + motor * np.where(v_mid < v_star, cap, 0.0)), 0.0, 1.0) * 100,
        "brake": np.where(braking > BRAKE_FORCE_G * m * G * v_mid, 100, 0),
        "straight_mode": straight,
        "deploy_kw": deploy / 1e3,
        "wheel_brake_kw": braking / 1e3,
        "regen_kw": regen / 1e3,
        "soc_mj": soc - soc.min(),
    }


def deploy_threshold(line: Track, car: Car, zones: np.ndarray, iterations: int = 18, *,
                     braking_model: BrakingModel = BrakingModel(), step_m=None, loads=None,
                     budget_mj: float | None = None, axle: RearAxle | None = None,
                     wing_close_s: float = 0., two_track=None, train=None, rise=None, pedal=None) -> float:
    """Speed below which the MGU-K deploys, chosen so the lap spends what it harvests (capped per lap), or a given
    budget. The surplus spent - budget moves continuously with the threshold, since the speed kernel ends deployment
    where the speed crosses it; bisection brackets the root and a secant step through the bracket's ends places it."""
    ds, grade = _path_steps(line, step_m)
    cap = car.rules["power_unit"]["harvest_per_lap_mj"]

    def surplus(v_star):
        tr = _flows(line, car, zones, v_star, braking_model, ds, grade, loads, axle, wing_close_s, two_track=two_track,
                    train=train, rise=rise, pedal=pedal)
        spent = float((tr["deploy_kw"] * tr["t_step"]).sum() / 1e3)
        if budget_mj is not None:
            return spent - budget_mj
        return spent - min(float((tr["regen_kw"] * tr["t_step"]).sum() / 1e3), cap)

    lo, hi, f_lo, f_hi = 0.0, VMAX, None, None
    for _ in range(iterations):
        v_star = 0.5 * (lo + hi)
        f = surplus(v_star)
        if f < 0:
            lo, f_lo = v_star, f
        else:
            hi, f_hi = v_star, f
    if f_lo is None or f_hi is None or f_hi == f_lo:
        return lo
    return lo + (hi - lo) * -f_lo / (f_hi - f_lo)


def simulate(line: Track, car: Car, zones: np.ndarray, v_star: float | None = None, *,
             braking_model: BrakingModel = BrakingModel(), step_m=None, loads=None,
             budget_mj: float | None = None, axle: RearAxle | None = None, wing_close_s: float = 0.,
             two_track=None, train: drivetrain.Drivetrain | None = None, hills: bool = False,
             pedal: Pedal | None = None) -> Lap:
    """Lap with an energy-neutral deployment threshold, one that spends `budget_mj`, or at a given one. With `axle`,
    the rear axle's grip also limits the drive force. With `wing_close_s`, the wings take that long to close out of
    straight mode instead of closing at once. With `train`, gears, spinning parts and tyre losses replace the fixed
    driveline efficiency and rolling resistance. With `hills`, or on a track
    that says it has `dips`, crests and dips change the tyres' load. With `pedal`,
    the driver feeds the power in after each corner instead of asking for all of it at once."""
    ds, grade = _path_steps(line, step_m)
    rise = line.rise() * (line.ds / ds) ** 2 if hills or line.dips else None
    if v_star is None:
        v_star = deploy_threshold(line, car, zones, braking_model=braking_model, step_m=step_m, loads=loads,
                                  budget_mj=budget_mj, axle=axle, wing_close_s=wing_close_s, two_track=two_track,
                                  train=train, rise=rise, pedal=pedal)
    tr = pd.DataFrame(_flows(line, car, zones, v_star, braking_model, ds, grade, loads, axle, wing_close_s,
                             two_track=two_track, train=train, rise=rise, pedal=pedal))
    if loads is not None:
        tr["fuel_kg"] = loads.mass_kg - car.rules["mass"]["minimum_kg"]
        friction = np.maximum(0., tr.wheel_brake_kw - tr.regen_kw/car.regen_eff)
        tr["front_brake_kw"] = np.minimum(tr.wheel_brake_kw * loads.front_share, friction)
        tr["rear_friction_kw"] = friction - tr.front_brake_kw
    tr = tr.iloc[np.argsort(tr.distance.to_numpy(), kind="stable")].reset_index(drop=True)
    tr["t"] = np.r_[0.0, np.cumsum(tr.t_step.to_numpy())[:-1]]
    tr["driven_distance_m"] = np.r_[0., np.cumsum(tr.path_step_m.to_numpy())[:-1]]
    if loads is not None:
        # Integrate electrical flow in timing-line order. The stored charge is relative to its lap minimum.
        net = (tr.regen_kw - tr.deploy_kw).to_numpy() * tr.t_step.to_numpy() / 1000
        soc = np.r_[0., np.cumsum(net)]
        tr["soc_mj"] = soc[:-1] - soc.min()
        if loads.hold_store and np.ptp(soc) > car.rules["power_unit"]["energy_store_mj"]:
            raise ValueError("race replay exceeds the usable battery window")
    if loads is not None and loads.cool_discs:
        heat, cooling = disc_heat(tr.front_brake_kw.to_numpy(), tr.t_step.to_numpy(),
                                  tr.path_step_m.to_numpy(), loads.cooling_half_distance_m)
        tr["front_heat_mj"], tr["front_cooling_kw"] = heat, cooling
    return Lap(trace=tr,
               lap_time=float(tr.t_step.sum()),
               deploy_mj=float((tr.deploy_kw * tr.t_step).sum() / 1e3),
               harvest_mj=float((tr.regen_kw * tr.t_step).sum() / 1e3),
               soc_swing_mj=float(tr.soc_mj.max()),
               deploy_below_kph=v_star * 3.6)


def disc_heat(front_kw, dt, ds, half_distance_m):
    """Front-disc pair, excess MJ above ambient, on a repeated lap at thermal equilibrium.

    Hold braking power and speed constant on each step and integrate dH/dt = P - kH exactly.
    Solve the periodic initial state before reporting heat at segment entry and mean cooling power.
    """
    exponent = np.log(2.) * ds / half_distance_m
    retain = np.exp(-exponent)
    deposited = front_kw * dt / 1000
    retained_input = deposited * -np.expm1(-exponent) / exponent
    heat = _periodic_heat(retain, retained_input, -np.expm1(-exponent.sum()))
    return heat[:-1], (deposited - np.diff(heat))*1000/dt


@njit(cache=True)
def _periodic_heat(retain, retained_input, lap_loss):
    """Heat at each segment entry. One lap from cold, divided by the lap's loss fraction, gives the periodic start."""
    carry = 0.
    for i in range(len(retain)):
        carry = retain[i]*carry + retained_input[i]
    heat = np.empty(len(retain) + 1)
    heat[0] = carry / lap_loss
    for i in range(len(retain)):
        heat[i+1] = retain[i]*heat[i] + retained_input[i]
    return heat
