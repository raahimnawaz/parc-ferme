import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.driver_lines import profile
from parc_ferme.bench.reconstruction import brake_counts, timing_order
from parc_ferme.core.car import Car
from parc_ferme.core.track import Track
from parc_ferme.sim.driver_line import History
from parc_ferme.sim.trajectory import calibrated_radius, rolling_estimate


def history():
    controls = np.zeros((5, 3, 30))
    controls[:, 0, :] = np.array([40., 60., 30., 72., 95.])[:, None]
    controls[:, 1, :] = 1.
    gap = np.zeros((5, 30))
    gap[0] = gap[3] = 1.
    return History(np.array([1, 2, 3, 1, 1]), np.array([0., 1., 7., 10., 20.]),
                   np.array([5., 8., 12., 16., 26.]), np.ones(5), np.array(["MEDIUM"]*5), controls, gap)


def test_only_completed_laps_supply_speed_and_pedals():
    h = history()
    prior = h.prior(3, individual=True, traffic=True)
    h.controls[2:] = np.nan  # current lap, a lap still in progress and the future
    np.testing.assert_allclose(h.prior(3, individual=True, traffic=True), prior)
    assert np.all(prior[1] <= 1.)
    with pytest.raises(ValueError, match="history"):
        h.prior(1, individual=True, traffic=True)


def test_traffic_driver_and_tyres_change_the_prior():
    h = history()
    pooled = h.prior(3, individual=False, traffic=False)
    np.testing.assert_allclose(pooled[0], 50.)
    for personal, traffic in [(True, False), (False, True)]:
        assert h.prior(3, individual=personal, traffic=traffic)[0].mean() < 50.
    h.compound[1] = "SOFT"
    assert h.prior(3, individual=False, traffic=False)[0].mean() < 50.
    h.exposure[3] = np.nan
    np.testing.assert_allclose(h.prior(3, individual=True, traffic=True),
                               h.prior(3, individual=True, traffic=False))


def test_no_interpolation_across_telemetry_outage():
    samples = pd.DataFrame(dict(s=[0., 10., 70., 80.], t=[0., .2, 1.4, 1.6],
                                v=[40., 38., 34., 35.], throttle=20., brake=0.))
    a = profile(samples, np.arange(0., 80., 5.), 300.)
    assert np.isnan(a[:, 2:14]).all()
    assert a[0, 1] == pytest.approx(39.)
    assert a[1, 1] == pytest.approx(.2)


def test_seam_carries_segment_energy_and_excludes_duplicate_endpoint():
    line = type("Lap", (), {"length": 100.})()
    grid = pd.DataFrame(dict(distance=[35., 60., 100., 125., 135.], electric_budget_kj=[1., 2., 3., 4., 0.]))
    rotated, idx = timing_order(grid, line)
    np.testing.assert_allclose(rotated.distance, [0., 25., 35., 60., 100.])
    np.testing.assert_allclose(rotated.electric_budget_kj, [3., 4., 1., 2., 0.])
    assert idx[0] == idx[-1]


def test_band_uses_lap_maxima_not_independent_nodes():
    e = np.zeros((9, 30))
    e[:, -1] = np.arange(1., 10.)
    assert calibrated_radius(e, 2*np.ones_like(e)) == 4.5
    with pytest.raises(ValueError, match="too few"):
        calibrated_radius(e[:-1], np.ones_like(e[:-1]))


def test_hidden_channel_only_scored_on_stable_binary_intervals():
    frame = pd.DataFrame(dict(distance=[0., 10., 20., 30., 40., 50.],
                              prior_brake=[0., 0., 1., 1., 0., 0.],
                              obs_brake=[0., 0., 1., 1., np.nan, 0.], net_kn=[0., -2., -3., -1., 0., 0.]))
    prior, blind = brake_counts(frame, Car())
    assert prior["supported_m"] == blind["supported_m"] == 20.
    assert blind["tp_m"] == 10. and blind["fp_m"] == blind["fn_m"] == 0.


def test_estimate_rolls_forward_without_forcing_a_terminal_speed_or_offset():
    s = np.arange(0., 182., 2.)
    grid = pd.DataFrame(dict(distance=s, qss_ms=40., kappa=0., left=5., right=5., grade=0.,
                             deploy_ms=0., electric_budget_kj=0., prior_m=.5,
                             prior_sd_m=.5, obs_ms=40.-s/60., obs_throttle=.1, obs_brake=np.nan))
    grid.loc[grid.distance.between(50., 70.), "obs_ms"] = np.nan
    zeros, room = np.zeros_like(s), np.full_like(s, 5.)
    line = Track("test", s, s, zeros, zeros, room, room, 2.)
    states = np.zeros((6, len(s)))
    states[0] = 40.
    tr = rolling_estimate(grid, Car(), line, states, 80., 40.)
    np.testing.assert_allclose(tr.distance, s)
    assert tr.window.max() > 2
    assert tr.speed_ms.iloc[-1] < 39.
    assert tr.offset_m.iloc[-1] > .1
    assert np.max(abs(np.diff(tr.offset_m))) < .2
    assert tr.deployed_kj.sum() < 1e-4
    assert tr.margin_m.min() > 0


def test_track_check_catches_between_node_excursion():
    from parc_ferme.sim.driver_line import clearance
    s = np.arange(0., 12., 2.)
    zeros, room = np.zeros_like(s), np.full_like(s, 1.45)
    line = Track("test", s, s, zeros, zeros, room, room, 2.)
    tr = pd.DataFrame(dict(distance=[0., 10.], offset_m=0., beta_rad=0., heading_rad=[.3, -.3]))
    assert clearance(line, Car(), tr) < -.25
    assert clearance(line, Car(), tr.assign(heading_rad=0.)) == pytest.approx(.5)


def test_tyre_adjustment_ignores_current_and_future_laps():
    from parc_ferme.bench.reconstruction import tyre_factor
    n = 20
    stations = np.arange(0., 600., 5.)
    controls = np.zeros((n, 3, len(stations)))
    controls[:, 0] = (40.-np.arange(n)*.1)[:, None]
    h = History(np.ones(n), np.arange(n)*2., np.arange(n)*2.+1., np.arange(n),
                np.array(["MEDIUM"]*n), controls, np.zeros((n, len(stations))))
    factor = tyre_factor(h, 14, stations, [110., 310., 510.])
    assert 0 < factor < 1
    h.controls[14:] *= 2.
    assert tyre_factor(h, 14, stations, [110., 310., 510.]) == pytest.approx(factor)

