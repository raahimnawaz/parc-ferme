"""Lap time of the min-curvature path from its offsets' own Frenet curvature at the stations, against the built line
(scratch): does the DP's station model agree with simulate when nothing is quantised?"""
import pickle
import sys
from pathlib import Path

import numpy as np

from parc_ferme.core.track import line_from_offsets, min_curvature_offsets, periodic_savgol, _window
from parc_ferme.sim.lapsim import deploy_threshold, kernel_args, qss_speed, simulate
from parc_ferme.sim.model import _on_line

ctx = pickle.loads(Path(sys.argv[1]).read_bytes())
ref, zones_ref, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
ds = ref.ds
a = min_curvature_offsets(ref, width, 0.3)
mc = line_from_offsets(ref, a, "mc")
lap = simulate(mc, car, _on_line(mc, ref, zones_ref))
share = np.interp(mc.s / mc.length, ref.s / ref.length, zones_ref.astype(float), period=1.0)
v_star = deploy_threshold(mc, car, share)
dx, dy = np.gradient(ref.x), np.gradient(ref.y)
psi = np.unwrap(np.arctan2(dy, dx))
total = 2 * np.pi * np.round((psi[-1] - psi[0]) / (2 * np.pi))
ext = np.r_[psi[-1] - total, psi, psi[0] + total]
kr = (ext[2:] - ext[:-2]) / (2 * ds)
dkr = (np.roll(kr, -1) - np.roll(kr, 1)) / (2 * ds)


def frenet(a):
    a1 = (np.roll(a, -1) - np.roll(a, 1)) / (2 * ds)
    a2 = (np.roll(a, -1) - 2 * a + np.roll(a, 1)) / ds ** 2
    q = 1 - a * kr
    sq = q * q + a1 * a1
    return (q * (q * kr + a2) + a1 * (2 * a1 * kr + a * dkr)) / sq ** 1.5, np.sqrt(sq) * ds


def lap_time(kappa, step):
    v = qss_speed(np.abs(kappa), ref.grade(), step, *kernel_args(car, zones_ref.astype(float)), v_star)
    return float(np.sum(2 * step / (v + np.roll(v, -1))))


k_raw, step = frenet(a)
w = _window(ds, 16.0)
print(f"built min-curvature line: {lap.lap_time:.4f} s at v* {lap.deploy_below_kph:.1f}; {mc.length:.1f} m")
print(f"raw Frenet curvature at the stations: {lap_time(k_raw, step):.4f} s; path {step.sum():.1f} m; "
      f"max |k| {np.abs(k_raw).max():.4f} vs built {np.abs(mc.kappa).max():.4f}")
print(f"  smoothed as the built line's curvature (savgol {w} pts, order 2): {lap_time(periodic_savgol(k_raw, w, 2), step):.4f} s")
k_sm, step_sm = frenet(periodic_savgol(a, w, 3))
print(f"  offsets smoothed first (savgol {w} pts, order 3): {lap_time(k_sm, step_sm):.4f} s")
print(f"  both: {lap_time(periodic_savgol(k_sm, w, 2), step_sm):.4f} s")
