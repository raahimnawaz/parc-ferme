"""Prototype: dynamic programming over a lateral grid at knots, with speed in the state (scratch).

State entering cell k (centred on knot k): the offsets at knots k-1 and k and the speed u at the boundary between
them. Choosing the offset at knot k+1 fixes cell k's curvature (three knot points), length and grade; the car crosses
the cell under the lap sim's own limits (power with the MGU-K below v_star, friction ellipse, corner speed, braking).
The value is interpolated linearly in speed, so an exit speed at the edge of what the car can reach need not be a node.
"""
import numpy as np
from numba import njit, prange

from parc_ferme.core.car import G
from parc_ferme.sim.lapsim import VMAX, VMIN, _drive_step

INF = 1e9
SUBSTEPS = 10


@njit(cache=True)
def arc_cell(x0, y0, x1, y1, x2, y2):
    """Curvature and length of the cell at vertex (x1, y1) of a polygon drawn as an arc spline: the arc tangent to both
    chords at half the shorter chord's length from the vertex, joined to the next arc along the chord."""
    ax, ay, bx, by = x1 - x0, y1 - y0, x2 - x1, y2 - y1
    l1, l2 = np.hypot(ax, ay), np.hypot(bx, by)
    turn = abs(np.arctan2(ax * by - ay * bx, ax * bx + ay * by))
    d = 0.5 * min(l1, l2)
    if turn < 1e-9:
        return 0.0, 0.5 * (l1 + l2), l1, l2
    t = np.tan(0.5 * turn)
    return t / d, d * turn / t + 0.5 * abs(l1 - l2), l1, l2


@njit(cache=True)
def corner_limit(k, m, mu, half_rho, cla_c):
    denom = m * k - mu * half_rho * cla_c
    return VMAX if denom <= 0 else min(np.sqrt(mu * m * G / denom), VMAX)


@njit(cache=True)
def drive_exit(u, length, cap, v_star, m, k, grade, cla, cda, mu, rolling, eff, ice_w, mguk_w, half_rho, rear):
    h = length / SUBSTEPS
    v = u
    for _ in range(SUBSTEPS):
        v2 = _drive_step(v, h, v_star, m, k, grade, cla, cda, mu, rolling, eff, ice_w, mguk_w, half_rho, False, rear)
        v = min(np.sqrt(max(v2, VMIN * VMIN)), cap)
    return v


@njit(cache=True)
def brake_entry(u_exit, length, m, k, grade, cla_c, cda_c, mu, rolling, half_rho, util):
    """Highest entry speed from which the car brakes to u_exit over the cell, as the QSS backward pass steps."""
    h = length / SUBSTEPS
    vv = u_exit
    for _ in range(SUBSTEPS):
        f_grip = mu * (m * G + half_rho * cla_c * vv * vv)
        f_lat = m * vv * vv * k
        f = util * np.sqrt(max(f_grip * f_grip - f_lat * f_lat, 0.0)) + half_rho * cda_c * vv * vv + rolling \
            + m * G * grade
        vv = np.sqrt(max(vv * vv + 2.0 * f / m * h, 0.0))
    return vv


@njit(cache=True)
def interp(row, u, u0, du):
    """Value at speed u from the node values, INF where either neighbour is infeasible or u is off the grid."""
    x = (u - u0) / du
    i = int(np.floor(x + 1e-9))
    m = row.shape[0]
    if i < 0 or i > m - 1:
        return INF
    f = x - i
    if i == m - 1 or f < 1e-9:
        return row[i]
    a, b = row[i], row[i + 1]
    if a >= INF or b >= INF:
        return INF
    return a + f * (b - a)


@njit(cache=True)
def lowest_exit(u, entry_max, nodes):
    """Lowest exit speed the car reaches from u braking flat out, from the entry speed each node's exit allows."""
    m = nodes.shape[0]
    for mm in range(m):
        if entry_max[mm] >= u:
            if mm == 0:
                return nodes[0]
            lo, hi = entry_max[mm - 1], entry_max[mm]
            return nodes[mm - 1] + (nodes[mm] - nodes[mm - 1]) * (u - lo) / max(hi - lo, 1e-12)
    return -1.0


@njit(cache=True)
def cell(X, Y, Z, k, nk, a, b, c):
    km, kp = (k - 1) % nk, (k + 1) % nk
    curv, length, l1, l2 = arc_cell(X[km, a], Y[km, a], X[k, b], Y[k, b], X[kp, c], Y[kp, c])
    return curv, length, (Z[kp] - Z[km]) / (l1 + l2)


