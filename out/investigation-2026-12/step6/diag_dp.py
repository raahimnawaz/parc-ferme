"""Where the DP's own lap and the lap sim on the built line disagree (scratch).
usage: diag_dp.py context.pkl dp.npz J"""
import pickle
import sys
from pathlib import Path

import numpy as np

from parc_ferme.core.track import line_from_offsets, min_curvature_offsets, offset_bounds
from parc_ferme.sim.lapsim import simulate
from parc_ferme.sim.model import _on_line

ctx = pickle.loads(Path(sys.argv[1]).read_bytes())
r = np.load(sys.argv[2])
ref, zones_ref, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
n = len(ref.s)
knots, a_knots, us = r["knots"], r["a_knots"], r["us"]
nk = len(knots)
a_dp = r["a_dp"]
line = line_from_offsets(ref, a_dp, "dp")
lap = simulate(line, car, _on_line(line, ref, zones_ref))
mc = line_from_offsets(ref, min_curvature_offsets(ref, width, 0.3), "mc")
lap_mc = simulate(mc, car, _on_line(mc, ref, zones_ref))
nx, ny = ref.normals()
X, Y = ref.x[knots] + a_knots * nx[knots], ref.y[knots] + a_knots * ny[knots]
# polygon turning per knot -> Menger curvature
P = np.c_[X, Y]
p0, p1, p2 = np.roll(P, 1, 0), P, np.roll(P, -1, 0)
l1, l2, l3 = (np.linalg.norm(p1 - p0, axis=1), np.linalg.norm(p2 - p1, axis=1), np.linalg.norm(p2 - p0, axis=1))
cross = (p1 - p0)[:, 0] * (p2 - p1)[:, 1] - (p1 - p0)[:, 1] * (p2 - p1)[:, 0]
dot = np.sum((p1 - p0) * (p2 - p1), axis=1)
turn = np.arctan2(cross, dot)
k_dp = np.tan(0.5 * turn) / (0.5 * np.minimum(l1, l2))
print(f"polygon length {np.sum(l2):.1f} m; built line {line.length:.1f} m; min-curvature {mc.length:.1f} m")
f_knot = ref.lap_distance(ref.s[knots]) / ref.length
f_line = line.lap_distance(line.s) / line.length
k_line = np.interp(f_knot, np.sort(f_line), line.kappa[np.argsort(f_line)], period=1.0)
tr = lap.trace
v_line = np.interp(f_knot, tr.distance / line.length, tr.v_kph, period=1.0)
trm = lap_mc.trace
v_mc = np.interp(f_knot, trm.distance / mc.length, trm.v_kph, period=1.0)
order_start = int(np.argmin(np.abs(np.r_[knots] - knots[10])))
# us is in rotated order starting at the start knot; recover its knot index
k0 = None
for cand in range(nk):
    if np.isclose(us[0], us[0]):
        pass
print("dp speeds stored in rotated order; first", us[0] * 3.6)
# the weave: second difference of the knot offsets on straights
d2 = np.roll(a_knots, -1) - 2 * a_knots + np.roll(a_knots, 1)
zk = zones_ref[knots]
print(f"knot offset second difference in zones: rms {np.sqrt(np.mean(d2[zk] ** 2)):.3f} m, "
      f"outside {np.sqrt(np.mean(d2[~zk] ** 2)):.3f} m")
print(f"|curvature| in zones: polygon rms {np.sqrt(np.mean(k_dp[zk] ** 2)):.5f}, built line rms "
      f"{np.sqrt(np.mean(k_line[zk] ** 2)):.5f} 1/m")
# per-section time: lap sim on the built line vs min-curvature, by lap fraction bins of 5 %
t_line = np.interp(np.linspace(0, 1, 21), np.r_[tr.distance / line.length, 1.0], np.r_[tr.t, lap.lap_time])
t_mc = np.interp(np.linspace(0, 1, 21), np.r_[trm.distance / mc.length, 1.0], np.r_[trm.t, lap_mc.lap_time])
print("section time, built DP line minus min-curvature [s] per 5 % of the lap:")
print(np.round(np.diff(t_line) - np.diff(t_mc), 3))
# biggest disagreements in curvature between polygon (DP's model) and built line
diff = np.abs(k_line) - np.abs(k_dp)
worst = np.argsort(-diff)[:12]
for i in sorted(worst):
    print(f"knot {i:3d} at {f_knot[i] * ref.length:6.0f} m: |k| DP {abs(k_dp[i]):.4f} built {abs(k_line[i]):.4f} "
          f"(R {1 / max(abs(k_dp[i]), 1e-9):6.0f} vs {1 / max(abs(k_line[i]), 1e-9):6.0f} m); v built {v_line[i]:.0f} "
          f"mc {v_mc[i]:.0f} km/h; zone {bool(zk[i])}")
