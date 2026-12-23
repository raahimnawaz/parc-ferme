"""Global minimum-time line: dynamic programming over a lateral grid, then direct collocation.

The pattern search (`raceline.min_time_line`) moves one spline control at a time and stops where no single move
gains 0.1 ms, short of the fastest line, at a point set by the order it tries the controls in. This searches a grid
of lines whole, then solves for the fastest line near the best of them.

Grid. Knots every 20 m along the reference carry a lateral correction to the minimum-curvature line: 48 points edge
to edge across the usable track, about a quarter-metre apart, one of them on the minimum-curvature line, and the
correction moves at most 8 points from one knot to the next. Between knots the correction follows the polygon
through them with each corner rounded by the parabola tangent to both its sides, so the path has no kinks, a zero
correction is the minimum-curvature line itself, and the cell around a knot is set by its correction and its two
neighbours'. A state is the corrections at two consecutive knots and the speed where the cell between them starts.
Each move fixes a cell, which is scored at the reference's 2 m stations under the lap sim's own limits: the offset
path's curvature (the minimum-curvature line's, smoothed as a built line's is, plus the change the correction makes),
track limits, corner speed, power with the MGU-K below the deployment threshold and the friction ellipse forward,
flat-out braking backward, and the slower of the two at each station. A cell may end slower than its powered run
would, where braking to that speed opens a faster way on. The knots are 20 m apart, not 2 m, because a quarter-metre
step between stations 2 m apart is a curvature step of 0.06 1/m (a 16 m radius), coarser than the corners; 20 m
apart it is 6e-4 1/m. Two things would need a third knot in the state, about 17 times as many states, and are left
out: the grid reads the correction's curvature unsmoothed where cells meet, so it scores a line slower than the lap
sim does (0.11 s at Barcelona), and it holds no curvature-rate limit, which the collocation holds.

Collocation. From the grid's line, the speed, heading and offset at every 2 m station, with the path's curvature
and the drive and brake forces as controls, under the same limits (the MGU-K's switch at the threshold smoothed over
0.5 m/s), minimising lap time. The curvature may change by at most 1.3e-3 1/m per metre, the sharpest of the
pattern search's eight Barcelona lines once built (1.13-1.30e-3), and a penalty on steering activity scaled to
0.02 s on the starting line, as in the pattern search, settles what lap time leaves flat. As there, the finished
line takes the least-curvature path through each straight-mode zone where that costs no lap time.

The collocation's own lap is 0.39 s faster than the lap sim's on the line built from it (Barcelona, the car fitted
on the minimum-curvature line, one threshold). The built line's curvature, smoothed by the build, sits 3.3e-4 1/m
rms off the collocation's, which costs 0.24 s, mostly at Turns 9 and 14 and on the straights after them, where the
downforce makes corner speed most sensitive to curvature. The lap sim's 2 m steps are first order, and refining them
takes 0.07 s off on the collocation's own curvature. The rest lies between the two speed models and in the built
line's stations.

At Barcelona, with one steering weight, the collocation ends on the same line (laps within 0.2 ms) from the grid's
line, the minimum-curvature line and the pattern search's fastest and slowest lines: there the grid decides nothing
the collocation would not.
"""

from dataclasses import dataclass

import casadi as ca
import numpy as np
from numba import njit, prange

from ..core.car import Car, G
from ..core.ers import deploy_fraction
from ..core.track import (
    LINE_SMOOTH_M,
    Registration,
    Track,
    _window,
    line_from_offsets,
    min_curvature_offsets,
    offset_bounds,
    periodic_savgol,
)
from .lapsim import VMAX, VMIN, _drive_step, deploy_threshold, kernel_args, simulate
from .raceline import STEERING_WEIGHT_S, LineResult, OffsetLapTime, mask_runs, station_measure, straighten_zones

