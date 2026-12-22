import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.turn9_actuation import CONTROL, TRIALS, actuation, pressure, throttle
from parc_ferme.bench.turn9_actuation_scores import braking_work
from parc_ferme.bench.turn9_traffic import match_laps, neighbours, paired_ranges, passages, pedal_review, separation
from parc_ferme.core.car import Car
from parc_ferme.sim.barcelona_hybrid import hybrid_trace


def test_release_and_torque_have_distinct_causal_responses():
    t = np.array([-.4, -.2, -.1, 0., .1, .2])
    command, drive = throttle(t, 0., .2, .1)
    np.testing.assert_allclose(command, [1, 1, .5, 0, 0, 0])
    assert (drive >= command).all() and np.all(np.diff(drive) <= 0.)
    assert drive[3] == pytest.approx(.5*(1.-np.exp(-2)))
    assert drive[4] == pytest.approx(drive[3]/np.e)
    binary, delayed = throttle(t, 0., 0., .1)
    assert binary[3] == 0 and delayed[3] == 1.
    np.testing.assert_allclose(throttle(t, 0., .2, 0.)[1], command)


def test_hydraulics_build_and_release_with_no_force_before_onset():
    t = np.array([0., .1, .16, .22, .28])
    pulse = pressure(t, .1, .12, .06)
    assert pulse[0] == pulse[1] == 0.
    assert pulse[2] == pytest.approx(1.-np.exp(-1))
    assert pulse[-1] == pytest.approx(pulse[-2]/np.e)
    np.testing.assert_allclose(pressure(t, .1, 0., .06), 0.)
    with pytest.raises(ValueError):
        pressure(t, .1, -.01, .1)


def test_interventions_share_the_window_and_do_not_add_full_regen_to_braking():
    seed = pd.DataFrame(dict(ref_m=np.arange(0., 110., 5.), speed_ms=50., dt_s=.1))
    plan = dict(choice="brake", brake_off_m=5., brake_onset_m=10., brake_duration_s=.2, brake_force_kn=3.)
    edges = np.arange(101.)
    runs = {mode: actuation(seed, edges, Car(), plan, mode) for mode in (CONTROL, *TRIALS)}
    for results in runs.values():
        np.testing.assert_allclose(results["effort_weight"], runs[CONTROL]["effort_weight"])
        assert not results["target_kn"][results["effort_weight"] == 0.].any()
    np.testing.assert_allclose(runs["slip"]["target_kn"], runs[CONTROL]["target_kn"])
    np.testing.assert_allclose(runs["regen"]["target_kn"][6:8], -3., atol=1.e-6)
    assert runs["regen"]["target_kn"][5] < 0. and runs["decay"]["target_kn"][5] > 0.
    assert runs["friction"]["target_kn"][6] > -3.
    assert runs["all"]["beta_cap_rad"][6] == pytest.approx(np.deg2rad(5.))
    assert np.isfinite(runs["all"]["target_kn"]).all()


def test_recovery_caps_and_battery_headroom_leave_the_rest_to_friction():
    car = Car()
    grid = pd.DataFrame(dict(distance=[0., 10., 20.], electric_budget_kj=0., regen_limit_kw=[15., 20., 0.]))
    x, u = np.zeros((6, 3)), np.zeros((4, 2))
    x[0] = 10.
    u[1], u[2] = .5, -6.
    tr = hybrid_trace(grid, car, x, u, np.ones(2), initial_charge_mj=3.98)
    tr = tr.assign(ref_m=tr.distance, net_kn=-6., front_kn=-3., rear_kn=-3.)
    work = braking_work(tr, car, np.arange(101.)-20.)
    assert tr.recovered_mj.iloc[0] == pytest.approx(.015*car.regen_eff)
    assert work["stored_kj"] == pytest.approx(20.)
    assert work["friction_kj"]+work["regen_absorbed_kj"] == pytest.approx(120.)
    assert work["front_friction_kj"] == pytest.approx(60.)
    assert work["rear_friction_kj"] > 0
    with pytest.raises(ValueError, match="regeneration"):
        hybrid_trace(grid.assign(regen_limit_kw=-1.), car, x, u, np.ones(2), initial_charge_mj=2.)


def test_passages_wrap_the_seam_and_reject_missing_or_pit_lane_fixes():
    t = np.array([0., .4, 1.6, 1.8])
    s = np.array([95., 5., 30., 40.])
    lateral = np.array([0., 0., 0., 25.])
    points = np.array([0., 4., 10., 35., 95.])
    hits = passages(t, s, lateral, points, 100.)
    assert hits.station.tolist() == [4, 0, 1]
    np.testing.assert_allclose(hits.time, [0., .2, .36])
    assert separation((t, s, lateral), .4, 98., 100.) == 7.
    assert np.isnan(separation((t, s, lateral), .9, 2., 100.))


def test_traffic_excludes_same_car_and_distinguishes_the_car_behind():
    times, drivers = np.array([0., .3, .6, 1.]), np.array([2, 1, 1, 3])
    other, gap, behind, distance = neighbours(times, drivers, 2)
    assert other == 2 and gap == .6 and behind == 3 and distance == pytest.approx(.4)
    assert np.isnan(neighbours(times, drivers, 0)[1])


def test_pairs_match_by_stint_and_nearest_tyre_age_without_using_error():
    df = pd.DataFrame(dict(mode="all", driver="A", driver_number=1, lap_number=[1, 2, 3, 5, 6],
                           stint_number=[1, 1, 1, 1, 2], compound="SOFT", tyre_age=[1, 2, 3, 5, 1],
                           gap_s_20=[4., 3., .3, np.nan, .8], ahead_20="B", phase="lift", brake_s=0.,
                           observed_20_kph=220., observed_40_kph=210., observed_60_kph=198., observed_77_kph=200.,
                           late_brake_s=np.nan, late_throttle_pct=np.nan, error_20_kph=0., error_40_kph=1.,
                           error_60_kph=-1., error_77_kph=[-1., -4., 7., 0., 3.],
                           lap_error_s=0.))
    pairs = match_laps(df)
    assert len(pairs) == 1
    assert pairs.iloc[0].clear_lap == 2 and pairs.iloc[0].close_lap == 3
    assert pairs.iloc[0].abs77_delta_kph == 3. and pairs.iloc[0].signed77_delta_kph == 11.
    assert "late_brake_delta_s" not in set(paired_ranges(pairs).metric)


def test_late_braking_uses_only_the_part_after_40_and_preserves_missing_telemetry():
    start = pd.Timestamp("2026-06-12T15:48:00Z")
    laps = pd.DataFrame(dict(driver_number=[1], driver="A", lap_number=7, date_start=start, tyre_age=10,
                             brake_s=.2, observed_20_kph=230., observed_40_kph=220.,
                             observed_60_kph=210., observed_77_kph=212.))
    gates = pd.DataFrame(dict(driver_number=1, lap_number=7, section="T9", gate=["20", "40", "77"],
                              elapsed_s=[.1, .5, 1.1]))
    feed = pd.DataFrame(dict(driver_number=1, date=start+pd.to_timedelta([0., .3, .7, 1., 1.2], unit="s"),
                             brake=[0, 100, 0, 0, 100], throttle=[100, 0, 50, 100, 0]))
    result = pedal_review(laps, gates, feed).iloc[0]
    assert result.late_brake_s == pytest.approx(.2)
    assert result.late_throttle_pct == pytest.approx(25./.6)
    assert result.late_samples == 2
    assert pedal_review(laps, gates.iloc[:2], feed).late_brake_s.isna().all()
