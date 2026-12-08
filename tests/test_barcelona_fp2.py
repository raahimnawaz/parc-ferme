import numpy as np

from parc_ferme.bench.barcelona_fp2 import gate_crossings, pedal_intervals


def test_pedal_replay_leaves_transition_and_unsupported_intervals_free():
    t = np.array([0., .2, .4, .6, 1.6, 1.8, 2.])
    d = np.array([0., 10., 20., 30., 40., 50., 60.])
    pedal = np.array([0, 0, 100, 100, 100, 0, 0])
    replay = pedal_intervals(d, t, t, pedal, d, 55.)
    np.testing.assert_equal(replay, [0., np.nan, 100., np.nan, np.nan, np.nan])
    # An unsupported brake sample also leaves the inferred wheel force unconstrained.
    pedal[2] = 104
    assert np.isnan(pedal_intervals(d, t, t, pedal, d, 60.)[2])


def test_gate_crossing_rejects_clock_gaps_and_implausible_position_jumps():
    t = np.array([0., .2, .4, .6, 1.6, 1.8, 2.])
    d = np.array([0., 15., 0., 80., 0., 6., 15.])
    np.testing.assert_allclose(gate_crossings(t, d, 10.), [2/15, 1.8+.2*4/9])
