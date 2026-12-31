"""Every driver's own car for a race page, at race pace.

A car fitted to one race can trade tyre grip for downforce freely, and at many circuits it ends far from any real car.
So a page can take its cars from `bench.profiles` instead, put together as they were for its test on qualifying: the
middle car known before the circuit's qualifying, and each driver's part from the qualifying of the other circuits. In a
race the field uses less grip than in qualifying, and here every car keeps the share that long runs elsewhere use
(`limit_car.middle_share`). That share hasn't been tested on drivers' own cars.
"""

from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

from ..bench.limit_car import GUESSED_ROADS, car_before, middle_share, opened
from ..bench.profiles import RANGE, elsewhere, opened_laps, readings
from ..bench.season import RACES, load
from ..core.car import Car
from ..models import profile
from ..paths import DATA

BENCH = DATA / "bench"  # what `bench.limit_car` and `bench.profiles` saved, in limit/ and profiles/
SHOWN = {"grip": ("grip_pct", "grip_low", "grip_high", 100), "drag": ("drag_m2", "drag_low", "drag_high", 1),
         "downforce": ("downforce_pct", "downforce_low", "downforce_high", 100)}


@dataclass(frozen=True)
class Known:
    """The saved circuits, every qualifying reading and the spreads each circuit's test used, by round."""

    saved: dict
    seen: pd.DataFrame
    spreads: dict


@dataclass(frozen=True)
class OwnCars:
    """The `middle` car and each driver's at race pace, the `model` whose line they drive, the `share` of their
    qualifying grip they keep, and a row per driver of how far they are from the middle car, with 80% ranges."""

    middle: Car
    cars: dict[str, Car]
    model: object
    share: float
    guessed_road: bool
    rows: list[dict]


def known_cars(folder: Path = BENCH) -> Known:
    learned = folder / "profiles"
    seen = readings(opened_laps(learned, "qualifying"), load(learned / "effects.pkl"))
    return Known(opened(folder / "limit"), seen, load(learned / "spreads-qualifying.pkl"))


def circuit_of(session_key) -> str:
    """The circuit whose race this session is."""
    return next(name for name, key in RACES.items() if key == session_key)


def own_cars(known: Known, circuit, entries, rho, fuel_kg) -> OwnCars:
    """The car of every (team, driver) of `entries` at a circuit, in this air [kg/m^3] and with this fuel."""
    at = known.seen["round"][known.seen.circuit.eq(circuit)].iloc[0]
    share = middle_share(known.saved, "long", without=circuit)
    limit = car_before(known.saved, circuit)
    middle = replace(limit, mu=share * limit.mu, rho=rho, fuel_kg=fuel_kg)
    found = profile.profiles(elsewhere(known.seen, at), known.spreads[at], at, entries)
    cars, rows = {}, []
    for team, driver in entries:
        own = found[team, driver]
        cars[driver] = car = own.of(middle)
        off = profile.PARTS, own.mean, RANGE * np.sqrt(np.diag(own.cov))
        row = {"driver": driver, "team": team, "mu": car.mu, "cla": car.cla_corner, "cda": car.cda_straight}
        for part, mean, reach in zip(*off, strict=True):
            size = SHOWN[part][3]
            row |= dict(zip(SHOWN[part], (size * mean, size * (mean - reach), size * (mean + reach)), strict=False))
        rows.append(row)
    return OwnCars(middle, cars, known.saved[circuit]["model"], share, circuit in GUESSED_ROADS, rows)
