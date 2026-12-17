"""Barcelona race-lap setup for the QSS solver."""

import json
from dataclasses import asdict, dataclass, replace

import numpy as np

from ..core.car import Car, air_density
from ..core.track import Track
from ..models.state import race_fuel
from ..paths import REPORTS
from . import powered_straights
from .lapsim import BrakingModel, RaceLoads, simulate
from .race_conditions import corner_inputs, exposure

RACE = 11307
BACKTEST_DIR = REPORTS / str(RACE) / "lap_backtest"
FIELD_DIR = REPORTS / str(RACE) / "stint_field"
BURN_KG_PER_LAP = .976
SHOWCASE = ("HAM", 44)
RACE_FACTORS = frozenset(("weather", "traffic", "fuel_burn", "limit_deploy", "cool_discs"))
REVISIONS = ("original", "blend", "distance", "fixed", "race", "calibrated")
CONDITIONED = frozenset(("race", "calibrated"))
# Backtest models as (tyre wear, braking limit, revision).
VARIANTS = {"current": (False, False, "original"), "tyres": (True, False, "original"),
            "braking": (False, True, "original"), "combined": (True, True, "original"),
            **{revision: (True, True, revision) for revision in REVISIONS[1:]}}


def fuel(lap_number):
    """Shared S7 declining-load scenario, kg at the start of the lap."""
    return race_fuel(lap_number, BURN_KG_PER_LAP)


def revised_loads(car, steps):
    """The revised path's loads: constant mass, and recovery from the rear axle's share of the braking alone, since
    the MGU-K drives only the rear axle."""
    return RaceLoads(np.full_like(steps, car.mass), limit_deploy=False, cool_discs=False)


@dataclass(frozen=True)
class BarcelonaPath:
    section_ends_m: list[float]
    section_lengths_m: list[float]
    corner_m: list[float]
    log_curvature_scale: list[float]
    age_weight: float

    def apply(self, line, *, curvature=True):
        # Keep the original coordinates for telemetry alignment. Integrate the measured
        # distance map exactly, including the step that crosses the timing line.
        ends = np.r_[0., self.section_ends_m]
        cumulative = np.r_[0., np.cumsum(self.section_lengths_m)]
        s = line.lap_distance(line.s)
        end = s + line.ds
        ds = (np.interp(end % line.length, ends, cumulative) + (end >= line.length)*cumulative[-1]
              - np.interp(s, ends, cumulative))
        if curvature:
            factors = np.exp(np.interp(s, self.corner_m, self.log_curvature_scale, period=line.length))
            line = replace(line, kappa=line.kappa * factors)
        return line, ds


@dataclass(frozen=True)
class BarcelonaCalibration:
    field_mu: float
    field_cla: float
    rho: float
    teams: dict
    reference_age: float
    wear_per_lap: float
    brake_utilisation: float
    path: BarcelonaPath | None = None

    traffic_loss: float | None = None
    traffic_reference: list[float | None] | None = None
    race_drag_m2: float | None = None

    def car(self, team, age, fuel_kg, *, tyres=True, age_weight=1.):
        """Predict on a known tyre age and assumed fuel load, using field grip for an unseen team."""
        if not np.isfinite(age) or age < 0 or not np.isfinite(fuel_kg) or fuel_kg < 0:
            raise ValueError("tyre age and fuel must be finite and nonnegative")
        mech, downforce = self.teams.get(team, (0., 0.))
        adjustment = -age_weight*self.wear_per_lap * (age-self.reference_age) if tyres else 0.
        return Car(fuel_kg=fuel_kg, rho=self.rho, mu=self.field_mu*np.exp(mech/100 + adjustment),
                   cla_corner=self.field_cla*np.exp(downforce/100))

    def setup(self, line, team, age, fuel_kg, *, tyres=True, braking=True, revision="fixed", conditions=None,
              factors=RACE_FACTORS):
        if revision not in REVISIONS:
            raise ValueError(f"unknown Barcelona lap model {revision}")
        weight = self.path.age_weight if self.path is not None and revision != "original" else 1.
        car = self.car(team, age, fuel_kg, tyres=tyres, age_weight=weight)
        steps = None
        if self.path is not None and revision in {"distance", "fixed", *CONDITIONED}:
            line, steps = self.path.apply(line, curvature=revision != "distance")
        model = BrakingModel(self.brake_utilisation, dc_cap=True) if braking else BrakingModel()
        loads = None if steps is None else revised_loads(car, steps)
        if revision in CONDITIONED:
            if conditions is None or self.path is None or self.traffic_loss is None:
                raise ValueError("race replay requires fitted traffic, a revised path and observed lap conditions")
            if not factors <= RACE_FACTORS:
                raise ValueError(f"unknown race conditions: {factors-RACE_FACTORS}")
            if "weather" in factors:
                rho = air_density(conditions["pressure"], conditions["air_temperature"], conditions["humidity"])
                car = replace(car, rho=rho)
            s = line.lap_distance(line.s)
            if "traffic" in factors:
                ref = np.array(self.traffic_reference, float)
                gaps = corner_inputs(conditions, len(ref))
                change = np.nan_to_num(exposure(gaps)-ref)
                # Adjust the mechanical component of lateral demand at the corner limit.
                offset = car.mu*.5*car.rho*car.cla_corner/car.mass
                factor = np.exp(2*self.traffic_loss*np.interp(s, self.path.corner_m, change, period=line.length))
                k = abs(line.kappa)
                line = replace(line, kappa=np.sign(line.kappa)*(k + np.maximum(k-offset, 0.)*(factor-1)))
            mass = np.full_like(steps, car.mass)
            if "fuel_burn" in factors:
                order = np.argsort(s)
                mid_distance = np.cumsum(steps[order]) - .5*steps[order]
                mass[order] -= min(fuel_kg, BURN_KG_PER_LAP)*mid_distance/steps.sum()
            loads = RaceLoads(mass, limit_deploy="limit_deploy" in factors, cool_discs="cool_discs" in factors)
        return line, car, model, steps, loads

    def lap(self, line, zones, team, age, fuel_kg, *, tyres=True, braking=True, revision="fixed", conditions=None,
            factors=RACE_FACTORS):
        line, car, model, steps, loads = self.setup(line, team, age, fuel_kg, tyres=tyres, braking=braking,
                                                    revision=revision, conditions=conditions, factors=factors)
        lap = simulate(line, car, zones, braking_model=model, step_m=steps, loads=loads)
        if revision == "calibrated":
            if self.race_drag_m2 is None:
                raise ValueError("run the Barcelona backtest to calibrate the race replay")
            return powered_straights.replay(lap, line, car, self.race_drag_m2, loads.cooling_half_distance_m)
        return lap


def save_setup(path, calibration, line, zones):
    """Save the exact training racing line and calibrations for deterministic scenario replays."""
    np.savez_compressed(path, calibration=json.dumps(asdict(calibration)), zones=zones, **asdict(line))


def load_setup(path):
    with np.load(path, allow_pickle=False) as data:
        params = json.loads(str(data["calibration"]))
        if params.get("path") is not None:
            params["path"] = BarcelonaPath(**params["path"])
        calibration = BarcelonaCalibration(**params)
        line = Track(name=str(data["name"]), ds=float(data["ds"]), start_s=float(data["start_s"]),
                     **{k: data[k] for k in ("s", "x", "y", "kappa", "width_left", "width_right", "z")})
        return calibration, line, data["zones"]
