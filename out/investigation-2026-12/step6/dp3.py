"""DP over a lateral grid of corrections to a base line at knots, scored at the reference's 2 m stations (scratch, v3).

The path is the base line's offsets plus a correction drawn like v2's path (offset polygon through the knots,
corners rounded by tangent parabolas), so a zero correction is the base line exactly. Curvature at a station is the
base line's, smoothed as the built line's is, plus the change the correction makes to the raw (Frenet) curvature.

The path's offset from the reference is the offset polygon through the knots with each corner rounded by the parabola
tangent to its two sides at their midpoints, so it is smooth (continuous slope) and set, inside the cell around a
knot, by that knot's offset and its two neighbours'. A state is the offsets at two consecutive knots and the speed
where the cell between them starts; choosing the next knot's offset fixes the cell's stations, where the path's
curvature (Frenet, exact for the offset path), length, track limits and the lap sim's own speed rules are applied:
power with the MGU-K below v_star and the friction ellipse forward, flat-out braking backward, corner speed at each
station, and the slower of the two at each station (the QSS profile inside the cell).
"""
import numpy as np
from numba import njit, prange

from parc_ferme.core.car import G
from parc_ferme.sim.lapsim import VMAX, VMIN, _drive_step

INF = 1e9
MAXS = 16


@njit(cache=True)
def blend(h1, h2, A0, A1, A2, x):
    """Offset and its first two derivatives [per station] at station x (from the knot, -h1 <= x < h2)."""
    s_in = (A1 - A0) / (2.0 * h1)
    s_out = (A2 - A1) / (2.0 * h2)
    y0, y1, y2 = A1 - s_in * h1, A1, A1 + s_out * h2
    if h1 == h2:
        tau = (x + h1) / (2.0 * h1)
    else:
        tau = (-h1 + np.sqrt(h1 * h1 + (h2 - h1) * (h1 + x))) / (h2 - h1)
    a = (1 - tau) ** 2 * y0 + 2 * tau * (1 - tau) * y1 + tau * tau * y2
    a_t = 2 * (1 - tau) * (y1 - y0) + 2 * tau * (y2 - y1)
    a_tt = 2 * (y2 - 2 * y1 + y0)
    x_t = 2 * h1 * (1 - tau) + 2 * h2 * tau
    x_tt = 2.0 * (h2 - h1)
    return a, a_t / x_t, (a_tt * x_t - a_t * x_tt) / x_t ** 3


@njit(cache=True)
def corner_limit(k, m, mu, half_rho, cla_c):
    denom = m * k - mu * half_rho * cla_c
    return VMAX if denom <= 0 else min(np.sqrt(mu * m * G / denom), VMAX)


@njit(cache=True)
def frenet(a, a1, a2, kr, dkr):
    q = 1.0 - a * kr
    sq = q * q + a1 * a1
    return (q * (q * kr + a2) + a1 * (2.0 * a1 * kr + a * dkr)) / sq ** 1.5, np.sqrt(sq)


@njit(cache=True)
def cell_path(h1, h2, A0, A1, A2, ds, kr, dkr, lo, hi, ab, ab1, ab2, kb_raw, kb_s, m, mu, half_rho, cla_c, kap, dss,
              cap):
    """Curvature, path length and corner speed at each station of the cell; False where it leaves the track."""
    for i in range(h1 + h2):
        d, d1, d2 = blend(h1, h2, A0, A1, A2, i - h1)
        a = ab[i] + d
        if a < lo[i] or a > hi[i]:
            return False
        k_raw, stretch = frenet(a, ab1[i] + d1 / ds, ab2[i] + d2 / (ds * ds), kr[i], dkr[i])
        kap[i] = abs(kb_s[i] + k_raw - kb_raw[i])
        dss[i] = stretch * ds
        cap[i] = corner_limit(kap[i], m, mu, half_rho, cla_c)
    return True


