import numpy as np
import pandas as pd
import pytest

from parc_ferme.core.car import Car
from parc_ferme.sim.barcelona_hybrid import hybrid_trace, interval


def test_section_clock_across_shifted_lap_seam():
    # The solver starts at 20 m. The published race lap begins at 0 m.
    trace = pd.DataFrame({"distance": [20., 70., 120.], "speed_ms": [10., 20., 10.],
                          "dt_s": [50/15., 50/15., 0.]})
    first = interval(trace, 0., 20., 100.)
    second = interval(trace, 20., 100., 100.)
    assert first["time_s"]+second["time_s"] == pytest.approx(100/15)
    assert first["exit_kph"] == pytest.approx(36.)
    assert second["entry_kph"] == pytest.approx(first["exit_kph"])
    assert second["exit_kph"] == pytest.approx(first["entry_kph"])
    assert second["min_kph"] == pytest.approx(36.)


def test_rear_wheel_energy_and_segment_ceiling():
    car = Car()
    grid = pd.DataFrame({"distance": [0., 50., 100.], "electric_budget_kj": [100., 0., 0.]})
    x = np.zeros((6, 3))
    x[0] = 50.
    u = np.zeros((4, 2))
    u[1] = .5  # front brake bias
    u[2] = [9., -12.]  # kN total wheel force
    trace = hybrid_trace(grid, car, x, u, np.ones(2))
    assert trace.deployed_mj.sum() == pytest.approx((450/car.driveline_eff-400)/1000)
    assert trace.recoverable_mj.sum() == pytest.approx(car.regen_eff*300/1000)
    assert trace.charge_mj.iloc[0] == pytest.approx(trace.charge_mj.iloc[-1])
    with pytest.raises(ValueError, match="segment deployment"):
        hybrid_trace(grid.assign(electric_budget_kj=0.), car, x, u, np.ones(2))
