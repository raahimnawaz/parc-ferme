from dataclasses import replace

import numpy as np
import pytest

from parc_ferme.bench import grip as bench
from parc_ferme.core import track as T
from parc_ferme.core.car import Car
from parc_ferme.models.grip import FUEL_AVG_KG, sim_corner_minima
from parc_ferme.sim.lapsim import deploy_threshold, simulate
from parc_ferme.sim.model import circuit_model
from parc_ferme.sim.raceline import (
    OffsetLapTime,
    best_pieces,
    mask_runs,
    min_time_line,
    pattern_search,
    periodic_basis,
    station_measure,
    straighten_zones,
)


def short_stadium(straight=300.0, radius=40.0, width=6.0):
    a = np.linspace(-np.pi / 2, np.pi / 2, 120)
    right = np.c_[straight / 2 + radius * np.cos(a), radius * np.sin(a)]
    left = np.c_[-straight / 2 - radius * np.cos(a), -radius * np.sin(a)]
    top = np.c_[np.linspace(straight / 2, -straight / 2, 150), np.full(150, radius)]
    bottom = np.c_[np.linspace(-straight / 2, straight / 2, 150), np.full(150, -radius)]
    p = np.r_[right, top[1:-1], left, bottom[1:-1]]
    n = len(p)
    return T.build("short stadium", p[:, 0], p[:, 1], np.full(n, width), np.full(n, width), ds=2.0)


def test_basis_is_a_partition_of_unity():
    b = periodic_basis(400, 10)
    assert np.allclose(b.sum(1), 1.0)


def test_pattern_search_handles_kinks():
    p, f, _ = pattern_search(lambda q: abs(q[0] - 1.3) + abs(q[1] + 2.2), np.zeros(2))
    assert f < 0.15 and abs(p[0] - 1.3) < 0.15 and abs(p[1] + 2.2) < 0.15


def test_the_smoothest_way_round_a_circle_is_the_widest_one():
    """Squared curvature summed round a circle is 2 pi / R. One solve from the middle moves to the inside instead."""
    a = np.linspace(0, 2 * np.pi, 400, endpoint=False)
    ring = T.build("ring", 50 * np.cos(a), 50 * np.sin(a), np.full(400, 6.0), np.full(400, 6.0))
    lo, _ = T.offset_bounds(ring, 1.9)
    assert T.min_curvature_offsets(ring, 1.9).min() > 1
    np.testing.assert_allclose(T.smoothest_offsets(ring, 1.9), lo, atol=1e-3)
    bend, _ = T.bends(ring, lo)
    assert bend @ bend == pytest.approx(2 * np.pi / (50 + 6 - 1.9 / 2 - 0.3), rel=1e-3)


def test_the_smoothest_line_opens_a_hairpin_whichever_line_describes_the_road():
    """A 14 m road round 10 m hairpins, described by its middle and by a line that is already half way to the answer."""
    def edges(line):
        """The widths from `line` to the same two edges, 3 m and 17 m from the stadium's spine."""
        across, (nx, ny), widths = np.arange(0.0, 20.0, 0.01), line.normals(), []
        for side in (across, -across):  # the inside is to the left
            x, y = line.x[:, None] + nx[:, None] * side, line.y[:, None] + ny[:, None] * side
            out = np.hypot(np.maximum(np.abs(x) - 150.0, 0.0), y)
            widths.append(across[np.argmax((out <= 3.0) | (out >= 17.0), axis=1)])
        return replace(line, width_left=widths[0], width_right=widths[1])

    middle = short_stadium(radius=10.0, width=7.0)
    half_way = edges(T.line_from_offsets(middle, T.smoothest_offsets(middle, 1.9) / 2, "half way"))
    apex, bent = {}, {}
    for offsets in (T.min_curvature_offsets, T.smoothest_offsets):
        a = [offsets(road, 1.9) for road in (middle, half_way)]
        apex[offsets] = [1 / np.abs(T.line_from_offsets(r, q, "line").kappa).max() for r, q in
                         zip((middle, half_way), a, strict=True)]
        bent[offsets] = [np.sum(T.bends(r, q)[0] ** 2) for r, q in zip((middle, half_way), a, strict=True)]
    assert apex[T.min_curvature_offsets][0] < 8
    assert apex[T.smoothest_offsets] == pytest.approx([13.0, 13.0], rel=0.02)
    assert bent[T.smoothest_offsets][1] == pytest.approx(bent[T.smoothest_offsets][0], rel=2e-3)
    assert min(bent[T.min_curvature_offsets]) > 1.01 * bent[T.smoothest_offsets][0]


