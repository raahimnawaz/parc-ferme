"""Does the grid's own model rate the polished line, snapped onto the grid, faster than the line the grid chose?
If so the search, not the model, loses it (scratch, Barcelona car0)."""
import pickle
from pathlib import Path

import numpy as np

from parc_ferme.core import track as T
from parc_ferme.sim import global_line as GL
from parc_ferme.sim.lapsim import deploy_threshold, kernel_args, qss_speed, simulate
from parc_ferme.sim.raceline import OffsetLapTime, mask_runs

here = Path(__file__).parent
ctx = pickle.loads((here / "context.pkl").read_bytes())
ref, zones, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
n, ds = len(ref.s), ref.ds
lo, hi = T.offset_bounds(ref, width, 0.3)
base = T.min_curvature_offsets(ref, width, 0.3)
mc = T.line_from_offsets(ref, base, "mc")
v_star = deploy_threshold(mc, car, np.interp(mc.s / mc.length, ref.s / ref.length, zones.astype(float), period=1.0))
objective = OffsetLapTime(ref, car, zones, v_star, start=base)
kr, dkr = GL.reference_frame(ref)
b1 = (np.roll(base, -1) - np.roll(base, 1)) / (2 * ds)
b2 = (np.roll(base, -1) - 2 * base + np.roll(base, 1)) / ds ** 2
kb_raw, _ = GL.frenet(base, b1, b2, kr, dkr)
kb_s = T.periodic_savgol(kb_raw, T._window(ds, T.LINE_SMOOTH_M), 2)
grade = ref.grade()


def model_lap(a, smooth=False):
    """The grid's model of the lap on offsets a (derivatives by central differences), as a closed QSS lap."""
    a1 = (np.roll(a, -1) - np.roll(a, 1)) / (2 * ds)
    a2 = (np.roll(a, -1) - 2 * a + np.roll(a, 1)) / ds ** 2
    k_raw, stretch = GL.frenet(a, a1, a2, kr, dkr)
    k = T.periodic_savgol(k_raw, T._window(ds, T.LINE_SMOOTH_M), 2) if smooth else kb_s + k_raw - kb_raw
    dss = stretch * ds
    v = qss_speed(np.abs(k), grade, dss, *kernel_args(car, zones.astype(float)), v_star)
    return float(np.sum(2 * dss / (v + np.roll(v, -1))))


def sim_lap(a):
    line = T.line_from_offsets(ref, a, "x")
    return simulate(line, car, GL._on_line(line, ref, zones), v_star).lap_time


# the grid as grid_line lays it out
line = T.line_from_offsets(ref, base, "base")
tr = simulate(line, car, GL._on_line(line, ref, zones), v_star).trace
v_base = np.interp(ref.lap_distance(ref.s) / ref.length, tr.distance.to_numpy() / line.length,
                   tr.v_kph.to_numpy() / 3.6, period=1.0)
fast = max(mask_runs(v_base >= 0.9 * v_base.max()), key=len)
pts, J, D = 10, GL.OFFSETS, GL.MAX_STEP
first = int(fast[len(fast) // 2])
knots = (first + np.arange(0, n - pts // 2, pts)) % n
gaps = np.diff(np.r_[knots, knots[0] + n]) % n
centre = J // 2
step = (hi - lo)[knots] / (J - 1)

a_dp, own = GL.grid_line(ref, car, zones, width, 0.3, v_star, base)
a_pol = np.load(here / "colloc_car0_mc_0.0013.npz")["a"]

corr = (a_pol - base)[knots]
j = np.clip(np.round(corr / step).astype(int) + centre, 0, J - 1)
print(f"polished line's correction at the knots: {corr.min():+.2f}..{corr.max():+.2f} m; grid reaches "
      f"{-step.max() * centre:+.2f}..{step.min() * (J - 1 - centre):+.2f} m; clipped knots "
      f"{int(np.sum(np.abs(corr) > step * centre))}")
print(f"at the closing knots: {corr[-1]:+.2f}, {corr[0]:+.2f} m (the grid holds them at 0)")
j[0] = j[-1] = centre
moves = np.abs(np.diff(np.r_[j, j[0]]))
print(f"largest move between knots {moves.max()} steps (grid allows {D}); knots over: {int(np.sum(moves > D))}")
values = step * (j - centre)
out = np.empty(n)
out[(first + np.arange(n)) % n] = GL.corrections(values, gaps)
a_proj = base + out
print(f"snapped line out of bounds at {int(np.sum((a_proj < lo - 1e-9) | (a_proj > hi + 1e-9)))} stations")

print(f"{'line':>22} {'grid model':>10} {'smoothed':>9} {'lap sim':>8} {'search obj':>10}")
for name, a in (("min-curvature (base)", base), ("grid's choice", a_dp), ("polished, snapped", a_proj),
                ("polished", a_pol)):
    print(f"{name:>22} {model_lap(a):10.4f} {model_lap(a, True):9.4f} {sim_lap(a):8.4f} {objective(a):10.4f}")
print(f"grid's own lap for its choice: {own:.4f} s")
np.savez(here / "diag_family_polish.npz", a_dp=a_dp, a_proj=a_proj, own=own)
