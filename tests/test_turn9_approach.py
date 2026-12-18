from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.turn9_actions import action_label, predict_actions, target_profile, traffic_at_start
from parc_ferme.bench.turn9_approach import approach_work
from parc_ferme.bench.turn9_approach_scores import applied_brake, approach_balance, axle_usage
from parc_ferme.bench.turn9_stint import compare
from parc_ferme.core.car import Car


def test_traffic_ignores_current_and_future_fixes_and_driver():
    start = pd.Timestamp("2026-01-01T00:00:00Z")
    times = start+pd.to_timedelta([-1.2, -.2, 0., .5], unit="s")
    field = pd.DataFrame(dict(date=times, s=[990., 40., 400., 90.]))
    grid = np.arange(0., 1000., 10.)

    def estimate(positions):
        return traffic_at_start(1000., 1, start, positions, grid, np.full(100, 50.), 550.,
                                np.random.default_rng(0))

    forecast = estimate({2: field})
    assert forecast == estimate({1: field, 2: field.iloc[:2]})
    assert forecast[0] > .9 and forecast[1] == 0 and forecast[2] == 1
    assert estimate({2: field.iloc[:1]}) == (0., 0., 0)
    assert estimate({1: field}) == (0., 0., 0)


def test_phase_plans_ignore_test_actions_and_keep_scenarios_separate():
    frame = pd.DataFrame(dict(driver_number=[1, 2, 3, 4, 2, 5], lap_number=[1, 1, 1, 1, 2, 2],
                              phase=["lift", "brake", "brake", "lift", "lift", "lift"],
                              split=["train"]*4+["test"]*2))
    x = np.array([[0., 0.], [1., 1.], [.8, .9], [.1, .2], [.9, .9], [.2, .2]])
    labels = np.array([[20., 55., 0., 0.], [5., 10., .5, 2.], [8., 12., .4, 3.], [30., 55., 0., 0.]])
    plans = predict_actions(x, frame.iloc[:4], labels, frame, None)
    frame.loc[4:, "phase"] = "brake"
    assert plans == predict_actions(x, frame.iloc[:4], labels, frame, None)
    assert plans["2-2"]["choice"] == "brake" and plans["5-2"]["choice"] == "lift"
    assert 2. < plans["2-2"]["brake_force_kn"] < 3.
    assert plans["5-2"]["lift_force_kn"] == 0.
    with pytest.raises(ValueError, match="training"):
        predict_actions(x, frame.iloc[1:5], labels, frame, None)


def test_schedule_splits_partial_intervals_and_does_not_pin_exit_speed():
    seed = pd.DataFrame(dict(ref_m=[0., 10., 20., 30., 40.], dt_s=[1., 1., 1., 1., 0.], speed_ms=10.))
    car = SimpleNamespace(ice_w=50000., driveline_eff=1.)
    plan = dict(choice="brake", brake_off_m=10., brake_onset_m=12., brake_duration_s=1., brake_force_kn=2.)
    edges = np.linspace(-15., 85., 101)
    force, coverage = target_profile(plan, seed, edges, car)
    np.testing.assert_allclose(coverage, [.5, 1., .5, 0., 0.])
    np.testing.assert_allclose(force, [5., 1.9, -2., 0., 0.])
    replay = "[[5,15,1,0,100],[15,25,1,100,0]]"
    recorded, _ = target_profile(plan, seed, edges, car, replay)
    np.testing.assert_allclose(recorded, [5., 1.5, -2., 0., 0.])
    assert plan["brake_onset_m"] == 12.


def test_effective_force_removes_resistance_and_respects_brake_flag():
    # Measured kinetic energy falls by 60 kJ over 20 m at 1,000 kg. Resistance accounts for 20 kJ.
    seed = pd.DataFrame(dict(ref_m=[0., 20., 40.], speed_ms=[20., 20., 20.],
                             dt_s=[1., 1., 0.], mass_kg=1000., net_kn=[1., 1., 0.]))
    edges = np.arange(101.)
    obs = pd.DataFrame(dict(ref_m=[30.], kph=[65.]))
    lap = SimpleNamespace(intervals="[[20,40,1,100,0]]", observed_20_kph=72., observed_40_kph=np.sqrt(280.)*3.6)
    np.testing.assert_allclose(action_label(lap, obs, seed, edges), [0., 0., 1., 2.])
    lap.intervals = "[[20,40,1,0,0]]"
    np.testing.assert_allclose(action_label(lap, obs, seed, edges), [0., 20., 0., 0.])


def test_power_audit_separates_shaft_work_and_engine_limit():
    with pytest.raises(ValueError, match="training"):
        approach_work(None, None, pd.DataFrame(dict(split=["test"])), None)
    trace = pd.DataFrame(dict(ref_m=[2625., 2645., 2665.], speed_ms=20., dt_s=[1., 1., 0.],
                              ice_kw=[400., 200., 0.], deployed_mj=[.03, .02, 0.], net_kn=5., road_kn=2.))
    car = SimpleNamespace(ice_w=400000., mass=803.)
    samples = trace.assign(kph=72.)
    whole = approach_balance(trace, samples, np.arange(2645., 2746.), SimpleNamespace(observed_20_kph=72.), car)[-1]
    assert whole["engine_limit_share"] == .5 and whole["missing_gain_kj"] == 0
    assert whole["electric_kj"] == 50. and whole["ice_kj"] == 600.


def test_history_comparison_only_bootstraps_supported_metrics():
    rows = pd.DataFrame(dict(mode=["history", "both"], driver_number=1, lap_number=2, error_77_kph=[-2., 1.]))
    change = compare(rows, [("history", "both")], ("error_77_kph",)).iloc[0]
    assert change.better == 1 and change.delta_mae == change.low == change.high == -1.


def test_actual_brake_uses_force_threshold_and_clips_time_at_both_edges():
    tr = pd.DataFrame(dict(ref_m=[0., 10., 20., 30.], speed_ms=10., dt_s=[1., 1., 1., 0.],
                           mass_kg=800., net_kn=[-2., -.5, -4., 0.]))
    edges = np.linspace(-15., 85., 101)
    values = applied_brake(tr, edges)
    assert values == dict(applied_onset_m=0., applied_duration_s=1., applied_force_kn=3.)
    empty = applied_brake(tr.assign(net_kn=0.), edges)
    assert np.isnan(empty["applied_onset_m"])
    assert empty["applied_duration_s"] == empty["applied_force_kn"] == 0.


def test_axle_audit_recovers_balanced_grip_and_rejects_excess():
    car = Car(mu=1., cla_corner=0.)
    lap = SimpleNamespace(team_mu=1., team_cla=1.)
    tr = pd.DataFrame(dict(speed_ms=[10., 10.], mass_kg=1000., dt_s=[1., 0.], yaw_rad_s=0., steer_rad=0.,
                           net_kn=0., front_kn=0., rear_kn=0., side_kn=4.905, load_shift_kn=0.,
                           used_front_grip_scale=1., used_rear_grip_scale=1.))
    usage = axle_usage(tr, lap, car, np.zeros(2, dtype=bool))
    np.testing.assert_allclose([usage["front"][0], usage["rear"][0]], [.5, .5], atol=1.e-5)
    with pytest.raises(ValueError, match="axle force"):
        axle_usage(tr.assign(side_kn=12.), lap, car, np.zeros(2, dtype=bool))