@njit(cache=True)
def brake_back(u_exit, cnt, kap, dss, cap, grade, m, mu, rolling, half_rho, cla_c, cda_c, util, out):
    """Backward (flat-out braking) profile from the exit speed, as the QSS backward pass steps."""
    out[cnt] = u_exit
    for i in range(cnt - 1, -1, -1):
        vv = out[i + 1]
        kk = kap[i + 1] if i + 1 < cnt else kap[cnt - 1]
        gg = grade[i + 1] if i + 1 < cnt else grade[cnt - 1]
        f_grip = mu * (m * G + half_rho * cla_c * vv * vv)
        f_lat = m * vv * vv * kk
        f = util * np.sqrt(max(f_grip * f_grip - f_lat * f_lat, 0.0)) + half_rho * cda_c * vv * vv + rolling \
            + m * G * gg
        out[i] = min(cap[i], np.sqrt(max(vv * vv + 2.0 * f / m * dss[i], 0.0)))


@njit(cache=True)
def drive_fwd(u, cnt, kap, dss, cap, grade, zone, v_star, m, mu, rolling, eff, ice_w, mguk_w, half_rho, rear,
              cla_c, cda_c, cla_s, cda_s, out):
    out[0] = u
    for i in range(cnt):
        cla = cla_s if zone[i] else cla_c
        cda = cda_s if zone[i] else cda_c
        v2 = _drive_step(out[i], dss[i], v_star, m, kap[i], grade[i], cla, cda, mu, rolling, eff, ice_w, mguk_w,
                         half_rho, False, rear)
        out[i + 1] = np.sqrt(max(v2, VMIN * VMIN))
        if i + 1 < cnt:
            out[i + 1] = min(out[i + 1], cap[i + 1])


@njit(cache=True)
def interp_edge(row, um, u, nodes, du):
    """Value at speed u from the node values and the value at the state's top speed um (stored last)."""
    m = nodes.shape[0]
    if u >= um - 1e-9:
        return row[m]
    x = (u - nodes[0]) / du
    i = int(np.floor(x))
    if i < 0:
        return row[0]
    if i >= m - 1:
        return row[m - 1]
    lo_v = row[i]
    if lo_v >= INF:
        return INF
    if nodes[i + 1] <= um:
        hi_v = row[i + 1]
        if hi_v >= INF:
            return INF
        return lo_v + (x - i) * (hi_v - lo_v)
    return lo_v + (u - nodes[i]) / (um - nodes[i]) * (row[m] - lo_v)


@njit(cache=True)
def cell_time(u, cnt, f, back, dss, um_next, use_back):
    t = 0.0
    if use_back:
        for i in range(cnt):
            v0 = min(f[i], back[i])
            v1 = min(f[i + 1], back[i + 1])
            t += 2.0 * dss[i] / (v0 + v1)
    else:
        for i in range(cnt):
            t += 2.0 * dss[i] / (f[i] + f[i + 1])
    return t


@njit(cache=True, parallel=True)
def backward_step(V_next, UM_next, O, k, nk, h1, h2, kr, dkr, lo, hi, ab, ab1, ab2, kb_raw, kb_s, grade, zone, nodes,
                  du, D, ds, v_star, m, mu, rolling, eff, ice_w, mguk_w, half_rho, rear, cla_c, cda_c, cla_s, cda_s,
                  util):
    """Values and top speeds of the states entering cell k from those entering cell k+1."""
    J = O.shape[1]
    M = nodes.shape[0]
    W = 2 * D + 1
    cnt = h1 + h2
    V = np.full((J, W, M + 1), INF)
    UM = np.full((J, W), -1.0)
    km, kp = (k - 1) % nk, (k + 1) % nk
    for a in prange(J):
        kap = np.empty((W, MAXS))
        dss = np.empty((W, MAXS))
        cap = np.empty((W, MAXS))
        back = np.empty((W, MAXS + 1))
        ok = np.zeros(W, np.bool_)
        f = np.empty(MAXS + 1)
        for wb in range(W):
            b = a + wb - D
            if b < 0 or b >= J:
                continue
            umax = -1.0
            for wc in range(W):
                ok[wc] = False
                c = b + wc - D
                if c < 0 or c >= J or UM_next[b, wc] < 0:
                    continue
                if not cell_path(h1, h2, O[km, a], O[k, b], O[kp, c], ds, kr, dkr, lo, hi, ab, ab1, ab2, kb_raw, kb_s,
                                 m, mu, half_rho, cla_c, kap[wc], dss[wc], cap[wc]):
                    continue
                brake_back(UM_next[b, wc], cnt, kap[wc], dss[wc], cap[wc], grade, m, mu, rolling, half_rho, cla_c,
                           cda_c, util, back[wc])
                ok[wc] = True
                umax = max(umax, back[wc, 0])
            if umax < 0:
                continue
            UM[a, wb] = umax
            for mi in range(M + 1):
                u = nodes[mi] if mi < M else umax
                if mi < M and u > umax:
                    continue
                best = INF
                for wc in range(W):
                    if not ok[wc] or u > back[wc, 0] + 1e-9:
                        continue
                    drive_fwd(u, cnt, kap[wc], dss[wc], cap[wc], grade, zone, v_star, m, mu, rolling, eff, ice_w,
                              mguk_w, half_rho, rear, cla_c, cda_c, cla_s, cda_s, f)
                    um_next = UM_next[b, wc]
                    use_back = f[cnt] > um_next
                    u_exit = um_next if use_back else f[cnt]
                    val = interp_edge(V_next[b, wc], um_next, u_exit, nodes, du)
                    if val >= INF:
                        continue
                    t = cell_time(u, cnt, f, back[wc], dss[wc], um_next, use_back) + val
                    if t < best:
                        best = t
                V[a, wb, mi] = best
    return V, UM


