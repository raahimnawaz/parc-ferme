import casadi as ca
import numpy as np
import pandas as pd
import pytest
from scipy.integrate import cumulative_trapezoid

from parc_ferme.bench.sensors import (
    AY,
    FIX,
    MOTION,
    STEER,
    YAW,
    fix_indices,
    lateral_acceleration,
    observations,
    separation_rates,
)
from parc_ferme.bench.turn9_energy import drawdown, reverse_positions, summarise
from parc_ferme.core.car import Car
from parc_ferme.sim.trajectory import estimation_cost


def cost(grid, states, ay):
    zero = ca.DM.zeros(1, len(grid)-1)
    return np.asarray(estimation_cost(grid, ca.DM(states), zero, zero, 8., ca.DM(ay).T)).ravel()


@pytest.mark.parametrize("channel", [STEER, YAW, AY, FIX])
def test_optional_measurements_are_signed_local_and_masked(channel):
    grid = pd.DataFrame(dict(distance=[0., 10., 20.], obs_ms=50., obs_brake=np.nan, obs_throttle=np.nan,
                             prior_m=0., prior_sd_m=.55))
    states = np.zeros((6, 3))
    states[0] = 50.
    states[1] = [-.3, .2, 0.]
    states[4] = [-.5, .1, .3]
    states[5] = [-.02, 0., .02]
    ay = [-5., 3.]
    match = {STEER: -.01, YAW: -.2, AY: -5., FIX: -.3}[channel]
    baseline = cost(grid, states, ay)
    grid[channel] = [match, np.nan, 999.]
    np.testing.assert_allclose(cost(grid, states, ay), baseline)
    grid.loc[0, channel] *= -1
    change = cost(grid, states, ay)-baseline
    assert change[0] > 0 and change[1] == 0.


def test_sensor_generation_keeps_lateral_truth_out_of_motion_channels():
    car = Car()
    s = np.arange(0., 310., 10.)
    frame = pd.DataFrame(dict(distance=s, straight_mode=False, grade=0.))
    trial = dict(state=np.zeros((6, len(s))), dt=np.full(len(s)-1, .2), side=np.linspace(-4., 4., len(s)-1))
    trial["state"][0] = 50.
    ay = lateral_acceleration(frame, car, trial["state"], trial["side"])
    np.testing.assert_allclose(ay, trial["side"]*1000/car.mass)
    trial["state"][3] = .02
    assert (lateral_acceleration(frame, car, trial["state"], trial["side"]) < ay).all()
    observed = observations(frame, car, trial, 7)
    trial["state"][1] += 2.
    shifted = observations(frame, car, trial, 7)
    for channel in MOTION:
        np.testing.assert_allclose(observed[channel], shifted[channel])
        assert np.isnan(observed[channel][-1])
    idx = np.r_[0, fix_indices(s)]
    np.testing.assert_array_equal(np.flatnonzero(np.isfinite(observed[FIX])), idx)
    np.testing.assert_allclose(shifted[FIX][idx]-observed[FIX][idx], 2.)


def test_energy_loss_uses_ordered_peak_before_trough_and_signed_units():
    s = np.arange(5.)*30
    result = drawdown(s, np.arange(5.), np.array([20., 40., 30., 25., 45.]), 800.)
    assert result["peak_m"] == 30.
    assert result["trough_m"] == 90.
    assert result["loss_kj"] == pytest.approx(390.)
    assert result["mean_kw"] == pytest.approx(195.)


def test_reverse_match_recovers_known_station_and_anchors_without_interior_positions():
    t = np.arange(0., 9., .25)
    v = 55.+6*np.cos(2.*t)
    arc = cumulative_trapezoid(v, t, initial=0.)
    station = arc*1.02+600.
    at = t[10:23]
    where, scale = reverse_positions(t[6:26], v[6:26], at, (station, t, v, arc), station[6], station[25])
    assert scale == pytest.approx(1.)
    for name in ("clock", "integral", "energy_match", "two_gate_integral"):
        np.testing.assert_allclose(where[name], station[10:23])


def test_raw_bin_error_is_sample_weighted_and_empty_bins_stay_missing():
    bins = pd.DataFrame(dict(bin=[1, 1, 2, 2], mae_kph=[2., 6., 3., 4.],
                             raw_n=[1, 3, 0, 0], raw_abs_kph=[2., 18., 0., 0.]))
    summary = summarise(bins)
    assert summary.laps.tolist() == [2, 2]
    assert summary.mae_kph.tolist() == [4., 3.5]
    assert summary.raw_mae_kph[0] == 5. and np.isnan(summary.raw_mae_kph[1])


def test_separation_requires_correct_side_and_distance_and_excludes_duplicate_endpoint():
    truth = np.array([[1., 1., .1, 1.], [0., 0., 0., 0.]])
    pred = np.array([[1., -1., 1., 1.], [0., 0., 0., 0.]])
    distance = np.array([0., 3., 4., 5.])
    result = separation_rates(truth, pred, distance, .5)
    assert result["recall"] == .75 and result["precision"] == .6
    assert result["false_positive_rate"] == 1.
    assert result["order_accuracy"] == .75
    silent = separation_rates(truth, pred*0., distance, .5)
    assert silent["recall"] == 0. and np.isnan(silent["precision"])

