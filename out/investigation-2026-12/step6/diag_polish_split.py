"""Split the polish's 0.39 s: the lap sim's speed passes on the collocation's own path and curvature (scratch)."""
import pickle
from pathlib import Path

import numpy as np

from parc_ferme.core import track as T
from parc_ferme.sim import global_line as GL
from parc_ferme.sim.lapsim import deploy_threshold, kernel_args, qss_speed, simulate

here = Path(__file__).parent
ctx = pickle.loads((here / "context.pkl").read_bytes())
ref, zones, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
n, ds = len(ref.s), ref.ds
base = T.min_curvature_offsets(ref, width, 0.3)
mc = T.line_from_offsets(ref, base, "mc")
v_star = deploy_threshold(mc, car, np.interp(mc.s / mc.length, ref.s / ref.length, zones.astype(float), period=1.0))
lo, hi = T.offset_bounds(ref, width, 0.3)
kr, dkr = GL.reference_frame(ref)
grade = ref.grade()
g = np.load(here / "colloc_car0_mc_0.0013.npz")  # the polish from the min-curvature line, with its speeds
N, K, V = g["a"], g["K"], g["V"]
print(f"NLP own lap {float(g['T']):.4f} s")


def qss_lap(k, step):
    v = qss_speed(np.abs(k), grade, step, *kernel_args(car, zones.astype(float)), v_star)
    return float(np.sum(2 * step / (v + np.roll(v, -1)))), v


n1 = (np.roll(N, -1) - np.roll(N, 1)) / (2 * ds)
n2 = (np.roll(N, -1) - 2 * N + np.roll(N, 1)) / ds ** 2
k_geo, stretch = GL.frenet(N, n1, n2, kr, dkr)
w = T._window(ds, T.LINE_SMOOTH_M)
t_K, v_K = qss_lap(K, stretch * ds)
t_geo, _ = qss_lap(k_geo, stretch * ds)
t_geo_s, _ = qss_lap(T.periodic_savgol(k_geo, w, 2), stretch * ds)
line = T.line_from_offsets(ref, N, "polished")
sim = simulate(line, car, GL._on_line(line, ref, zones), v_star).lap_time
print(f"QSS on the NLP's stations: its curvature K {t_K:.4f} s; the path's own (from N) raw {t_geo:.4f} s, "
      f"smoothed {t_geo_s:.4f} s; lap sim on the built line {sim:.4f} s (all at v* {v_star * 3.6:.1f} km/h)")
print(f"|K - k_geo|: mean {np.mean(np.abs(K - k_geo)):.2e}, max {np.max(np.abs(K - k_geo)):.2e}; "
      f"|dK| max {np.max(np.abs(np.diff(K))):.2e} (limit {GL.RATE_LIMIT * ds:.2e})")
# where the QSS on the NLP's own path differs from the NLP, section by section (same stations, no mapping)
seg = np.linspace(0, n, 25).astype(int)
t_nlp = ds * stretch / V
t_qss = 2 * stretch * ds / (v_K + np.roll(v_K, -1))
print(" from_m    to_m   t_nlp   t_qss    diff  vmin_nlp vmin_qss  vmax_nlp vmax_qss")
for i0, i1 in zip(seg[:-1], seg[1:], strict=True):
    idx = np.arange(i0, i1)
    print(f"{ref.s[i0]:7.0f} {ref.s[i1 - 1]:7.0f} {t_nlp[idx].sum():7.3f} {t_qss[idx].sum():7.3f} "
          f"{t_nlp[idx].sum() - t_qss[idx].sum():+7.3f} {3.6 * V[idx].min():9.1f} {3.6 * v_K[idx].min():8.1f} "
          f"{3.6 * V[idx].max():9.1f} {3.6 * v_K[idx].max():8.1f}")
np.savez(here / "diag_polish_split.npz", V=V, v_K=v_K, K=K, k_geo=k_geo, stretch=stretch)
