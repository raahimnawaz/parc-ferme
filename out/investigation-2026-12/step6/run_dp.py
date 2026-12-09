"""Run the DP prototype for car0 on Barcelona and compare it with the min-curvature line (scratch).
usage: run_dp.py context.pkl knot_pts J D [du]"""
import pickle
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import dp_proto as dp  # noqa: E402

from parc_ferme.core.track import Registration, line_from_offsets, min_curvature_offsets, offset_bounds  # noqa: E402
from parc_ferme.sim.lapsim import deploy_threshold, kernel_args, simulate  # noqa: E402
from parc_ferme.sim.model import _on_line  # noqa: E402
from parc_ferme.sim.raceline import OffsetLapTime, mask_runs, periodic_basis  # noqa: E402

ctx = pickle.loads(Path(sys.argv[1]).read_bytes())
knot_pts, J, D = int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
du = float(sys.argv[5]) if len(sys.argv) > 5 else 1.0
ref, zones_ref, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
n = len(ref.s)
lo, hi = offset_bounds(ref, width, 0.3)
a_mc = min_curvature_offsets(ref, width, 0.3)
mc = line_from_offsets(ref, a_mc, f"{ref.name} min-curvature")
share = np.interp(mc.s / mc.length, ref.s / ref.length, zones_ref.astype(float), period=1.0)
v_star = deploy_threshold(mc, car, share)
lap_mc = simulate(mc, car, _on_line(mc, ref, zones_ref))
objective = OffsetLapTime(ref, car, zones_ref, v_star, start=a_mc)
print(f"min-curvature line: {mc.length:.1f} m, lap {lap_mc.lap_time:.4f} s, search objective {objective(a_mc):.4f} s, "
      f"v* {v_star * 3.6:.1f} km/h")

knots = np.arange(0, n, knot_pts)
nk = len(knots)
nx, ny = ref.normals()
step = (hi - lo)[knots] / (J - 1)
O = lo[knots, None] + step[:, None] * np.arange(J)[None, :]
X = ref.x[knots, None] + O * nx[knots, None]
Y = ref.y[knots, None] + O * ny[knots, None]
Z = np.zeros(nk) if ref.z is None else ref.z[knots].astype(float)
zone = zones_ref[knots].astype(np.bool_)
da = np.abs(np.diff(np.r_[a_mc[knots], a_mc[knots[0]]])) / step
print(f"lateral step {step.min():.2f}-{step.max():.2f} m; min-curvature line moves up to {da.max():.1f} steps per knot "
      f"(99th pct {np.percentile(da, 99):.1f}); allowed {D}")
nodes = np.arange(10.0, 105.0 + 1e-9, du)
cla, cda, cla_z, cda_z, mass, mu, rolling, eff, ice_w, mguk_w, half_rho, _, rear = kernel_args(car, np.array([0., 1.]))
args = (v_star, float(mass[0]), float(mu), float(rolling[0]), float(eff), float(ice_w), float(mguk_w[0]),
        float(half_rho), rear, float(cla[0]), float(cda[0]), float(cla_z[1]), float(cda_z[1]), 1.0)