@pytest.mark.parametrize("power", [2, 8])
def test_curvature_and_its_derivative_are_right_for_every_power(power):
    a = np.linspace(0, 2 * np.pi, 400, endpoint=False)
    ring = T.build("ring", 50 * np.cos(a), 50 * np.sin(a))
    bend, _ = T.bends(ring, np.zeros(len(ring.s)), power)
    assert np.sum(np.abs(bend) ** power) == pytest.approx(2 * np.pi * 50.0 ** (1 - power), rel=1e-3)
    road, h = short_stadium(radius=60.0, width=7.0), 1e-6
    at, way = 2 * np.sin(np.arange(len(road.s)) / 9), np.random.default_rng(0).normal(size=len(road.s))
    ahead, behind = (T.bends(road, at + d * way, power)[0] for d in (h, -h))
    change = T.bends(road, at, power)[1] @ way
    np.testing.assert_allclose((ahead - behind) / (2 * h), change, atol=1e-6 * np.abs(change).max())


@pytest.mark.parametrize("radius", [10.0, 60.0])
def test_the_evenest_line_takes_a_long_corner_on_one_wide_radius(radius):
    road, tightest = short_stadium(radius=radius, width=7.0), {}
    lo, hi = T.offset_bounds(road, 1.9)
    for offsets in (T.smoothest_offsets, T.evenest_offsets):
        a = offsets(road, 1.9)
        assert np.all(a >= lo) and np.all(a <= hi)
        tightest[offsets] = 1 / np.abs(T.line_from_offsets(road, a, "line").kappa).max()
    assert 1.1 * tightest[T.smoothest_offsets] < tightest[T.evenest_offsets] < radius - lo.min()


def test_two_lines_are_joined_where_each_is_the_better_one():
    ref = short_stadium()
    left, best = np.ones(len(ref.s)), np.where(ref.s < ref.length / 2, 1.0, -1.0)

    def cost(a):
        return np.mean((a - best) ** 2)

    for pair in ((left, -left), (-left, left)):
        assert cost(best_pieces(cost, ref, *pair)[0]) < 0.25 * min(cost(left), cost(-left))
    assert np.array_equal(best_pieces(cost, ref, 3 * left, left)[0], left)


def test_a_second_start_frees_a_search_that_is_stuck():
    ref, car = short_stadium(radius=90.0, width=7.0), Car()
    zones, (lo, hi) = np.zeros(len(ref.s), bool), T.offset_bounds(ref, 1.9)
    one, two = (min_time_line(ref, car, zones, 1.9, spacings_m=(40.0,), evened=e) for e in (False, True))
    assert two.lap_time_s < one.lap_time_s - 0.1 and two.evaluations > 2 * one.evaluations
    assert np.all(two.offsets >= lo - 1e-9) and np.all(two.offsets <= hi + 1e-9)
    assert np.array_equal(two.min_curvature.x, one.min_curvature.x)
    with pytest.raises(ValueError, match="only the pattern search"):
        circuit_model(None, Car(), method="global", evened=True)


def test_the_search_starts_from_the_settled_line_only_when_asked():
    ref, car = short_stadium(radius=10.0, width=7.0), Car()
    zones = np.zeros(len(ref.s), bool)
    once, settled = (min_time_line(ref, car, zones, 1.9, spacings_m=(40.0,), settled=s) for s in (False, True))
    for found, offsets in ((once, T.min_curvature_offsets), (settled, T.smoothest_offsets)):
        assert np.array_equal(found.min_curvature.x, T.line_from_offsets(ref, offsets(ref, 1.9), "start").x)
    with pytest.raises(ValueError, match="start to settle"):
        circuit_model(None, None, settled=True)


