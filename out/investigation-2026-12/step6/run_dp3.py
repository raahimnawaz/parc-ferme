"""Run the station-exact DP for car0 on Barcelona (scratch).
usage: run_dp2.py context.pkl knot_pts J D [du]"""
import pickle
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import dp3 as dp2  # noqa: E402

from parc_ferme.core.track import (_window, line_from_offsets, min_curvature_offsets, offset_bounds,  # noqa: E402
                                   periodic_savgol)
from parc_ferme.sim.lapsim import deploy_threshold, kernel_args, simulate  # noqa: E402
from parc_ferme.sim.model import _on_line  # noqa: E402
from parc_ferme.sim.raceline import OffsetLapTime, mask_runs  # noqa: E402

ctx = pickle.loads(Path(sys.argv[1]).read_bytes())
knot_pts, J, D = int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
du = float(sys.argv[5]) if len(sys.argv) > 5 else 1.0
car_key = sys.argv[6] if len(sys.argv) > 6 else "car0"
ref, zones_ref, car, width = ctx["ref"], ctx["zones_ref"], ctx[car_key], ctx["width"]
n = len(ref.s)
ds = ref.ds
lo, hi = offset_bounds(ref, width, 0.3)
a_mc = min_curvature_offsets(ref, width, 0.3)
mc = line_from_offsets(ref, a_mc, f"{ref.name} min-curvature")
share = np.interp(mc.s / mc.length, ref.s / ref.length, zones_ref.astype(float), period=1.0)
v_star = deploy_threshold(mc, car, share)
lap_mc = simulate(mc, car, _on_line(mc, ref, zones_ref))
objective = OffsetLapTime(ref, car, zones_ref, v_star, start=a_mc)
print(f"min-curvature line: {mc.length:.1f} m, lap {lap_mc.lap_time:.4f} s, search objective {objective(a_mc):.4f} s, "
      f"v* {v_star * 3.6:.1f} km/h")

# reference frame as the normals see it
dx, dy = np.gradient(ref.x), np.gradient(ref.y)
psi = np.unwrap(np.arctan2(dy, dx))
total = 2 * np.pi * np.round((psi[-1] - psi[0]) / (2 * np.pi))
ext = np.r_[psi[-1] - total, psi, psi[0] + total]
kr = (ext[2:] - ext[:-2]) / (2 * ds)
dkr = (np.roll(kr, -1) - np.roll(kr, 1)) / (2 * ds)
grade = ref.grade()
ab = a_mc
ab1 = (np.roll(ab, -1) - np.roll(ab, 1)) / (2 * ds)
ab2 = (np.roll(ab, -1) - 2 * ab + np.roll(ab, 1)) / ds ** 2
q = 1 - ab * kr
kb_raw = (q * (q * kr + ab2) + ab1 * (2 * ab1 * kr + ab * dkr)) / (q * q + ab1 * ab1) ** 1.5
kb_s = periodic_savgol(kb_raw, _window(ds, 16.0), 2)

knots = np.arange(0, n, knot_pts)
nk = len(knots)
gaps = np.diff(np.r_[knots, knots[0] + n])
assert np.all(gaps % 2 == 0), gaps
step = (hi - lo)[knots] / (J - 1)
jc = J // 2
j0 = np.full(nk, jc)
O_all = step[:, None] * (np.arange(J)[None, :] - jc)  # corrections, zero at the centre index
cla, cda, cla_z, cda_z, mass, mu, rolling, eff, ice_w, mguk_w, half_rho, _, rear = kernel_args(car, np.array([0., 1.]))
phys = (v_star, float(mass[0]), float(mu), float(rolling[0]), float(eff), float(ice_w), float(mguk_w[0]),
        float(half_rho), rear, float(cla[0]), float(cda[0]), float(cla_z[1]), float(cda_z[1]), 1.0)

