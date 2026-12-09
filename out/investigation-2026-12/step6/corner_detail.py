"""Offsets, limits, curvature and speed of two lines through one corner (scratch).
usage: corner_detail.py context.pkl file.npz corner [half_window_m]"""
import pickle
import sys
from pathlib import Path

import numpy as np

from parc_ferme.core.track import line_from_offsets, min_curvature_offsets, offset_bounds
from parc_ferme.sim.lapsim import simulate
from parc_ferme.sim.model import _on_line

ctx = pickle.loads(Path(sys.argv[1]).read_bytes())
ref, zones_ref, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
lo, hi = offset_bounds(ref, width, 0.3)
a_mc = min_curvature_offsets(ref, width, 0.3)
a_new = np.load(sys.argv[2])["a"]
corner = int(sys.argv[3])
half = float(sys.argv[4]) if len(sys.argv) > 4 else 200.0
c_ref = ref.lap_distance(ctx["corner_s_ref"][corner]) if corner in ctx["corner_s_ref"] else ctx["fractions"][corner] * ref.length
out = {}
for name, a in (("mc", a_mc), ("new", a_new)):
    line = line_from_offsets(ref, a, name)
    lap = simulate(line, car, _on_line(line, ref, zones_ref))
    tr = lap.trace
    f_ref = ref.lap_distance(ref.s) / ref.length
    v = np.interp(f_ref, tr.distance / line.length, tr.v_kph, period=1.0)
    k = np.interp(f_ref, np.sort(line.lap_distance(line.s) / line.length),
                  line.kappa[np.argsort(line.lap_distance(line.s))], period=1.0)
    out[name] = (v, k)
d = ref.lap_distance(ref.s)
sel = np.flatnonzero(np.abs(((d - c_ref + ref.length / 2) % ref.length) - ref.length / 2) <= half)
sel = sel[np.argsort((d[sel] - c_ref + ref.length / 2) % ref.length)]
print(f"corner {corner} at {c_ref:.0f} m from the line; width left/right at the marker "
      f"{ref.width_left[sel[len(sel) // 2]]:.1f}/{ref.width_right[sel[len(sel) // 2]]:.1f} m; ref curvature max "
      f"{np.abs(ref.kappa[sel]).max():.4f}")
print("   d-c    lo     hi   a_mc  a_new   k_ref   k_mc  k_new  v_mc  v_new")
for i in sel[::5]:
    rel = (d[i] - c_ref + ref.length / 2) % ref.length - ref.length / 2
    print(f"{rel:6.0f} {lo[i]:6.1f} {hi[i]:6.1f} {a_mc[i]:6.2f} {a_new[i]:6.2f} {ref.kappa[i]:7.4f} "
          f"{out['mc'][1][i]:7.4f} {out['new'][1][i]:7.4f} {out['mc'][0][i]:5.0f} {out['new'][0][i]:5.0f}")
