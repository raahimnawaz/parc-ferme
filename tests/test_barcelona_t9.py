import numpy as np
import pytest

from parc_ferme.bench.barcelona_t9 import replay
from parc_ferme.core.car import Car
from parc_ferme.core.track import Track


def test_replay_uses_supplied_curvature_and_times_only_the_scoring_window():
    # Straight coordinates give a known distance map. The transplanted bend is the only
    # changed input and the long run-out must not contribute to the gate time.
    s = np.arange(0., 400., 2.)
    zeros, widths = np.zeros_like(s), np.full_like(s, 6.)
    line = Track("test", s, s, zeros, zeros, widths, widths, 2.)
    nodes = s[(s >= 20) & (s <= 320)]
    inputs, exit_m, point = np.array([168., 168., 171.]), 240., 180.
    zones = np.zeros_like(nodes, dtype=bool)
    bend = np.where((nodes >= 160) & (nodes <= 200), 1/65., 0.)
    pred, trace = replay(line, line, nodes, inputs, bend, Car(), 60., zones, exit_m, point)
    straight, _ = replay(line, line, nodes, inputs, bend*0, Car(), 60., zones, exit_m, point)
    assert trace[0] == pytest.approx(inputs.mean())
    assert pred.entry_kph.tolist() == [168., 171.]
    assert np.allclose(pred.length_m, 220.)
    assert (pred.predicted_min_kph < straight.predicted_min_kph).all()
    assert (pred.predicted_s > straight.predicted_s).all()
    for v0, saved in zip(pred.entry_kph, pred.predicted_s, strict=True):
        _, v = replay(line, line, nodes, [v0], bend, Car(), 60., zones, exit_m, point)
        used = nodes[1:] <= exit_m
        assert saved == pytest.approx(np.sum(7.2*np.diff(nodes)[used]/(v[:-1]+v[1:])[used]))
