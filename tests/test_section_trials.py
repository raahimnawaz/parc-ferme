import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.barcelona_section_trials import (
    allocate,
    approach_coverage,
    blocks,
    braking,
    entry_reset,
    finish_work,
    paired_changes,
    profiles,
    segment_profile,
    transitions,
)


def test_motor_scenarios_distinguish_redistribution_and_reserve():
    base = np.array([40., 60., 0., 0., 0.])
    finish = np.array([False, False, True, True, False])
    dt = np.array([1., 1., 1., 2., 0.])
    np.testing.assert_allclose(allocate(base, dt, finish, 30., move=True), [28., 42., 10., 20., 0.])
    np.testing.assert_allclose(allocate(base, dt, finish, 30., move=False), [40., 60., 10., 20., 0.])
    np.testing.assert_allclose(base, [40., 60., 0., 0., 0.])
    with pytest.raises(ValueError, match="deployment"):
        allocate(base, dt, finish, 120., move=True)
    with pytest.raises(ValueError, match="earlier"):
        finish_work(None, None, pd.DataFrame(dict(split=["train", "test"])))


def test_periodic_profiles_close_at_seam_and_preserve_missing_speed():
    tr = pd.DataFrame(dict(ref_m=[1., 11., 21.], speed_ms=10., dt_s=[1., 1., 0.],
                           deployed_mj=[.2, 0., 0.], recovered_mj=[0., .1, 0.]))
    obs = pd.DataFrame(dict(start_m=[0., 5., 10., 15.], end_m=[5., 10., 15., 20.],
                            ref_m=[2.5, 7.5, 12.5, 17.5], kph=[36., np.nan, 36., 36.],
                            time_s=.5, observed_m=5., observed_loss_kj=0.))
    frame = segment_profile(tr, obs, 20.)
    np.testing.assert_allclose(frame.distance_m, 5.)
    np.testing.assert_allclose(frame.time_error_ms, 0., atol=1e-9)
    np.testing.assert_allclose(frame.error_kph, [0., np.nan, 0., 0.])
    np.testing.assert_allclose(frame.deployed_mj, [.08, .10, .02, 0.])
    np.testing.assert_allclose(frame.recovered_mj, [.01, 0., .04, .05])


def test_local_clock_and_distance_have_separate_support():
    df = pd.DataFrame(dict(mode="path", section="T10–T12", driver_number=1, lap_number=3,
                           bin=np.arange(1, 41), time_error_ms=-5., distance_error_m=-.25,
                           loss_error_kj=1., deployed_mj=0., recovered_mj=0.))
    df.loc[0, "distance_error_m"] = np.nan
    out = blocks(df)
    np.testing.assert_allclose(out.time_error_ms, [-100., -100.])
    np.testing.assert_allclose(out.distance_error_m, [np.nan, -5.])
    assert out.distances.tolist() == [0, 1]


def test_approach_needs_five_sustained_bins_across_boundary():
    frame = pd.DataFrame(dict(mode="forecast", phase="all", section=["T7–T8"]*100+["T9"]*100,
                              bin=np.tile(np.arange(1, 101), 2), bias_kph=1., laps=55, ref_m=np.arange(200)))
    frame.loc[60:62, "bias_kph"] = -4.
    frame.loc[97:103, "bias_kph"] = -2.5
    frame.loc[110:115, "bias_kph"] = -3.5
    crossings = transitions(frame)
    assert crossings.bin.tolist() == [98, 98, 98, 11]
    assert crossings.section.iloc[-1] == "T9"


def test_fixed_approach_sample_excludes_laps_with_gaps_only_in_the_window():
    frame = pd.DataFrame(dict(mode="forecast", phase="brake", section=["T7–T8"]*100+["T9"]*100,
                              driver_number=1, lap_number=2, ref_m=np.arange(200), bin=np.tile(np.arange(1, 101), 2),
                              kph=150., error_kph=1., brake=0., lift=0., throttle=100., loss_error_kj=0.,
                              deployed_mj=0., time_error_ms=0., distance_error_m=0.))
    frame.loc[95:, "error_kph"] = -1.5
    frame.loc[130, "error_kph"] = np.nan
    other = frame.assign(lap_number=3, error_kph=-4.)
    other.loc[100, "error_kph"] = np.nan
    sample = pd.concat([frame, other], ignore_index=True)
    bins = profiles(sample)
    entry = bins.query("phase == 'all' and section == 'T9' and bin == 1").iloc[0]
    assert entry.slower_laps == entry.laps == 1
    result = approach_coverage(sample, bins).query("phase == 'all' and threshold_kph == 1")
    assert result.bin.tolist() == [46, 96]
    assert result.laps.tolist() == [2, 1]


def test_reset_speed_preserves_energy_change_and_uses_matching_lap():
    df = pd.DataFrame(dict(section="T9", mode="forecast", driver_number=1, lap_number=2, phase="brake",
                           bin=[1, 20, 40, 77], kph=[100., 100., 85., 75.], model_kph=[95., 95., 90., 80.]))
    out = entry_reset(df)
    end = out.query("start == 20 and end == 77").iloc[0]
    assert end.bias_kph == 5.
    assert end.reset_bias_kph == pytest.approx(np.sqrt(100**2+80**2-95**2)-75)
    assert end.loss_error_kj < 0


def test_missing_clocks_do_not_enter_paired_timing_change():
    df = pd.DataFrame(dict(section="A", driver_number=[1, 1, 2, 2], lap_number=4,
                           mode=["predicted", "path"]*2, error_s=[-.5, .2, np.nan, -.4]))
    result = paired_changes(df).iloc[0]
    assert result.laps == result.better == 1
    assert result.delta_mae_s == pytest.approx(-.3)


def test_work_requires_full_support_and_onset_uses_first_brake_in_window():
    frame = pd.DataFrame(dict(section="T10–T12", mode="predicted", driver_number=3, lap_number=2,
                              bin=np.arange(1, 31), ref_m=5.*np.arange(30), error_kph=0.,
                              brake=0., model_brake=False, throttle=0., observed_loss_kj=70., loss_error_kj=-3.))
    frame.loc[4:10, "brake"] = 1.
    frame.loc[2:10, "model_brake"] = True
    result = braking(frame).iloc[0]
    assert result.first_brake_bias_m == -10.
    assert result.loss_error_kj == -90.
    frame.loc[0, "brake"] = np.nan
    assert braking(frame).iloc[0].energy_laps == 0