@njit(cache=True, parallel=True)
def backward_step(V_next, X, Y, Z, zone, k, nk, nodes, du, D, v_star, m, mu, rolling, eff, ice_w, mguk_w,
                  half_rho, rear, cla_c, cda_c, cla_s, cda_s, util):
    """V at the boundary entering cell k, from V at the boundary entering cell k+1."""
    J = X.shape[1]
    M = nodes.shape[0]
    W = 2 * D + 1
    u0 = nodes[0]
    V = np.full((J, W, M), INF)
    cla_d = cla_s if zone[k] else cla_c
    cda_d = cda_s if zone[k] else cda_c
    for a in prange(J):
        entry_max = np.empty(M)
        for wb in range(W):
            b = a + wb - D
            if b < 0 or b >= J:
                continue
            for c in range(max(0, b - D), min(J, b + D + 1)):
                curv, length, grade = cell(X, Y, Z, k, nk, a, b, c)
                cap = corner_limit(curv, m, mu, half_rho, cla_c)
                row = V_next[b, c - b + D]
                for mm in range(M):
                    entry_max[mm] = brake_entry(nodes[mm], length, m, curv, grade, cla_c, cda_c, mu, rolling,
                                                half_rho, util)
                for mi in range(M):
                    u = nodes[mi]
                    if u > cap:
                        break
                    best = V[a, wb, mi]
                    top = drive_exit(u, length, cap, v_star, m, curv, grade, cla_d, cda_d, mu, rolling, eff,
                                     ice_w, mguk_w, half_rho, rear)
                    val = interp(row, top, u0, du)
                    if val < INF:
                        best = min(best, 2.0 * length / (u + top) + val)
                    bottom = lowest_exit(u, entry_max, nodes)
                    if bottom > 0.0:
                        if bottom < top:
                            val = interp(row, bottom, u0, du)
                            if val < INF:
                                best = min(best, 2.0 * length / (u + bottom) + val)
                        for mj in range(M):
                            un = nodes[mj]
                            if un >= top:
                                break
                            if un <= bottom:
                                continue
                            val = row[mj]
                            if val < INF:
                                t = 2.0 * length / (u + un) + val
                                if t < best:
                                    best = t
                    V[a, wb, mi] = best
    return V


@njit(cache=True)
def forward_choice(V_next, X, Y, Z, zone, k, nk, a, b, u, nodes, du, D, v_star, m, mu, rolling, eff, ice_w,
                   mguk_w, half_rho, rear, cla_c, cda_c, cla_s, cda_s, util):
    """Best next offset and exit speed from the state (a, b, u) entering cell k, the cell's time and the value."""
    J = X.shape[1]
    M = nodes.shape[0]
    u0 = nodes[0]
    cla_d = cla_s if zone[k] else cla_c
    cda_d = cda_s if zone[k] else cda_c
    best, best_c, best_u, best_t = INF, -1, 0.0, 0.0
    entry_max = np.empty(M)
    cands = np.empty(M + 2)
    for c in range(max(0, b - D), min(J, b + D + 1)):
        curv, length, grade = cell(X, Y, Z, k, nk, a, b, c)
        cap = corner_limit(curv, m, mu, half_rho, cla_c)
        if u > cap + 1e-9:
            continue
        row = V_next[b, c - b + D]
        for mm in range(M):
            entry_max[mm] = brake_entry(nodes[mm], length, m, curv, grade, cla_c, cda_c, mu, rolling, half_rho, util)
        top = drive_exit(u, length, cap, v_star, m, curv, grade, cla_d, cda_d, mu, rolling, eff, ice_w, mguk_w,
                         half_rho, rear)
        bottom = lowest_exit(u, entry_max, nodes)
        nc = 0
        cands[nc] = top
        nc += 1
        if bottom > 0.0:
            if bottom < top:
                cands[nc] = bottom
                nc += 1
            for mj in range(M):
                if bottom < nodes[mj] < top:
                    cands[nc] = nodes[mj]
                    nc += 1
        for ci in range(nc):
            un = cands[ci]
            val = interp(row, un, u0, du)
            if val >= INF:
                continue
            t = 2.0 * length / (u + un)
            if t + val < best:
                best, best_c, best_u, best_t = t + val, c, un, t
    return best_c, best_u, best_t, best
