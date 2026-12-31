"""Assemble the S1 track and S2 car for an ingested session, and run the simulated lap against a real one."""

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from .. import warmup
from ..bench.fake import render
from ..checks import lap_distances
from ..core import track as T
from ..core.car import Car, Gearing, rules
from ..core.road import on_surveyed_road
from ..session import Session
from ..telemetry import lap_trace
from .compare import compare
from .global_line import global_line
from .lapsim import Lap, simulate, zone_mask
from .raceline import min_time_line
from .whole_line import whole_line


@dataclass
class CircuitModel:
    reference: T.Track
    line: T.Track
    min_curvature: T.Track
    corner_s: dict[int, float]
    corner_fraction: dict[int, float]
    zones: np.ndarray
    stats: dict
    driving: object = None  # `models.driving.Driving` the line was searched with, if any

    def driven(self, car: Car) -> dict:
        """What `simulate` needs to drive the line the way it was searched; nothing for the default lap."""
        return {} if self.driving is None else self.driving.on(self.line, self.reference, car)


@dataclass
class BorrowedModel(CircuitModel):
    """A model whose line was `searched` on other laps, and is driven the way it was there."""
    searched: CircuitModel = None

    def driven(self, car: Car) -> dict:
        return self.searched.driven(car)


def borrowed(shape: CircuitModel, searched: CircuitModel) -> BorrowedModel:
    """A session's own `shape`, so distances stay its own, with the line of a model `searched` on other laps. Two
    sessions' reference tracks start a few metres apart."""
    stats = {k: v for k, v in searched.stats.items() if k != "speed_integrated_lap_m"}
    return BorrowedModel(shape.reference, searched.line, searched.min_curvature, searched.corner_s,
                         shape.corner_fraction, searched.zones, shape.stats | stats, searched=searched)


def _on_line(line: T.Track, ref: T.Track, mask_ref: np.ndarray) -> np.ndarray:
    return np.interp(line.s / line.length, ref.s / ref.length, mask_ref.astype(float), period=1.0) > 0.5


