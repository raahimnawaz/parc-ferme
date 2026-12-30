"""Minimum-time racing line, found by moving all of it at once.

`raceline.min_time_line` moves one control point at a time, and jams. A corner is driven at the speed its sharpest
point allows, so nearly any single bump sharpens some point and loses time, even on the way to a quicker line. Where
the search jams depends on where its control points start, and corner speeds move by 2 to 6 km/h with that.

Here each round solves for the whole line together: control points 4 m apart, the speeds, the drive and brake forces
and the pedal. The path's shape, the grip, the brakes and the road's edges are exact. Only the power, the gears and
the driver's foot are straightened out round the present lap (`_slopes`), so the lap model then drives the answer and
has the last word.

The first answers are taken whole, whatever they do to the lap. Each is the quickest line for a car close to the
present one, so what the start looked like is soon forgotten. The last two are joined where each is quicker. From then
on every stretch between two braking points takes the share of its move that gains it the most, on a leash of its own.

The lap model smooths the path twice, which hides a ripple finer than about 30 m from the lap's time but not from the
line that is built. Left free, the solver used that: lines rippled by 3 to 5 cm every 10 m and lost up to 0.9 s when
built. So curvature that the second smoothing hides is charged for (`HIDDEN_WEIGHT`).
"""

from dataclasses import replace
from typing import NamedTuple

import casadi as ca
import numpy as np
from numba import njit
from scipy import sparse
from scipy.signal import find_peaks
from scipy.sparse.linalg import factorized

from ..core.car import Car, G
from ..core.track import (
    LINE_SMOOTH_M,
    Track,
    _window,
    curvature,
    line_from_offsets,
    offset_bounds,
    periodic_savgol,
    smoothest_offsets,
)
from . import drivetrain
from .lapsim import VMAX, VMIN, BrakingModel, _drive_accel, _drive_step, _speeds, kernel_args
from .pedal import pressed_past_full
from .raceline import (
    PENALTY_S_PER_M2,
    STEERING_WEIGHT_S,
    LineResult,
    OffsetLapTime,
    best_pieces,
    start_threshold,
    station_measure,
    straighten_zones,
)

CONTROL_M = 4.0
HIDDEN_WEIGHT = 400.0  # [s m], times the squared curvature that smoothing hides, summed along the path
WHOLE_ROUNDS, SETTLING_ROUNDS = 4, 5
STOP_S = 3e-4  # a round that gains less is the last
FREE_M, FIRST_M, LAST_M = 100.0, 0.5, 0.003  # leashes: only the road's edges, the first of a stretch, and the shortest
SHARES = (1.0, 0.75, 0.5, 0.35, 0.25, 0.15, 0.1, 0.05)  # of a move
BLEND_M = 60.0  # to each side of a braking point, over which one stretch's share passes into the next one's
BRAKING_MPS = 2.0  # how far a peak in speed stands out when it is a braking point


class Road(NamedTuple):
    """What the lap model takes at each point beside the line's own curvature."""

    mass: np.ndarray
    grade: np.ndarray
    bank: np.ndarray
    rise: np.ndarray
    cla: np.ndarray
    cda: np.ndarray
    rolling: np.ndarray
    mguk_w: np.ndarray


class Power(NamedTuple):
    eff: float
    ice_w: float
    half_rho: float
    rear: tuple
    v_star: float


@njit(cache=True)
def _at(road, i):
    return Road(road.mass[i], road.grade[i], road.bank[i], road.rise[i], road.cla[i], road.cda[i], road.rolling[i],
                road.mguk_w[i])


@njit(cache=True)
def _reach(v, kappa, ds, share, gear, up, mu, here, power, train):
    """Speed at the end of a segment on the power, or on the grip `mu` leaves where that is less. A car that changes
    `up` gets the energy of the change."""
    shift = 0.0
    if train is not None:
        if up:
            crank = drivetrain.crank_w(v, gear, v < power.v_star, power.ice_w, here.mguk_w, train)
            shift = drivetrain.upshift_energy(gear, crank, train) / ds
    load = here.cla + here.mass * (here.rise + kappa * here.bank) / power.half_rho
    v2 = _drive_step(v, ds, power.v_star, here.mass, abs(kappa), here.grade, load, here.cda, mu, here.rolling,
                     power.eff, power.ice_w, here.mguk_w, power.half_rho, False, power.rear, None, train, gear, shift,
                     share, G * here.bank * np.sign(kappa))
    return np.sqrt(max(v2, VMIN * VMIN))