def test_a_line_that_runs_back_over_itself_is_unfolded():
    road = short_stadium()
    assert T.unfolded(road) is road
    x, i = road.x.copy(), 130
    ahead = np.sign(x[i + 5] - x[i - 5])
    x[i + 1:i + 3] = x[i] - ahead * np.array([1.9, 0.9])  # two points 2 m back, on a straight
    folded = replace(road, x=x, z=np.linspace(0, 1, len(x)))
    fixed = T.unfolded(folded)
    steps = np.diff(fixed.x[i - 20:i + 20]) * ahead
    assert steps.min() > 1.5 and np.abs(fixed.kappa[i - 20:i + 20]).max() < 1e-3
    assert fixed.length == pytest.approx(road.length, rel=1e-3) and len(fixed.z) == len(fixed.x)


def test_offset_objective_matches_the_built_line():
    ref, car = short_stadium(), Car()
    zones = np.zeros(len(ref.s), bool)
    a = T.min_curvature_offsets(ref, 1.9)
    line = T.line_from_offsets(ref, a, "line")
    v_star = deploy_threshold(line, car, np.zeros(len(line.s), bool))
    objective = OffsetLapTime(ref, car, zones, v_star, start=a)
    assert objective(a) == pytest.approx(simulate(line, car, np.zeros(len(line.s), bool), v_star).lap_time, rel=3e-3)


def test_offset_objective_drives_exactly_the_built_line_at_its_start():
    """At the offsets it starts from, the search's objective drives the line `line_from_offsets` builds: the same
    step and curvature at the same points. Elsewhere it keeps the start's point counts, so it varies continuously."""
    ref, car = short_stadium(), Car()
    a = T.min_curvature_offsets(ref, 1.9)
    line = T.line_from_offsets(ref, a, "line")
    _, ds, kappa = OffsetLapTime(ref, car, np.zeros(len(ref.s), bool), 80.0, start=a).speeds(a)
    assert np.array_equal(ds, np.full(len(line.s), line.ds)) and np.array_equal(kappa, line.kappa)


def test_min_time_line_is_no_slower_and_stays_on_track(monkeypatch):
    ref, car = short_stadium(), Car()
    zones = np.zeros(len(ref.s), bool)
    solve_count = 0
    speeds = OffsetLapTime.speeds

    def counted_speeds(self, offsets):
        nonlocal solve_count
        solve_count += 1
        return speeds(self, offsets)

    monkeypatch.setattr(OffsetLapTime, "speeds", counted_speeds)
    r = min_time_line(ref, car, zones, 1.9, spacings_m=(40.0, 20.0))
    assert solve_count <= r.evaluations + 2  # Allow one solve each for the starting and final lines.
    lo, hi = T.offset_bounds(ref, 1.9)
    assert r.lap_time_s <= r.start_lap_time_s + 1e-6
    assert np.all(r.offsets >= lo - 1e-9) and np.all(r.offsets <= hi + 1e-9)


def wavy_top_straight(ref, half_zone=140.0, amplitude=1.5, wavelength=100.0):
    """A straight-mode zone on the stadium's top straight, and offsets that weave across its middle only."""
    zone = (ref.y > 0) & (np.abs(ref.x) <= half_zone)
    weave = (ref.y > 0) & (np.abs(ref.x) <= wavelength)
    return np.where(weave, amplitude * np.sin(2 * np.pi * ref.x / wavelength), 0.0), zone


def test_mask_runs_join_a_run_across_the_start():
    runs = mask_runs(np.array([1, 1, 0, 0, 1, 1, 0, 1], bool))
    assert [r.tolist() for r in runs] == [[4, 5], [7, 0, 1]]


