"""Where does the collocation's own lap time (73.12 s) part from the lap sim's on the line built from it (73.41 s)?
(scratch, Barcelona car0, the polish from the min-curvature line at rate 1.3e-3)"""
import pickle
from pathlib import Path

import numpy as np

from parc_ferme.core import track as T
from parc_ferme.sim import global_line as GL
from parc_ferme.sim.lapsim import deploy_threshold, simulate

here = Path(__file__).parent
ctx = pickle.loads((here / "context.pkl").read_bytes())
ref, zones, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
n, ds = len(ref.s), ref.ds
base = T.min_curvature_offsets(ref, width, 0.3)
mc = T.line_from_offsets(ref, base, "mc")
v_star = deploy_threshold(mc, car, np.interp(mc.s / mc.length, ref.s / ref.length, zones.astype(float), period=1.0))
d = np.load(here / "colloc_car0_mc_0.0013.npz")
N, V, K, T_nlp = d["a"], d["V"], d["K"], float(d["T"])
kr, dkr = GL.reference_frame(ref)
n1 = (np.roll(N, -1) - np.roll(N, 1)) / (2 * ds)
stretch = np.sqrt((1 - N * kr) ** 2 + n1 ** 2)
dt_nlp = ds * 0.5 * (stretch / V + np.roll(stretch / V, -1))  # trapezoid of sfac / v between stations
print(f"NLP: T {T_nlp:.4f} s, from N's stretch {np.sum(ds * stretch / V):.4f} s; path {np.sum(ds * stretch):.1f} m")

line = T.line_from_offsets(ref, N, "polished")
lap = simulate(line, car, GL._on_line(line, ref, zones), v_star)
print(f"built line {line.length:.1f} m, lap sim {lap.lap_time:.4f} s at the NLP's v* {v_star * 3.6:.1f} km/h; "
      f"re-solved v*: {simulate(line, car, GL._on_line(line, ref, zones)).lap_time:.4f} s")

# carry the built line's speed, curvature and time to the reference's stations
s_l, _ = T.Registration.identity().project(ref, line.x, line.y)
o = np.argsort(s_l)
tr = lap.trace
f_ref = ref.lap_distance(ref.s) / ref.length
v_line = np.interp(f_ref, tr.distance.to_numpy() / line.length, tr.v_kph.to_numpy() / 3.6, period=1.0)
k_line = np.interp(ref.s, s_l[o], line.kappa[o], period=ref.length)
# cumulative time on the built line by its own points, then by reference s
cum = np.r_[0.0, np.cumsum(tr.t_step.to_numpy())[:-1]]  # trace is in timing-line order
s_trace = np.interp(tr.distance.to_numpy() / line.length, f_ref[np.argsort(f_ref)], ref.s[np.argsort(f_ref)])
order = np.argsort(s_trace)
cum_ref = np.interp(ref.s, s_trace[order], cum[order], period=ref.length)
cum_nlp = np.cumsum(dt_nlp)
seg = np.linspace(0, n, 25).astype(int)
print(" from_m    to_m   nlp_m  line_m  t_nlp  t_line   diff  vmin_nlp vmin_line  kmax_nlp kmax_line")
for i0, i1 in zip(seg[:-1], seg[1:], strict=True):
    idx = np.arange(i0, i1)
    t_n = float(np.sum(dt_nlp[idx]))
    t_l = float(np.sum(2 * ds * stretch[idx] / (v_line[idx] + np.roll(v_line, -1)[idx])))
    print(f"{ref.s[i0]:7.0f} {ref.s[i1 - 1]:7.0f} {np.sum(ds * stretch[idx]):7.1f} {'':>6} {t_n:6.3f} {t_l:6.3f} "
          f"{t_n - t_l:+7.3f} {3.6 * V[idx].min():9.1f} {3.6 * v_line[idx].min():9.1f} {np.abs(K[idx]).max():9.4f} "
          f"{np.abs(k_line[idx]).max():9.4f}")
print(f"sum of the per-section times on the line's speeds over N's stretch: "
      f"{np.sum(2 * ds * stretch / (v_line + np.roll(v_line, -1))):.4f} s")
np.savez(here / "diag_polish_gap.npz", v_line=v_line, k_line=k_line, V=V, K=K, stretch=stretch)