main = max(mask_runs(zones_ref), key=len)
k0 = int(np.argmin(np.abs(knots - main[len(main) // 2])))
order = np.r_[np.arange(k0, nk), np.arange(0, k0)]
snap = np.clip(np.round((a_mc[knots] - lo[knots]) / step), 0, J - 1).astype(int)
ja, jb = snap[order[-1]], snap[order[0]]
tr = lap_mc.trace
u_start = float(np.interp(ref.lap_distance(ref.s[knots[k0]]) / ref.length, tr.distance / mc.length, tr.v_kph / 3.6,
                          period=1.0))
print(f"start at knot {k0} ({ref.lap_distance(ref.s[knots[k0]]):.0f} m from the line), offsets {ja}->{jb}, "
      f"{u_start * 3.6:.1f} km/h; {nk} knots, {J} offsets, steps +-{D}, {len(nodes)} speeds")

Xo, Yo, Zo, zo = X[order], Y[order], Z[order], zone[order]
W = 2 * D + 1
zone_end = main[-1]
rest_m = float((zone_end - knots[k0]) % n * ref.ds)
for it in range(4):
    t0 = time.time()
    V_end = np.full((J, W, len(nodes)), dp.INF)
    if it == 0:  # first pass: any end speed, to find the speed the lap returns with
        V_end[ja, jb - ja + D, :] = 0.0
    else:  # finishing slower than the start costs the time the deficit loses over the rest of the straight
        V_end[ja, jb - ja + D, :] = np.maximum(u_start - nodes, 0.0) * rest_m / u_start ** 2
    Vs = [None] * (nk + 1)
    Vs[nk] = V_end
    for kk in range(nk - 1, -1, -1):
        Vs[kk] = dp.backward_step(Vs[kk + 1], Xo, Yo, Zo, zo, kk, nk, nodes, du, D, *args)
    took = time.time() - t0
    row = Vs[0][ja, jb - ja + D]
    ok = nodes[row < dp.INF]
    print(f"pass {it}: backward {took:.1f} s; start state feasible at {ok.min() * 3.6 if len(ok) else -1:.0f}-"
          f"{ok.max() * 3.6 if len(ok) else -1:.0f} km/h", flush=True)
    if it == 0 and u_start > ok.max():
        u_start = float(ok.max())
    a, b, u = ja, jb, u_start
    js, us, total = [b], [u], 0.0
    for kk in range(nk):
        c, un, t, val = dp.forward_choice(Vs[kk + 1], Xo, Yo, Zo, zo, kk, nk, a, b, u, nodes, du, D, *args)
        if c < 0:
            raise RuntimeError(f"no feasible move at cell {kk}")
        total += t
        a, b, u = b, c, un
        js.append(c)
        us.append(u)
    print(f"        DP lap {total:.4f} s, ends at ({a},{b}) for ({ja},{jb}), {u * 3.6:.1f} km/h for "
          f"{u_start * 3.6:.1f}", flush=True)
    if it > 0 and abs(u - u_start) < 0.05:
        break
    u_start = u
j_knots = np.empty(nk, int)
j_knots[order] = np.array(js[:-1])
a_knots = O[np.arange(nk), j_knots]


def arc_spline(P, step_m=0.25):
    """Points along the arc spline through the closed polygon P, as the DP's cells draw it."""
    out = []
    m = len(P)
    for k in range(m):
        p0, p1, p2 = P[k - 1], P[k], P[(k + 1) % m]
        u1, u2 = p1 - p0, p2 - p1
        l1, l2 = np.hypot(*u1), np.hypot(*u2)
        u1, u2 = u1 / l1, u2 / l2
        d = 0.5 * min(l1, l2)
        turn = np.arctan2(u1[0] * u2[1] - u1[1] * u2[0], u1 @ u2)
        a, b = p1 - u1 * d, p1 + u2 * d
        if abs(turn) > 1e-9:
            r = d / np.tan(0.5 * abs(turn))
            left = np.array([-u1[1], u1[0]]) * np.sign(turn)
            centre = a + left * r
            phi0 = np.arctan2(*(a - centre)[::-1])
            phis = phi0 + np.sign(turn) * np.linspace(0.0, abs(turn), max(2, int(r * abs(turn) / step_m)))
            out.append(centre + r * np.c_[np.cos(phis), np.sin(phis)])
        else:
            out.append(np.array([a, b]))
        # straight along the outgoing chord to the next cell's arc
        l3 = np.hypot(*(P[(k + 2) % m] - p2))
        a_next = p2 - u2 * 0.5 * min(l2, l3)
        gap = np.hypot(*(a_next - b))
        out.append(b + np.outer(np.linspace(0.0, 1.0, max(2, int(gap / step_m)))[1:-1], a_next - b))
    return np.vstack(out)


pts = arc_spline(np.c_[X[np.arange(nk), j_knots], Y[np.arange(nk), j_knots]])
s_p, lat = Registration.identity().project(ref, pts[:, 0], pts[:, 1])
o = np.argsort(s_p)
a_dp = np.clip(np.interp(ref.s, s_p[o], lat[o], period=ref.length), lo, hi)
seg = np.hypot(*np.diff(np.r_[pts, pts[:1]], axis=0).T)
print(f"arc spline {seg.sum():.1f} m")
line = line_from_offsets(ref, a_dp, f"{ref.name} dp")
lap = simulate(line, car, _on_line(line, ref, zones_ref))
print(f"DP line: {line.length:.1f} m, simulated lap {lap.lap_time:.4f} s (v* {lap.deploy_below_kph:.1f} km/h), "
      f"search objective {objective(a_dp):.4f} s")
out = Path(sys.argv[1]).with_name(f"dp_{knot_pts}_{J}_{D}_{du:g}.npz")
np.savez(out, a_dp=a_dp, a_knots=a_knots, knots=knots, lap=lap.lap_time, dp_lap=total, us=np.array(us))
print("wrote", out)