def test_least_curvature_fill_moves_only_the_free_points():
    ref = short_stadium()
    a, free = wavy_top_straight(ref)
    filled = T.min_curvature_offsets(ref, 1.9, start=a, free=free)
    lo, hi = T.offset_bounds(ref, 1.9)
    assert np.array_equal(filled[~free], a[~free])
    assert np.all(filled >= lo - 1e-9) and np.all(filled <= hi + 1e-9)
    weave = T.line_from_offsets(ref, a, "weave")
    straight = T.line_from_offsets(ref, filled, "straight")
    middle = (straight.y > 39) & (np.abs(straight.x) < 120)
    assert np.abs(weave.kappa).max() > 4e-3 and np.abs(straight.kappa[middle]).max() < 2e-4


def test_straightening_a_zone_keeps_lap_time_and_removes_the_weave():
    ref, car = short_stadium(), Car()
    a, zones = wavy_top_straight(ref)
    measure = station_measure(ref, car, zones, [])
    straightened, solves = straighten_zones(measure, ref, a, zones, 1.9)
    assert solves >= 2 and measure(straightened)[0] <= measure(a)[0] + 1e-4
    out = T.line_from_offsets(ref, straightened, "straightened")
    assert np.abs(out.kappa[(out.y > 39) & (np.abs(out.x) < 120)]).max() < 2e-4
    assert np.array_equal(straightened[~zones], a[~zones])


def test_straightening_gives_up_the_ends_of_a_zone_where_lap_time_depends_on_them():
    ref = short_stadium()
    a, zones = wavy_top_straight(ref)
    run = np.flatnonzero(zones)
    ends = np.r_[run[:10], run[-10:]]  # the first and last 20 m of the zone

    def measure(b):
        return 80.0 + float(np.any(b[ends] != a[ends])), np.array([])

    straightened, _ = straighten_zones(measure, ref, a, zones, 1.9)
    assert np.array_equal(straightened[ends], a[ends])
    assert np.abs(straightened[run]).max() < .1 * np.abs(a).max()


def test_station_measure_reads_the_built_lines_lap_and_corner_minima():
    """The finished line's points lie elsewhere on the road, but it drives the same lap. Corners are placed from the
    timing line, here 400 m past the first station."""
    ref, corners = bench.rounded_rectangle(width=600.0, height=240.0, radii=(15.0, 50.0, 30.0, 70.0))
    ref, corners = replace(ref, start_s=400.0), {n: (f - 400.0 / ref.length) % 1.0 for n, f in corners.items()}
    car, a = Car(), T.min_curvature_offsets(ref, 1.9)
    line = T.line_from_offsets(ref, a, "line")
    no_zones = np.zeros(len(line.s), bool)
    lap_time, speeds = station_measure(ref, car, np.zeros(len(ref.s), bool), list(corners.values()))(a)
    assert lap_time == pytest.approx(simulate(line, car, no_zones).lap_time, rel=1e-3)
    assert np.allclose(speeds, sim_corner_minima(line, car, no_zones, corners).to_numpy(), rtol=0.01)


def test_straightening_may_not_move_a_corner_minimum():
    ref = short_stadium()
    a, zones = wavy_top_straight(ref)
    run = np.flatnonzero(zones)
    ends = np.r_[run[:10], run[-10:]]

    def measure(b):  # a corner whose lowest speed depends on the first and last 20 m of the zone
        return 80.0, np.array([30.0 + float(np.abs(b[ends] - a[ends]).sum())])

    straightened, _ = straighten_zones(measure, ref, a, zones, 1.9)
    assert np.array_equal(straightened[ends], a[ends])
    assert np.abs(straightened[run]).max() < .1 * np.abs(a).max()


def weaving_top_straight():
    """A track of four corners with their lap fractions, a line along its middle that weaves up to 1 m either side of
    it down the top straight, and that straight's points."""
    track, corners = bench.rounded_rectangle(width=600.0, height=240.0, radii=(15.0, 50.0, 30.0, 70.0))
    straight = (track.y > track.y.max() - 1) & (np.abs(track.x) < 210)
    u = np.linspace(0, 1, straight.sum())
    a = np.zeros(len(track.s))
    a[straight] = np.sin(6 * np.pi * u) * np.sin(np.pi * u)
    return track, corners, a, straight


