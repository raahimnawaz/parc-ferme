"""Does smoothing the correction's curvature as the built line smooths its own close the gap? (scratch)"""
import numpy as np

from parc_ferme.bench import grip as bench
from parc_ferme.core import track as T
from parc_ferme.core.car import Car
from parc_ferme.models.grip import FUEL_AVG_KG
from parc_ferme.sim import global_line as GL
from parc_ferme.sim.lapsim import deploy_threshold, kernel_args, qss_speed, simulate

d = np.load("/private/tmp/claude-501/s/823822654821/scratchpad/step6/diag_grid_bench.npz")
track, _ = bench.rounded_rectangle(width=400.0, height=240.0, radii=(15.0, 50.0, 30.0, 70.0))
car = Car(fuel_kg=FUEL_AVG_KG, mu=1.43, cla_corner=8.44)
n, ds = len(track.s), track.ds
zones = np.zeros(n, bool)
base, offsets = d["base"], d["offsets"]
mc = T.line_from_offsets(track, base, "mc")
v_star = deploy_threshold(mc, car, np.zeros(len(mc.s), bool))
kr, dkr = GL.reference_frame(track)
w = T._window(ds, T.LINE_SMOOTH_M)


def raw(a):
    a1 = (np.roll(a, -1) - np.roll(a, 1)) / (2 * ds)
    a2 = (np.roll(a, -1) - 2 * a + np.roll(a, 1)) / ds ** 2
    return GL.frenet(a, a1, a2, kr, dkr)


def lap(kap, dss):
    v = qss_speed(np.abs(kap), track.grade(), dss, *kernel_args(car, zones), v_star)
    return float(np.sum(2 * dss / (v + np.roll(v, -1))))


kb_raw, _ = raw(base)
kb_s = T.periodic_savgol(kb_raw, w, 2)
for name, a in (("base", base), ("grid", offsets)):
    k_raw, st = raw(a)
    dss = st * ds
    line = T.line_from_offsets(track, a, name)
    sim = simulate(line, car, np.zeros(len(line.s), bool), v_star).lap_time
    print(f"{name}: lap sim {sim:.4f} | base-smoothed + raw delta {lap(kb_s + k_raw - kb_raw, dss):.4f} | "
          f"all smoothed {lap(T.periodic_savgol(k_raw, w, 2), dss):.4f} | all raw {lap(k_raw, dss):.4f}")
