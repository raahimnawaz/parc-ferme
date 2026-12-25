from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from scipy.spatial import cKDTree

from parc_ferme.core import road
from parc_ferme.core import track as T
from parc_ferme.core.car import Car, G
from parc_ferme.core.road import on_surveyed_road, survey
from parc_ferme.sim.drivetrain import Drivetrain
from parc_ferme.sim.ggv import TwoTrack
from parc_ferme.sim.lapsim import banked, simulate
from parc_ferme.sim.raceline import OffsetLapTime

CAR = Car(mu=1.6, cla_corner=2.5)
R = 60.0


def circle(turn=1.0):
    a = turn * np.linspace(0, 2 * np.pi, 400, endpoint=False)
    return T.build("circle", R * np.cos(a), R * np.sin(a), ds=2.0)


def oval(bank=None):
    a = np.linspace(0, 2 * np.pi, 1200, endpoint=False)
    t = T.build("oval", 400 * np.cos(a), 150 * np.sin(a), ds=3.0)
    return t if bank is None else replace(t, bank=np.full(len(t.s), bank))


def lap(track, **kw):
    return simulate(track, CAR, np.zeros(len(track.s), bool), **kw)


@pytest.mark.parametrize("turn", [1.0, -1.0])
@pytest.mark.parametrize("inward", [0.05, -0.03])
def test_corner_speed_matches_the_banked_turn_by_hand(turn, inward):
    t = circle(turn)
    t = replace(t, bank=np.full(len(t.s), turn * inward))
    k = np.abs(t.kappa).mean()
    q = 0.5 * CAR.rho * CAR.cla_corner / CAR.mass
    # v^2 k - g b = mu (g + q v^2 + v^2 k b)
    v = np.sqrt(G * (CAR.mu + inward) / (k - CAR.mu * (q + k * inward)))
    assert lap(t).trace.v_kph.median() / 3.6 == pytest.approx(v, rel=2e-3)


def test_a_level_survey_changes_nothing():
    flat, level = lap(oval()), lap(oval(0.0))
    np.testing.assert_allclose(level.trace.v_kph, flat.trace.v_kph, rtol=1e-12)


def test_banking_into_the_turn_is_faster_and_away_is_slower():
    assert lap(oval(0.04)).lap_time < lap(oval()).lap_time < lap(oval(-0.04)).lap_time


def test_a_drivetrain_drives_the_banked_road():
    train = Drivetrain.team("Mercedes", "2026-06-14")
    assert lap(oval(0.04), train=train).lap_time < lap(oval(), train=train).lap_time


def test_the_two_track_car_refuses_banking():
    with pytest.raises(ValueError, match="two-track"):
        lap(oval(0.04), two_track=TwoTrack())


def test_a_line_carries_the_banking_and_height_of_the_road_under_it():
    """A line that cuts one part of the lap shorter than another is not at the same share of its own length."""
    t = oval()
    f = 2 * np.pi * t.s / t.length
    t = replace(t, bank=0.03 + 0.02 * np.sin(f), z=3 * np.sin(3 * f))
    line = T.line_from_offsets(t, 2.0 + 2.0 * np.sin(f), "inside")
    under, _ = T.Registration.identity().project(t, line.x, line.y)
    np.testing.assert_allclose(line.bank, np.interp(under, t.s, t.bank, period=t.length), atol=1e-5)
    np.testing.assert_allclose(line.z, np.interp(under, t.s, t.z, period=t.length), atol=5e-3)
    flat = T.line_from_offsets(oval(), np.zeros(len(t.s)), "flat")
    assert flat.bank is None and flat.z is None


def test_a_track_with_dips_drives_them_everywhere():
    t = oval()
    hilly = replace(t, z=3.0 * np.sin(6 * np.pi * t.s / t.length))
    felt = replace(hilly, dips=True)
    assert lap(felt).lap_time == lap(hilly, hills=True).lap_time != lap(hilly).lap_time
    assert T.line_from_offsets(felt, np.zeros(len(t.s)), "line").dips


def test_the_line_search_times_the_dips_the_lap_feels():
    t = oval()
    t = replace(t, z=3.0 * np.sin(6 * np.pi * t.s / t.length))
    zones, a = np.zeros(len(t.s), bool), np.zeros(len(t.s))
    gap = {}
    for dips in (False, True):
        ref = replace(t, dips=dips)
        built = lap(T.line_from_offsets(ref, a, "line"))
        gap[dips] = OffsetLapTime(ref, CAR, zones, built.deploy_below_kph / 3.6, a)(a) - built.lap_time
    assert gap[True] == pytest.approx(gap[False], abs=2e-3)


def surveyed_centre():
    p = survey(15)
    return T.build("Barcelona", p.x_m, p.y_m, ds=2.0, smooth_m=20.0)


