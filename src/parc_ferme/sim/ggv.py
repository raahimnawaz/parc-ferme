"""Quasi-steady four-wheel force envelope for the experimental S2 lap solver."""

from typing import NamedTuple

import numpy as np
from numba import njit

from ..core.car import G


class TwoTrack(NamedTuple):
    # Assumptions, shared by the field. Distances are metres. Rear drive is used in race comparisons.
    cg_height: float = .28
    track_width: float = 1.60
    wheelbase: float = 3.4
    front_weight: float = .46
    front_aero: float = .45
    front_roll: float = .48
    rear_drive: bool = True


def _axle_peak_table():
    """Maximum summed lateral force at one common slip angle for unequal left/right wheel loads.

    Each tyre uses D sin(C atan(B alpha)), E=0. D scales as Fz^0.88 and B as Fz^-0.13.
    Tabulate the split between inner and outer wheels. Uniform scaling of both loads shifts
    the optimum slip and scales the axle peak by the same power law.
    """
    angle = np.linspace(0., .65, 1025)
    angle = np.r_[angle, np.tan(np.pi/(2*1.4))/11.]  # include the balanced tyre's exact peak
    transfer = np.linspace(0., 1., 257)[:, None]
    force = np.zeros((len(transfer), len(angle)))
    for load in (1-transfer, 1+transfer):
        stiffness = 11.*np.maximum(load, 1e-12)**-.13
        force += .5 * load**.88 * np.sin(1.4*np.arctan(stiffness*angle))
    return force.max(axis=1)


_AXLE_PEAK = _axle_peak_table()


@njit(cache=True)
def _axle_limit(load, reference, shift, mu):
    if load <= 0. or 2.*shift > load:
        return -1.  # no four-wheel equilibrium beyond inside-wheel lift
    pos = 2.*shift/load * (len(_AXLE_PEAK)-1)
    i = min(int(pos), len(_AXLE_PEAK)-2)
    split_factor = _AXLE_PEAK[i] + (pos-i)*(_AXLE_PEAK[i+1]-_AXLE_PEAK[i])
    return mu * reference * (load/reference)**.88 * split_factor


@njit(cache=True)
def available(ax_force, lateral, mass, downforce, mu, geometry, drive):
    """Axle yaw balance, vertical load transfer, then a combined-force circle at each axle."""
    front = geometry.front_weight
    front_ref = front*mass*G + geometry.front_aero*downforce
    rear_ref = mass*G + downforce - front_ref
    pitch = ax_force*geometry.cg_height/geometry.wheelbase
    roll = lateral*geometry.cg_height/geometry.track_width
    cap_f = _axle_limit(front_ref-pitch, front_ref, roll*geometry.front_roll, mu)
    cap_r = _axle_limit(rear_ref+pitch, rear_ref, roll*(1-geometry.front_roll), mu)
    yf, yr = front*lateral, (1-front)*lateral
    if cap_f < yf or cap_r < yr:
        return -1.
    rear = np.sqrt(max(0., cap_r**2-yr**2))
    if drive and geometry.rear_drive:
        return rear
    return rear + np.sqrt(max(0., cap_f**2-yf**2))


@njit(cache=True)
def longitudinal(v, curvature, mass, aero, mu, geometry, drive):
    lateral = mass*v*v*curvature
    downforce = aero*v*v
    lo, hi = 0., mu*(mass*G + downforce)*1.5
    sign = 1. if drive else -1.
    for _ in range(33):
        mid = .5*(lo+hi)
        if mid <= available(sign*mid, lateral, mass, downforce, mu, geometry, drive):
            lo = mid
        else:
            hi = mid
    return lo


@njit(cache=True)
def corner_speed(curvature, mass, aero, mu, geometry, vmax):
    if geometry.cg_height == 0.:
        # With no roll transfer the first axle to saturate sets the lateral speed ceiling.
        share = min(geometry.front_aero / geometry.front_weight,
                    (1 - geometry.front_aero) / (1 - geometry.front_weight))
        denom = mass * curvature - mu * aero * share
        return vmax if denom <= 0 else min(np.sqrt(mu * mass * G / denom), vmax)
    lo, hi = 0., vmax
    for _ in range(40):
        speed = .5*(lo+hi)
        if available(0., mass*speed**2*curvature, mass, aero*speed**2, mu, geometry, False) >= 0.:
            lo = speed
        else:
            hi = speed
    return lo


def envelope_table(car, geometry):
    """Wheel-force limits on level ground, before drag, power and energy limits, in corner aero mode."""
    import pandas as pd

    aero = .5*car.rho*car.cla_corner
    weight = car.mass*G
    rows = []
    for kph in range(60, 341, 20):
        v = kph/3.6
        downforce = aero*v*v
        lo, hi = 0., 1.5*car.mu*(weight + downforce)
        for _ in range(40):
            mid = .5*(lo+hi)
            if available(0., mid, car.mass, downforce, car.mu, geometry, False) >= 0.:
                lo = mid
            else:
                hi = mid
        for lateral in np.linspace(0., lo, 31):
            curvature = lateral/(car.mass*v*v)
            drive = longitudinal(v, curvature, car.mass, aero, car.mu, geometry, True)
            brake = longitudinal(v, curvature, car.mass, aero, car.mu, geometry, False)
            rows.append((kph, lateral/weight, drive/weight, -brake/weight))
    return pd.DataFrame(rows, columns=["speed_kph", "lateral_g", "drive_tyre_g", "brake_tyre_g"])
