import numpy as np

from parc_ferme.bench import grip as bench
from parc_ferme.core import track as T
from parc_ferme.sim import global_line as GL

d = np.load("/private/tmp/claude-501/s/823822654821/scratchpad/step6/diag_grid_bench.npz")
track, _ = bench.rounded_rectangle(width=400.0, height=240.0, radii=(15.0, 50.0, 30.0, 70.0))
n, ds = len(track.s), track.ds
base, a = d["base"], d["offsets"]
kr, dkr = GL.reference_frame(track)
w = T._window(ds, T.LINE_SMOOTH_M)


def raw(x):
    x1 = (np.roll(x, -1) - np.roll(x, 1)) / (2 * ds)
    x2 = (np.roll(x, -1) - 2 * x + np.roll(x, 1)) / ds ** 2
    return GL.frenet(x, x1, x2, kr, dkr)[0]


kb_raw = raw(base)
k_raw = raw(a)
corr = a - base
c2 = (np.roll(corr, -1) - 2 * corr + np.roll(corr, 1)) / ds ** 2
for lo_m, hi_m in ((380, 520), (720, 800)):
    print(f"--- {lo_m}-{hi_m} m: station, s, corr, corr'' , kb_raw, k_raw, model(kb_s+delta), all-smoothed, line")
    for i in range(int(lo_m / ds), int(hi_m / ds)):
        print(f"{i:4d} {track.s[i]:6.0f} {corr[i]:+6.2f} {c2[i]:+8.4f} {kb_raw[i]:+8.4f} {k_raw[i]:+8.4f} "
              f"{d['kap_m'][i]:8.4f} {abs(T.periodic_savgol(k_raw, w, 2)[i]):8.4f} {d['k_line'][i]:8.4f}")
