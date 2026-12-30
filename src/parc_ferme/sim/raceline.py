"""Minimum-time racing line: lateral offsets chosen to minimise the lap sim's own lap time.

A small penalty on steering activity (curvature rate) keeps the line from drifting where lap time is flat, as on a
straight; it is scaled to 0.02 s on the starting line, so it decides nothing that lap time decides. It is too weak
to stop a weave the search leaves on a straight: no single move that would remove it gains the search's 0.1 ms step,
yet the weave can use up the grip of a slower car in straight mode. So inside each straight-mode zone the finished
line takes the least-curvature path between the zone's ends wherever that keeps lap time within the same 0.1 ms and
each guarded corner's lowest speed within 0.05 km/h, both compared at the reference's own points, which stay put on
the road (`station_measure`).

The minimum-curvature line has the least squared curvature summed round the lap, which ignores that the car's
acceleration is limited. Where a corner leads onto a straight, the faster line gives up some minimum speed for a later
apex and an earlier, straighter exit. This optimises the offset directly against the QSS lap time, starting from the
minimum-curvature line, so it can only match or improve on it. It moves one control at a time, so it can stay on the
shape it starts from where another is quicker: 0.4-0.6 s at Barcelona's T14 (docs/barcelona-whole-model.md). Searching
from a second line too, and joining the quicker pieces of both (`evened`), frees some of those corners. `whole_line`
moves every control at once: its laps are 0.5-1.6 s quicker, and its corner speeds don't depend on where it starts.
"""

from dataclasses import dataclass, replace

import numpy as np
from scipy.interpolate import CubicSpline

from ..core.car import Car
from ..core.track import (
    LINE_SMOOTH_M,
    Track,
    _window,
    curvature,
    evenest_offsets,
    line_from_offsets,
    min_curvature_offsets,
    offset_bounds,
    periodic_savgol,
    periodic_smooth,
    smooth_closed,
    smoothest_offsets,
)
from ..models.grip import lap_window
from .lapsim import VMAX, banked, deploy_threshold, kernel_args, qss_speed, simulate

PENALTY_S_PER_M2 = 50.0
STEERING_WEIGHT_S = 0.02
TOLERANCE_S = 1e-4
CORNER_TOLERANCE_MPS = 0.05 / 3.6
TRIM_M = 20.0
PIECES_M, RAMP_M = (800.0, 400.0, 200.0, 100.0), 40.0  # of one line put in another, and the length they blend over


@dataclass
class LineResult:
    line: Track
    offsets: np.ndarray
    lap_time_s: float
    start_lap_time_s: float
    evaluations: int
    min_curvature: Track


def periodic_basis(n: int, spacing_pts: int) -> np.ndarray:
    """n x m matrix mapping m control values to a periodic cubic spline sampled at n points."""
    knots = np.arange(0, n, spacing_pts, dtype=float)
    m = len(knots)
    eye = np.eye(m)
    t = np.arange(n, dtype=float)
    return np.column_stack([CubicSpline(np.r_[knots, n], np.r_[eye[j], eye[j][0]], bc_type="periodic")(t)
                            for j in range(m)])


