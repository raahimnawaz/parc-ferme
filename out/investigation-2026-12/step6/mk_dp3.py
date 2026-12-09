from pathlib import Path
s = Path("dp2.py").read_text()
s = s.replace('''"""DP over a lateral grid at knots, scored on the path it builds at the reference's 2 m stations (scratch, v2).''',
'''"""DP over a lateral grid of corrections to a base line at knots, scored at the reference's 2 m stations (scratch, v3).

The path is the base line's offsets plus a correction drawn like v2's path (offset polygon through the knots,
corners rounded by tangent parabolas), so a zero correction is the base line exactly. Curvature at a station is the
base line's, smoothed as the built line's is, plus the change the correction makes to the raw (Frenet) curvature.''')
old = s[s.index("@njit(cache=True)\ndef cell_path"):s.index("@njit(cache=True)\ndef brake_back")]
new = '''@njit(cache=True)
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


'''
s = s.replace(old, new)
reps = [
('''def backward_step(V_next, UM_next, O, k, nk, h1, h2, kr, dkr, lo, hi, grade, zone, nodes, du, D, ds, v_star, m, mu,
                  rolling, eff, ice_w, mguk_w, half_rho, rear, cla_c, cda_c, cla_s, cda_s, util):''',
'''def backward_step(V_next, UM_next, O, k, nk, h1, h2, kr, dkr, lo, hi, ab, ab1, ab2, kb_raw, kb_s, grade, zone, nodes,
                  du, D, ds, v_star, m, mu, rolling, eff, ice_w, mguk_w, half_rho, rear, cla_c, cda_c, cla_s, cda_s,
                  util):'''),
('''                if not cell_path(h1, h2, O[km, a], O[k, b], O[kp, c], ds, kr, dkr, lo, hi, m, mu, half_rho, cla_c,
                                 kap[wc], dss[wc], cap[wc]):''',
'''                if not cell_path(h1, h2, O[km, a], O[k, b], O[kp, c], ds, kr, dkr, lo, hi, ab, ab1, ab2, kb_raw, kb_s,
                                 m, mu, half_rho, cla_c, kap[wc], dss[wc], cap[wc]):'''),
('''def forward_choice(V_next, UM_next, O, k, nk, h1, h2, kr, dkr, lo, hi, grade, zone, a, b, u, nodes, du, D, ds,
                   v_star, m, mu, rolling, eff, ice_w, mguk_w, half_rho, rear, cla_c, cda_c, cla_s, cda_s, util):''',
'''def forward_choice(V_next, UM_next, O, k, nk, h1, h2, kr, dkr, lo, hi, ab, ab1, ab2, kb_raw, kb_s, grade, zone, a, b,
                   u, nodes, du, D, ds, v_star, m, mu, rolling, eff, ice_w, mguk_w, half_rho, rear, cla_c, cda_c,
                   cla_s, cda_s, util):'''),
('''        if not cell_path(h1, h2, O[km, a], O[k, b], O[kp, c], ds, kr, dkr, lo, hi, m, mu, half_rho, cla_c, kap, dss,
                         cap):''',
'''        if not cell_path(h1, h2, O[km, a], O[k, b], O[kp, c], ds, kr, dkr, lo, hi, ab, ab1, ab2, kb_raw, kb_s, m, mu,
                         half_rho, cla_c, kap, dss, cap):'''),
]
for a, b in reps:
    assert s.count(a) == 1, a[:60]
    s = s.replace(a, b)
Path("dp3.py").write_text(s)

r = Path("run_dp2.py").read_text()
reps = [
("import dp2  # noqa: E402", "import dp3 as dp2  # noqa: E402"),
("from parc_ferme.core.track import line_from_offsets, min_curvature_offsets, offset_bounds  # noqa: E402",
 "from parc_ferme.core.track import (_window, line_from_offsets, min_curvature_offsets, offset_bounds,  # noqa: E402\n"
 "                                   periodic_savgol)"),
('''grade = ref.grade()
''', '''grade = ref.grade()
ab = a_mc
ab1 = (np.roll(ab, -1) - np.roll(ab, 1)) / (2 * ds)
ab2 = (np.roll(ab, -1) - 2 * ab + np.roll(ab, 1)) / ds ** 2
q = 1 - ab * kr
kb_raw = (q * (q * kr + ab2) + ab1 * (2 * ab1 * kr + ab * dkr)) / (q * q + ab1 * ab1) ** 1.5
kb_s = periodic_savgol(kb_raw, _window(ds, 16.0), 2)
'''),
('''step = (hi - lo)[knots] / (J - 1)
O_all = lo[knots, None] + step[:, None] * np.arange(J)[None, :]''', '''step = (hi - lo)[knots] / (J - 1)
j0 = np.clip(np.round((ab[knots] - lo[knots]) / step), 0, J - 1)
O_all = step[:, None] * (np.arange(J)[None, :] - j0[:, None])  # corrections; zero at j0'''),
('''cells = {name: np.zeros((nk, MAXS)) for name in ("kr", "dkr", "lo", "hi", "grade")}''',
 '''names = ("kr", "dkr", "lo", "hi", "ab", "ab1", "ab2", "kb_raw", "kb_s", "grade")
cells = {name: np.zeros((nk, MAXS)) for name in names}'''),
('''    for name, arr in (("kr", kr), ("dkr", dkr), ("lo", lo), ("hi", hi), ("grade", grade)):''',
 '''    for name, arr in zip(names, (kr, dkr, lo, hi, ab, ab1, ab2, kb_raw, kb_s, grade), strict=True):'''),
('''snap = np.clip(np.round((a_mc[knots] - lo[knots]) / step), 0, J - 1).astype(int)[order]''',
 '''snap = j0.astype(int)[order]'''),
('''    return (O, k, nk, int(h1s[k]), int(h2s[k]), cells["kr"][k], cells["dkr"][k], cells["lo"][k], cells["hi"][k],
            cells["grade"][k], zone_c[k])''',
 '''    return (O, k, nk, int(h1s[k]), int(h2s[k]), *(cells[name][k] for name in names), zone_c[k])'''),
('''a_dp = dp2.path_offsets(O, j_rot, h1s, h2s, n, start_station)''',
 '''a_dp = ab + dp2.path_offsets(O, j_rot, h1s, h2s, n, start_station)'''),
('''out = Path(sys.argv[1]).with_name(f"dp2_{car_key}_{knot_pts}_{J}_{D}_{du:g}.npz")''',
 '''out = Path(sys.argv[1]).with_name(f"dp3_{car_key}_{knot_pts}_{J}_{D}_{du:g}.npz")'''),
]
for a, b in reps:
    assert r.count(a) == 1, a[:60]
    r = r.replace(a, b)
Path("run_dp3.py").write_text(r)
print("written")
