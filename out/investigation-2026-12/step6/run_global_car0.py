"""Barcelona car0: the fixed grid search, the polish from its line, then straightening, timed (scratch)."""
import pickle
import time
from pathlib import Path

import numpy as np

from parc_ferme.core import track as T
from parc_ferme.sim import global_line as GL
from parc_ferme.sim.lapsim import deploy_threshold, simulate
from parc_ferme.sim.raceline import OffsetLapTime, fit_measure, straighten_zones

here = Path(__file__).parent
ctx = pickle.loads((here / "context.pkl").read_bytes())
ref, zones, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
base = T.min_curvature_offsets(ref, width, 0.3)
mc = T.line_from_offsets(ref, base, "mc")
v_star = deploy_threshold(mc, car, np.interp(mc.s / mc.length, ref.s / ref.length, zones.astype(float), period=1.0))
objective = OffsetLapTime(ref, car, zones, v_star, start=base)


def report(name, a):
    line = T.line_from_offsets(ref, a, name)
    fixed = simulate(line, car, GL._on_line(line, ref, zones), v_star).lap_time
    lap = simulate(line, car, GL._on_line(line, ref, zones))
    print(f"{name}: {line.length:.1f} m; lap sim {lap.lap_time:.4f} s (v* {lap.deploy_below_kph:.1f} km/h), "
          f"{fixed:.4f} s at the search's v*; search objective {objective(a):.4f} s", flush=True)


report("min-curvature", base)
t0 = time.time()
grid, own = GL.grid_line(ref, car, zones, width, 0.3, v_star, base)
print(f"grid search {time.time() - t0:.0f} s, its own lap {own:.4f} s", flush=True)
report("grid line", grid)
t0 = time.time()
p = GL.polish(ref, car, zones, width, 0.3, grid, v_star)
print(f"polish {time.time() - t0:.0f} s, {p.iterations} iterations, solved {p.solved}, its own lap "
      f"{p.lap_time_s:.4f} s", flush=True)
report("polished", p.offsets)
corners = [(ctx["fractions"][k] + off / ref.length) % 1.0 for k, off in ctx["apex"].items()]
t0 = time.time()
b, solves = straighten_zones(fit_measure(ref, car, zones, corners), ref, p.offsets, zones, width, 0.3)
print(f"straightening {time.time() - t0:.0f} s, {solves} solves", flush=True)
report("global line", b)
np.savez(here / "global_car0.npz", grid=grid, own=own, polished=p.offsets, K=p.curvature, nlp=p.lap_time_s,
         final=b)
