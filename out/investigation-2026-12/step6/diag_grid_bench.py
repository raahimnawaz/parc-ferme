"""Where does the grid search's own lap time part from the lap sim's on the built line? (scratch, bench track)"""
import numpy as np

from parc_ferme.bench import grip as bench
from parc_ferme.core import track as T
from parc_ferme.core.car import Car
from parc_ferme.models.grip import FUEL_AVG_KG
from parc_ferme.sim import global_line as GL
from parc_ferme.sim.lapsim import deploy_threshold, kernel_args, qss_speed, simulate

track, _ = bench.rounded_rectangle(width=400.0, height=240.0, radii=(15.0, 50.0, 30.0, 70.0))
car = Car(fuel_kg=FUEL_AVG_KG, mu=1.43, cla_corner=8.44)
n, ds = len(track.s), track.ds
zones = np.zeros(n, bool)
base = T.min_curvature_offsets(track, 1.9)
mc = T.line_from_offsets(track, base, "mc")
v_star = deploy_threshold(mc, car, np.zeros(len(mc.s), bool))
print(f"track {track.length:.1f} m, {n} stations; mc line {mc.length:.1f} m, v* {v_star * 3.6:.1f} km/h")

kr, dkr = GL.reference_frame(track)


def model_curvature(a):
    """The grid search's curvature and step at the stations, for offsets a (derivatives by central differences)."""
    b1 = (np.roll(base, -1) - np.roll(base, 1)) / (2 * ds)
    b2 = (np.roll(base, -1) - 2 * base + np.roll(base, 1)) / ds ** 2
    kb_raw, _ = GL.frenet(base, b1, b2, kr, dkr)
    kb_s = T.periodic_savgol(kb_raw, T._window(ds, T.LINE_SMOOTH_M), 2)
    a1 = (np.roll(a, -1) - np.roll(a, 1)) / (2 * ds)
    a2 = (np.roll(a, -1) - 2 * a + np.roll(a, 1)) / ds ** 2
    k_raw, stretch = GL.frenet(a, a1, a2, kr, dkr)
    return np.abs(kb_s + k_raw - kb_raw), stretch * ds, k_raw


def model_lap(a):
    kap, dss, _ = model_curvature(a)
    v = qss_speed(kap, track.grade(), dss, *kernel_args(car, zones), v_star)
    return float(np.sum(2 * dss / (v + np.roll(v, -1)))), v, kap, dss


def sim_lap(a):
    line = T.line_from_offsets(track, a, "line")
    lap = simulate(line, car, np.zeros(len(line.s), bool), v_star)
    return lap, line


for name, a in (("base", base),):
    t_model, *_ = model_lap(a)
    lap, line = sim_lap(a)
    print(f"{name}: model lap {t_model:.4f} s on {np.sum(model_curvature(a)[1]):.1f} m; "
          f"lap sim {lap.lap_time:.4f} s on {line.length:.1f} m")

offsets, own = GL.grid_line(track, car, zones, 1.9, 0.3, v_star, base)
t_model, v_m, kap_m, dss_m = model_lap(offsets)
lap, line = sim_lap(offsets)
print(f"grid: own {own:.4f} s; model (qss on stations) {t_model:.4f} s on {np.sum(dss_m):.1f} m; "
      f"lap sim {lap.lap_time:.4f} s on {line.length:.1f} m")
corr = offsets - base
print(f"correction range {corr.min():.2f}..{corr.max():.2f} m")

# compare the two along the lap, by lap fraction
s_l, _ = T.Registration.identity().project(track, line.x, line.y)
o = np.argsort(s_l)
k_line = np.interp(track.s, s_l[o], np.abs(line.kappa)[o], period=track.length)
tr = lap.trace
v_line = np.interp(track.lap_distance(track.s) / track.length, tr.distance.to_numpy() / line.length,
                   tr.v_kph.to_numpy() / 3.6, period=1.0)
t_model_cum = np.cumsum(2 * dss_m / (v_m + np.roll(v_m, -1)))
seg = np.array_split(np.arange(n), 12)
print(" from_m   to_m  model_m  kmax_model  kmax_line  vmin_model  vmin_line  dt_model-line[s]")
dt_line = 2 * dss_m / (v_line + np.roll(v_line, -1))  # line speeds on the model's steps (approx)
for idx in seg:
    print(f"{track.s[idx[0]]:7.0f} {track.s[idx[-1]]:6.0f} {np.sum(dss_m[idx]):8.1f} {kap_m[idx].max():11.4f} "
          f"{k_line[idx].max():10.4f} {3.6 * v_m[idx].min():11.1f} {3.6 * v_line[idx].min():10.1f} "
          f"{np.sum(2 * dss_m[idx] / (v_m[idx] + np.roll(v_m, -1)[idx])) - np.sum(dt_line[idx]):+10.4f}")
np.savez("/private/tmp/claude-501/s/823822654821/scratchpad/step6/diag_grid_bench.npz", offsets=offsets, base=base,
         kap_m=kap_m, k_line=k_line, v_m=v_m, v_line=v_line, dss_m=dss_m)