main = max(mask_runs(zones_ref), key=len)
k0 = int(np.argmin(np.abs(knots - main[len(main) // 2])))
order = np.r_[np.arange(k0, nk), np.arange(0, k0)]
O = O_all[order]
h1s = (gaps[(order - 1) % nk] // 2).astype(np.int64)
h2s = (gaps[order] // 2).astype(np.int64)
MAXS = dp2.MAXS
names = ("kr", "dkr", "lo", "hi", "ab", "ab1", "ab2", "kb_raw", "kb_s", "grade")
cells = {name: np.zeros((nk, MAXS)) for name in names}
zone_c = np.zeros((nk, MAXS), np.bool_)
for k in range(nk):
    st = (knots[order[k]] - h1s[k] + np.arange(h1s[k] + h2s[k])) % n
    for name, arr in zip(names, (kr, dkr, lo, hi, ab, ab1, ab2, kb_raw, kb_s, grade), strict=True):
        cells[name][k, :len(st)] = arr[st]
    zone_c[k, :len(st)] = zones_ref[st]
start_station = int((knots[order[0]] - h1s[0]) % n)

snap = j0.astype(int)[order]
ja, jb = snap[-1], snap[0]
tr = lap_mc.trace
u_start = float(np.interp(ref.lap_distance(ref.s[knots[k0]] - h1s[0] * ds) / ref.length, tr.distance / mc.length,
                          tr.v_kph / 3.6, period=1.0))
nodes = np.arange(10.0, 105.0 + 1e-9, du)
M = len(nodes)
W = 2 * D + 1
rest_m = float((main[-1] - knots[k0]) % n * ds)
print(f"start at knot {k0}, offsets {ja}->{jb}, {u_start * 3.6:.1f} km/h; {nk} knots, {J} offsets "
      f"({step.min():.2f}-{step.max():.2f} m), steps +-{D}, {M} speeds", flush=True)


def args_for(k):
    return (O, k, nk, int(h1s[k]), int(h2s[k]), *(cells[name][k] for name in names), zone_c[k])


for it in range(4):
    t0 = time.time()
    V_end = np.full((J, W, M + 1), dp2.INF)
    UM_end = np.full((J, W), -1.0)
    UM_end[ja, jb - ja + D] = nodes[-1]
    if it == 0:
        V_end[ja, jb - ja + D, :] = 0.0
    else:
        V_end[ja, jb - ja + D, :M] = np.maximum(u_start - nodes, 0.0) * rest_m / u_start ** 2
        V_end[ja, jb - ja + D, M] = 0.0
    Vs, UMs = [None] * (nk + 1), [None] * (nk + 1)
    Vs[nk], UMs[nk] = V_end, UM_end
    for k in range(nk - 1, -1, -1):
        Vs[k], UMs[k] = dp2.backward_step(Vs[k + 1], UMs[k + 1], *args_for(k), nodes, du, D, ds, *phys)
    took = time.time() - t0
    um0 = UMs[0][ja, jb - ja + D]
    print(f"pass {it}: backward {took:.1f} s; start state top speed {um0 * 3.6:.1f} km/h", flush=True)
    if u_start > um0:
        u_start = float(um0)
    a, b, u = ja, jb, u_start
    js, us, total = [b], [u], 0.0
    for k in range(nk):
        o = args_for(k)
        c, un, t, val = dp2.forward_choice(Vs[k + 1], UMs[k + 1], *o, a, b, u, nodes, du, D, ds, *phys)
        if c < 0:
            raise RuntimeError(f"no feasible move at cell {k}")
        total += t
        a, b, u = b, c, un
        js.append(c)
        us.append(u)
    print(f"        DP lap {total:.4f} s, ends at ({a},{b}) for ({ja},{jb}), {u * 3.6:.1f} km/h for "
          f"{u_start * 3.6:.1f}", flush=True)
    if it > 0 and abs(u - u_start) < 0.05:
        break
    u_start = u
j_rot = np.array(js[:-1])
a_dp = ab + dp2.path_offsets(O, j_rot, h1s, h2s, n, start_station)
line = line_from_offsets(ref, a_dp, f"{ref.name} dp")
lap = simulate(line, car, _on_line(line, ref, zones_ref))
print(f"DP line: {line.length:.1f} m, simulated lap {lap.lap_time:.4f} s (v* {lap.deploy_below_kph:.1f} km/h), "
      f"search objective {objective(a_dp):.4f} s; out of bounds {np.sum((a_dp < lo - 1e-9) | (a_dp > hi + 1e-9))}")
out = Path(sys.argv[1]).with_name(f"dp3_{car_key}_{knot_pts}_{J}_{D}_{du:g}.npz")
j_knots = np.empty(nk, int)
j_knots[order] = j_rot
np.savez(out, a_dp=a_dp, j_knots=j_knots, knots=knots, lap=lap.lap_time, dp_lap=total, us=np.array(us),
         order=order)
print("wrote", out)