@njit(cache=True)
def _foot(v, after, kappa, ds, share, gear, here, power, train, pedal):
    """The pedal after a segment that took the car from speed v to `after`, not yet held at the floor."""
    load = here.cla + here.mass * (here.rise + kappa * here.bank) / power.half_rho
    asked = _drive_accel(v, v < power.v_star, here.mass, abs(kappa), here.grade, load, here.cda, np.inf, here.rolling,
                         power.eff, power.ice_w, here.mguk_w, power.half_rho, False, power.rear, None, train, gear,
                         0.0, share, G * here.bank * np.sign(kappa))
    return pressed_past_full(share, after, (after * after - v * v) / (2 * ds), asked, 2 * ds / (v + after), pedal)


@njit(cache=True)
def _follow(v, kappa, ds, mu, road, power, train, pedal):
    """The pedal and gear at each point of a solved lap, and whether the car changes up on the segment after it, as
    the speed kernel had them. The first time round only settles what the lap starts with."""
    n = len(v)
    shares, gears, ups = np.ones(n), np.zeros(n, np.int64), np.zeros(n, np.bool_)
    share, gear = 1.0, 0
    if train is not None:
        gear = drivetrain.gear_at(v[0], train)
    for k in range(2 * n):
        i, j = k % n, (k + 1) % n
        shares[i], gears[i], here = share, gear, _at(road, i)
        if train is not None:
            ups[i] = _reach(v[i], kappa[i], ds[i], share, gear, False, mu, here, power, train) >= train.upshift_ms[gear]
            gear += ups[i]
        if pedal is not None:
            share = min(1.0, _foot(v[i], v[j], kappa[i], ds[i], share, gear, here, power, train, pedal))
        if train is not None:
            gear = drivetrain.gear_at(v[j], train, gear)
    return shares, gears, ups


@njit(cache=True)
def _slopes(v, kappa, ds, shares, gears, ups, road, power, train, pedal):
    """The speed each segment's power reaches, grip aside, and its slopes by the entry speed, the square of the tyres'
    share of the turn, the segment's length and the pedal. Then the pedal after the segment and its slopes by the
    pedal before and by the speed, which counts at both ends and never pays for going slower."""
    n = len(v)
    out = np.zeros((8, n))
    for i in range(n):
        here, after = _at(road, i), v[(i + 1) % n]
        vv, k, d, s = v[i], kappa[i], ds[i], shares[i]
        rest = (gears[i], ups[i], np.inf, here, power, train)
        out[0, i] = _reach(vv, k, d, s, *rest)
        out[1, i] = (_reach(vv + 0.01, k, d, s, *rest) - _reach(vv - 0.01, k, d, s, *rest)) / 0.02
        lean = G * here.bank / (vv * vv)
        more = k + (1e-3 if k >= lean else -1e-3)
        out[2, i] = (_reach(vv, more, d, s, *rest) - out[0, i]) / ((more - lean) ** 2 - (k - lean) ** 2)
        out[3, i] = (_reach(vv, k, d + 1e-4, s, *rest) - _reach(vv, k, d - 1e-4, s, *rest)) / 2e-4
        out[4, i] = (_reach(vv, k, d, s + 1e-4, *rest) - _reach(vv, k, d, s - 1e-4, *rest)) / 2e-4
        if pedal is not None:
            foot = (gears[i] + ups[i], here, power, train, pedal)
            out[5, i] = _foot(vv, after, k, d, s, *foot)
            out[6, i] = (_foot(vv, after, k, d, s + 1e-4, *foot) - _foot(vv, after, k, d, s - 1e-4, *foot)) / 2e-4
            faster = _foot(vv + 0.01, after, k, d, s, *foot) + _foot(vv, after + 0.01, k, d, s, *foot)
            slower = _foot(vv - 0.01, after, k, d, s, *foot) + _foot(vv, after - 0.01, k, d, s, *foot)
            out[7, i] = max((faster - slower) / 0.02, 0.0)
    return out