def test_the_white_lines_stay_put_when_the_track_moves_across_the_road():
    """The bug this replaces laid the road around whichever line was driven."""
    centre = surveyed_centre()
    a = 3.0 * np.sin(10 * np.pi * centre.s / centre.length)
    edges = []
    for line in (centre, T.line_from_offsets(centre, a, "driven")):
        road = on_surveyed_road(line, 15, ("road",))
        nx, ny = road.normals()
        edges.append(np.c_[road.x + road.width_left * nx, road.y + road.width_left * ny])
        assert (road.width_left + road.width_right).mean() == pytest.approx(survey(15).width_m.mean(), abs=0.05)
    gap = cKDTree(edges[0]).query(edges[1])[0]
    assert np.quantile(gap, 0.95) < 1.1  # the points sit 2 m apart along the edge


def test_barcelonas_survey_is_the_official_length_and_leans_into_its_corners():
    t = on_surveyed_road(surveyed_centre(), 15)
    assert t.length == pytest.approx(4657, abs=10)
    assert 27 < np.ptp(t.z) < 32 and t.dips
    tight = np.abs(t.kappa) > 1 / 120
    assert np.mean(t.bank[tight] * np.sign(t.kappa[tight]) > 0) > 0.95
    assert 0.03 < np.mean(np.abs(t.bank[tight])) < 0.05


@pytest.fixture
def roads(tmp_path, monkeypatch):
    """An empty folder in place of the data folder's surveys."""
    monkeypatch.setattr(road, "road_path", lambda key: tmp_path / f"road_{key}.csv")
    return tmp_path


def test_the_survey_refuses_other_layouts_and_unknown_parts(roads):
    t = surveyed_centre()
    with pytest.raises(ValueError, match="from the surveyed"):
        on_surveyed_road(replace(t, x=t.x + 500), 15)
    with pytest.raises(ValueError, match="no road survey"):
        survey(19)
    with pytest.raises(ValueError, match="a surveyed road has"):
        on_surveyed_road(t, 15, ("bumps",))


def test_a_survey_in_the_data_folder_offers_only_what_was_measured(roads):
    t = surveyed_centre()
    survey(15)[["x_m", "y_m", "width_m"]].to_csv(roads / "road_19.csv", index=False)
    here, there = (on_surveyed_road(t, key, ("road",)) for key in (19, 15))
    np.testing.assert_array_equal(here.width_left, there.width_left)
    with pytest.raises(ValueError, match="no dips or banking in the survey of circuit 19"):
        on_surveyed_road(t, 19)


def test_the_car_stays_on_a_road_that_lies_beside_the_feeds_line():
    """At Monza the timing feed's line runs up to 4.8 m outside the surveyed road, so the car has to leave it."""
    t, half = oval(), 1.9 / 2 + 0.3
    aside = 6.0 * np.sin(2 * np.pi * t.s / t.length)
    road = replace(t, width_left=4.0 + aside, width_right=4.0 - aside)
    lo, hi = T.offset_bounds(road, 1.9)
    np.testing.assert_allclose(lo, aside - 4.0 + half)
    np.testing.assert_allclose(hi, aside + 4.0 - half)
    for a in (T.min_curvature_offsets(road, 1.9), T.smoothest_offsets(road, 1.9)):
        line = T.line_from_offsets(road, a, "line")
        assert min(line.width_left.min(), line.width_right.min()) > half - 0.05


def test_a_road_too_narrow_for_the_car_is_driven_down_its_middle():
    t = replace(oval(), width_left=np.full(len(oval().s), 3.0), width_right=np.full(len(oval().s), -1.0))
    for bound in T.offset_bounds(t, 1.9):
        np.testing.assert_allclose(bound, 2.0)


def test_a_road_that_crosses_itself_is_surveyed_pass_by_pass(roads, eight):
    """The first pass over the crossing is on a road 13 m wide, the second on one of 9 m."""
    width = 11 + 2 * np.sin(2 * np.pi * eight.s / eight.length)
    _, x, y, w = T.resample_closed(eight.x, eight.y, 1200, width)
    pd.DataFrame({"x_m": x, "y_m": y, "width_m": w}).to_csv(roads / "road_46.csv", index=False)
    there = on_surveyed_road(eight, 46, ("road",))
    np.testing.assert_allclose(there.width_left + there.width_right, width, atol=0.02)
    np.testing.assert_allclose(there.width_left, width / 2, atol=0.05)


@pytest.mark.parametrize("slope", [0.06, 0.30])
def test_steep_banking_is_exact_for_the_tyres_and_within_one_percent_with_wings(slope):
    """Zandvoort's steepest corner is 0.30. There the wings press 4% harder than `banked` allows for."""
    radius, angle = R, np.arctan(slope)
    sin, cos = np.sin(angle), np.cos(angle)

    def speeds(mu, cla):
        lean, press = banked(1 / radius, slope)
        q = 0.5 * CAR.rho * cla / CAR.mass
        model = np.sqrt((mu * G + lean) / (1 / radius - mu * (q + press)))
        # Along the slope, m v^2 cos / R - m g sin = mu N, with N = m g cos + m v^2 sin / R + m q v^2.
        exact = np.sqrt(G * (mu * cos + sin) / ((cos - mu * sin) / radius - mu * q))
        return model, exact

    model, exact = speeds(1.2, 0.0)
    assert model == pytest.approx(exact, rel=1e-12)
    model, exact = speeds(1.2, 2.5)
    assert model == pytest.approx(exact, rel=0.01)
