import numpy as np
import pytest

from parc_ferme.aero.lattice import loads, ring_velocity, solve, span_effect, stations
from parc_ferme.aero.section import Section, naca4
from parc_ferme.aero.wing import Endplate, Wing

X = np.linspace(0.0, 1.0, 40)
FLAT = Section(np.column_stack([X, 0 * X]), np.column_stack([X, 0 * X]))


def plate(span, alpha=2.0, height=50.0, **kw):
    return Wing(FLAT, 1.0, span, alpha, height, **kw)


def test_a_square_ring_induces_the_textbook_velocity_at_its_centre():
    ring = np.array([[[1.0, 1, 0], [-1, 1, 0], [-1, -1, 0], [1, -1, 0]]])
    v = ring_velocity(np.zeros((1, 3)), ring)[0, 0]
    np.testing.assert_allclose(v, [0, 0, np.sqrt(2) / np.pi], atol=1e-12)


def test_endless_flat_plate_lifts_two_pi():
    assert loads(plate(400.0), ground=False).mid_cl == pytest.approx(2 * np.pi * np.radians(2), rel=0.01)


def test_square_flat_plate_matches_the_exact_lifting_surface_slope():
    r = loads(plate(1.0), ground=False)
    assert r.cl / np.radians(2) == pytest.approx(1.460227, rel=0.01)  # Tuck 1993


@pytest.mark.parametrize("ar", [4.0, 6.0, 10.0])
def test_induced_drag_is_that_of_the_span(ar):
    r = loads(plate(ar), ground=False)
    assert 0.95 < r.cl**2 / (np.pi * ar * r.cdi) < 1.01  # a rectangular wing is a little worse than elliptic


def test_the_ground_mirror_stops_flow_through_the_ground():
    rings = np.random.default_rng(0).normal(size=(5, 4, 3)) + [0, 0, 3]
    ground = np.random.default_rng(1).normal(size=(8, 3)) * [1, 1, 0]
    v = ring_velocity(ground, rings)
    both = v + v * [1, 1, -1]  # points on the ground are their own mirror images
    np.testing.assert_allclose(both[..., 2], 0, atol=1e-15)


def test_the_ground_adds_downforce_and_fades_with_height():
    w = [loads(plate(5.0, height=h)).cl for h in (0.3, 0.6, 1.2, 40.0)]
    assert w[0] > w[1] > w[2] > w[3]
    assert w[3] == pytest.approx(loads(plate(5.0, height=40.0), ground=False).cl, rel=2e-3)


def test_endplates_recover_part_of_the_span_effect_and_sides_balance():
    plates = Endplate(1.2, 0.5, 0.02, -0.1, 0.05)
    bare, fenced = plate(5.0, height=0.5), plate(5.0, height=0.5, endplate=plates)
    assert span_effect(bare) < span_effect(fenced) < 1.0
    r = loads(fenced)
    np.testing.assert_allclose(r.section_cl, r.section_cl[::-1], rtol=1e-6)


def test_refining_the_lattice_barely_moves_the_answer():
    w = Wing(naca4("4412"), 1.0, 5.0, 3.0, 0.3)
    coarse, fine = loads(w, chordwise=6, spanwise=16).cl, loads(w, chordwise=14, spanwise=40).cl
    assert coarse == pytest.approx(fine, rel=0.015)


def test_a_tilted_plane_given_as_a_bare_sheet_matches_the_wing():
    x, y = stations(10, 30)
    xx, yy = np.meshgrid(x, 4 * (y - 0.5), indexing="ij")
    tilted = np.stack([xx, yy, 5 + np.tan(np.radians(2)) * xx], axis=-1)
    assert solve([tilted], 4.0, ground=False).cl == pytest.approx(loads(plate(4.0), ground=False).cl, rel=2e-3)
