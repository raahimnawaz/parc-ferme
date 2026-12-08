import numpy as np
import pytest

from parc_ferme.bench.t1_diagnosis import apex_from_crossing, error_terms, late_rate, onset_fit


def test_signed_speed_gap_equals_crossing_location_and_late_rate_terms():
    obs = np.array([125., 137.])
    sim = np.array([140., 131.])
    left = np.array([73., 67.])
    a, b = error_terms(obs, sim, left, left-5.)
    np.testing.assert_allclose(a+b, sim-obs)
    assert (a > 0.).all()
    # If the rate is shared, the crossing location alone explains the gap.
    v = apex_from_crossing(late_rate(obs, left), left-5.)
    a, b = error_terms(obs, v, left, left-5.)
    np.testing.assert_allclose(b, 0., atol=1e-12)
    np.testing.assert_allclose(a, v-obs)
    with pytest.raises(ValueError):
        late_rate(120., 0.)


def test_onset_match_keeps_unreachable_inputs_at_the_closest_limit():
    assert onset_fit(lambda u: 100*u-70) == pytest.approx(.7, abs=.002)
    assert onset_fit(lambda u: u-.1) == .45
    assert onset_fit(lambda u: u-1.3) == 1.
