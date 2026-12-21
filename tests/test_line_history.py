import numpy as np
import pandas as pd
import pytest

from parc_ferme.sim.line_history import line_preference, prior_lengths, reference_windows


def test_prior_is_strictly_historical_and_shrunk():
    arcs = np.array([[50., np.nan], [60., 60.], [60., 61.], [60., 62.], [60., 59.],
                     [2., 5.], [500., 100.]])
    ids = [1, 2, 2, 2, 2, 1, 1]
    def estimate(**opts):
        return prior_lengths(arcs, ids, np.arange(7), 1, 5, **opts)
    np.testing.assert_allclose(estimate(personal=False), [60., np.nan])
    np.testing.assert_allclose(estimate(), [59.25, np.nan])
    arcs[5:] = 1000.
    np.testing.assert_allclose(estimate(), [59.25, np.nan])
    with pytest.raises(ValueError, match="earlier"):
        prior_lengths(arcs, ids, np.arange(7), 1, 0)


def test_preference_direction_support_and_limits():
    grid = pd.DataFrame(dict(distance=np.arange(0., 121., 10.), left=2., right=5.))
    def prefer(angle, arc):
        length = np.full(len(grid), 60.)
        geometry = length, np.full_like(length, angle), np.zeros_like(length)
        return line_preference(grid, geometry, np.full_like(length, arc), 2.)
    np.testing.assert_allclose(prefer(-1., 64.), 1.)
    np.testing.assert_allclose(prefer(1., 64.), -2.)
    for angle, arc in [(0., 65.), (1., np.nan), (1., 74.)]:
        np.testing.assert_allclose(prefer(angle, arc), 0.)


def test_window_uses_physical_chords_and_wraps():
    from types import SimpleNamespace

    theta = np.arange(360) * np.pi / 180
    class Circle:
        x, y = 100 * np.cos(theta), 100 * np.sin(theta)
        length = 220 * np.pi
        s = theta * 110

        def lap_distance(self, s):
            return s % self.length

        def normals(self):
            return -self.x / 100, -self.y / 100

    model = SimpleNamespace(reference=Circle(), line=Circle())
    grid = pd.DataFrame(dict(ref_m=[0., 180., Circle.length]))
    length, angle, offset = reference_windows(model, grid, span=66.)
    np.testing.assert_allclose(length, 60., atol=.005)
    np.testing.assert_allclose(angle, .6, atol=.001)
    np.testing.assert_allclose(offset, 0., atol=.005)
