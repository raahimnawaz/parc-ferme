import numpy as np
import pytest

from parc_ferme.aero.section import Section, from_table, naca4
from parc_ferme.aero.surface import Surface, box, join, loft, read_stl
from parc_ferme.aero.wing import Endplate, Wing

PLATE = Endplate(length=0.25, height=0.1, thickness=0.004, x=-0.01, drop=0.005)


def wing(**kw):
    return Wing(**dict(section=naca4("4412"), chord=0.2, span=1.0, incidence_deg=4.0, ride_height=0.05) | kw)


def test_naca_thickness_and_camber():
    s = naca4("4412", 400)
    assert s.thickness()[0] == pytest.approx(0.12, abs=3e-4)
    assert s.te_gap == pytest.approx(0.0025, abs=1e-4)
    assert naca4("0012", blunt=False).te_gap == pytest.approx(0.0, abs=1e-12)


def test_opening_the_trailing_edge_leaves_the_mean_line_alone():
    s = naca4("0012", 200, blunt=False)
    opened = s.open_te(0.007)
    assert opened.te_gap == pytest.approx(0.007)
    np.testing.assert_allclose(opened.upper + opened.lower, s.upper + s.lower, atol=1e-12)


def test_resampling_a_rounded_table_stays_within_its_rounding():
    exact = naca4("4412", 45)
    table = Section(np.round(exact.upper, 4), np.round(exact.lower, 4))
    fine, smooth = naca4("4412", 2000), table.resample(160, 0.5e-4)
    for side in ("upper", "lower"):
        got, true = getattr(smooth, side), getattr(fine, side)
        order = np.argsort(true[:, 0])
        inside = (got[:, 0] > 0.02) & (got[:, 0] < 0.98)
        miss = got[inside, 1] - np.interp(got[inside, 0], *true[order].T)
        assert np.abs(miss).max() < 1.5e-4


def test_a_tunnel_table_comes_back_upright_at_zero_incidence(tmp_path):
    s, a = naca4("4412", 60), np.radians(3.45)
    turn = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    suction, pressure = (0.2234 * (p * [1, -1]) @ turn.T for p in (s.upper, s.lower))
    rows = "\n".join(",".join(f"{v:.9f}" for v in r) for r in np.hstack([suction, pressure]))
    path = tmp_path / "t.csv"
    path.write_text("# a comment\nxs,ys,xp,yp\n" + rows)
    back = from_table(path)
    np.testing.assert_allclose(back.upper, s.upper, atol=1e-7)
    np.testing.assert_allclose(back.lower, s.lower, atol=1e-7)


def test_box_and_loft_close_and_enclose_the_right_volume():
    b = box((0, 0, 0), (1, 2, 3))
    assert b.check()["closed"] and b.volume == pytest.approx(6) and b.area == pytest.approx(22)
    for n in (40, 41):
        th = np.linspace(0, 2 * np.pi, n, endpoint=False)
        tube = loft(np.column_stack([np.cos(th), np.sin(th)]), np.linspace(0, 3, 5))
        assert tube.check()["closed"]
        assert tube.volume == pytest.approx(3 * n / 2 * np.sin(2 * np.pi / n))


def test_wing_parts_close_and_sit_at_the_ride_height():
    w = wing(endplate=PLATE)
    parts = w.parts()
    for s in parts.values():
        c = s.check()
        assert c["closed"] and c["volume_m3"] > 0
    assert parts["wing"].bounds[0, 2] == pytest.approx(0.05)
    assert parts["endplates"].bounds[0, 2] == pytest.approx(0.045)
    np.testing.assert_allclose(parts["endplates"].bounds[:, 1], [-0.504, 0.504])


def test_positive_incidence_lifts_the_trailing_edge_of_the_inverted_wing():
    o = wing().outline()
    te = (o[0] + o[-1]) / 2
    nose = o[len(o) // 2]
    assert np.degrees(np.arctan2(te[1] - nose[1], te[0] - nose[0])) == pytest.approx(4.0, abs=0.01)
    assert o[: len(o) // 2, 1].min() < o[len(o) // 2:, 1].min()  # suction side faces the ground


def test_ride_height_can_be_set_at_another_incidence():
    low = wing(incidence_deg=3.45, height_incidence_deg=2.45).outline()
    assert low[:, 1].min() != pytest.approx(0.05, abs=1e-5)
    assert low[:, 1].min() == pytest.approx(0.05, abs=1e-3)


def test_endplates_in_the_ground_are_refused():
    with pytest.raises(ValueError, match="into the ground"):
        wing(ride_height=0.004, endplate=PLATE).parts()


@pytest.mark.parametrize("text", [False, True])
def test_stl_round_trip(tmp_path, text):
    s, path = wing().parts()["wing"], tmp_path / "w.stl"
    if text:
        facets = "".join("facet normal 0 0 0\nouter loop\n" + "".join(
            "vertex " + " ".join(f"{x:.9e}" for x in v) + "\n" for v in t) + "endloop\nendfacet\n" for t in s.triangles)
        path.write_text(f"solid w\n{facets}endsolid w\n")
    else:
        s.write(path)
    back = read_stl(path)
    assert back.check()["closed"] and len(back.faces) == len(s.faces)
    assert back.volume == pytest.approx(s.volume, rel=1e-5)


def test_reading_repairs_winding_and_finds_holes(tmp_path):
    b = box((0, 0, 0), (1, 1, 1))
    rng = np.random.default_rng(1)
    mixed = np.where(rng.random(len(b.faces))[:, None] < 0.5, b.faces[:, ::-1], b.faces)
    scrambled = Surface(b.vertices, mixed)
    assert scrambled.check()["flipped_edges"] > 0
    fixed = scrambled.oriented()
    assert fixed.check()["closed"] and fixed.volume == pytest.approx(1)
    inside_out = join(b, box((2, 0, 0), (3, 1, 1)))
    inside_out = Surface(inside_out.vertices, inside_out.faces[:, ::-1]).oriented()
    assert inside_out.volume == pytest.approx(2) and inside_out.check()["pieces"] == 2
    holed = Surface(b.vertices, b.faces[1:]).check()
    assert not holed["closed"] and holed["open_edges"] == 3


def test_a_file_that_is_not_stl_is_refused(tmp_path):
    path = tmp_path / "x.stl"
    path.write_text("not a mesh")
    with pytest.raises(ValueError, match="not an STL"):
        read_stl(path)
