from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.turn9_controls import (
    carry_work,
    engine_work,
    fit_correction,
    fuel_at,
    gate_target,
    mass_profile,
    overlap,
    shaft_mj_per_kg,
    split_phase,
)
from parc_ferme.core.car import Car
from parc_ferme.sim.barcelona_hybrid import hybrid_trace
from parc_ferme.sim.roll import Roll


def test_pedals_stop_at_gate_and_brake_takes_precedence():
    t = np.arange(6.)/4
    throttle = np.array([100., 0., 35., 80., 100., 0.])
    brake = np.array([0., 0., 0., 0., 100., 100.])
    phase = split_phase(t, brake, throttle, .1, 1.)
    assert phase["phase"] == "lift" and phase["lift_s"] == pytest.approx(.75)
    assert phase["zero_s"] == .25 and phase["brake_s"] == 0
    phase = split_phase(t, brake, throttle, .1, 1.1)
    assert phase["phase"] == "brake" and phase["brake_s"] == pytest.approx(.1)
    assert split_phase(t, brake, throttle, 0., .2)["phase"] == "power"
    with pytest.raises(ValueError, match="unsupported"):
        split_phase(t, brake, throttle, .1, 2.1)


def test_work_fit_cannot_see_later_laps_or_downstream_speed():
    df = pd.DataFrame(dict(phase=["lift", "lift", "brake", "brake", "brake"], split=["train"]*4+["test"],
                           brake_s=[0., 0., .1, .5, .6], lift_s=[.1, .2, 0., 0., 0.],
                           observed_early_kj=[70., 80., 120., 160., 500.], original_early_kj=100.))
    result = fit_correction(df)
    np.testing.assert_allclose(result["brake"], [100., 10.])
    np.testing.assert_allclose(result["lift"], [100., -40.])
    df.loc[4, "observed_early_kj"] = np.nan
    df["observed_77_kph"] = np.arange(5.)
    np.testing.assert_allclose(fit_correction(df)["brake"], result["brake"])


def test_energy_carry_changes_only_speed_and_keeps_energy_increments_to_exit():
    edges = np.arange(101.)*3
    s = np.arange(0., 501., 5.)
    pace = np.array([50.+.02*s, s/500., np.zeros_like(s)])
    baseline = pace.copy()
    updated = carry_work(pace, s, edges, 40., 800.)
    np.testing.assert_array_equal(pace, baseline)
    np.testing.assert_array_equal(updated[1:], pace[1:])
    delta = .4*(pace[0]**2-updated[0]**2)
    np.testing.assert_allclose(delta[(s >= 120) & (s <= 300)], 40.)
    np.testing.assert_allclose(delta[(s <= 60) | (s >= 450)], 0., atol=1e-10)
    targets = gate_target(s, pace[0], [60., 120.], 40., 800.)
    assert targets[0][2] == pytest.approx(pace[0, 12]**2)
    assert targets[1][2] == pytest.approx(updated[0, 24]**2)


def test_dropping_fuel_uses_only_previous_completed_laps():
    lap = SimpleNamespace(lap_start=10, lap_number=12, date_start=90.)
    history = {10: (70., .7, 1., 1.2, .97), 11: (92., .9, 2., 3., .99), 12: (190., .8, 1.2, 1.6, 1.)}
    load = fuel_at(lap, history)
    assert load["spent_kg"] == 2. and load["forecast_kg"] == 1.
    assert load["burn_kg"] == 1.2 and load["filled_laps"] == 1
    grid = pd.DataFrame(dict(distance=[0., 50., 100.]))
    mass = mass_profile(grid, Car(), SimpleNamespace(**load), np.array([[50.]*3, [1.]*3]), 35.)
    np.testing.assert_allclose(mass-Car().rules["mass"]["minimum_kg"], [32.75, 32.25, 32.])


def test_roll_transient_conserves_angular_impulse_and_settles():
    model = Roll()
    angle, rate, moment = map(float, model.step(0., 0., 3000., .01))
    assert 0. < angle < model.suspended*3000./model.stiffness
    assert 0. < moment < 3000.
    assert .01*(3000.-moment) == pytest.approx(model.inertia*rate)
    settled = model.step(angle, rate, 3000., 2.)
    assert float(settled[0]) == pytest.approx(model.suspended*3000./model.stiffness)
    assert float(settled[1]) == pytest.approx(0., abs=1e-9)
    with pytest.raises(ValueError, match="roll"):
        Roll(damping_ratio=1.).step(0., 0., 1., .1)


def test_hybrid_cannot_double_count_deployment_or_overspend():
    car = Car()
    grid = pd.DataFrame(dict(distance=[0., 50., 100.], electric_budget_kj=[30., 0., 0.]))
    states, controls = np.zeros((6, 3)), np.zeros((4, 2))
    states[0] = 50.
    controls[2] = [1.9, -2.]
    tr = hybrid_trace(grid, car, states, controls, np.ones(2), ice_kw=np.array([70., 0.]))
    tr["rear_kn"] = [1.9, -2., np.nan]
    tr["ice_kw"] = [70., 0., 0.]
    np.testing.assert_allclose(engine_work(tr, car), [.07, 0.])
    assert tr.deployed_mj.sum() == pytest.approx(.03)
    assert tr.recovered_mj.sum() == pytest.approx(.03)
    assert shaft_mj_per_kg(car) == pytest.approx(18.96)
    with pytest.raises(ValueError, match="budget"):
        hybrid_trace(grid, car, states, controls, np.ones(2), ice_kw=np.array([60., 0.]))


def test_two_partial_segments_use_only_work_between_the_gates():
    np.testing.assert_allclose(overlap(np.array([0., 10., 20., 40.]), 5., 25.), [.5, 1., .25])

