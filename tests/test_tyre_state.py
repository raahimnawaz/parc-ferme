from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.turn9_tyres import initial_state, parameters, sequences, tyre_terms
from parc_ferme.core.car import Car
from parc_ferme.models.tyres import Wear
from parc_ferme.sim.turn2_mpcc import horizon
from parc_ferme.sim.tyre_state import Tyres, TyreState


def coast():
    return pd.DataFrame(dict(distance=[0., 10., 20.], dt_s=[.2, .2, 0.], speed_ms=50., beta_rad=0.,
                             steer_rad=0., yaw_rad_s=0., front_kn=0., rear_kn=0., side_kn=0., mass_kg=800.))


def test_s6_effects_exclude_driver_intercept_track_evolution_and_old_stints():
    fit = Wear(["A"], ["MEDIUM", "SOFT"], [("A", "SOFT")], [("A", 1)],
               np.array([.77, .04, -.005, -.008, .3]), np.array([.001, .11, -.033]), np.ones(4), False)
    panel = pd.DataFrame(dict(driver=["A"], compound=["MEDIUM"], tyre_age=[4]))
    laps = pd.DataFrame(dict(driver=["A", "B"], compound="SOFT", tyre_age=5))
    effects = tyre_terms(fit, panel, laps)
    np.testing.assert_allclose(effects.log_fresh, .06)
    np.testing.assert_allclose(effects.wear_rate, [.007, .008])
    assert effects.personal_wear.tolist() == [True, False]
    with pytest.raises(ValueError, match="compound"):
        tyre_terms(fit, panel, laps.assign(compound="WET"))


def test_team_and_thermal_models_have_distinct_roles():
    lap = SimpleNamespace(team_mu=1.05, team_cla=.97, tyre_age=4, log_fresh=.035, wear_rate=.007,
                          air_temperature=28., track_temperature=45.)
    car = Car()
    vehicle, rubber = parameters(car, lap, "team", TyreState())
    assert rubber is None
    assert vehicle.mu == pytest.approx(car.mu*1.05)
    assert vehicle.cla_corner == pytest.approx(car.cla_corner*.97)
    for mode in ("wear", "predict", "thermal", "forward", "coupled", "forecast"):
        adjusted, tyres = parameters(car, lap, mode, TyreState())
        assert adjusted.mu == vehicle.mu
        assert (tyres.initial is None) == (mode in ("wear", "predict"))
        assert (tyres.wear_per_10c > 1.) == (mode in ("coupled", "forecast"))


def test_wear_uses_distance_and_advances_by_exactly_one_lap():
    tyre = Tyres(4., 0., .01, 30., 45.)
    out = tyre.schedule([80., 85., 100.])
    np.testing.assert_allclose(out["tyre_age_laps"], [4., 4.25, 5.])
    np.testing.assert_allclose(out["front_grip_scale"][:-1], np.exp(-.01*np.array([4.125, 4.625])))
    np.testing.assert_equal(out["front_grip_scale"], out["rear_grip_scale"])
    with pytest.raises(ValueError, match="distance"):
        tyre.schedule([80., 80., 100.])


def test_forces_heat_the_correct_axle_and_disc_dissipates():
    rubber = Tyres(4., 0., .01, 30., 45., TyreState())
    tr = coast()
    cold = rubber.advance(tr, tr.mass_kg)
    braking = rubber.advance(tr.assign(front_kn=[-4., 0., 0.]), tr.mass_kg)
    assert cold["front_surface_c"][-1] < 90.
    assert braking["front_surface_c"][-1] > cold["front_surface_c"][-1]
    assert braking["front_core_c"][-1] > cold["front_core_c"][-1]
    assert braking["front_grip_scale"][1] > cold["front_grip_scale"][1]
    np.testing.assert_array_equal(braking["rear_surface_c"], cold["rear_surface_c"])
    assert 0 < braking["front_disc_heat_mj"][2] < braking["front_disc_heat_mj"][1] < .04
    with pytest.raises(ValueError, match="steps"):
        rubber.advance(tr.assign(dt_s=0.), tr.mass_kg)


