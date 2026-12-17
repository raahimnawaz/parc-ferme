import numpy as np
import pytest

from parc_ferme.bench import grip as bench
from parc_ferme.core import track as T
from parc_ferme.core.car import Car
from parc_ferme.models.grip import FUEL_AVG_KG
from parc_ferme.sim import global_line as GL
from parc_ferme.sim.lapsim import VMAX, VMIN, deploy_threshold, kernel_args, simulate
from parc_ferme.sim.model import circuit_model
from parc_ferme.sim.raceline import min_time_line


def bench_track():
    track, _ = bench.rounded_rectangle(width=400.0, height=240.0, radii=(15.0, 50.0, 30.0, 70.0))
    return track, Car(fuel_kg=FUEL_AVG_KG, mu=1.43, cla_corner=8.44)


def lap(track, car, offsets, v_star=None):
    line = T.line_from_offsets(track, offsets, "line")
    return simulate(line, car, np.zeros(len(line.s), bool), v_star).lap_time


def test_the_path_meets_each_side_of_the_knot_polygon_without_a_kink():
    """Each corner of the polygon through the knots is rounded by the parabola tangent to both its sides, and
    consecutive cells meet on the side between their knots, at its slope, so the path has no kinks, wherever along a
    side the cells meet (a side of an odd number of stations has no middle station)."""
    gaps = np.array([10, 10, 7, 10, 6, 10, 9])
    values = np.random.default_rng(0).normal(0.0, 2.0, len(gaps))
    a = GL.corrections(values, gaps)
    knots = np.r_[0, np.cumsum(gaps)[:-1]]
    slopes = np.diff(np.r_[values, values[0]]) / gaps
    for k, (i, g) in enumerate(zip(knots, gaps, strict=True)):
        assert a[i + g // 2] == pytest.approx(values[k] + slopes[k] * (g // 2))
    turn = np.abs(slopes - np.roll(slopes, 1)).max()
    # A kink would put a knot's whole change of slope into one station; the path spreads it over the cell.
    assert np.abs(np.diff(np.r_[a[-1], a, a[0]], 2)).max() < turn / 2


def test_an_offset_paths_curvature_follows_from_the_references():
    """On a circle of radius R a path at constant offset a (left positive, turning left) runs on radius R - a; on a
    straight it is the offset curve's own curvature, a'' / (1 + a'^2)^1.5."""
    k, stretch = GL.frenet(2.0, 0.0, 0.0, 1 / 50, 0.0)
    assert k == pytest.approx(1 / 48) and stretch == pytest.approx(48 / 50)
    k, stretch = GL.frenet(1.0, 0.3, 0.02, 0.0, 0.0)
    assert k == pytest.approx(0.02 / 1.09 ** 1.5) and stretch == pytest.approx(np.sqrt(1.09))


def test_the_reference_frame_turns_once_around_a_closed_track():
    track, _ = bench_track()
    kr, _ = GL.reference_frame(track)
    assert np.sum(kr) * track.ds == pytest.approx(2 * np.pi, rel=1e-3)


def bench_base():
    track, car = bench_track()
    base = T.min_curvature_offsets(track, 1.9)
    mc = T.line_from_offsets(track, base, "mc")
    return track, car, base, deploy_threshold(mc, car, np.zeros(len(mc.s), bool))


def test_held_to_its_base_the_grid_scores_it_as_the_lap_sim_does():
    """The grid always holds the base line, zero correction at every knot, where its curvature is the base line's
    smoothed as a built line's is: with no room to move, its line is the base and its lap time the lap sim's."""
    track, car, base, v_star = bench_base()
    held, own = GL.grid_line(track, car, np.zeros(len(track.s), bool), 1.9, 0.3, v_star, base, max_step=0)
    assert held == pytest.approx(base)
    assert own == pytest.approx(lap(track, car, base, v_star), rel=3e-3)


def test_the_grid_line_keeps_to_the_track_and_beats_its_base():
    track, car, base, v_star = bench_base()
    offsets, _ = GL.grid_line(track, car, np.zeros(len(track.s), bool), 1.9, 0.3, v_star, base)
    lo, hi = T.offset_bounds(track, 1.9)
    assert np.all(offsets >= lo - 1e-9) and np.all(offsets <= hi + 1e-9)
    assert lap(track, car, offsets, v_star) < lap(track, car, base, v_star)


def test_the_grid_brakes_harder_where_a_slower_entry_opens_a_faster_way_on():
    """The car need not enter the next state at the highest speed it can: it brakes to a lower speed where the time
    on from that speed beats every higher speed's by more than the braking costs, as braking earlier for a later apex
    does. Here a straight 20 m cell entered at 50 m/s, into a state that takes up to 80 m/s."""
    _, car = bench_track()
    cla, cda, cla_z, cda_z, mass, mu, rolling, eff, ice_w, mguk_w, half_rho, _, rear = kernel_args(
        car, np.array([0.0, 1.0]))
    m, roll, cnt, u, top = float(mass[0]), float(rolling[0]), 10, 50.0, 80.0
    kap, dss, cap, grade = np.zeros(cnt), np.full(cnt, 2.0), np.full(cnt, VMAX), np.zeros(cnt)
    f, back, tmp = np.empty(cnt + 1), np.empty(cnt + 1), np.empty(cnt + 1)
    GL._drive(u, 0, cnt, kap, dss, cap, grade, np.zeros(cnt, bool), VMAX, m, mu, roll, eff, ice_w, float(mguk_w[0]),
              half_rho, rear, float(cla[0]), float(cda[0]), float(cla_z[1]), float(cda_z[1]), f)
    GL._brake(top, 0, cnt, kap, dss, cap, grade, m, mu, roll, half_rho, float(cla[0]), float(cda[0]), back)
    nodes = np.arange(VMIN, VMAX + 1e-9, 1.0)
    row = np.r_[np.where(nodes <= top, 10.0 - 0.05 * nodes, GL.INF), 10.0 - 0.05 * top]  # faster in, sooner home

    def best_exit():
        return GL._best_exit(u, 0, cnt, f, back, top, row, nodes, 1.0, kap, dss, cap, grade, m, mu, roll, half_rho,
                             float(cla[0]), float(cda[0]), tmp)

    assert best_exit()[1] == pytest.approx(f[cnt])  # flat out: no reason to slow
    row[np.flatnonzero(nodes == 40.0)[0]] = 5.0  # a way on from 40 m/s, 3 s quicker than from 40 m/s before
    total, exit_, t = best_exit()
    assert exit_ == 40.0 and total == pytest.approx(t + 5.0)


def test_the_polish_beats_its_start_and_keeps_to_the_track_and_the_steering_limit():
    track, car, base, v_star = bench_base()
    p = GL.polish(track, car, np.zeros(len(track.s), bool), 1.9, 0.3, base, v_star)
    lo, hi = T.offset_bounds(track, 1.9)
    assert p.solved
    assert np.all(p.offsets >= lo - 1e-9) and np.all(p.offsets <= hi + 1e-9)
    assert np.abs(np.diff(np.r_[p.curvature, p.curvature[0]])).max() <= GL.RATE_LIMIT * track.ds + 1e-7
    assert lap(track, car, p.offsets, v_star) < lap(track, car, base, v_star)


def test_the_global_line_beats_the_pattern_search():
    track, car = bench_track()
    zones = np.zeros(len(track.s), bool)
    pattern = min_time_line(track, car, zones, 1.9)
    best = GL.global_line(track, car, zones, 1.9)
    lo, hi = T.offset_bounds(track, 1.9)
    assert np.all(best.offsets >= lo - 1e-9) and np.all(best.offsets <= hi + 1e-9)
    assert best.lap_time_s < pattern.lap_time_s
    assert best.start_lap_time_s == pytest.approx(pattern.start_lap_time_s)


def test_the_circuit_model_refuses_a_line_search_it_does_not_have():
    """An unknown search is refused before anything is built, rather than falling back to the pattern search."""
    with pytest.raises(ValueError, match="no line search 'dp'"):
        circuit_model(None, None, method="dp")
