"""Where the polish's 0.39 s goes (scratch). (1) The lap sim's QSS kernel on the collocation's own curvature and
steps, refined from 2 m to 0.25 m: does the kernel's explicit first-order step account for the gap to the
collocation's trapezoidal one? (2) The same refinement on the built line. (3) The built line's curvature against the
collocation's, mapped through the reference."""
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
g = np.load(here / "colloc_car0_mc_0.0013.npz")
N, K, V = g["a"], g["K"], g["V"]
kr, dkr = GL.reference_frame(ref)
n1 = (np.roll(N, -1) - np.roll(N, 1)) / (2 * ds)
n2 = (np.roll(N, -1) - 2 * N + np.roll(N, 1)) / ds ** 2
_, stretch = GL.frenet(N, n1, n2, kr, dkr)
grade = ref.grade()


def up(x, f):
    """x at f times as many points, linear and periodic."""
    m = len(x)
    t = np.arange(m * f) / f
    return np.interp(t, np.arange(m + 1), np.r_[x, x[0]])


def qss_lap(k, step, gr, zn):
    v = qss_speed(np.abs(k), gr, step, *kernel_args(car, zn), v_star)
    return float(np.sum(2 * step / (v + np.roll(v, -1))))


print(f"collocation's own lap {float(g['T']):.4f} s, v* {3.6 * v_star:.1f} km/h")
print("QSS kernel on the collocation's curvature K and its steps:")
for f in (1, 2, 4, 8):
    t = qss_lap(up(K, f), up(stretch, f) * ds / f, up(grade, f), up(zones.astype(float), f))
    print(f"  step {ds / f:5.3f} m: {t:.4f} s", flush=True)
line = T.line_from_offsets(ref, N, "polished")
zl = GL._on_line(line, ref, zones).astype(float)
print(f"lap sim on the built line ({line.length:.1f} m): {simulate(line, car, zl > 0.5, v_star).lap_time:.4f} s")
gl = line.grade() if hasattr(line, "grade") else np.zeros(len(line.s))
print("QSS kernel on the built line's curvature and steps:")
for f in (1, 2, 4, 8):
    t = qss_lap(up(line.kappa, f), np.full(len(line.s) * f, line.ds / f), up(gl, f), up(zl, f))
    print(f"  step {line.ds / f:5.3f} m: {t:.4f} s", flush=True)
# the built line's curvature on the reference's stations, through each line point's projection
s_l, _ = T.Registration.identity().project(ref, line.x, line.y)
o = np.argsort(s_l)
k_line = np.interp(ref.s, s_l[o], np.abs(line.kappa)[o], period=ref.length)
dk = k_line - np.abs(K)
print(f"|built line's k| - |K| on the reference's stations: mean {dk.mean():+.2e}, rms {np.sqrt(np.mean(dk ** 2)):.2e}, "
      f"max {dk.max():+.2e}, min {dk.min():+.2e}")
t_k = qss_lap(np.abs(K), stretch * ds, grade, zones.astype(float))
t_kl = qss_lap(k_line, stretch * ds, grade, zones.astype(float))
print(f"QSS at 2 m on the collocation's stations and steps: its K {t_k:.4f} s, the built line's curvature {t_kl:.4f} s")
# odd-even content: the part of K a [1, 2, 1] / 4 average removes
r = K - (np.roll(K, 1) + 2 * K + np.roll(K, -1)) / 4
print(f"K's station-to-station zigzag (K minus its 1-2-1 average): rms {np.sqrt(np.mean(r ** 2)):.2e}, "
      f"max {np.abs(r).max():.2e}; reference's: rms "
      f"{np.sqrt(np.mean((kr - (np.roll(kr, 1) + 2 * kr + np.roll(kr, -1)) / 4) ** 2)):.2e}")
t_k121 = qss_lap((np.roll(np.abs(K), 1) + 2 * np.abs(K) + np.roll(np.abs(K), -1)) / 4, stretch * ds, grade,
                 zones.astype(float))
print(f"QSS at 2 m on K's 1-2-1 average: {t_k121:.4f} s")
seg = np.linspace(0, n, 25).astype(int)
v_k = qss_speed(np.abs(K), grade, stretch * ds, *kernel_args(car, zones.astype(float)), v_star)
v_kl = qss_speed(k_line, grade, stretch * ds, *kernel_args(car, zones.astype(float)), v_star)
print(" from_m    to_m  t_K     t_line   diff   kmax_K  kmax_line  rms dk")
for i0, i1 in zip(seg[:-1], seg[1:], strict=True):
    idx = np.arange(i0, i1)
    a = np.sum(2 * stretch[idx] * ds / (v_k[idx] + np.roll(v_k, -1)[idx]))
    b = np.sum(2 * stretch[idx] * ds / (v_kl[idx] + np.roll(v_kl, -1)[idx]))
    print(f"{ref.s[i0]:7.0f} {ref.s[i1 - 1]:7.0f} {a:7.3f} {b:7.3f} {b - a:+7.3f} {np.abs(K[idx]).max():8.4f} "
          f"{k_line[idx].max():8.4f} {np.sqrt(np.mean(dk[idx] ** 2)):.1e}")
np.savez(here / "diag_polish_converge.npz", k_line=k_line, K=K, s_ref=ref.s)
