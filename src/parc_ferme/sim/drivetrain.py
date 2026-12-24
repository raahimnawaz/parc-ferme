"""The gears, spinning parts and tyre losses between the power unit and the road.

The default car sends a fixed share of crank power to the road and rolls against a constant force. A `Drivetrain`
replaces both. The lap model solves its speeds with it and reads power, battery use and braking back with the same
equations. Under power the rear tyres push with f:

    gearbox * crank / v + shift = f (1 + f / (slip * rear load)) + (rear wheels + engine * turn^2) a
    f = (m + front wheels) a + drag + grade + rolling * load + side^2 / (corner * load)

`shift` is the energy an upshift hands over, spread over the segment it happens in. At the grip limit the tyres' own
losses are already inside the friction circle and the brakes stop the wheels, so neither changes a cornering or a
braking speed.
"""

import tomllib
from functools import cache
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd
from numba import njit

from ..core.car import G, Gearing
from ..core.ers import deploy_fraction

TEAMS_FILE = Path(__file__).resolve().parents[1] / "core" / "gears_2026.toml"
KEEP = 0.97  # a car changes down once it has fallen to this share of the speed it changed up at
# Drag areas [m²] that go with the losses below and a 400 kW engine. Straight mode is read from the field's laps
# (`bench.straight_drag`). Corner mode is 0.30 more, the default car's gap, which isn't measured.
DRAG = {"cda_straight": 0.98, "cda_corner": 1.28}


class Drivetrain(NamedTuple):
    """One car's gears, rotating parts and losses.

    The gears and what an upshift gives the car are measured from telemetry (`models/shifts.py`). That push fits an
    engine inertia anywhere from 0.04 to 0.10, each with its own `lost_s`, so change the two together. The wheels'
    spin is an estimate. The rest are published values: `rolling` and `gearbox` from TUM's laptime-simulation,
    `motor` from FIA C5.2.21, and `slip` and `corner` from the tyre data of Limebeer, Perantoni and Rao."""

    rad_per_m: np.ndarray  # engine turn per metre of road in each gear
    upshift_ms: np.ndarray  # road speed of the upshift out of each gear, inf for the top one
    lost_s: float = 0.011  # drive lost at each upshift
    engine_kgm2: float = 0.065  # everything that turns with the engine
    front_kg: float = 19.0  # spin of each axle's wheels, tyres and discs, as mass at the tread
    rear_kg: float = 25.0
    rolling: float = 0.03  # share of the tyres' load, downforce included
    gearbox: float = 0.96
    motor: float = 0.97
    slip: float = 39.0  # drive force per unit of wheel slip and load
    corner: float = 29.7  # side force per radian of slip angle and load

    @classmethod
    def of(cls, gearing: Gearing, **losses) -> "Drivetrain":
        ratio = np.asarray(gearing.kph_per_krpm, float)
        return cls(120 * np.pi / ratio, np.r_[ratio[:-1] * gearing.upshift_rpm / 3600, np.inf], **losses)

    @classmethod
    def team(cls, name: str, date) -> "Drivetrain":
        """The gears, upshifts and lost drive measured for a 2026 team's car on a date."""
        day = pd.Timestamp(date).date()
        car = max((c for c in _teams() if c["team"] == name and c["since"] <= day), key=lambda c: c["since"])
        ratio = np.array(car["kph_per_krpm"])
        upshift = ratio[:-1] * car["upshift_rpm"] / 3600
        return cls(120 * np.pi / ratio, np.r_[upshift, np.inf], lost_s=car["lost_ms"] / 1000)


@cache
def _teams() -> list[dict]:
    return tomllib.loads(TEAMS_FILE.read_text())["car"]


@njit(cache=True)
def gear_at(v, train, g=0):
    """Gear (from 0) at speed v for a car that was in gear g. It changes up at the upshift speed and keeps the higher
    gear through a small loss of speed, so drive lost in a change can't leave it stuck at the upshift."""
    at = train.upshift_ms
    while v >= at[g]:
        g += 1
    while g > 0 and v < KEEP * at[g - 1]:
        g -= 1
    return g


