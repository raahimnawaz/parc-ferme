"""Score the zero-correction path with dp3's own cell geometry and a plain QSS (scratch)."""
import pickle
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import dp3  # noqa: E402

from parc_ferme.core.track import _window, min_curvature_offsets, offset_bounds, periodic_savgol  # noqa: E402
from parc_ferme.sim.lapsim import deploy_threshold, kernel_args, qss_speed  # noqa: E402
from parc_ferme.core.track import line_from_offsets  # noqa: E402

ctx = pickle.loads(Path(sys.argv[1]).read_bytes())
ref, zones_ref, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
n, ds = len(ref.s), ref.ds
lo, hi = offset_bounds(ref, width, 0.3)
ab = min_curvature_offsets(ref, width, 0.3)
mc = line_from_offsets(ref, ab, "mc")
share = np.interp(mc.s / mc.length, ref.s / ref.length, zones_ref.astype(float), period=1.0)
v_star = deploy_threshold(mc, car, share)
dx, dy = np.gradient(ref.x), np.gradient(ref.y)
psi = np.unwrap(np.arctan2(dy, dx))
total = 2 * np.pi * np.round((psi[-1] - psi[0]) / (2 * np.pi))
ext = np.r_[psi[-1] - total, psi, psi[0] + total]
kr = (ext[2:] - ext[:-2]) / (2 * ds)
dkr = (np.roll(kr, -1) - np.roll(kr, 1)) / (2 * ds)
ab1 = (np.roll(ab, -1) - np.roll(ab, 1)) / (2 * ds)
ab2 = (np.roll(ab, -1) - 2 * ab + np.roll(ab, 1)) / ds ** 2
q = 1 - ab * kr
kb_raw = (q * (q * kr + ab2) + ab1 * (2 * ab1 * kr + ab * dkr)) / (q * q + ab1 * ab1) ** 1.5
kb_s = periodic_savgol(kb_raw, _window(ds, 16.0), 2)
knots = np.arange(0, n, 10)
gaps = np.diff(np.r_[knots, knots[0] + n])
kap_all, dss_all = np.zeros(n), np.zeros(n)
cla, cda, *_ = kernel_args(car, np.array([0., 1.]))
for k, i_k in enumerate(knots):
    h1, h2 = gaps[k - 1] // 2, gaps[k] // 2
    st = (i_k - h1 + np.arange(h1 + h2)) % n
    kap, dss, cap = np.zeros(16), np.zeros(16), np.zeros(16)
    ok = dp3.cell_path(int(h1), int(h2), 0.0, 0.0, 0.0, ds, kr[st], dkr[st], lo[st], hi[st], ab[st], ab1[st], ab2[st],
                       kb_raw[st], kb_s[st], car.mass, car.mu, 0.5 * car.rho, float(cla[0]), kap, dss, cap)
    if not ok:
        print("zero correction leaves the track at knot", k)
    kap_all[st], dss_all[st] = kap[:len(st)], dss[:len(st)]
v = qss_speed(kap_all, ref.grade(), dss_all, *kernel_args(car, zones_ref.astype(float)), v_star)
print(f"zero correction through dp3's cells, plain QSS: {np.sum(2 * dss_all / (v + np.roll(v, -1))):.4f} s; "
      f"path {dss_all.sum():.1f} m; |k| max {kap_all.max():.4f} vs smoothed base {np.abs(kb_s).max():.4f}")
