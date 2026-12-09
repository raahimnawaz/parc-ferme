"""How well the DP's path family (parabolic blends at knots) represents the min-curvature line (scratch)."""
import pickle
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import dp2  # noqa: E402

from parc_ferme.core.track import line_from_offsets, min_curvature_offsets, offset_bounds  # noqa: E402
from parc_ferme.sim.lapsim import simulate  # noqa: E402
from parc_ferme.sim.model import _on_line  # noqa: E402

ctx = pickle.loads(Path(sys.argv[1]).read_bytes())
ref, zones_ref, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
n = len(ref.s)
lo, hi = offset_bounds(ref, width, 0.3)
a_mc = min_curvature_offsets(ref, width, 0.3)


def lap_of(a, name):
    line = line_from_offsets(ref, a, name)
    lap = simulate(line, car, _on_line(line, ref, zones_ref))
    return lap.lap_time, line.length, line


t_mc, l_mc, mc = lap_of(a_mc, "mc")
print(f"min-curvature line itself: {t_mc:.4f} s, {l_mc:.1f} m")
for knot_pts in (10, 6, 4):
    knots = np.arange(0, n, knot_pts)
    nk = len(knots)
    gaps = np.diff(np.r_[knots, knots[0] + n])
    h1s, h2s = gaps[np.arange(nk) - 1] // 2, gaps // 2
    for J in (40, 80, 0):
        if J:
            step = (hi - lo)[knots] / (J - 1)
            j = np.clip(np.round((a_mc[knots] - lo[knots]) / step), 0, J - 1).astype(int)
            O = lo[knots, None] + step[:, None] * np.arange(J)[None, :]
        else:  # unquantised knot offsets
            j = np.zeros(nk, int)
            O = a_mc[knots, None]
        a = dp2.path_offsets(O, j, h1s, h2s, n, int((knots[0] - h1s[0]) % n))
        out = np.sum((a < lo - 1e-9) | (a > hi + 1e-9))
        t, length, line = lap_of(np.clip(a, lo, hi), "blend")
        k_err = np.interp(mc.s / mc.length, line.s / line.length, np.abs(line.kappa)) - np.abs(mc.kappa)
        print(f"knots every {knot_pts * ref.ds:.0f} m, {'J=' + str(J) if J else 'exact offsets'}: blend of the "
              f"min-curvature line {t:.4f} s ({t - t_mc:+.4f}), {length:.1f} m, out of bounds at {out} stations, "
              f"|k| error rms {np.sqrt(np.mean(k_err ** 2)):.5f} max {np.abs(k_err).max():.4f} 1/m")