@njit(cache=True)
def forward_choice(V_next, UM_next, O, k, nk, h1, h2, kr, dkr, lo, hi, ab, ab1, ab2, kb_raw, kb_s, grade, zone, a, b,
                   u, nodes, du, D, ds, v_star, m, mu, rolling, eff, ice_w, mguk_w, half_rho, rear, cla_c, cda_c,
                   cla_s, cda_s, util):
    """Best next knot offset from the state (a, b, u) entering cell k: offset, exit speed, cell time, value."""
    J = O.shape[1]
    W = 2 * D + 1
    cnt = h1 + h2
    km, kp = (k - 1) % nk, (k + 1) % nk
    kap = np.empty(MAXS)
    dss = np.empty(MAXS)
    cap = np.empty(MAXS)
    back = np.empty(MAXS + 1)
    f = np.empty(MAXS + 1)
    best, best_c, best_u, best_t = INF, -1, 0.0, 0.0
    for wc in range(W):
        c = b + wc - D
        if c < 0 or c >= J or UM_next[b, wc] < 0:
            continue
        if not cell_path(h1, h2, O[km, a], O[k, b], O[kp, c], ds, kr, dkr, lo, hi, ab, ab1, ab2, kb_raw, kb_s, m, mu,
                         half_rho, cla_c, kap, dss, cap):
            continue
        um_next = UM_next[b, wc]
        brake_back(um_next, cnt, kap, dss, cap, grade, m, mu, rolling, half_rho, cla_c, cda_c, util, back)
        if u > back[0] + 1e-6:
            continue
        drive_fwd(u, cnt, kap, dss, cap, grade, zone, v_star, m, mu, rolling, eff, ice_w, mguk_w, half_rho, rear,
                  cla_c, cda_c, cla_s, cda_s, f)
        use_back = f[cnt] > um_next
        u_exit = um_next if use_back else f[cnt]
        val = interp_edge(V_next[b, wc], um_next, u_exit, nodes, du)
        if val >= INF:
            continue
        t = cell_time(u, cnt, f, back, dss, um_next, use_back)
        if t + val < best:
            best, best_c, best_u, best_t = t + val, c, u_exit, t
    return best_c, best_u, best_t, best


def path_offsets(O, j_knots, h1s, h2s, n, start_station):
    """Offsets at every station from the chosen knot offsets (knots in the rotated order the DP ran in)."""
    nk = len(j_knots)
    a = np.empty(n)
    st = start_station
    for k in range(nk):
        A0, A1, A2 = O[k - 1, j_knots[k - 1]], O[k, j_knots[k]], O[(k + 1) % nk, j_knots[(k + 1) % nk]]
        for i in range(h1s[k] + h2s[k]):
            a[(st + i) % n] = blend(h1s[k], h2s[k], A0, A1, A2, i - h1s[k])[0]
        st += h1s[k] + h2s[k]
    return a