def circuit_model(s: Session, car: Car | None, laps: pd.DataFrame | None = None,
                  guard: dict[int, float] | None = None, seed: int | None = None,
                  method: str = "pattern", surveyed=(), driving=None, settled: bool = False,
                  evened: bool = False) -> CircuitModel:
    """S1 for this session (timing-feed layout, surveyed widths, elevation) and the minimum-time line for `car`;
    with no car, the minimum-curvature line, which no car's performance shapes. `guard` maps the corners whose
    lowest speeds straightening the straight-mode zones may not move to the distance [m] from each one's marker to
    the window it is measured in (default: every corner, on its marker). `method` picks the line search: "pattern"
    (`min_time_line`, whose order `seed` draws), "global" (`global_line`) or "whole" (`whole_line`), which both draw
    nothing. `surveyed` names the parts of the surveyed road to drive on (`core.road.PARTS`); by default none, and the
    road is laid around the timing feed's line. `driving` (`models.driving`) searches for the line with the field's
    measured battery power, pedal and losses. `settled` starts the pattern search from the smoothest line solved to the
    end, and `evened` searches from the most evenly curved line too and joins the quicker pieces."""
    if method not in ("pattern", "global", "whole"):
        raise ValueError(f"no line search {method!r}")
    if surveyed and method == "global":
        raise ValueError("the global line search has no surveyed road")
    if driving is not None and method == "global":
        raise ValueError("the global line search has no measured driving")
    if (settled or evened) and (method != "pattern" or car is None):
        raise ValueError("only the pattern search has a start to settle, or a second one")
    laps = warmup.laps(s) if laps is None else laps
    loc = s.location[(s.location.x != 0) | (s.location.y != 0)]
    ref, stats = T.driven_line(s.circuit.name, loc, laps[laps.green])
    if settled or method == "whole":
        ref = T.unfolded(ref)
    if s.circuit.centreline is None:
        half = np.full(len(ref.s), rules()["circuits"][str(s.circuit.key)]["width_m"] / 2)
        ref, matched = replace(ref, width_left=half, width_right=half), 0.0
    else:
        ref, matched = T.transfer_widths(ref, T.from_centreline("centreline database", s.circuit.centreline))
    if surveyed:
        ref = on_surveyed_road(ref, s.meta["circuit_key"], surveyed)
    c = s.circuit.corners
    ident = T.Registration.identity()
    s_ref, _ = ident.project(ref, c.x_m.to_numpy(), c.y_m.to_numpy())
    zones_ref = zone_mask(ref, dict(zip(c.number.astype(int), s_ref, strict=True)), s.meta["circuit_key"])
    width = rules()["dimensions"]["width_m"]
    fractions = {int(n): float(ref.lap_distance(x) / ref.length) for n, x in zip(c.number, s_ref, strict=True)}
    if car is None:
        mc = line = T.racing_line(ref, width)
        evaluations = 0
    else:
        held = dict.fromkeys(fractions, 0.0) if guard is None else guard
        corners = [(fractions[n] + off / ref.length) % 1.0 for n, off in held.items()]
        if method == "whole":
            best = whole_line(ref, car, zones_ref, width, corners=corners, driving=driving)
        elif method == "global":
            best = global_line(ref, car, zones_ref, width, corners=corners)
        else:
            best = min_time_line(ref, car, zones_ref, width, corners=corners, seed=seed, driving=driving,
                                 settled=settled, evened=evened)
        mc, line, evaluations = best.min_curvature, best.line, best.evaluations
    s_line, _ = ident.project(line, c.x_m.to_numpy(), c.y_m.to_numpy())
    zones = _on_line(line, ref, zones_ref)
    stats |= {
        "width_matched_share": matched,
        "speed_integrated_lap_m": float(lap_distances(s, laps).median()),
        "min_curvature_line_m": mc.length,
    }
    if car is not None:
        driven = {} if driving is None else driving.on(mc, ref, car)
        stats["min_curvature_lap_s"] = simulate(mc, car, _on_line(mc, ref, zones_ref), **driven).lap_time
    stats |= {
        "racing_line_m": line.length,
        "line_search_evaluations": evaluations,
        "straight_mode_share": float(zones.mean()),
    }
    return CircuitModel(ref, line, mc, dict(zip(c.number.astype(int), s_line, strict=True)), fractions, zones, stats,
                        driving)


@dataclass
class SimResult:
    lap: Lap
    summary: dict
    corners: pd.DataFrame
    fake_car_data: pd.DataFrame
    fake_location: pd.DataFrame
    real: pd.DataFrame
    fake: pd.DataFrame


def run(s: Session, driver: str, car: Car, seed: int = 0, *, two_track=None) -> tuple[CircuitModel, SimResult]:
    laps = warmup.laps(s)
    model = circuit_model(s, car, laps)
    lap = simulate(model.line, car, model.zones, two_track=two_track)

    best = warmup.fastest_lap(laps, driver)
    cd = s.car_data[s.car_data.driver_number == best.driver_number]
    real = lap_trace(cd, best.date_start, best.lap_time)
    intervals = cd.sort_values("date").date.diff().dt.total_seconds().dropna()
    intervals = intervals[(intervals > 0) & (intervals < 1.0)].to_numpy()

    rng = np.random.default_rng(seed)
    z = np.interp(lap.trace.s, model.line.s, model.line.z) if model.line.z is not None else None
    fake_cd, fake_loc = render(lap, Gearing.fit(cd), best.date_start, 0, intervals, rng, z=z)
    fake = lap_trace(fake_cd, best.date_start, lap.lap_time)

    summary, corners = compare(real, fake, model.corner_fraction, float(best.lap_time), lap.lap_time)
    summary |= {"driver": driver, "lap_number": int(best.lap_number), "compound": best.compound,
                "fuel_kg_assumed": car.fuel_kg, "deploy_mj": lap.deploy_mj, "harvest_mj": lap.harvest_mj,
                "soc_swing_mj": lap.soc_swing_mj, "deploy_below_kph": lap.deploy_below_kph}
    return model, SimResult(lap, summary, corners, fake_cd, fake_loc, real, fake)
