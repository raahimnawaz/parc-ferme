"""Section times, corner minimum speeds and offsets of lines against the min-curvature line (scratch).
usage: compare_lines.py context.pkl name=file.npz[:key] ..."""
import pickle
import sys
from pathlib import Path

import numpy as np

from parc_ferme.core.track import line_from_offsets, min_curvature_offsets, offset_bounds
from parc_ferme.models.grip import lap_window
from parc_ferme.sim.lapsim import simulate
from parc_ferme.sim.model import _on_line

ctx = pickle.loads(Path(sys.argv[1]).read_bytes())
ref, zones_ref, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
lo, hi = offset_bounds(ref, width, 0.3)
lines = {"mc": min_curvature_offsets(ref, width, 0.3)}
for arg in sys.argv[2:]:
    name, _, spec = arg.partition("=")
    path, _, key = spec.partition(":")
    a = np.load(path)[key or "a"]
    lines[name] = a[0] if a.ndim > 1 else a
fr = ctx["fractions"]
v_ref = ctx["v_ref"]
apex = ctx["apex"]
corners = list(v_ref.index)
edges = np.linspace(0, 1, 11)
rows = {}
for name, a in lines.items():
    line = line_from_offsets(ref, a, name)
    lap = simulate(line, car, _on_line(line, ref, zones_ref))
    tr = lap.trace
    f = tr.distance.to_numpy() / line.length
    t = np.interp(edges, np.r_[f, 1.0], np.r_[tr.t.to_numpy(), lap.lap_time])
    s_line = line.lap_distance(line.s)
    mins = {}
    for c in corners:
        fc = (fr[c] + apex.get(c, 0.0) / ref.length) % 1.0
        w = lap_window(f, fc)
        mins[c] = tr.v_kph.to_numpy()[w].min()
    edge = np.minimum(a - lo, hi - a)
    rows[name] = (lap.lap_time, line.length, np.diff(t), mins, np.mean(edge < 0.05), np.abs(a - lines["mc"]).max())
for name, (lt, length, sec, mins, at_edge, dmax) in rows.items():
    err = np.array([mins[c] - v_ref[c] * 3.6 for c in corners])
    print(f"{name:>10}: lap {lt:.4f} s, {length:.1f} m, at a track limit on {100 * at_edge:.0f}% of stations, "
          f"up to {dmax:.1f} m from min-curvature; corner minima vs drivers rms {np.sqrt(np.mean(err ** 2)):.2f} km/h")
print("tenths of the lap, time against min-curvature [s]:")
for name, (_, _, sec, *_r) in rows.items():
    print(f"{name:>10}: " + " ".join(f"{x:+.3f}" for x in sec - rows["mc"][2]))
print("corner minima [km/h] (drivers' median first):")
print("    corner " + " ".join(f"{c:>6}" for c in corners))
print("   drivers " + " ".join(f"{v_ref[c] * 3.6:6.1f}" for c in corners))
for name, (*_r, mins, _a, _d) in rows.items():
    print(f"{name:>10} " + " ".join(f"{mins[c]:6.1f}" for c in corners))
