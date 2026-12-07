from dataclasses import replace

import numpy as np
import pytest

from parc_ferme.bench import grip as bench
from parc_ferme.core import track as T
from parc_ferme.core.car import Car
from parc_ferme.models.grip import FUEL_AVG_KG, sim_corner_minima
from parc_ferme.sim.lapsim import deploy_threshold, simulate
from parc_ferme.sim.raceline import (
    OffsetLapTime,
    fit_measure,
    mask_runs,
    min_time_line,
    pattern_search,
    periodic_basis,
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
    measure = fit_measure(ref, car, zones, [])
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


def test_fit_measure_reads_the_car_fits_lap_and_corner_minima():
    ref, car = short_stadium(), Car()
    ref = replace(ref, start_s=float(ref.s[np.argmin(np.where(ref.y > 0, np.abs(ref.x), np.inf))]))
    a = T.min_curvature_offsets(ref, 1.9)
    line = T.line_from_offsets(ref, a, "line")
    no_zones = np.zeros(len(line.s), bool)
    apex = ref.s[np.argmax(ref.x)]
    corners = {1: float(ref.lap_distance(apex) / ref.length),  # and a window in the braking zone before it,
               2: float(ref.lap_distance(apex - 40.0) / ref.length)}  # where a few metres change the minimum
    lap_time, speeds = fit_measure(ref, car, np.zeros(len(ref.s), bool), list(corners.values()))(a)
    assert lap_time == pytest.approx(simulate(line, car, no_zones).lap_time, rel=1e-12)
    assert np.allclose(speeds, sim_corner_minima(line, car, no_zones, corners).to_numpy(), rtol=1e-12)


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
