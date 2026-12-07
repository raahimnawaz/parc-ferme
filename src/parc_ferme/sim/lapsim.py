"""S2 quasi-steady-state lap simulator for a 2026 car, with active aero zones and an electrical energy budget.

Ported from engine-map-pinn's QSS solver and extended for 2026: a power unit split into ICE and MGU-K with the
speed taper, braking-only harvesting capped by MGU-K power, a deployment threshold chosen so the lap is
energy-neutral, straight mode only inside FIA zones, and road grade.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numba import njit

from ..core.car import Car, G
from ..core.ers import deploy_fraction
from ..core.track import Track
from . import ggv

VMAX = 120.0
VMIN = 5.0
BRAKE_FORCE_G = 0.1


def zone_mask(line: Track, corner_s: dict[int, float], zones: list, exit_m: float = 60.0,
              entry_m: float = 150.0) -> np.ndarray:
    """Straight-mode zones as a mask along the line. Each zone runs from `exit_m` past the first corner's apex
    to `entry_m` before the next one's; ["start_finish"] runs from the last corner to the first."""
    s = line.s
    mask = np.zeros(len(s), bool)
    numbers = sorted(corner_s)
    for z in zones:
        a, b = (numbers[-1], numbers[0]) if z == ["start_finish"] else z
        start, end = (corner_s[a] + exit_m) % line.length, (corner_s[b] - entry_m) % line.length
        mask |= (s >= start) & (s < end) if start < end else (s >= start) | (s < end)
    return mask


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
    """Segment masses and assumed front-axle fraction of the total wheel braking demand."""
    mass_kg: np.ndarray
    front_share: float = .55
    cooling_half_distance_m: float = 500.
    rear_recovery: bool = True
    limit_deploy: bool = True
    cool_discs: bool = True


@dataclass
class Lap:
    trace: pd.DataFrame
    lap_time: float
    deploy_mj: float
    harvest_mj: float
    soc_swing_mj: float
    deploy_below_kph: float


@njit(cache=True)
def qss_speed(k, grade, ds, cla_c, cda_c, cla_z, cda_z, mass, mu, rolling, eff, ice_w, mguk_w,
              half_rho, v_star, n_iter=3, brake_utilisation=1.0, two_track=None, boundaries=None):
    """Quasi-steady speed at each point of a closed path. Segment i runs from point i to i+1 with length ds[i].
    Forward passes are power- and grip-limited (straight-mode aero where zoned); backward passes are grip-limited
    braking in corner mode."""
    n = k.shape[0]
    v = np.empty(n)
    v_corner = np.empty(n)
    for i in range(n):
        m = mass[i]
        denom = m * k[i] - mu * half_rho * cla_c[i]
        v_corner[i] = VMAX if denom <= 0 else min(np.sqrt(mu * m * G / denom), VMAX)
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
    for _ in range(n_iter):
        for i in range(first, n):
            j = i - 1 if i > 0 else n - 1
            vv = v[j]
            m = mass[j]
            f_grip = mu * (m * G + half_rho * cla_z[j] * vv * vv)
            f_lat = m * vv * vv * k[j]
            f_long = np.sqrt(max(f_grip * f_grip - f_lat * f_lat, 0.0))
            if two_track is not None:
                f_long = ggv.longitudinal(vv, k[j], m, half_rho*cla_z[j], mu, two_track, True)
            p = ice_w
            if vv < v_star:
                p += mguk_w * deploy_fraction(vv)
            f = min(eff * p / max(vv, VMIN), f_long)
            a = (f - half_rho * cda_z[j] * vv * vv - rolling[j] - m * G * grade[j]) / m
            v[i] = min(v[i], np.sqrt(max(vv * vv + 2.0 * a * ds[j], VMIN * VMIN)), v_corner[i])
        for i in range(last, first-1, -1):
            j = i + 1 if i < n - 1 else 0
            vv = v[j]
            m = mass[i]
            f_grip = mu * (m * G + half_rho * cla_c[j] * vv * vv)
            f_lat = m * vv * vv * k[j]
            f_long = brake_utilisation * np.sqrt(max(f_grip * f_grip - f_lat * f_lat, 0.0))
            if two_track is not None:
                f_long = brake_utilisation * ggv.longitudinal(vv, k[j], m, half_rho*cla_c[j], mu, two_track, False)
            f = f_long + half_rho * cda_c[j] * vv * vv + rolling[i] + m * G * grade[j]
            v[i] = min(v[i], np.sqrt(vv * vv + 2.0 * f / m * ds[i]))
    return v


