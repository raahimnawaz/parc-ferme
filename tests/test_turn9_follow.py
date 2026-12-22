from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.turn9_follow import (
    CONTROL,
    MODES,
    field_profiles,
    forecast_field,
    late_fit,
    late_profile,
    locate,
    targets,
)
from parc_ferme.bench.turn9_follow_scores import closing_speed, results

START = pd.Timestamp("2026-06-12T15:50:00Z")


def test_rival_estimates_are_cut_off_strictly_before_lap_start_and_wrap():
    frame = pd.DataFrame(dict(date=START+pd.to_timedelta([-.5, -.3, -.1, 0., .2], unit="s"),
                              s=[984., 994., 4., 650., 850.], offset=0.))
    result = locate(frame, START, 1000.)
    np.testing.assert_allclose(result, [9., 50., .1])
    assert result == locate(frame.iloc[:3], START, 1000.)
    assert locate(frame, START+pd.Timedelta(seconds=2), 1000.) is None


def test_multiple_fixes_can_recover_one_noisy_interval_but_reject_a_jump():
    frame = pd.DataFrame(dict(date=START+pd.to_timedelta([-.9, -.7, -.5, -.3, -.1], unit="s"),
                              s=[10., 26., 42., 58., 81.], offset=0.))
    assert locate(frame, START, 1000.) is None
    np.testing.assert_allclose(locate(frame, START, 1000., robust=True), [82., 80., .1])
    frame.loc[4, "s"] = 250.
    assert locate(frame, START, 1000., robust=True) is None
    frame.loc[4, ["s", "offset"]] = [80., 17.]
    assert locate(frame, START, 1000., robust=True) is None


def test_rival_profiles_exclude_incomplete_laps_and_future_starts():
    history = SimpleNamespace(start=np.array([0., 40., 100., 200.]), finish=np.array([80., 120., 180., 290.]),
                              driver=np.array([1, 2, 3, 4]), controls=np.full((4, 3, 15), 50.))
    history.controls[1:, 0] = 90.
    profile = field_profiles(history, 2)
    assert set(profile) == {1, None}
    np.testing.assert_allclose(profile[1], 50.)


def test_forecast_projects_arrivals_and_simultaneous_closing_speed():
    stations = np.arange(1000.)
    lap = SimpleNamespace(driver_number=8, lap_number=12, date_start=START)
    positions = pd.DataFrame(dict(date=START+pd.to_timedelta([-.5, -.3, -.1], unit="s"),
                                  s=[70., 78., 86.], offset=0.))
    forecast, rivals = forecast_field(lap, {8: positions, 9: positions}, {9: "LEAD"},
                                     {None: np.full(1000, 40.)}, stations, np.full(1000, 50.), 1000., 250.)
    assert len(rivals) == 1 and forecast["predicted_ahead"] == "LEAD"
    assert rivals[0]["free_gap_s"] == pytest.approx(1.)
    assert forecast["closing_ms"] == pytest.approx(10.)
    assert 0 < forecast["p_close"] <= 1
    assert forecast["expected_drop_ms"] == pytest.approx(forecast["p_close"]*10./3.)


def test_driver_continuations_use_predicted_phase_and_guard_the_training_split():
    train = pd.DataFrame(dict(driver_number=[8, 9], tyre_age=12, compound="SOFT",
                              split="train", phase=["brake", "lift"]))
    lap = SimpleNamespace(driver_number=8, tyre_age=12, compound="SOFT")
    patterns = np.array([[[1., 0.], [0., 1.], [0., 1.]], [[0., 0.], [1., 1.], [1., 1.]]])
    grid = pd.DataFrame(dict(ref_m=[0., 1.]))
    flag, throttle, drive = late_profile(lap, train, patterns, .8, np.zeros((3, 2)), grid.ref_m, grid, 2.)
    np.testing.assert_allclose(flag, [.4, 0.])
    np.testing.assert_allclose(throttle, [.1, .5])
    np.testing.assert_allclose(drive, throttle)
    with pytest.raises(ValueError, match="training"):
        late_fit(train, train.assign(split="test"), np.arange(101.))


def test_partial_step_combines_both_windows_and_only_traffic_changes_gate_work():
    seed = pd.DataFrame(dict(ref_m=np.arange(0., 105., 7.), speed_ms=50., mass_kg=800.))
    edges = np.arange(101.)
    s = seed.ref_m.to_numpy()
    fraction = np.r_[np.diff(np.clip(s, 20., 40.))/7., 0.]
    early = np.where(fraction > 0., -1., 0.)
    late = np.full(37, 2.)
    base, cover, work = targets(seed, edges, early, fraction, None, 0., 0.)
    np.testing.assert_allclose(base, early)
    np.testing.assert_allclose(cover, fraction)
    assert work == 0.
    force, weight, correction = targets(seed, edges, early, fraction, late, 1., 0.)
    assert correction == pytest.approx(.4*(50**2-49**2))
    assert force[5] == pytest.approx((5*(-1.-correction/20)+4.)/7)
    np.testing.assert_allclose(weight[:-1], np.diff(np.clip(s, 20., 77.))/7.)
    assert force@weight*7. == pytest.approx(-20.-correction+74.)
    with pytest.raises(ValueError):
        targets(seed, edges, early, fraction, late, 51., 0.)


def test_closing_speed_interpolates_both_cars_at_same_time_and_rejects_missing_data():
    t = pd.to_datetime([START, START+pd.Timedelta(seconds=.4)]).as_unit("us")
    ego = pd.DataFrame(dict(date=t, speed=[230., 210.]))
    lead = pd.DataFrame(dict(date=t, speed=[200., 204.]))
    at = START+pd.Timedelta(seconds=.200000001)
    assert closing_speed(ego, lead, at) == pytest.approx(5.)
    assert np.isnan(closing_speed(ego, lead.iloc[:1], at))


def test_scores_keep_observed_groups_fixed_and_require_every_trial():
    scores = pd.DataFrame([dict(driver_number=n, lap_number=5, mode=mode, close=n == 1,
                                error_77_kph=-j, lap_error_s=j/10, error_40_kph=0., error_60_kph=0.,
                                t9_error_s=0., late_mae_kph=1.)
                           for n in (1, 2) for j, mode in enumerate((CONTROL, *MODES))])
    summary, changes = results(scores)
    assert summary.query("group=='clear' and mode=='both'").mae_77_kph.item() == 3.
    assert changes.query("group=='traffic' and baseline=='keep_pedal' and candidate=='late' "
                         "and metric=='error_77_kph'").delta_mae.item() == 1.
    with pytest.raises(ValueError, match="missing matched scores"):
        results(scores.iloc[:-1])