KNOT_M = 20.0
OFFSETS = 48
MAX_STEP = 8
SPEED_STEP_MPS = 1.0
RATE_LIMIT = 1.3e-3
DEPLOY_SMOOTH_MPS = 0.5
INF = 1e9
MAX_CELL = 32


def reference_frame(ref: Track) -> tuple[np.ndarray, np.ndarray]:
    """Signed curvature of the reference and its rate along s [1/m, 1/m^2], in the frame its normals use."""
    psi = np.unwrap(np.arctan2(np.gradient(ref.y), np.gradient(ref.x)))
    turn = 2 * np.pi * np.round((psi[-1] - psi[0]) / (2 * np.pi))
    kr = (np.r_[psi[1:], psi[0] + turn] - np.r_[psi[-1] - turn, psi[:-1]]) / (2 * ref.ds)
    return kr, (np.roll(kr, -1) - np.roll(kr, 1)) / (2 * ref.ds)


@njit(cache=True)
def frenet(a, a1, a2, kr, dkr):
    """Curvature of the path at offset a (slope a1, second derivative a2, per metre of reference) from a reference
    of curvature kr changing at dkr, and the path's length per metre of reference."""
    q = 1.0 - a * kr
    sq = q * q + a1 * a1
    return (q * (q * kr + a2) + a1 * (2.0 * a1 * kr + a * dkr)) / sq ** 1.5, np.sqrt(sq)


@njit(cache=True)
def blend(h1, h2, g_in, g_out, v0, v1, v2, x):
    """Correction and its first two derivatives [per station] at station x of the cell around a knot (-h1 <= x < h2)
    with value v1, between neighbours v0 and v2 that are g_in and g_out stations away: the quadratic Bezier tangent
    to the polygon's sides h1 before and h2 after the knot."""
    s_in, s_out = (v1 - v0) / g_in, (v2 - v1) / g_out
    y0, y2 = v1 - s_in * h1, v1 + s_out * h2
    tau = (x + h1) / (2.0 * h1) if h1 == h2 else (-h1 + np.sqrt(h1 * h1 + (h2 - h1) * (h1 + x))) / (h2 - h1)
    a = (1 - tau) ** 2 * y0 + 2 * tau * (1 - tau) * v1 + tau * tau * y2
    a_t = 2 * (1 - tau) * (v1 - y0) + 2 * tau * (y2 - v1)
    x_t = 2 * h1 * (1 - tau) + 2 * h2 * tau
    return a, a_t / x_t, (2 * (y2 - 2 * v1 + y0) * x_t - a_t * 2.0 * (h2 - h1)) / x_t ** 3