class Drive(NamedTuple):
    """A lap along the line at offsets `a`: its smoothed path, the curvature before (`bend`) and after smoothing, the
    distance to the next point, the speed, and what each segment costs [s]."""

    a: np.ndarray
    x: np.ndarray
    y: np.ndarray
    bend: np.ndarray
    kappa: np.ndarray
    step: np.ndarray
    v: np.ndarray
    cost: np.ndarray

    @property
    def total(self) -> float:
        return float(self.cost.sum())


class Clock:
    """Drives lines at offsets from a reference track, from one of its points to the next as `station_measure` does.
    A segment costs its time, a little for steering and for leaving the road as in `min_time_line`, and the curvature
    that smoothing hides."""

    def __init__(self, ref: Track, car: Car, zones: np.ndarray, bounds, v_star: float, start: np.ndarray, driving=None):
        self.ref, self.car, self.zones, self.bounds, self.v_star = ref, car, zones, bounds, v_star
        self.loads = self.train = self.pedal = None
        if driving is not None:
            self.loads, self.train, self.pedal = driving.loads(car, driving.shares(ref)), driving.train, driving.pedal
        self.window, self.normals = _window(ref.ds, LINE_SMOOTH_M), ref.normals()
        self.grade, self.rise = ref.grade(), ref.rise() if ref.dips else None
        self.laps, self.steering = 0, 0.0
        first = self(start)
        self.steering = STEERING_WEIGHT_S / np.sum((np.roll(first.kappa, -1) - first.kappa) ** 2 / first.step)

    def slopes(self, step) -> tuple:
        """The road's slope, and the vertical curvature of its dips if the lap feels them, along steps this long."""
        shorter = self.ref.ds / step
        return self.grade * shorter, None if self.rise is None else self.rise * shorter ** 2

    def __call__(self, a: np.ndarray) -> Drive:
        x, y = (periodic_savgol(p + a * n, self.window)
                for p, n in zip((self.ref.x, self.ref.y), self.normals, strict=True))
        bend = curvature(x, y)
        kappa = periodic_savgol(bend, self.window, 2)
        step = np.hypot(np.roll(x, -1) - x, np.roll(y, -1) - y)
        grade, rise = self.slopes(step)
        v, _ = _speeds(replace(self.ref, x=x, y=y, kappa=kappa), self.car, self.zones, self.v_star, BrakingModel(),
                       step, grade, self.loads, None, 0.0, train=self.train, rise=rise, pedal=self.pedal)
        lo, hi = self.bounds
        off = np.maximum(a - hi, 0.0) + np.maximum(lo - a, 0.0)
        self.laps += 1
        return Drive(a, x, y, bend, kappa, step, v,
                     2 * step / (v + np.roll(v, -1)) + self.steering * (np.roll(kappa, -1) - kappa) ** 2 / step
                     + PENALTY_S_PER_M2 * off ** 2 + HIDDEN_WEIGHT * (bend - kappa) ** 2 * step)


def _bumps(n: int, m: int, slide: float) -> sparse.csc_matrix:
    """n x m matrix from m control points round a loop of n points to a cubic B-spline, slid along by `slide` points."""
    away = np.abs((np.arange(n)[:, None] - slide - np.arange(m) * n / m + n / 2) % n - n / 2) * m / n
    return sparse.csc_matrix(np.where(away < 1, 2 / 3 - away ** 2 + away ** 3 / 2, np.maximum(2 - away, 0) ** 3 / 6))