def test_hot_wear_persists_when_surface_cools_and_is_neutral_at_reference():
    tr = coast().iloc[[0, 1]]
    start = TyreState(front_surface_c=100., rear_surface_c=90.)
    rubber = Tyres(3., 0., .01, 30., 45., start, wear_per_10c=1.25)
    result = pd.DataFrame(rubber.advance(tr, tr.mass_kg))
    end = TyreState.final(result)
    assert end.front_extra_age_laps == pytest.approx(.25)
    assert end.rear_extra_age_laps == pytest.approx(0.)
    next_lap = replace(rubber, age=4., initial=replace(end, front_surface_c=90., rear_surface_c=90.))
    same_temp = replace(next_lap, sensitivity=0.)
    next_result = same_temp.advance(tr, tr.mass_kg)
    assert next_result["front_grip_scale"][0] == pytest.approx(np.exp(-.01*4.75))
    assert next_result["rear_grip_scale"][0] == pytest.approx(np.exp(-.01*4.5))
    assert rubber.thermal(95., 95.) == 1.
    assert rubber.thermal(85., 85.) == pytest.approx(rubber.thermal(105., 105.))


def test_heat_carries_only_across_consecutive_laps_on_the_same_set():
    laps = pd.DataFrame(dict(driver_number=[9, 9, 9, 9, 9, 9, 8], lap_number=[2, 1, 4, 5, 6, 7, 8],
                             tyre_age=[2, 1, 4, 1, 2, 3, 4], stint_number=[1, 1, 1, 1, 1, 2, 2],
                             compound=["SOFT"]*4+["MEDIUM"]*3))
    groups = list(sequences(laps))
    assert sorted(map(len, groups)) == [1, 1, 1, 1, 1, 2]
    previous, lap = next(group for group in groups if len(group) == 2)
    hot = TyreState(front_surface_c=100., front_disc_heat_mj=.3, front_extra_age_laps=.2)
    assert initial_state(lap, previous, hot) == hot
    for group in groups:
        assert initial_state(group[0], previous, hot) == TyreState()


def test_axle_grip_changes_the_periodic_corner_solution():
    grid = pd.DataFrame(dict(distance=np.arange(0., 101., 5.), qss_ms=31., kappa=.021, left=4., right=4.,
                             grade=0., deploy_ms=0., electric_budget_kj=0.))
    _, _, fast = horizon(grid, Car(), None, False)
    reduced = grid.assign(front_grip_scale=.85, rear_grip_scale=.85)
    _, _, slow = horizon(reduced, Car(), None, False)
    assert slow.sum() > fast.sum()+.1
    with pytest.raises(ValueError, match="both axles"):
        horizon(grid.assign(front_grip_scale=.8), Car(), None, False)
    with pytest.raises(ValueError, match="invalid axle"):
        horizon(reduced.assign(rear_grip_scale=-.5), Car(), None, False)


def test_repeated_solver_passes_only_advance_tyre_state_once(monkeypatch):
    from parc_ferme.sim import driver_line

    tr = coast()
    initial = TyreState(front_surface_c=72.)
    tyres = Tyres(2., 0., .006, 30., 45., initial, wear_per_10c=1.25)
    calls = []

    def solve(grid, car, line, previous=None, **kwargs):
        calls.append(grid.front_grip_scale.iloc[0])
        return tr.copy(), None

    monkeypatch.setattr(driver_line, "solve_line", solve)
    solved = driver_line.solve_tyre_lap(tr, Car(), None, tyres)
    assert len(calls) == 2 and calls[1] < calls[0]
    assert "front_grip_scale" not in tr
    assert solved.grip_residual.max() == 0.
    expected = tyres.advance(tr, tr.mass_kg)
    np.testing.assert_array_equal(solved.front_extra_age_laps, expected["front_extra_age_laps"])
    np.testing.assert_array_equal(solved.front_surface_c, expected["front_surface_c"])
    with pytest.raises(ValueError, match="stations"):
        driver_line.solve_tyre_lap(tr, Car(), None, tyres, seed=tr.iloc[:-1])


def test_no_battery_balance_without_energy_policy():
    grid = pd.DataFrame(dict(distance=[0., 10., 20.], qss_ms=40., kappa=0., left=4., right=4., grade=0.))
    with pytest.raises(ValueError, match="fuel-budgeted"):
        horizon(grid, Car(), None, False, balance_recovery=True)