def _halves(gaps: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Stations of each knot's cell before and after it: cells meet g // 2 stations after a knot, g its gap."""
    after = gaps // 2
    return np.roll(gaps - after, 1), after


def corrections(values: np.ndarray, gaps: np.ndarray) -> np.ndarray:
    """The correction at every station, from its values at knots `gaps` stations apart, the first at station 0."""
    n, nk = int(gaps.sum()), len(gaps)
    h1, h2 = _halves(gaps)
    out = np.empty(n)
    i = 0
    for k in range(nk):
        for x in range(-int(h1[k]), int(h2[k])):
            out[(i + x) % n] = blend(h1[k], h2[k], gaps[k - 1], gaps[k], values[k - 1], values[k],
                                     values[(k + 1) % nk], x)[0]
        i += gaps[k]
    return out


@njit(cache=True)
def _corner_limit(k, m, mu, half_rho, cla_c):
    denom = m * k - mu * half_rho * cla_c
    return VMAX if denom <= 0 else min(np.sqrt(mu * m * G / denom), VMAX)


@njit(cache=True)
def _cell(st, h1, h2, g_in, g_out, v0, v1, v2, ds, base, m, mu, half_rho, cla_c, kap, dss, cap):
    """Curvature, path length and corner speed at the cell's stations; False where the path leaves the track.
    `base` rows: reference curvature and its rate, track limits, base offset and its two derivatives, the base
    path's raw curvature and its curvature smoothed as a built line's."""
    for i in range(h1 + h2):
        j = st + i
        d, d1, d2 = blend(h1, h2, g_in, g_out, v0, v1, v2, i - h1)
        a = base[4, j] + d
        if a < base[2, j] or a > base[3, j]:
            return False
        k_raw, stretch = frenet(a, base[5, j] + d1 / ds, base[6, j] + d2 / (ds * ds), base[0, j], base[1, j])
        kap[i] = abs(base[8, j] + k_raw - base[7, j])
        dss[i] = stretch * ds
        cap[i] = _corner_limit(kap[i], m, mu, half_rho, cla_c)
    return True


@njit(cache=True)
def _brake(u_exit, st, cnt, kap, dss, cap, grade, m, mu, rolling, half_rho, cla_c, cda_c, out):
    """Speeds braking flat out back from u_exit, as the lap sim's backward pass steps."""
    out[cnt] = u_exit
    for i in range(cnt - 1, -1, -1):
        vv, j = out[i + 1], min(i + 1, cnt - 1)
        f_grip = mu * (m * G + half_rho * cla_c * vv * vv)
        f_lat = m * vv * vv * kap[j]
        f = np.sqrt(max(f_grip * f_grip - f_lat * f_lat, 0.0)) + half_rho * cda_c * vv * vv + rolling \
            + m * G * grade[st + j]
        out[i] = min(cap[i], np.sqrt(max(vv * vv + 2.0 * f / m * dss[i], 0.0)))


@njit(cache=True)
def _drive(u, st, cnt, kap, dss, cap, grade, zone, v_star, m, mu, rolling, eff, ice_w, mguk_w, half_rho, rear,
           cla_c, cda_c, cla_s, cda_s, out):
    """Speeds under full power from u, as the lap sim's forward pass steps."""
    out[0] = u
    for i in range(cnt):
        z = zone[st + i]
        v2 = _drive_step(out[i], dss[i], v_star, m, kap[i], grade[st + i], cla_s if z else cla_c,
                         cda_s if z else cda_c, mu, rolling, eff, ice_w, mguk_w, half_rho, False, rear)
        out[i + 1] = np.sqrt(max(v2, VMIN * VMIN))
        if i + 1 < cnt:
            out[i + 1] = min(out[i + 1], cap[i + 1])


@njit(cache=True)
def _value(row, top, u, nodes, du):
    """Value at speed u of a state whose top speed is `top`, from its values at the speed nodes and at `top`."""
    m = nodes.shape[0]
    if u >= top - 1e-9:
        return row[m]
    i = min(max(int(np.floor((u - nodes[0]) / du)), 0), m - 2)
    if row[i] >= INF:
        return INF
    if nodes[i + 1] <= top:
        return INF if row[i + 1] >= INF else row[i] + (u - nodes[i]) / du * (row[i + 1] - row[i])
    return row[i] + (u - nodes[i]) / (top - nodes[i]) * (row[m] - row[i])


@njit(cache=True)
def _time(cnt, f, back, dss, braking):
    """Time across a cell on the slower of full power f and the braking curve `back`, or on full power alone."""
    t = 0.0
    for i in range(cnt):
        v0, v1 = (min(f[i], back[i]), min(f[i + 1], back[i + 1])) if braking else (f[i], f[i + 1])
        t += 2.0 * dss[i] / (v0 + v1)
    return t


@njit(cache=True)
def _best_exit(u, st, cnt, f, back, top, row, nodes, du, kap, dss, cap, grade, m, mu, rolling, half_rho, cla_c,
               cda_c, tmp):
    """Fastest way across a cell entered at u (f: the speeds under full power) into the state whose values are `row`
    and whose top speed is `top`: the time from the cell's start on, the exit speed and the cell's time. The car
    leaves at the highest speed it can, the slower of full power and the state's top speed (braking for that on
    `back`), or brakes harder, to a speed node whose time on beats every higher speed's: a slower entry can open a
    faster way on, as braking earlier does for a later apex."""
    braking = f[cnt] > top
    exit_ = top if braking else f[cnt]
    floor = _value(row, top, exit_, nodes, du)
    t = _time(cnt, f, back, dss, braking)
    best, best_exit, best_t = t + floor, exit_, t
    for i in range(min(int(np.ceil((exit_ - nodes[0]) / du)), nodes.shape[0]) - 1, -1, -1):
        if row[i] >= floor:  # a higher exit is as good from there on and costs less braking
            continue
        floor = row[i]
        _brake(nodes[i], st, cnt, kap, dss, cap, grade, m, mu, rolling, half_rho, cla_c, cda_c, tmp)
        if tmp[0] < u - 1e-9:  # it cannot slow that much inside the cell, nor to any lower speed
            break
        t = _time(cnt, f, tmp, dss, True)
        if t + row[i] < best:
            best, best_exit, best_t = t + row[i], nodes[i], t
    return best, best_exit, best_t


@njit(cache=True, parallel=True)
def _backward(V_next, top_next, corr, shift, k, nk, st, h1, h2, g_in, g_out, base, grade, zone, nodes, du, D, ds,
              phys):
    """Values and top speeds of the states entering cell k, from those entering cell k + 1. A state is the grid
    indices (a, b) at knots k - 1 and k, held as a and b's move from the base line's, as are the next knot's."""
    v_star, m, mu, rolling, eff, ice_w, mguk_w, half_rho, rear, cla_c, cda_c, cla_s, cda_s = phys
    J, M, W, cnt = corr.shape[1], nodes.shape[0], 2 * D + 1, h1 + h2
    V = np.full((J, W, M + 1), INF)
    top = np.full((J, W), -1.0)
    km, kp = (k - 1) % nk, (k + 1) % nk
    for a in prange(J):
        kap, dss, cap = np.empty((W, MAX_CELL)), np.empty((W, MAX_CELL)), np.empty((W, MAX_CELL))
        back, f, tmp = np.empty((W, MAX_CELL + 1)), np.empty(MAX_CELL + 1), np.empty(MAX_CELL + 1)
        ok = np.zeros(W, np.bool_)
        for wb in range(W):
            b = a + shift[k] + wb - D
            if b < 0 or b >= J:
                continue
            umax = -1.0
            for wc in range(W):
                c = b + shift[kp] + wc - D
                ok[wc] = 0 <= c < J and top_next[b, wc] >= 0 and _cell(
                    st, h1, h2, g_in, g_out, corr[km, a], corr[k, b], corr[kp, c], ds, base, m, mu, half_rho, cla_c,
                    kap[wc], dss[wc], cap[wc])
                if ok[wc]:
                    _brake(top_next[b, wc], st, cnt, kap[wc], dss[wc], cap[wc], grade, m, mu, rolling, half_rho,
                           cla_c, cda_c, back[wc])
                    umax = max(umax, back[wc, 0])
            if umax < 0:
                continue
            top[a, wb] = umax
            for mi in range(M + 1):  # the speed nodes up to the top speed, then the top speed itself
                u = nodes[mi] if mi < M else umax
                if mi < M and u > umax:
                    continue
                best = INF
                for wc in range(W):
                    if not ok[wc] or u > back[wc, 0] + 1e-9:
                        continue
                    _drive(u, st, cnt, kap[wc], dss[wc], cap[wc], grade, zone, v_star, m, mu, rolling, eff, ice_w,
                           mguk_w, half_rho, rear, cla_c, cda_c, cla_s, cda_s, f)
                    best = min(best, _best_exit(u, st, cnt, f, back[wc], top_next[b, wc], V_next[b, wc], nodes, du,
                                                kap[wc], dss[wc], cap[wc], grade, m, mu, rolling, half_rho, cla_c,
                                                cda_c, tmp)[0])
                V[a, wb, mi] = best
    return V, top


@njit(cache=True)
def _forward(V_next, top_next, corr, shift, k, nk, st, h1, h2, g_in, g_out, base, grade, zone, a, b, u, nodes, du, D,
             ds, phys):
    """Best next knot from the state (a, b) entered at speed u: its grid index, the exit speed and the cell time."""
    v_star, m, mu, rolling, eff, ice_w, mguk_w, half_rho, rear, cla_c, cda_c, cla_s, cda_s = phys
    J, W, cnt = corr.shape[1], 2 * D + 1, h1 + h2
    km, kp = (k - 1) % nk, (k + 1) % nk
    kap, dss, cap = np.empty(MAX_CELL), np.empty(MAX_CELL), np.empty(MAX_CELL)
    back, f, tmp = np.empty(MAX_CELL + 1), np.empty(MAX_CELL + 1), np.empty(MAX_CELL + 1)
    best, best_c, best_u, best_t = INF, -1, 0.0, 0.0
    for wc in range(W):
        c = b + shift[kp] + wc - D
        if c < 0 or c >= J or top_next[b, wc] < 0 or not _cell(
                st, h1, h2, g_in, g_out, corr[km, a], corr[k, b], corr[kp, c], ds, base, m, mu, half_rho, cla_c, kap,
                dss, cap):
            continue
        _brake(top_next[b, wc], st, cnt, kap, dss, cap, grade, m, mu, rolling, half_rho, cla_c, cda_c, back)
        if u > back[0] + 1e-6:
            continue
        _drive(u, st, cnt, kap, dss, cap, grade, zone, v_star, m, mu, rolling, eff, ice_w, mguk_w, half_rho, rear,
               cla_c, cda_c, cla_s, cda_s, f)
        val, u_exit, t = _best_exit(u, st, cnt, f, back, top_next[b, wc], V_next[b, wc], nodes, du, kap, dss, cap,
                                    grade, m, mu, rolling, half_rho, cla_c, cda_c, tmp)
        if val < best:
            best, best_c, best_u, best_t = val, c, u_exit, t
    return best_c, best_u, best_t


def grid_line(ref: Track, car: Car, zones: np.ndarray, car_width: float, margin: float, v_star: float,
              base: np.ndarray, knot_m: float = KNOT_M, offsets: int = OFFSETS, max_step: int = MAX_STEP,
              speed_step: float = SPEED_STEP_MPS) -> tuple[np.ndarray, float]:
    """The fastest line on the grid of corrections to `base` and its lap time as the search scores it. At each knot
    the grid spans the track, `offsets` points edge to edge placed so that one of them is the base's offset, and a
    line moves at most `max_step` points from knot to knot beyond the base's own move. The lap starts in the middle of
    the fastest stretch of the base line's lap, where both its knots keep the base offsets; a first pass finds the
    speed the lap comes back with there, a second starts at that speed, and finishing slower costs the time the
    deficit would lose over the rest of that stretch."""
    n, ds = len(ref.s), ref.ds
    lo, hi = offset_bounds(ref, car_width, margin)
    kr, dkr = reference_frame(ref)
    b1 = (np.roll(base, -1) - np.roll(base, 1)) / (2 * ds)
    b2 = (np.roll(base, -1) - 2 * base + np.roll(base, 1)) / ds ** 2
    k_raw, _ = frenet(base, b1, b2, kr, dkr)
    rows = np.array([kr, dkr, lo, hi, base, b1, b2, k_raw, periodic_savgol(k_raw, _window(ds, LINE_SMOOTH_M), 2)])
    grade = ref.grade()

    line = line_from_offsets(ref, base, "base")
    trace = simulate(line, car, _on_line(line, ref, zones), v_star).trace
    v_base = np.interp(ref.lap_distance(ref.s) / ref.length, trace.distance.to_numpy() / line.length,
                       trace.v_kph.to_numpy() / 3.6, period=1.0)
    fast = max(mask_runs(v_base >= 0.9 * v_base.max()), key=len)
    pts = max(2, int(round(knot_m / ds)))
    first = int(fast[len(fast) // 2])
    knots = (first + np.arange(0, n - pts // 2, pts)) % n
    gaps = np.diff(np.r_[knots, knots[0] + n]) % n
    gaps[gaps == 0] = n
    nk = len(knots)
    h1s, h2s = _halves(gaps)
    if (h1s + h2s).max() > MAX_CELL:
        raise ValueError(f"knots {knot_m} m apart make cells longer than {MAX_CELL} stations")
    starts = (knots - h1s) % n
    # the cells' stations, unrolled so each cell's rows are contiguous
    idx = np.concatenate([(s + np.arange(a + b)) % n for s, a, b in zip(starts, h1s, h2s, strict=True)])
    offset = np.r_[0, np.cumsum(h1s + h2s)[:-1]]
    rows_c, grade_c, zone_c = np.ascontiguousarray(rows[:, idx]), grade[idx], zones[idx].astype(np.bool_)
    step = (hi - lo)[knots] / (offsets - 1)
    j0 = np.clip(np.round((base[knots] - lo[knots]) / step), 0, offsets - 1).astype(np.int64)  # the base's points
    corr = step[:, None] * (np.arange(offsets)[None, :] - j0[:, None])
    shift = j0 - np.roll(j0, 1)
    cla_c, cda_c, cla_z, cda_z, mass, mu, rolling, eff, ice_w, mguk_w, half_rho, _, rear = kernel_args(
        car, np.array([0.0, 1.0]))
    phys = (float(v_star), float(mass[0]), float(mu), float(rolling[0]), float(eff), float(ice_w), float(mguk_w[0]),
            float(half_rho), rear, float(cla_c[0]), float(cda_c[0]), float(cla_z[1]), float(cda_z[1]))
    nodes = np.arange(VMIN, VMAX + 1e-9, speed_step)
    M, W = len(nodes), 2 * max_step + 1
    rest_m = float(len(fast) // 2 * ds)
    u_start = float(v_base[starts[0]])

    def cell_args(k):
        return (corr, shift, k, nk, int(offset[k]), int(h1s[k]), int(h2s[k]), float(gaps[k - 1]), float(gaps[k]),
                rows_c, grade_c, zone_c)

    for final in (False, True):
        V_end, top_end = np.full((offsets, W, M + 1), INF), np.full((offsets, W), -1.0)
        top_end[j0[-1], max_step] = nodes[-1]
        V_end[j0[-1], max_step] = 0.0 if not final else np.r_[np.maximum(u_start - nodes, 0.0) * rest_m / u_start ** 2,
                                                              0.0]
        Vs, tops = [None] * (nk + 1), [None] * (nk + 1)
        Vs[nk], tops[nk] = V_end, top_end
        for k in range(nk - 1, -1, -1):
            Vs[k], tops[k] = _backward(Vs[k + 1], tops[k + 1], *cell_args(k), nodes, speed_step, max_step, ds, phys)
        if tops[0][j0[-1], max_step] < 0:
            raise RuntimeError("the grid search found no way round the lap from the base line's start")
        u = u_start = min(u_start, float(tops[0][j0[-1], max_step]))
        a, b, chosen, lap_time = j0[-1], j0[0], [j0[0]], 0.0
        for k in range(nk):
            c, u, t = _forward(Vs[k + 1], tops[k + 1], *cell_args(k), a, b, u, nodes, speed_step, max_step, ds, phys)
            if c < 0:
                raise RuntimeError(f"the grid search found no way through cell {k}")
            a, b, lap_time = b, c, lap_time + t
            chosen.append(c)
        u_start = u
    values = corr[np.arange(nk), np.array(chosen[:-1])]
    out = np.empty(n)
    out[(first + np.arange(n)) % n] = corrections(values, gaps)
    return base + out, lap_time


@dataclass
class Polished:
    offsets: np.ndarray
    curvature: np.ndarray
    lap_time_s: float
    iterations: int
    solved: bool


def _start(ref: Track, car: Car, zones: np.ndarray, a0: np.ndarray, v_star: float):
    """Offset, heading, curvature and speed at the stations of the line built from `a0`, for the solver's start."""
    line = line_from_offsets(ref, a0, "start")
    trace = simulate(line, car, _on_line(line, ref, zones), v_star).trace
    s_l, lateral = Registration.identity().project(ref, line.x, line.y)
    o = np.argsort(s_l)
    psi_line = np.arctan2(np.gradient(line.y), np.gradient(line.x))
    i = np.searchsorted(ref.s, s_l, side="left") % len(ref.s)
    psi_ref = np.arctan2(np.gradient(ref.y), np.gradient(ref.x))[i]
    rel = np.angle(np.exp(1j * (psi_line - psi_ref)))

    def at_stations(v):
        return np.interp(ref.s, s_l[o], v[o], period=ref.length)

    v0 = np.interp(ref.lap_distance(ref.s) / ref.length, trace.distance.to_numpy() / line.length,
                   trace.v_kph.to_numpy() / 3.6, period=1.0)
    return at_stations(lateral), at_stations(rel), at_stations(line.kappa), v0


def polish(ref: Track, car: Car, zones: np.ndarray, car_width: float, margin: float, start: np.ndarray,
           v_star: float, rate_limit: float = RATE_LIMIT, steering_weight: float | None = None,
           max_iter: int = 3000) -> Polished:
    """The fastest line near the one built from offsets `start`, by direct collocation at the reference's stations.
    States: offset n, heading xi against the reference, speed v; controls: path curvature k and drive and brake
    forces (in m g); trapezoidal steps along the reference. Unknowns are scaled to order one for the solver. The
    steering penalty's weight [s m^3] defaults to 0.02 s on the starting line."""
    if deploy_fraction(v_star) < 1.0:
        raise ValueError("the collocation's power holds the MGU-K's full power up to the deployment threshold")
    n, ds = len(ref.s), ref.ds
    lo, hi = offset_bounds(ref, car_width, margin)
    kr, _ = reference_frame(ref)
    grade, zone = ref.grade(), zones.astype(float)
    m, mu, hr = car.mass, car.mu, 0.5 * car.rho
    cla_c, cda_c = car.cla_corner, car.cda_corner
    cla_z, cda_z = cla_c + (car.cla_straight - cla_c) * zone, cda_c + (car.cda_straight - cda_c) * zone
    roll = car.crr * m * G
    n0, xi0, k0, v0 = _start(ref, car, zones, start, v_star)
    if steering_weight is None:
        steering_weight = STEERING_WEIGHT_S / float(np.sum((np.roll(k0, -1) - k0) ** 2) / ds)
    sfac0 = (1 - n0 * kr) / np.cos(xi0)
    f0 = (m * (np.roll(v0, -1) ** 2 - v0 ** 2) / (2 * ds * sfac0) + hr * cda_z * v0 ** 2 + roll
          + m * G * grade) / (m * G)

    opti = ca.Opti()
    N, xi_s, v_s, k_s, FD, FB = (opti.variable(n) for _ in range(6))
    xi, v, k = 0.1 * xi_s, 10.0 * v_s, 0.01 * k_s

    def nxt(x):
        return ca.vertcat(x[1:], x[0])

    sfac = (1 - N * kr) / ca.cos(xi)
    fn = (1 - N * kr) * ca.tan(xi)
    fxi = k * sfac - kr
    fv = 2 * (G * (FD - FB) - (hr * cda_z * v ** 2 + roll) / m - G * grade) * sfac
    opti.subject_to(nxt(N) - N == ds / 2 * (fn + nxt(fn)))
    opti.subject_to(10 * (nxt(xi) - xi) == 10 * ds / 2 * (fxi + nxt(fxi)))
    opti.subject_to((nxt(v) ** 2 - v ** 2) / 100 == ds / 2 * (fv + nxt(fv)) / 100)
    lateral = v ** 2 * k / G
    opti.subject_to(FD ** 2 + lateral ** 2 <= (mu * (1 + hr * cla_z * v ** 2 / (m * G))) ** 2)
    opti.subject_to(FB ** 2 + lateral ** 2 <= (mu * (1 + hr * cla_c * v ** 2 / (m * G))) ** 2)
    deploy = 1 / (1 + ca.exp((v - v_star) / DEPLOY_SMOOTH_MPS))
    opti.subject_to(FD * v * m * G / 1e5 <= car.driveline_eff * (car.ice_w + car.mguk_w * deploy) / 1e5)
    opti.subject_to(opti.bounded(-rate_limit * ds * 100, nxt(k_s) - k_s, rate_limit * ds * 100))
    opti.subject_to(opti.bounded(lo, N, hi))
    opti.subject_to(opti.bounded(VMIN / 10, v_s, VMAX / 10))
    opti.subject_to(opti.bounded(-10.0, xi_s, 10.0))
    opti.subject_to(FD >= 0)
    opti.subject_to(FB >= 0)
    lap_time = ds * ca.sum1(sfac / v)
    opti.minimize(lap_time + steering_weight * ca.sumsqr(nxt(k) - k) / ds)
    for var, value in ((N, n0), (xi_s, xi0 / 0.1), (v_s, v0 / 10), (k_s, k0 / 0.01), (FD, np.maximum(f0, 0)),
                       (FB, np.maximum(-f0, 0))):
        opti.set_initial(var, value)
    opti.solver("ipopt", {"expand": True, "print_time": False},
                {"max_iter": max_iter, "print_level": 0, "sb": "yes", "tol": 1e-6, "acceptable_tol": 1e-5,
                 "acceptable_iter": 10, "mu_strategy": "adaptive"})
    try:
        sol, solved = opti.solve(), True
    except RuntimeError:
        sol, solved = opti.debug, False
    stats = opti.stats()
    return Polished(np.clip(np.asarray(sol.value(N)).ravel(), lo, hi), np.asarray(sol.value(k)).ravel(),
                    float(sol.value(lap_time)), int(stats["iter_count"]), solved)


def _on_line(line: Track, ref: Track, mask_ref: np.ndarray) -> np.ndarray:
    return np.interp(line.s / line.length, ref.s / ref.length, np.asarray(mask_ref, float), period=1.0) > 0.5


def global_line(ref: Track, car: Car, zones: np.ndarray, car_width: float, margin: float = 0.3,
                corners=None) -> LineResult:
    """The fastest line on the grid of corrections to the minimum-curvature line, polished by collocation, with
    each straight-mode zone straightened where that costs no lap time. Arguments and result as `min_time_line`'s;
    `evaluations` counts the collocation's iterations and the straightening's lap solves."""
    a = min_curvature_offsets(ref, car_width, margin)
    start = line_from_offsets(ref, a, f"{ref.name} min-curvature")
    v_star = deploy_threshold(start, car, np.interp(start.s / start.length, ref.s / ref.length,
                                                    zones.astype(float), period=1.0))
    lap_time = OffsetLapTime(ref, car, zones, v_star, start=a)
    grid, _ = grid_line(ref, car, zones, car_width, margin, v_star, a)
    p = polish(ref, car, zones, car_width, margin, grid, v_star)
    if not p.solved:
        raise RuntimeError("the collocation did not converge")
    b, solves = straighten_zones(station_measure(ref, car, zones, corners or []), ref, p.offsets, zones, car_width,
                                 margin)
    line = line_from_offsets(ref, b, f"{ref.name} min-time")
    return LineResult(line, b, lap_time(b), lap_time(a), p.iterations + solves, start)
