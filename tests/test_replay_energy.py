import numpy as np
import pandas as pd
import pytest

from parc_ferme.core.car import Car
from parc_ferme.sim.replay_energy import allocate, dynamic_grid
from parc_ferme.sim.stint_state import battery_path

POWER = {"energy_store_mj": 4., "harvest_per_lap_mj": 1.}


def test_energy_cannot_arrive_early_and_surplus_spills():
    early, soc = allocate([2000., 0., 0.], [0., 1500., 0.], .5, POWER)
    assert early[0] <= 100.
    assert soc[1] >= .4
    _, full = allocate([0., 0., 0.], [2000., 2000., 0.], 3.8, POWER)
    np.testing.assert_allclose(full, [3.8, 4., 4., 4.])
    _, capped = allocate([0., 0., 0.], [800., 800., 800.], 1., POWER)
    np.testing.assert_allclose(capped, [1., 1.8, 2., 2.])
    with pytest.raises(ValueError, match="deployment precedes"):
        battery_path(.2, np.array([.21, 0.]), np.array([0., 1.]), 4., 1.)


def test_recovered_energy_available_later_in_same_lap():
    request = [0., 1500., 0., 1500.]
    possible = [1800., 0., 1800., 0.]
    power = dict(POWER, harvest_per_lap_mj=8.5)
    plan, soc = allocate(request, possible, 2., power)
    assert plan.sum() > 2000.
    recovered, true = battery_path(2., plan / 1000., np.array(possible) / 1000., 4., 8.5)
    np.testing.assert_allclose(soc, true)
    assert recovered.sum() <= 3.6
    limited, _ = allocate(request, possible, 2., power, credit=0.)
    assert limited.sum() < plan.sum()


def test_a_qualifying_plan_can_empty_the_store():
    request, possible = [1500., 0., 2500., 0., 2500.], [0., 600., 0., 600., 0.]
    power = dict(POWER, harvest_per_lap_mj=8.5)
    kept, race = allocate(request, possible, 3.8, power)
    plan, soc = allocate(request, possible, 3.8, power, empty_store=True)
    assert soc[-1] == pytest.approx(.4)  # the 10% floor
    assert race[-1] > 1.
    assert plan.sum() > kept.sum()
    # The recovery is available only after it happens, so the exact battery trace must accept the plan.
    _, true = battery_path(3.8, plan/1000., np.array(possible)/1000., 4., 8.5)
    np.testing.assert_allclose(soc, true)
    small, _ = allocate([100., 0.], [0., 0.], 3.8, power, empty_store=True)
    np.testing.assert_allclose(small, [100., 0.])
    empty, _ = allocate([500.], [0.], .2, power, empty_store=True)
    assert empty.sum() == 0.


def test_throttle_lift_braking_and_correct_energy_units():
    grid = pd.DataFrame({"distance": np.arange(7)*10., "replay_brake": [0., 0., 0., 0., 100., 100., np.nan]})
    seed = grid.assign(speed_ms=50., dt_s=.2, deployed_mj=.02, rear_kn=[4., 4., 0., -2., -5., -6., np.nan],
                       mass_kg=803.)
    pace = np.array([[50.]*7, [1., 1., .5, 0., 0., 1., 1.], [0.]*7])
    plan = dynamic_grid(grid, pace, Car(), seed, 3.)
    assert plan.electric_budget_kj.iloc[0] == pytest.approx(20.)
    assert 0. < plan.electric_budget_kj.iloc[1] < 20.
    assert plan.electric_budget_kj.iloc[3:].sum() == 0.
    assert plan.regen_limit_kw.iloc[0] == 0.
    assert 0 < plan.regen_limit_kw.iloc[3] < plan.regen_limit_kw.iloc[4]
    assert plan.regen_limit_kw.iloc[4] == Car().mguk_w / 1000
    assert "electric_budget_kj" not in grid
    with pytest.raises(ValueError, match="same replay stations"):
        dynamic_grid(grid, pace, Car(), seed.assign(distance=seed.distance+10), 2.)
    with pytest.raises(ValueError, match="invalid fractional pedal"):
        dynamic_grid(grid, pace*2., Car(), seed, 2.)


@pytest.mark.parametrize("bad", [-1., np.nan, np.inf])
def test_invalid_inputs_fail_closed(bad):
    with pytest.raises(ValueError):
        allocate([bad], [0.], 2., POWER)
    with pytest.raises(ValueError):
        allocate([0.], [bad], 2., POWER)
    with pytest.raises(ValueError):
        allocate([0.], [0.], bad, POWER)