def _smoother(n: int, window: int, order: int) -> sparse.csc_matrix:
    """`periodic_savgol` as a matrix."""
    spike = np.zeros(n)
    spike[n // 2] = 1
    reach = np.arange(-(window // 2), window // 2 + 1)
    weights = periodic_savgol(spike, window, order)[n // 2 + reach]
    rows, columns = np.repeat(np.arange(n), window), (np.arange(n)[:, None] + reach[::-1]).ravel() % n
    return sparse.csc_matrix((np.tile(weights, n), (rows, columns)), (n, n))


def _casadi(m) -> ca.DM:
    """A sparse matrix for CasADi, which crashes unless each column's rows are in order."""
    m = sparse.csc_matrix(m)
    m.sort_indices()
    return ca.DM(ca.Sparsity(*m.shape, m.indptr.tolist(), m.indices.tolist()), m.data)


def _next(q):
    return ca.vertcat(q[1:], q[0])


def _last(q):
    return ca.vertcat(q[-1], q[:-1])


class Mover:
    """Solves for the line that makes a lap quickest, starting from one the `clock` has driven."""

    def __init__(self, clock: Clock, slide_m: float = 0.0):
        ref = clock.ref
        n, m = len(ref.s), int(round(ref.length / CONTROL_M))
        self.clock, self.m, self.basis = clock, m, _bumps(n, m, slide_m / ref.ds)
        self.at = np.round(np.arange(m) * n / m).astype(int) % n
        cla_c, cda_c, cla_z, cda_z, mass, self.mu, rolling, eff, ice_w, mguk_w, half_rho, _, rear = kernel_args(
            clock.car, clock.zones, clock.loads, train=clock.train)
        self.bank = np.zeros(n) if ref.bank is None else ref.bank
        self.road = Road(mass, clock.grade, self.bank, np.zeros(n), cla_z, cda_z, rolling, mguk_w)
        self.power = Power(eff, ice_w, half_rho, rear, clock.v_star)
        self.moving = mass + (0.0 if clock.train is None else clock.train.front_kg)
        self.cda_c = cda_c

        speed, control, drive, brake, bend, turn, foot = (ca.MX.sym(k, m if k == "control" else n) for k in (
            "speed", "control", "drive", "brake", "bend", "turn", "foot"))
        p = {k: ca.MX.sym(k, n) for k in ("x", "y", "step", "v", "share", "grade", "rise", "lean", "turn2", "reach",
                                          "by_v", "by_turn2", "by_step", "by_share", "foot", "foot_by_share",
                                          "foot_by_v")}
        smooth = _smoother(n, clock.window, 3)
        x, y = (p[k] + _casadi(smooth @ sparse.diags(q) @ self.basis) @ control
                for k, q in zip("xy", clock.normals, strict=True))
        dx, dy = _next(x) - x, _next(y) - y
        step = ca.sqrt(dx ** 2 + dy ** 2)
        mx, my = (dx + _last(dx)) / 2, (dy + _last(dy)) / 2
        bends = (mx * (dy - _last(dy)) - my * (dx - _last(dx))) / (mx ** 2 + my ** 2) ** 1.5

        v, k, weight = 10 * speed, turn / 100, mass * G
        after, across, a = _next(v), v ** 2 * k / G - self.bank, (_next(v) ** 2 - v ** 2) / (2 * step)
        dip = v ** 2 * (k * self.bank + p["rise"]) / G
        grip_z, grip_c = (self.mu * (1 + half_rho * cla * v ** 2 / weight + dip) for cla in (cla_z, cla_c))
        resist = (rolling + half_rho * cda_z * v ** 2) / weight + p["grade"]
        behind = (rolling + half_rho * np.roll(cda_c, -1) * after ** 2) / weight + _next(p["grade"])
        reach = (p["reach"] + p["by_v"] * (v - p["v"]) + p["by_turn2"] * ((k - p["lean"]) ** 2 - p["turn2"])
                 + p["by_step"] * (step - p["step"]) + p["by_share"] * (foot - p["share"]))
        limits = [drive - (self.moving * a / weight + resist), grip_z ** 2 - drive ** 2 - across ** 2,
                  brake + (a / G + behind), _next(grip_c) ** 2 - brake ** 2 - _next(across) ** 2, (reach - after) / 10]
        if clock.pedal is not None:
            limits.append(p["foot"] + p["foot_by_share"] * (foot - p["share"])
                          + p["foot_by_v"] * (after - _next(p["v"])) - _next(foot))
        cost = (2 * step / (v + after) + clock.steering * (_next(turn) - turn) ** 2 / p["step"] / 1e4
                + HIDDEN_WEIGHT * (bend - turn) ** 2 * p["step"] / 1e4)
        same = [bend - 100 * bends, turn - _casadi(_smoother(n, clock.window, 2)) @ bend]
        self.names, self.equal, self.limits = list(p), n * len(same), n * len(limits)
        self.solver = ca.nlpsol("line", "ipopt", {
            "x": ca.vertcat(speed, control, drive, brake, bend, turn, foot), "p": ca.vertcat(*p.values()),
            "f": ca.sum1(cost), "g": ca.vertcat(*same, *limits, _casadi(self.basis) @ control)},
            {"expand": True, "print_time": False,
             "ipopt": {"print_level": 0, "sb": "yes", "max_iter": 150, "tol": 1e-7, "acceptable_tol": 1e-6,
                       "acceptable_iter": 5}})

    def onto(self, a: np.ndarray, base: np.ndarray) -> np.ndarray:
        """The nearest line to `a` that the control points can draw on `base`. They could never change the rest."""
        fit = factorized((self.basis.T @ self.basis).tocsc())
        return base + self.basis @ fit(self.basis.T @ (a - base))

    def move(self, lap: Drive, leash) -> tuple[np.ndarray, float, bool]:
        """Offsets of the quickest line whose control points stay within `leash` [m] of the `lap`'s, one leash or one
        for each point. Also what the solver thinks it costs, and whether the solver finished."""
        clock, n, m, v, weight = self.clock, len(lap.v), self.m, lap.v, self.road.mass * G
        grade, rise = clock.slopes(lap.step)
        road = self.road._replace(grade=grade, rise=self.road.rise if rise is None else rise)
        shares, gears, ups = _follow(v, lap.kappa, lap.step, self.mu, road, self.power, clock.train, clock.pedal)
        found = _slopes(v, lap.kappa, lap.step, shares, gears, ups, road, self.power, clock.train, clock.pedal)
        lean = G * self.bank / v ** 2
        p = dict(zip(self.names, (lap.x, lap.y, lap.step, v, shares, grade, road.rise, lean, (lap.kappa - lean) ** 2,
                                  *found), strict=True))
        after = np.roll(v, -1)
        a = (after ** 2 - v ** 2) / (2 * lap.step)
        drive = self.moving * a / weight + (road.rolling + self.power.half_rho * road.cda * v ** 2) / weight + grade
        brake = -a / G - (road.rolling + self.power.half_rho * np.roll(self.cda_c, -1) * after ** 2) / weight
        brake -= np.roll(grade, -1)
        guess = (v / 10, np.zeros(m), np.maximum(drive, 0), np.maximum(brake, 0), 100 * lap.bend, 100 * lap.kappa,
                 shares)
        tied, some, none = np.broadcast_to(leash, n)[self.at], np.full(n, np.inf), np.zeros(n)
        least = (np.full(n, VMIN / 10), -tied, none, none, -some, -some, none if clock.pedal is not None else none + 1)
        most = (np.full(n, VMAX / 10), tied, some, some, some, some, none + 1)
        lo, hi = clock.bounds
        out = self.solver(x0=np.concatenate(guess), p=np.concatenate([p[k] for k in self.names]),
                          lbx=np.concatenate(least), ubx=np.concatenate(most),
                          lbg=np.r_[np.zeros(self.equal + self.limits), lo - lap.a],
                          ubg=np.r_[np.zeros(self.equal), np.full(self.limits, np.inf), hi - lap.a])
        control = np.asarray(out["x"]).ravel()[n:n + m]
        return (np.clip(lap.a + self.basis @ control, lo, hi), float(out["f"]),
                self.solver.stats()["return_status"] in ("Solve_Succeeded", "Solved_To_Acceptable_Level"))


def _braking_points(v: np.ndarray) -> np.ndarray:
    """Where the car starts to slow for each corner; the lap's start if it never does."""
    n = len(v)
    peaks = find_peaks(np.tile(v, 3), prominence=BRAKING_MPS)[0]
    peaks = np.sort(peaks[(peaks >= n) & (peaks < 2 * n)] - n)
    return peaks if len(peaks) else np.zeros(1, int)


def _blend(share: np.ndarray, starts: np.ndarray, where: np.ndarray, ds: float) -> np.ndarray:
    """One share for each stretch as a share for each point, passing smoothly from one stretch to the next."""
    n, out = len(where), share[where]
    long = np.diff(np.r_[starts, starts[0] + n])
    for c, i in enumerate(starts):
        half = int(min(BLEND_M / ds, 0.3 * min(long[c], long[c - 1])))
        t = np.arange(1, 2 * half + 1) / (2 * half + 1)
        out[(i - half + np.arange(2 * half)) % n] = share[c - 1] + (share[c] - share[c - 1]) * t * t * (3 - 2 * t)
    return out


def settle(clock: Clock, lap: Drive, to: np.ndarray, leash: np.ndarray) -> tuple[Drive, np.ndarray]:
    """The lap after each stretch between two braking points has moved towards the offsets `to` by the share that gains
    it the most, or all of them by one share if that is better. A stretch that couldn't take its whole move is on a
    shorter leash next time."""
    n, starts, step = len(lap.a), _braking_points(lap.v), to - lap.a
    where = (np.searchsorted(starts, np.arange(n), side="right") - 1) % len(starts)
    tries = [clock(lap.a + s * step) for s in SHARES]
    change = np.array([np.bincount(where, t.cost - lap.cost, len(starts)) for t in tries])
    share = np.where(change.min(axis=0) < 0, np.array(SHARES)[change.argmin(axis=0)], 0.0)
    new = clock(lap.a + _blend(share, starts, where, clock.ref.ds) * step)
    best = int(np.argmin([t.total for t in tries]))
    if tries[best].total < new.total:
        new, share = tries[best], np.full(len(starts), SHARES[best])
    if new.total >= lap.total:
        new, share = lap, np.zeros(len(starts))
    size = np.array([np.abs(step[where == c]).max() for c in range(len(starts))])
    tied = np.where(share == 1, 2 * size, np.where(share > 0, np.maximum(share, 0.25) * size, size / 8))
    return new, np.minimum(leash, np.maximum(tied, LAST_M)[where])


def whole_line(ref: Track, car: Car, zones: np.ndarray, car_width: float, margin: float = 0.3, corners=None,
               driving=None, *, start: np.ndarray | None = None, slide_m: float = 0.0,
               first_m: float = FREE_M) -> LineResult:
    """The fastest line, with each straight-mode zone straightened where that costs no lap time. Arguments and result
    as `min_time_line`'s. The offsets it starts from (`start`, by default the smoothest line's), how far along the road
    its control points are slid (`slide_m`) and how far the first round may move them (`first_m`) shouldn't matter.
    They are arguments so that a check can vary them."""
    bounds, smoothest = offset_bounds(ref, car_width, margin), smoothest_offsets(ref, car_width, margin)
    first = line_from_offsets(ref, smoothest, f"{ref.name} min-curvature")
    v_star = start_threshold(ref, car, zones, first, driving)
    clock = Clock(ref, car, zones, bounds, v_star, smoothest, driving)
    mover = Mover(clock, slide_m)
    lap = clock(mover.onto(smoothest if start is None else start, smoothest))
    leash = np.full(len(ref.s), FIRST_M)
    for k in range(WHOLE_ROUNDS):
        before = lap
        to, _, solved = mover.move(lap, FREE_M if k else first_m)
        lap = clock(to) if solved else settle(clock, lap, to, leash)[0]
    lap = clock(best_pieces(lambda a: clock(a).total, ref, before.a, lap.a)[0])
    for _ in range(SETTLING_ROUNDS):
        before = lap
        lap, leash = settle(clock, lap, mover.move(lap, leash)[0], leash)
        if before.total - lap.total < STOP_S:
            break
    a, solves = straighten_zones(station_measure(ref, car, zones, corners or [], driving), ref, lap.a, zones, car_width,
                                 margin)
    lap_time = OffsetLapTime(ref, car, zones, v_star, start=smoothest, driving=driving)
    return LineResult(line_from_offsets(ref, a, f"{ref.name} min-time"), a, lap_time(a), lap_time(smoothest),
                      clock.laps + solves, first)
