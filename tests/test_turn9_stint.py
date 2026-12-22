from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.turn9_stint import brake_probability, compare, phase_profiles, split_prior, work_map
from parc_ferme.core.car import Car
from parc_ferme.sim.barcelona_hybrid import hybrid_trace
from parc_ferme.sim.stint_state import CarState, battery_path, funded_budget
from parc_ferme.sim.tyre_state import TyreState


def lap(number=10, stint=2, driver=63, age=4, compound="SOFT", spent=3.):
    return SimpleNamespace(driver_number=driver, lap_number=number, stint_number=stint, compound=compound,
                           tyre_age=age, spent_kg=spent, forecast_kg=1.1)


def start(record, previous=None):
    return CarState.start(record, previous, initial_kg=35., initial_mj=2.)


def test_consecutive_car_starts_from_last_simulated_finish():
    first = start(lap())
    assert first.fuel_kg == 32.
    hot = TyreState(front_surface_c=103., rear_extra_age_laps=.12)
    trace = pd.DataFrame(dict(fuel_kg=[32., 31.3, 30.9], charge_mj=[2., 1.8, 2.1], recovered_mj=[0., .3, 0.],
                              deployed_mj=[.2, 0., 0.], tyre_age_laps=[4., 4.5, 5.], **vars(hot)))
    finish = first.finish(trace)
    second = start(lap(11, age=5, spent=7.), finish)
    assert (second.fuel_kg, second.charge_mj, second.tyres) == (30.9, 2.1, hot)
    with pytest.raises(AssertionError):
        first.finish(trace.assign(charge_mj=[2., 1.8, 2.]))
    with pytest.raises(ValueError, match="trajectory"):
        first.finish(trace.assign(fuel_kg=[32., 32.1, 30.9]))


def test_gap_consumes_fuel_pit_resets_tyres_and_other_cars_are_isolated():
    last = replace(start(lap()), charge_mj=3.2, tyres=TyreState(front_surface_c=99.))
    gap = start(lap(13, age=6), last)
    assert gap.fuel_kg == pytest.approx(29.8)
    assert gap.charge_mj == 3.2 and gap.tyres == TyreState()
    pit = start(lap(14, stint=3, age=1, spent=1.), last)
    assert pit.fuel_kg == 34. and pit.charge_mj == 3.2 and pit.tyres == TyreState()
    assert start(lap(11, compound="MEDIUM"), last).tyres == TyreState()
    for invalid in [lap(10), lap(9), lap(11, driver=4), lap(11, stint=1)]:
        with pytest.raises(ValueError, match="wrong car"):
            start(invalid, last)
    with pytest.raises(ValueError, match="car state"):
        start(lap(44), last)


def test_charge_path_limits_harvest_and_rejects_borrowing():
    recovered, charge = battery_path(3.9, [0., .4, 0., 0.], [.6, 0., 1., .5], 4., .35)
    np.testing.assert_allclose(recovered, [.1, 0., .25, 0.])
    np.testing.assert_allclose(charge, [3.9, 4., 3.6, 3.85, 3.85])
    with pytest.raises(ValueError, match="precedes"):
        battery_path(.1, [.2, 0.], [0., 1.], 4., 8.5)
    with pytest.raises(ValueError, match="invalid charge"):
        battery_path(4.1, [0.], [0.], 4., 8.5)


def test_low_charge_changes_the_available_plan():
    plan = np.array([100., 50., 0.])
    np.testing.assert_allclose(funded_budget(plan, .075), [50., 25., 0.])
    np.testing.assert_array_equal(funded_budget(plan, 2.), plan)
    np.testing.assert_array_equal(funded_budget(plan, 0.), np.zeros(3))
    with pytest.raises(ValueError):
        funded_budget([1., -1.], 2.)


def test_hybrid_trace_distinguishes_carried_and_periodic_charge():
    grid = pd.DataFrame(dict(distance=[0., 50., 100.], electric_budget_kj=[30., 0., 0.]))
    states, controls = np.zeros((6, 3)), np.zeros((4, 2))
    states[0] = 50.
    controls[2] = [1.9, -2.]
    args = (grid, Car(), states, controls, np.ones(2))
    fixed = hybrid_trace(*args, ice_kw=np.array([70., 0.]))
    carried = hybrid_trace(*args, ice_kw=np.array([70., 0.]), initial_charge_mj=2.)
    assert fixed.charge_mj.iloc[-1] == pytest.approx(fixed.charge_mj.iloc[0])
    assert carried.charge_mj.iloc[0] == 2.
    assert carried.charge_mj.iloc[-1] > 2.
    np.testing.assert_allclose(carried.deployed_mj, fixed.deployed_mj)
    np.testing.assert_allclose(np.diff(carried.charge_mj), (carried.recovered_mj-carried.deployed_mj).iloc[:-1])


def test_action_fit_cannot_see_test_labels_or_scale_with_future_features():
    features = np.array([[0., 1.], [.03, .9], [.7, .1], [.9, .2], [.85, .1], [.05, .9]])
    mask = np.array([True]*4+[False]*2)
    labels = np.array(["lift", "power", "brake", "brake", "lift", "brake"])
    p = brake_probability(features, mask, labels)
    assert p[4] > .5 > p[5]
    labels[4:] = ["brake", "lift"]
    features[-1] = [40., -30.]
    np.testing.assert_allclose(brake_probability(features, mask, labels)[:-1], p[:-1])
    with pytest.raises(ValueError, match="training"):
        brake_probability(features, mask, ["brake"]*6)


def test_work_correction_excludes_power_and_comparison_pairs_by_car():
    fit = work_map(pd.DataFrame(dict(phase=["brake", "lift", "power"], missing_kj=[80., -40., 5000.])))
    assert fit == dict(brake=80., lift=-40., pool=20.)
    df = pd.DataFrame(dict(driver_number=[1, 1, 2, 2], lap_number=[8]*4, mode=["a", "b", "b", "a"],
                           lap_error_s=[2., -1., 2., -3.], t9_error_s=.2, error_77_kph=4.))
    row = compare(df, [("a", "b")]).iloc[0]
    assert row.better == 2 and row.delta_mae == row.low == row.high == -1.


def test_separate_profile_selects_one_action_and_preserves_both_work_gates():
    station = np.arange(-10., 121.)
    edges = np.arange(101.)
    pace = np.array([60.-station*.05, np.full(len(station), .6), np.full(len(station), .2)])
    brake = np.array([63.-station*.15, np.zeros(len(station)), np.ones(len(station))])
    lift = np.array([57.-station*.03, np.full(len(station), .3), np.zeros(len(station))])
    a = split_prior(pace, station, edges, (station, brake))
    b = split_prior(pace, station, edges, (station, lift))
    outside = (station <= 20) | (station >= 100)
    np.testing.assert_allclose(a[:, outside], pace[:, outside])
    np.testing.assert_allclose(b[:, outside], pace[:, outside])
    np.testing.assert_allclose(a[0, station == 40], pace[0, station == 40])
    np.testing.assert_allclose(b[0, station == 40], pace[0, station == 40])
    assert a[0, station == 60] < b[0, station == 60]
    assert a[2, station == 60] == 1. and b[2, station == 60] == 0.
    assert pace[2, station == 60] == .2


def test_action_templates_reject_later_measurements():
    with pytest.raises(ValueError, match="only training"):
        phase_profiles(None, pd.DataFrame(dict(split=["train", "test"])))

