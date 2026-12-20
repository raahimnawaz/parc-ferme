"""Point-mass grip and quasi-static wheel loads. Positive curvature turns left."""
from dataclasses import dataclass

import numpy as np

from ..core.car import G

WHEELS = ("FL", "FR", "RL", "RR")
CHASSIS_RANGES = {"cg_height_m": (.25, .31), "front_weight": (.44, .48),
                  "front_aero": (.42, .48), "front_roll": (.43, .53)}


@dataclass(frozen=True)
class Chassis:
    cg_height_m: float = .28
    track_m: float = 1.60
    wheelbase_m: float = 3.4
    front_weight: float = .46
    front_aero: float = .45
    front_roll: float = .48


@dataclass(frozen=True)
class Aero:
    cla_corner: tuple[float, float, float]
    cla_straight: float
    cda_corner: tuple[float, float, float] = (.9, 1.1, 1.3)
    straight_cda_drop: float = .30


def tyre_forces(v, accel_g, kappa, grade, mass, rho, cda, crr):
    return mass*G*(accel_g + grade + crr) + .5*rho*cda*v**2, mass*kappa*v**2


def wheel_loads(fx, fy, v, mass, rho, cla, chassis):
    c = chassis
    down = .5*rho*cla*v**2
    front = mass*G*c.front_weight + down*c.front_aero - fx*c.cg_height_m/c.wheelbase_m
    rear = mass*G + down - front
    roll = fy*c.cg_height_m/c.track_m
    f, r = roll*c.front_roll, roll*(1-c.front_roll)
    return np.stack((front/2-f, front/2+f, rear/2-r, rear/2+r), axis=-1)


def envelope_g(v, mass, rho, mu, cla):
    return mu*(1 + .5*rho*cla*v**2/(mass*G))


def grip_used(fx, fy, v, mass, rho, mu, cla):
    return np.hypot(fx, fy)/(mass*G*envelope_g(v, mass, rho, mu, cla))


def _states(v_kph, accel_g, radius_g, kappa, grade, in_zone, mass, rho, aero, crr):
    """The extrema of Fx are monotone in acceleration and drag at each speed and wing state."""
    for offset in (-.5, .5):
        v = np.maximum(0, v_kph+offset)/3.6
        for straight in (False, True):
            active = in_zone & straight
            cla = tuple(np.where(active, aero.cla_straight, a) for a in aero.cla_corner)
            drop = active*aero.straight_cda_drop
            lo, fy = tyre_forces(v, accel_g-radius_g, kappa, grade, mass, rho, aero.cda_corner[0]-drop, crr)
            hi, _ = tyre_forces(v, accel_g+radius_g, kappa, grade, mass, rho, aero.cda_corner[2]-drop, crr)
            yield v, lo, hi, fy, cla


def load_band(v_kph, accel_g, radius_g, kappa, grade, in_zone, mass, rho, aero, crr):
    """Exact box corners. For each axle choose the monotone weight, aero and pitch extrema directly."""
    c = Chassis()
    ranges = CHASSIS_RANGES
    limits = []
    for side in (0, 1):
        values = []
        for v, lo, hi, fy, cla in _states(v_kph, accel_g, radius_g, kappa, grade, in_zone, mass, rho, aero, crr):
            axles = []
            for rear in (False, True):
                w, a, roll = (ranges[k] for k in ("front_weight", "front_aero", "front_roll"))
                if rear:
                    w, a, roll = (tuple(1-x for x in reversed(pair)) for pair in (w, a, roll))
                base = (mass*G*w[side] + .5*rho*cla[2*side]*v**2*a[side])/2
                pitch = ((lo, hi)[side] if rear else (-hi, -lo)[side])/(2*c.wheelbase_m)
                for lateral in (-fy/c.track_m, fy/c.track_m):
                    transfer = pitch + np.where(lateral >= 0, roll[side], roll[1-side])*lateral
                    h = ranges["cg_height_m"]
                    axles.append(base + transfer*np.where(transfer >= 0, h[side], h[1-side]))
            values.append(np.stack(axles, axis=-1))
        limits.append((np.min, np.max)[side](values, axis=0))
    return tuple(limits)


def grip_band(v_kph, accel_g, radius_g, kappa, grade, in_zone, mass, rho, mu, aero, crr):
    lower, upper = [], []
    for v, lo, hi, fy, cla in _states(v_kph, accel_g, radius_g, kappa, grade, in_zone, mass, rho, aero, crr):
        lower.append(grip_used(np.clip(0., lo, hi), fy, v, mass, rho, mu, cla[1]))
        upper.append(grip_used(np.maximum(abs(lo), abs(hi)), fy, v, mass, rho, mu, cla[1]))
    return np.min(lower, axis=0), np.max(upper, axis=0)


def ring(v_kph, in_zone, mass, rho, mu, aero, crr, grade):
    v = v_kph/3.6
    centre = -(.5*rho*aero.cda_corner[1]*v**2/(mass*G) + crr + grade)
    low, _, high = aero.cla_corner
    low = np.where(in_zone, min(low, aero.cla_straight), low)
    high = np.where(in_zone, max(high, aero.cla_straight), high)
    return centre, envelope_g(v, mass, rho, mu[0], low), envelope_g(v, mass, rho, mu[2], high)
