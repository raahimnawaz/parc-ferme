"""Barcelona race-lap setup for the QSS solver."""

from dataclasses import dataclass, replace

import numpy as np

from ..core.car import Car, air_density
from .lapsim import BrakingModel, RaceLoads, simulate
from .race_conditions import corner_inputs, exposure


def fuel(lap_number):
    """Shared S7 declining-load scenario, kg at the start of the lap."""
    return np.maximum(0., 70. - .976 * (lap_number - 1))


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

    def car(self, team, age, fuel_kg, *, tyres=True, age_weight=1.):
        """Predict on a known tyre age and assumed fuel load, using field grip for an unseen team."""
        if not np.isfinite(age) or age < 0 or not np.isfinite(fuel_kg) or fuel_kg < 0:
            raise ValueError("tyre age and fuel must be finite and nonnegative")
        mech, downforce = self.teams.get(team, (0., 0.))
        adjustment = -age_weight*self.wear_per_lap * (age-self.reference_age) if tyres else 0.
        return Car(fuel_kg=fuel_kg, rho=self.rho, mu=self.field_mu*np.exp(mech/100 + adjustment),
                   cla_corner=self.field_cla*np.exp(downforce/100))

    def lap(self, line, zones, team, age, fuel_kg, *, tyres=True, braking=True, revision="fixed", conditions=None):
        if revision not in {"original", "blend", "distance", "fixed", "race"}:
            raise ValueError(f"unknown Barcelona lap model {revision}")
        weight = self.path.age_weight if self.path is not None and revision != "original" else 1.
        car = self.car(team, age, fuel_kg, tyres=tyres, age_weight=weight)
        steps = None
        if self.path is not None and revision in {"distance", "fixed", "race"}:
            line, steps = self.path.apply(line, curvature=revision != "distance")
        model = BrakingModel(self.brake_utilisation, dc_cap=True) if braking else BrakingModel()
        loads = None
        if revision == "race":
            if conditions is None or self.path is None or self.traffic_loss is None:
                raise ValueError("race replay requires fitted traffic, a revised path and observed lap conditions")
            rho = air_density(conditions["pressure"], conditions["air_temperature"], conditions["humidity"])
            car = replace(car, rho=rho)
            ref = np.array(self.traffic_reference, float)
            gaps = corner_inputs(conditions, len(ref))
            change = np.nan_to_num(exposure(gaps)-ref)
            s = line.lap_distance(line.s)
            # Convert the empirical log-speed response into an equivalent lateral demand.
            # k = mu*g/v^2 + aero term, so adjust only the mechanical component at the corner limit.
            offset = car.mu*.5*rho*car.cla_corner/car.mass
            factor = np.exp(2*self.traffic_loss*np.interp(s, self.path.corner_m, change, period=line.length))
            k = abs(line.kappa)
            line = replace(line, kappa=np.sign(line.kappa)*(k + np.maximum(k-offset, 0.)*(factor-1)))
            order = np.argsort(s)
            mid_distance = np.cumsum(steps[order]) - .5*steps[order]
            mass = np.empty_like(steps)
            mass[order] = car.mass - min(fuel_kg, .976)*mid_distance/steps.sum()
            loads = RaceLoads(mass)
        return simulate(line, car, zones, braking_model=model, step_m=steps, loads=loads)


def save_setup(path, calibration, line, zones):
    """Save the exact training racing line and calibrations for deterministic scenario replays."""
    import json
    from dataclasses import asdict

    np.savez_compressed(path, calibration=json.dumps(asdict(calibration)), zones=zones, **asdict(line))


def load_setup(path):
    import json

    from ..core.track import Track

    with np.load(path, allow_pickle=False) as data:
        params = json.loads(str(data["calibration"]))
        if params.get("path") is not None:
            params["path"] = BarcelonaPath(**params["path"])
        calibration = BarcelonaCalibration(**params)
        line = Track(name=str(data["name"]), ds=float(data["ds"]), start_s=float(data["start_s"]),
                     **{k: data[k] for k in ("s", "x", "y", "kappa", "width_left", "width_right", "z")})
        return calibration, line, data["zones"]
