"""Carry fuel, stored electrical energy and tyre state between laps of one car."""

from dataclasses import dataclass

import numpy as np

from .tyre_state import TyreState


@dataclass(frozen=True)
class CarState:
    driver_number: int
    stint_number: int
    lap_number: int
    compound: str
    tyre_age: float
    fuel_kg: float
    charge_mj: float
    tyres: TyreState

    def __post_init__(self):
        values = np.array([self.fuel_kg, self.charge_mj, self.tyre_age])
        if not np.isfinite(values).all() or (values < 0).any():
            raise ValueError("invalid car state")

    @classmethod
    def start(cls, lap, previous, *, initial_kg, initial_mj):
        """Start of a flying lap. Previous is the last simulated finish for this car.

        An FP2 garage visit permits a new fuel load. For skipped laps in a run,
        assume neutral electrical energy and use a past-only fuel estimate.
        """
        if previous is not None and (lap.driver_number != previous.driver_number
                                     or lap.lap_number <= previous.lap_number
                                     or lap.stint_number < previous.stint_number):
            raise ValueError("wrong car or out-of-order lap")
        same = previous is not None and lap.stint_number == previous.stint_number
        missing = lap.lap_number-previous.lap_number-1 if same else 0
        fuel = previous.fuel_kg-missing*lap.forecast_kg if same else initial_kg-lap.spent_kg
        charge = previous.charge_mj if previous is not None else initial_mj
        consecutive = (same and not missing and lap.compound == previous.compound
                       and lap.tyre_age == previous.tyre_age)
        return cls(lap.driver_number, lap.stint_number, lap.lap_number, lap.compound, lap.tyre_age,
                   fuel, charge, previous.tyres if consecutive else TyreState())

    def finish(self, trace):
        fuel, soc = trace.fuel_kg.to_numpy(), trace.charge_mj.to_numpy()
        np.testing.assert_allclose([fuel[0], soc[0]], [self.fuel_kg, self.charge_mj], atol=1e-7)
        np.testing.assert_allclose(np.diff(soc), (trace.recovered_mj-trace.deployed_mj).to_numpy()[:-1], atol=1e-7)
        np.testing.assert_allclose(trace.tyre_age_laps.iloc[[0, -1]], [self.tyre_age, self.tyre_age+1])
        if (not np.isfinite([fuel, soc]).all() or np.any(np.diff(fuel) > 1e-7)
                or np.any(soc < -1e-7) or np.any(fuel < 0)):
            raise ValueError("invalid stint trajectory")
        return CarState(self.driver_number, self.stint_number, self.lap_number, self.compound, self.tyre_age+1,
                        float(fuel[-1]), max(0., float(soc[-1])), TyreState.final(trace))


def funded_budget(budget_kj, initial_mj):
    """Reserve the plan from starting charge only. Energy recovered this lap is available next lap."""
    budget = np.asarray(budget_kj)
    if not (np.isfinite(budget).all() and (budget >= 0).all() and np.isfinite(initial_mj) and initial_mj >= 0):
        raise ValueError("invalid electrical budget")
    return budget*min(1., 1000*initial_mj/budget.sum()) if budget.sum() else budget.copy()


def battery_path(initial, deployed, available, capacity, harvest_limit):
    """Recover actual rear braking energy in order, spilling at the store or lap limit."""
    if (not np.isfinite([initial, capacity, harvest_limit]).all() or not 0 <= initial <= capacity
            or harvest_limit < 0 or not np.isfinite([deployed, available]).all()
            or np.min([deployed, available]) < 0):
        raise ValueError("invalid charge or battery work")
    soc = np.empty(len(deployed)+1)
    soc[0] = initial
    recovery = np.empty(len(deployed))
    left = harvest_limit
    for i, (draw, braking) in enumerate(zip(deployed, available, strict=True)):
        if draw > soc[i]+1e-7:
            raise ValueError("deployment precedes available charge")
        recovery[i] = min(braking, max(0., capacity-soc[i]+draw), left)
        left -= recovery[i]
        soc[i+1] = soc[i]-draw+recovery[i]
    return recovery, soc
