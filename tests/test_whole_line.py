from dataclasses import replace

import numpy as np
import pytest

from parc_ferme.bench import grip as bench
from parc_ferme.core import track as T
from parc_ferme.core.car import Car
from parc_ferme.models.driving import Driving
from parc_ferme.sim.drivetrain import Drivetrain
from parc_ferme.sim.lapsim import VMAX, simulate
from parc_ferme.sim.model import circuit_model
from parc_ferme.sim.pedal import Pedal
from parc_ferme.sim.raceline import min_time_line, station_measure
from parc_ferme.sim.whole_line import Clock, Mover, settle, whole_line

CAR = Car(fuel_kg=35.0)
AT = (np.arange(40) + 0.5) / 40
DRIVING = Driving(Drivetrain.team("McLaren", "2026-06-14"), Pedal(-0.08, 0.013, 0.2), AT,
                  0.5 + 0.4 * np.sin(6 * np.pi * AT))


def road(name, x, y, half_width=6.0):
    t = T.build(name, x, y, ds=2.0)
    wide = np.full(len(t.s), half_width)
    return replace(t, width_left=wide, width_right=wide)


def oval(bank=False, dips=False):
    """Two 47 m corners, driven downhill, and two flat-out sides in straight mode, driven uphill."""
    a = np.linspace(0, 2 * np.pi, 1600, endpoint=False)
    t = road("oval", 260 * np.cos(a), 110 * np.sin(a))
    f = 2 * np.pi * t.s / t.length
    return (replace(t, z=-5 * np.sin(2 * f), dips=dips, bank=0.10 + 0.04 * np.sin(f) if bank else None),
            np.abs(t.kappa) < 1 / 400)


def corners_of(radius, width, height, half_width):
    """A rectangle with four corners of this radius, no straight mode, and the lap fractions the corners are at."""
    track, at = bench.rounded_rectangle(width=width, height=height, radii=(radius,) * 4)
    wide = np.full(len(track.s), half_width)
    return replace(track, width_left=wide, width_right=wide), np.zeros(len(track.s), bool), list(at.values())


def clock_on(ref, zones, driving, v_star):
    start = T.smoothest_offsets(ref, 1.9)
    return Clock(ref, CAR, zones, T.offset_bounds(ref, 1.9), v_star, start, driving), start


@pytest.fixture(scope="module")
def loop():
    """Sliding the control points of `min_time_line` along this road moves its corners by up to 8 km/h."""
    return corners_of(90.0, 300.0, 200.0, 7.0)


@pytest.mark.parametrize("bank, dips", [(False, False), (True, True)])
@pytest.mark.parametrize("driving, v_star", [(None, 60.0), (DRIVING, VMAX)])
def test_the_solver_drives_the_lap_models_car(driving, v_star, bank, dips):
    """Held to the line it is given, it gets the lap model's own lap: the same grip, brakes, power and pedal."""
    clock, start = clock_on(*oval(bank, dips), driving, v_star)
    lap = clock(start)
    same, said, solved = Mover(clock).move(lap, 1e-5)
    assert solved and np.abs(same - lap.a).max() < 1e-4
    assert said == pytest.approx(lap.total, abs=3e-3)


def test_the_solver_knows_what_a_bend_costs_a_car_on_the_power():
    """Flat out through fast esses, the lap it promises for the line it moves to is the one the lap model drives."""
    a = np.linspace(0, 2 * np.pi, 4000, endpoint=False)
    r = 420 + 14 * np.cos(9 * a)
    ref = road("esses", 1.3 * r * np.cos(a), r * np.sin(a))
    clock, start = clock_on(ref, np.zeros(len(ref.s), bool), DRIVING, VMAX)
    mover, lap = Mover(clock), clock(start)
    for _ in range(2):
        to, said, solved = mover.move(lap, 100.0)
        lap = clock(to)
    assert solved and lap.total == pytest.approx(said, abs=5e-3)


def test_each_stretch_takes_only_what_gains_it_time():
    """Offered a better line in one half of the lap and a weave in the other, it moves to the first, leaves the second
    where it was, and lets it move less next time."""
    ref, zones, _ = corners_of(40.0, 400.0, 240.0, 6.0)
    clock, start = clock_on(ref, zones, None, 60.0)
    lap, n = clock(start), len(ref.s)
    better = Mover(clock).move(lap, 100.0)[0]
    offered = np.where(np.arange(n) < n / 2, better, lap.a + 0.3 * np.sin(2 * np.pi * ref.s / 40))
    new, leash = settle(clock, lap, offered, np.full(n, 0.5))
    first, second = slice(n // 8, 3 * n // 8), slice(5 * n // 8, 7 * n // 8)
    moved = np.abs(new.a - lap.a)
    assert new.total < lap.total - 0.03
    assert moved[first].max() > 0.5 and moved[second].max() < 0.01
    assert leash[second].max() < leash[first].min()


@pytest.mark.parametrize("driving", [None, DRIVING])
def test_the_line_doesnt_depend_on_where_the_search_starts(loop, driving):
    """Control points slid by half their spacing, or a start up to half a metre off, change the lap by less than
    0.01 s and no corner's lowest speed by 1 km/h."""
    ref, zones, corners = loop
    measure = station_measure(ref, CAR, zones, corners, driving)
    f = 2 * np.pi * ref.s / ref.length
    off = 0.25 * (np.sin(9 * f) + np.cos(23 * f))
    lines = [whole_line(ref, CAR, zones, 1.9, driving=driving, **choice)
             for choice in ({}, dict(slide_m=2.0), dict(start=T.smoothest_offsets(ref, 1.9) + off))]
    laps, speeds = zip(*(measure(line.offsets) for line in lines), strict=True)
    assert np.ptp(laps) < 0.01
    assert 3.6 * np.ptp(speeds, axis=0).max() < 1


def test_it_beats_the_search_that_moves_one_point_at_a_time(loop):
    ref, zones, corners = loop
    lo, hi = T.offset_bounds(ref, 1.9)
    whole, one = (search(ref, CAR, zones, 1.9, corners=corners) for search in (whole_line, min_time_line))
    assert whole.lap_time_s < one.lap_time_s
    assert np.all(whole.offsets >= lo - 1e-9) and np.all(whole.offsets <= hi + 1e-9)


def test_it_hides_no_ripples_from_the_lap_model():
    """The lap model smooths a line's curvature, so a line can ripple for free. On the path as drawn it is still
    quicker than the other search's, whose control points are too far apart to ripple."""
    ref, zones, _ = corners_of(15.0, 400.0, 240.0, 6.0)
    whole, one = (search(ref, CAR, zones, 1.9).line for search in (whole_line, min_time_line))
    drawn = [simulate(replace(line, kappa=T.curvature(line.x, line.y)), CAR, np.zeros(len(line.s), bool)).lap_time
             for line in (whole, one)]
    assert drawn[0] < drawn[1]


def test_it_searches_a_banked_road_with_dips_for_a_car_driven_as_measured():
    ref, zones = oval(bank=True, dips=True)
    lo, hi = T.offset_bounds(ref, 1.9)
    found = whole_line(ref, CAR, zones, 1.9, driving=DRIVING)
    assert found.lap_time_s < found.start_lap_time_s - 0.05
    assert np.all(found.offsets >= lo - 1e-9) and np.all(found.offsets <= hi + 1e-9)


@pytest.mark.parametrize("option", ["settled", "evened"])
def test_the_pattern_searchs_starts_arent_for_this_one(option):
    with pytest.raises(ValueError, match="only the pattern search"):
        circuit_model(None, CAR, method="whole", **{option: True})