def kernel_args(car: Car, zones: np.ndarray, loads=None) -> tuple:
    cda_c, cla_c = car.aero(np.zeros(len(zones), bool))
    cda_z, cla_z = car.aero(zones)
    mass = np.full(len(zones), car.mass) if loads is None else loads.mass_kg
    return (cla_c.astype(float), cda_c.astype(float), cla_z.astype(float), cda_z.astype(float), mass, car.mu,
            car.crr * mass * G, car.driveline_eff, car.ice_w, car.mguk_w, 0.5 * car.rho)


def _path_steps(line, step_m):
    if step_m is None:
        return np.full(len(line.s), line.ds), line.grade()
    ds = np.asarray(step_m, dtype=float)
    if ds.shape != line.s.shape or not np.all(np.isfinite(ds) & (ds > 0)):
        raise ValueError("driven distance must be finite and positive for every line segment")
    return ds, line.grade() * (line.ds / ds)


def _flows(line, car, zones, v_star, braking_model, ds, grade, loads=None, two_track=None) -> dict:
    """Speed profile and segment power flows at one deployment threshold, as trace columns."""
    v = qss_speed(np.abs(line.kappa), grade, ds, *kernel_args(car, zones, loads), v_star,
                  brake_utilisation=braking_model.utilisation, two_track=two_track)
    m = car.mass if loads is None else loads.mass_kg
    v_next = np.roll(v, -1)
    v_mid = 0.5 * (v + v_next)
    dt = ds / v_mid
    accel = (v_next ** 2 - v ** 2) / (2 * ds)
    straight = zones & (accel > -0.5)
    cda, _ = car.aero(straight)
    resist = 0.5 * car.rho * cda * v_mid ** 2 + car.crr * m * G + m * G * grade
    f_req = m * accel + resist
    p_wheel = np.maximum(f_req, 0.0) * v_mid
    p_avail = car.driveline_eff * (car.ice_w + np.where(v_mid < v_star, car.mguk_limit_w(v_mid), 0.0))
    deploy = np.maximum(p_wheel / car.driveline_eff - car.ice_w, 0.0)
    braking = np.maximum(-f_req, 0.0) * v_mid
    if loads is not None and loads.limit_deploy:
        deploy = np.minimum(deploy, car.mguk_limit_w(v_mid))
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
        "throttle": np.clip(p_wheel / p_avail, 0.0, 1.0) * 100,
        "brake": np.where(-f_req > BRAKE_FORCE_G * m * G, 100, 0),
        "straight_mode": straight,
        "deploy_kw": deploy / 1e3,
        "wheel_brake_kw": braking / 1e3,
        "regen_kw": regen / 1e3,
        "soc_mj": soc - soc.min(),
    }


def deploy_threshold(line: Track, car: Car, zones: np.ndarray, iterations: int = 18, *,
                     braking_model: BrakingModel = BrakingModel(), step_m=None, loads=None, two_track=None) -> float:
    """Speed below which the MGU-K deploys, chosen so the lap spends what it harvests (capped per lap)."""
    ds, grade = _path_steps(line, step_m)
    cap = car.rules["power_unit"]["harvest_per_lap_mj"]
    lo, hi = 0.0, VMAX
    for _ in range(iterations):
        v_star = 0.5 * (lo + hi)
        tr = _flows(line, car, zones, v_star, braking_model, ds, grade, loads, two_track)
        spent = float((tr["deploy_kw"] * tr["t_step"]).sum() / 1e3)
        budget = min(float((tr["regen_kw"] * tr["t_step"]).sum() / 1e3), cap)
        lo, hi = (v_star, hi) if spent < budget else (lo, v_star)
    return lo


def simulate(line: Track, car: Car, zones: np.ndarray, v_star: float | None = None, *,
             braking_model: BrakingModel = BrakingModel(), step_m=None, loads=None, two_track=None) -> Lap:
    """Lap with an energy-neutral deployment threshold, or at a given one."""
    if v_star is None:
        v_star = deploy_threshold(line, car, zones, braking_model=braking_model, step_m=step_m, loads=loads,
                                  two_track=two_track)
    ds, grade = _path_steps(line, step_m)
    tr = pd.DataFrame(_flows(line, car, zones, v_star, braking_model, ds, grade, loads, two_track))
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
        if np.ptp(soc) > car.rules["power_unit"]["energy_store_mj"]:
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
