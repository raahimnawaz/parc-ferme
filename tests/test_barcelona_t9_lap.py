import numpy as np
import pytest

from parc_ferme.bench.barcelona_t9_lap import t9_path
from parc_ferme.core.track import Track


def circle(radius, n=600):
    phi = 2*np.pi*np.arange(n)/n
    ds = radius*2*np.pi/n
    widths = np.full(n, 6.)
    return Track("circle", np.arange(n)*ds, radius*np.cos(phi), radius*np.sin(phi),
                 np.full(n, 1/radius), widths, widths, ds)


def test_t9_path_preserves_public_exterior_and_drives_searched_interior():
    ref, donor = circle(100.), circle(103.)
    entry, exit_m, blend = 155.25, 321.5, 45.
    path, ds, margin = t9_path(ref, donor, entry, exit_m, blend, 2.)
    outside = (ref.s <= entry) | (ref.s >= exit_m)
    for coord in ("x", "y", "kappa"):
        assert np.array_equal(getattr(path, coord)[outside], getattr(ref, coord)[outside])
    full_outside_steps = (ref.s+ref.ds <= entry) | (ref.s >= exit_m)
    np.testing.assert_array_equal(ds[full_outside_steps], ref.ds)
    core = (ref.s > entry+blend) & (ref.s+ref.ds < exit_m-blend)
    np.testing.assert_allclose(np.hypot(path.x[core], path.y[core]), 103., atol=1e-7)
    np.testing.assert_allclose(path.kappa[core], 1/103.)
    np.testing.assert_allclose(ds[core]/ref.ds, 1.03)
    assert margin > 1.
    with pytest.raises(ValueError, match="usable width"):
        t9_path(ref, circle(109.), entry, exit_m, blend, 2.)
