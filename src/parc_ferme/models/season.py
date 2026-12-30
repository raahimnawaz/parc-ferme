"""The season car: one tyre grip for every circuit, and a downforce for each.

One circuit doesn't pin down downforce, because more tyre grip with less wing fits its corner speeds almost as well.
Every circuit is driven on the same tyres, so fitting them together breaks that trade. Teams change wings, so each
circuit keeps a downforce of its own, near a typical one:

    real corner speed = V(grip, the circuit's downforce) + N(0, miss^2)
    ln(the circuit's downforce) ~ N(ln(typical downforce), spread^2)

V is the lap sim's lowest speed at that corner (`corner_table`). The fit weighs every car on a fine grid (`LN_GRIP` by
`LN_WING`), so it needs no starting guess for the car. The spreads and the miss are the most likely ones, and the ranges
hold 80% with what the shared numbers leave open included.
"""

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from scipy.interpolate import RectBivariateSpline
from scipy.optimize import minimize
from scipy.special import logsumexp

from ..core.car import Car, G
from .grip import sim_corner_minima

GRIPS = np.exp(np.linspace(np.log(1.3), np.log(2.6), 29))  # cars the lap sim is run for
WINGS = np.exp(np.linspace(np.log(0.8), np.log(12.0), 49))  # downforce areas [m^2]
LN_GRIP = np.linspace(np.log(1.3), np.log(2.6), 139)  # cars the fit weighs, half a percent apart
LN_WING = np.linspace(np.log(0.8), np.log(12.0), 137)  # and 2%
START = {"grip": 0.04, "downforce": 0.2, "miss": 8.0}  # where the search for the spreads and the miss begins
RANGE = (0.1, 0.5, 0.9)
TINY = 1e-300


@dataclass(frozen=True)
class Misfit:
    """The squared misses [(km/h)^2] of every car on the fine grid, summed over a circuit's `corners`."""

    squares: np.ndarray
    corners: int


@dataclass(frozen=True)
class SeasonCar:
    """The shared `grip` and typical `downforce` area [m^2], how far circuits spread around each (standard deviation of
    the logarithm), and the `miss` [km/h] at one corner. `circuits` has the grip and downforce at every circuit fitted,
    with the `low` and `high` ends of the downforce's 80% range."""

    grip: float
    grip_range: tuple[float, float]
    downforce: float
    grip_spread: float
    downforce_spread: float
    miss: float
    circuits: pd.DataFrame

    def at(self, circuit, car: Car) -> Car:
        """`car` with this grip and the circuit's downforce, or the typical one at a circuit the fit hasn't seen."""
        if circuit not in self.circuits.index:
            return replace(car, mu=self.grip, cla_corner=self.downforce)
        here = self.circuits.loc[circuit]
        return replace(car, mu=float(here.grip), cla_corner=float(here.downforce))


def grip_used(v, kg, area, rho):
    """The tyre grip a corner takes at speed `v` [m/s], times its radius [m]: sideways force over the tyres' load, with
    a downforce `area` [m^2]. At the same corner the radius drops out, so two speeds compare the grip they use."""
    return kg * v ** 2 / (kg * G + 0.5 * rho * area * v ** 2)


def speed_using(used, kg, area, rho):
    """The speed [m/s] that uses this much grip (`grip_used`)."""
    return np.sqrt(used * kg * G / (kg - 0.5 * rho * area * used))


def corner_table(line, zones, car: Car, windows, driven=None) -> np.ndarray:
    """The lap sim's lowest speed [km/h] at every corner, for `car` with each of `GRIPS` and `WINGS`."""
    return 3.6 * np.array([[sim_corner_minima(line, replace(car, mu=float(mu), cla_corner=float(area)), zones, windows,
                                              driven=driven).to_numpy() for area in WINGS] for mu in GRIPS])


def curves(kph: np.ndarray) -> list:
    """A `corner_table` for any car: each corner's speed [km/h] against the logarithms of grip and downforce."""
    return [RectBivariateSpline(np.log(GRIPS), np.log(WINGS), corner) for corner in np.moveaxis(kph, -1, 0)]


def misfit(kph: np.ndarray, real) -> Misfit:
    """How far every car on the fine grid is from the `real` corner speeds [km/h], from a `corner_table`."""
    squares = sum((speed(LN_GRIP, LN_WING) - v) ** 2 for speed, v in zip(curves(kph), real, strict=True))
    return Misfit(squares, len(real))


def _around(x, width) -> np.ndarray:
    """How likely each value of the grid `x` is (columns) with each one as the centre (rows): normal with this width, or
    the centre itself if there is none."""
    if not width:
        return np.eye(len(x))
    p = np.exp(-0.5 * ((x[:, None] - x) / width) ** 2)
    return p / p.sum(axis=1, keepdims=True)


def _points(x, weight) -> np.ndarray:
    """The values at `RANGE` of a distribution over the logarithms `x`."""
    weight = weight / weight.sum()
    return np.exp(np.interp(RANGE, np.cumsum(weight) - weight / 2, x))


def fit(circuits: dict[str, Misfit], own=("downforce",)) -> SeasonCar:
    """The season car from every circuit's `misfit`. `own` names what each circuit has for itself: its downforce, a
    small grip adjustment too, or nothing, which leaves one car for them all."""
    squares = np.array([c.squares for c in circuits.values()])
    best = squares.min(axis=(1, 2), keepdims=True)
    corners = np.array([c.corners for c in circuits.values()])[:, None, None]
    free = [name for name in START if name in own or name == "miss"]

    def weigh(p):
        """For shared numbers at every point of the grid: how likely each circuit's speeds are, and the parts of it."""
        size = dict.fromkeys(START, 0.0) | dict(zip(free, np.exp(p), strict=True))
        grips, wings = _around(LN_GRIP, size["grip"]), _around(LN_WING, size["downforce"])
        here = np.exp(-0.5 * (squares - best) / size["miss"] ** 2)
        each = grips @ here @ wings.T
        least = 0.5 * best / size["miss"] ** 2 + corners * np.log(size["miss"])
        return size, grips, wings, here, each, (np.log(np.maximum(each, TINY)) - least).sum(axis=0)

    found = minimize(lambda p: -logsumexp(weigh(p)[-1]), np.log([START[name] for name in free]), method="Nelder-Mead",
                     options={"xatol": 1e-3, "fatol": 1e-4})
    size, grips, wings, here, each, total = weigh(found.x)
    shared = np.exp(total - logsumexp(total))
    low, middle, high = _points(LN_GRIP, shared.sum(axis=1))
    rows = {}
    for name, speeds, likely in zip(circuits, here, each, strict=True):
        cars = speeds * (grips.T @ (shared / np.maximum(likely, TINY)) @ wings)
        less, area, more = _points(LN_WING, cars.sum(axis=0))
        rows[name] = {"grip": _points(LN_GRIP, cars.sum(axis=1))[1], "downforce": area, "low": less, "high": more}
    return SeasonCar(float(middle), (float(low), float(high)), float(_points(LN_WING, shared.sum(axis=0))[1]),
                     float(size["grip"]), float(size["downforce"]), float(size["miss"]),
                     pd.DataFrame.from_dict(rows, orient="index"))