def test_a_weave_goes_even_though_the_straight_gets_shorter():
    """Without its weave a straight is a few centimetres shorter, so a line rebuilt on even points has every later
    point elsewhere on the road, and reads another lowest speed in corners that have not changed."""
    track, corners, a, zone = weaving_top_straight()
    car = Car(fuel_kg=FUEL_AVG_KG, mu=1.43, cla_corner=8.44)
    measure = station_measure(track, car, zone, list(corners.values()))
    straightened, solves = straighten_zones(measure, track, a, zone, 1.9)
    assert solves == 2  # the whole zone at the first try
    assert np.array_equal(straightened, T.min_curvature_offsets(track, 1.9, start=a, free=zone))


def test_a_straight_that_slows_its_corner_is_still_refused():
    """A zone that opens at Turn 2's apex: the least-curvature path from there turns harder at first, which slows the
    corner though the lap gains. The corner keeps its searched line, and the straight after it still loses its weave."""
    track, corners, a, straight = weaving_top_straight()
    zone = (track.s >= corners[2] * track.length) & (track.s <= track.s[straight].max())
    car = Car(fuel_kg=FUEL_AVG_KG, mu=1.43, cla_corner=8.44)
    measure = station_measure(track, car, zone, list(corners.values()))
    lap_time, speeds = measure(a)
    whole_lap_time, whole = measure(T.min_curvature_offsets(track, 1.9, start=a, free=zone))
    assert whole_lap_time < lap_time and whole[1] < speeds[1] - 5 / 3.6

    straightened, _ = straighten_zones(measure, track, a, zone, 1.9)
    turning = zone & (track.x > 250)  # the arc ends at x = 250 m
    assert np.array_equal(straightened[turning], a[turning])
    middle = straight & (np.abs(track.x) < 150)
    bend, weave = (np.abs(np.diff(b[middle], 2)).max() for b in (straightened, a))
    assert bend < 0.1 * weave


def test_line_search_moves_continuously_with_the_car():
    """Lap time moves continuously with the car (deployment ends where the speed crosses v*, and v* is placed
    exactly), so the search makes the same moves for a car changed by up to 1e-4."""
    track, _ = bench.rounded_rectangle(width=400.0, height=240.0, radii=(15.0, 50.0, 30.0, 70.0))
    no_zones = np.zeros(len(track.s), bool)
    car = Car(fuel_kg=FUEL_AVG_KG, mu=1.43, cla_corner=8.44)
    base = min_time_line(track, car, no_zones, 1.9)
    for field in ("mu", "cla_corner"):
        for d in (1e-6, 1e-5, 1e-4):
            moved = min_time_line(track, replace(car, **{field: getattr(car, field) * (1 + d)}), no_zones, 1.9)
            assert np.abs(moved.offsets - base.offsets).max() < 0.01


def test_a_seed_draws_where_the_line_search_stops():
    """The search stops short of the fastest line at a point set by the order it tries the controls in. A seed draws
    that order: the same seed gives the same line, another seed another line of about the same lap time."""
    track, _ = bench.rounded_rectangle(width=400.0, height=240.0, radii=(15.0, 50.0, 30.0, 70.0))
    no_zones = np.zeros(len(track.s), bool)
    car = Car(fuel_kg=FUEL_AVG_KG, mu=1.43, cla_corner=8.44)
    a, b, c = (min_time_line(track, car, no_zones, 1.9, spacings_m=(80.0, 40.0), seed=s) for s in (1, 1, 2))
    assert np.array_equal(a.offsets, b.offsets)
    assert np.abs(c.offsets - a.offsets).max() > 0.1
    assert c.lap_time_s == pytest.approx(a.lap_time_s, abs=0.5)