class OffsetLapTime:
    """Lap time of the path at offsets `a` from a reference track, built exactly as `line_from_offsets` builds the
    final line (`smooth_closed`) but with the point counts of the line at offsets `start` held fixed, and with each
    segment's share of straight mode rather than a mask that flips as points move across a zone's end, so it varies
    continuously. With `driving` (`models.driving`) the car is driven the way the field was measured to drive."""

    def __init__(self, ref: Track, car: Car, zones: np.ndarray, v_star: float, start: np.ndarray,
                 smooth_m: float = LINE_SMOOTH_M, driving=None):
        self.ref, self.smooth_m, self.v_star, self.driving = ref, smooth_m, v_star, driving
        self.nx, self.ny = ref.normals()
        self.z = np.zeros(len(ref.s)) if ref.z is None else ref.z
        self.zones = zones.astype(float)
        self.battery = None if driving is None else driving.shares(ref)
        self.car = car
        self.counts = smooth_closed(*self.path(start), ref.ds, smooth_m)[0]

    def path(self, a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return self.ref.x + a * self.nx, self.ref.y + a * self.ny

    def speeds(self, a: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        extra = [q for q in (self.ref.bank, self.battery) if q is not None]
        _, step, _, _, kappa, zr, zone, *extra = smooth_closed(*self.path(a), self.ref.ds, self.smooth_m, self.z,
                                                               self.zones, *extra, counts=self.counts)
        ds = np.full(len(kappa), step)
        grade = (np.roll(zr, -1) - zr) / step
        rise = None
        if self.ref.dips:
            smooth = periodic_smooth(zr, _window(step, 60.0))
            rise = (np.roll(smooth, -1) - 2 * smooth + np.roll(smooth, 1)) / step ** 2
        lean, rise = banked(kappa, None if self.ref.bank is None else extra[0], rise)
        loads = train = pedal = None
        if self.driving is not None:
            loads, train, pedal = self.driving.loads(self.car, extra[-1]), self.driving.train, self.driving.pedal
        return qss_speed(np.abs(kappa), grade, ds, *kernel_args(self.car, zone, loads, rise=rise, train=train),
                         self.v_star, train=train, pedal=pedal, lean=lean), ds, kappa

    def time_and_steering(self, a: np.ndarray) -> tuple[float, float]:
        """Lap time and integrated squared curvature rate [1/m^3] for the same path."""
        v, ds, kappa = self.speeds(a)
        lap_time = float(np.sum(2.0 * ds / (v + np.roll(v, -1))))
        steering = float(np.sum((np.roll(kappa, -1) - kappa) ** 2 / ds))
        return lap_time, steering

    def __call__(self, a: np.ndarray) -> float:
        return self.time_and_steering(a)[0]

    def steering_rate(self, a: np.ndarray) -> float:
        """Integral of squared curvature rate along the path [1/m^3]: what a driver feels as steering activity."""
        return self.time_and_steering(a)[1]


def mask_runs(mask: np.ndarray) -> list[np.ndarray]:
    """Index runs of a closed-loop mask, ordered by first index; a run through the last point continues at 0."""
    mask = np.asarray(mask, bool)
    if mask.all():
        return [np.arange(len(mask))]
    idx = np.roll(np.arange(len(mask)), -int(np.argmin(mask)))
    edges = np.flatnonzero(np.diff(np.r_[0, mask[idx].astype(int), 0]))
    return sorted((idx[a:b] for a, b in zip(edges[::2], edges[1::2], strict=True)), key=lambda r: r[0])


def station_measure(ref: Track, car: Car, zones: np.ndarray, corners, driving=None) -> callable:
    """Lap time and lowest speed [m/s] near each corner of the path at offsets `a`, driven from one of the reference's
    points to the next with the deployment threshold re-solved for it. Those points stay put on the road, so a speed
    changes only where the car drives differently. The built line would not do: its points are spaced evenly along it,
    so a straight a few centimetres shorter slides every later one along the road, and a corner that has not changed
    can read 3 km/h apart. `zones` is the straight-mode mask on the reference's points; `corners` are lap fractions
    from the timing line."""
    w = _window(ref.ds, LINE_SMOOTH_M)
    nx, ny = ref.normals()
    options = {} if driving is None else driving.options(car, driving.shares(ref))

    def measure(a: np.ndarray) -> tuple[float, np.ndarray]:
        x, y = periodic_savgol(ref.x + a * nx, w), periodic_savgol(ref.y + a * ny, w)
        path = replace(ref, x=x, y=y, kappa=periodic_savgol(curvature(x, y), w, 2))
        lap = simulate(path, car, zones, step_m=np.hypot(np.roll(x, -1) - x, np.roll(y, -1) - y), **options)
        f = lap.trace.distance.to_numpy() / ref.length
        v = lap.trace.v_kph.to_numpy() / 3.6
        return lap.lap_time, np.array([v[lap_window(f, c)].min() for c in corners])

    return measure


def straighten_zones(measure, ref: Track, a: np.ndarray, zones: np.ndarray, car_width: float,
                     margin: float = 0.3) -> tuple[np.ndarray, int]:
    """Least-curvature offsets inside each straight-mode zone, between ends that keep their searched offsets. Where
    the lap time `measure` gives rises by more than the tolerance, or a corner's lowest speed it gives moves by more
    than its tolerance, a corner exit or entry reaches into the zone: hand the ends back to the search 20 m at a time.
    Returns the offsets and the number of lap solves."""
    runs = mask_runs(zones)
    if not runs:
        return a, 0
    best, held = measure(a)
    solves = 1
    trim = max(1, int(round(TRIM_M / ref.ds)))
    for run in runs:
        for k in range(0, (len(run) + 1) // 2, trim):
            free = np.zeros(len(a), bool)
            free[run[k:len(run) - k]] = True
            b = min_curvature_offsets(ref, car_width, margin, start=a, free=free)
            t, speeds = measure(b)
            solves += 1
            if t > best + TOLERANCE_S or np.abs(speeds - held).max(initial=0.0) > CORNER_TOLERANCE_MPS:
                continue
            a, best = b, min(best, t)
            break
    return a, solves


def pattern_search(f, p: np.ndarray, steps=(2.0, 1.0, 0.5, 0.25, 0.1), max_sweeps: int = 8,
                   tol_s: float = TOLERANCE_S, rng: np.random.Generator | None = None) -> tuple[np.ndarray, float, int]:
    """Coordinate pattern search: try each control +-h, keep any improvement, shrink h when a sweep stalls.
    Lap time has kinks wherever the speed profile switches between grip, power and braking limits, which stalls
    gradient methods; this needs only function values. Controls are tried in order, or with `rng` in a fresh random
    order every sweep: where the search stops depends on that order."""
    fp = f(p)
    evals = 1
    for h in steps:
        for _ in range(max_sweeps):
            improved = False
            for j in range(len(p)) if rng is None else rng.permutation(len(p)):
                for d in (h, -h):
                    q = p.copy()
                    q[j] += d
                    fq = f(q)
                    evals += 1
                    if fq < fp - tol_s:
                        p, fp, improved = q, fq, True
                        break
            if not improved:
                break
    return p, fp, evals


def best_pieces(cost, ref: Track, a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, int]:
    """The better of two lines, with a piece of the other put in wherever that lowers the `cost`, tried over and over
    round the lap until nothing helps. Returns the offsets and the number of lines tried."""
    best, other = cost(a), cost(b)
    if other < best:
        a, b, best = b, a, other
    tried, helped = 2, True
    while helped:
        helped = False
        for length in PIECES_M:
            for centre in np.arange(0.0, ref.length, length / 2):
                away = np.abs((ref.s - centre + ref.length / 2) % ref.length - ref.length / 2)
                share = np.clip((length / 2 - away) / RAMP_M + 0.5, 0.0, 1.0)
                swap = share ** 2 * (3 - 2 * share) * (b - a)
                now = cost(a + swap)
                tried += 1
                if now < best - TOLERANCE_S:
                    a, b, best, helped = a + swap, b - swap, now, True
    return a, tried


def start_threshold(ref: Track, car: Car, zones: np.ndarray, start: Track, driving=None) -> float:
    """The speed below which the battery is used on the line a search starts from, which the search keeps. Measured
    driving says itself where the battery is used."""
    if driving is not None:
        return VMAX
    zones = np.interp(start.s / start.length, ref.s / ref.length, zones.astype(float), period=1.0)
    return deploy_threshold(start, car, zones, rise=start.rise() if ref.dips else None)


def min_time_line(ref: Track, car: Car, zones: np.ndarray, car_width: float, margin: float = 0.3,
                  spacings_m=(80.0, 40.0, 20.0), corners=None, seed: int | None = None, driving=None,
                  settled: bool = False, evened: bool = False) -> LineResult:
    """Start from the minimum-curvature line and refine the offsets against lap time, coarse sections first.
    `zones` is the straight-mode mask on the reference track's points; `corners`, lap fractions of the corners
    whose lowest speeds straightening the zones may not move. The search stops short of the fastest line, at a
    point that depends on the order it tries the controls in: `seed` draws that order at random, so a set of seeds
    gives the spread of any number that depends on the line; with none it is the same fixed order every time. With
    `driving` (`models.driving`) the line is the fastest for a car driven the way the field was measured to drive.
    The start is one solve from the reference, which hugs the inside of hairpins; `settled` solves it to the end
    (`smoothest_offsets`). `evened` searches from the most evenly curved line too (`evenest_offsets`), joins the two
    results where each is quicker (`best_pieces`) and searches once more from there."""
    rng = None if seed is None else np.random.default_rng(seed)
    lo, hi = offset_bounds(ref, car_width, margin)
    starts = [f(ref, car_width, margin) for f in (smoothest_offsets if settled else min_curvature_offsets,
                                                  *[evenest_offsets] * evened)]
    start = line_from_offsets(ref, starts[0], f"{ref.name} min-curvature")
    v_star = start_threshold(ref, car, zones, start, driving)
    lap_time = OffsetLapTime(ref, car, zones, v_star, start=starts[0], driving=driving)
    t0, start_steering = lap_time.time_and_steering(starts[0])
    steer_w = STEERING_WEIGHT_S / start_steering
    evals = 0

    def cost(x):
        over = np.maximum(x - hi, 0.0) + np.maximum(lo - x, 0.0)
        time, steering = lap_time.time_and_steering(x)
        return time + steer_w * steering + PENALTY_S_PER_M2 * float(np.sum(over * over))

    def searched(a, spacings):
        nonlocal evals
        for spacing in spacings:
            basis = periodic_basis(len(ref.s), max(2, int(round(spacing / ref.ds))))
            p, _, n = pattern_search(lambda p, a=a, basis=basis: cost(a + basis @ p), np.zeros(basis.shape[1]), rng=rng)
            evals += n
            a = np.clip(a + basis @ p, lo, hi)
        return a

    found = [searched(a, spacings_m) for a in starts]
    a = found[0]
    if evened:
        a, n = best_pieces(cost, ref, *found)
        evals += n
        a = searched(a, spacings_m[-1:])
    a, n = straighten_zones(station_measure(ref, car, zones, corners or [], driving), ref, a, zones, car_width, margin)
    evals += n
    line = line_from_offsets(ref, a, f"{ref.name} min-time")
    return LineResult(line, a, lap_time(a), t0, evals, start)