@njit(cache=True)
def engine_w(v, g, ice_w, train):
    """Combustion power in gear g: full from 10,500 rpm, less below, where the FIA's fuel-flow limit falls with revs."""
    rpm = train.rad_per_m[g] * v * 30 / np.pi
    return ice_w * min(1.0, (0.27 * rpm + 165) / 3000)


@njit(cache=True)
def crank_w(v, g, deploy, ice_w, mguk_w, train):
    return engine_w(v, g, ice_w, train) + (train.motor * mguk_w * deploy_fraction(v) if deploy else 0.0)


@njit(cache=True)
def upshift_energy(g, crank, train):
    """Energy [J] the change up from gear g gives the car: the spin the engine gives up by slowing, less the drive lost
    while the gears change. The lost drive counts as spent, not saved, and is charged at full power even where the
    driver asks for less."""
    spin = 0.5 * train.engine_kgm2 * (train.rad_per_m[g] ** 2 - train.rad_per_m[g + 1] ** 2) * train.upshift_ms[g] ** 2
    return spin - train.lost_s * train.gearbox * crank


@njit(cache=True)
def tyre_drag(v, m, k, load, train):
    """Rolling resistance and the backward pull of cornering tyres [N]."""
    side = m * v * v * k
    return train.rolling * load + side * side / (train.corner * load)


@njit(cache=True)
def powered_accel(v, g, shift, deploy, m, k, grade, cla, cda, f_long, ice_w, mguk_w, half_rho, rear, train,
                  share=1.0):
    """Acceleration [m/s^2] in gear g on a `share` of the power, or at the grip `f_long` that cornering leaves where
    that is less."""
    air = half_rho * v * v
    load = m * G + air * cla
    road = air * cda + m * G * grade
    resist = road + tyre_drag(v, m, k, load, train)
    moving = m + train.front_kg
    spin = (train.rear_kg + train.engine_kgm2 * train.rad_per_m[g] ** 2) / moving
    stiff = train.slip * (rear[0] * m * G + rear[1] * air * cla)
    # Put a = (f - resist) / moving into the balance of push: f^2 / stiff + (1 + spin) f = push + spin * resist.
    ask = train.gearbox * share * crank_w(v, g, deploy, ice_w, mguk_w, train) / v + shift + spin * resist
    f = 2 * ask / (1 + spin + np.sqrt((1 + spin) ** 2 + 4 * ask / stiff))
    return min(f - resist, f_long - road) / moving


@njit(cache=True)
def demand(v, ds, v_star, m, k, grade, cla, cda, ice_w, mguk_w, half_rho, rear, train):
    """Crank power needed, engine power available and brake power [W] on every segment of a solved lap. The gears are
    followed from the lap's slowest point, as the speed kernel follows them."""
    n = len(v)
    crank, engine, brake = np.empty(n), np.empty(n), np.empty(n)
    start = int(np.argmin(v))
    g = gear_at(v[start], train)
    for step in range(n):
        i = (start + step) % n
        after = v[(i + 1) % n]
        mid = 0.5 * (v[i] + after)
        a = (after * after - v[i] * v[i]) / (2 * ds[i])
        air = half_rho * mid * mid
        load = m[i] * G + air * cla[i]
        resist = air * cda[i] + m[i] * G * grade[i] + tyre_drag(mid, m[i], k[i], load, train)
        moving = m[i] + train.front_kg
        spin = train.rear_kg + train.engine_kgm2 * train.rad_per_m[g] ** 2
        slip = (moving * a + resist) / (train.slip * (rear[0] * m[i] * G + rear[1] * air * cla[i]))
        push = (moving * a + resist) * (1 + slip) + spin * a
        engine[i] = engine_w(mid, g, ice_w, train)
        if push > 0 and after > KEEP * train.upshift_ms[g]:
            shift = upshift_energy(g, crank_w(v[i], g, v[i] < v_star, ice_w, mguk_w[i], train), train)
            # The kernel changes up where the step reaches the upshift speed before the change adds its energy.
            if after * after - 2 * shift / (moving * (1 + 2 * slip) + spin) >= train.upshift_ms[g] ** 2:
                push -= shift / ds[i]
                g += 1
        crank[i] = max(push, 0.0) * mid / train.gearbox
        brake[i] = max(-(moving + train.rear_kg) * a - resist, 0.0) * mid
        g = gear_at(after, train, g)
    return crank, engine, brake
