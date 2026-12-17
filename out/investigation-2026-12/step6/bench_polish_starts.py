"""Barcelona car0 (scratch): the package's polish from four starts, and at three curvature-rate limits."""
import pickle
import time
from pathlib import Path

import numpy as np

from parc_ferme.core import track as T
from parc_ferme.sim import global_line as GL
from parc_ferme.sim.lapsim import deploy_threshold, simulate
from parc_ferme.sim.raceline import STEERING_WEIGHT_S, OffsetLapTime

here = Path(__file__).parent
ctx = pickle.loads((here / "context.pkl").read_bytes())
ref, zones, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
base = T.min_curvature_offsets(ref, width, 0.3)
mc = T.line_from_offsets(ref, base, "mc")
v_star = deploy_threshold(mc, car, np.interp(mc.s / mc.length, ref.s / ref.length, zones.astype(float), period=1.0))
objective = OffsetLapTime(ref, car, zones, v_star, start=base)
# one steering weight for every start: 0.02 s on the min-curvature line, as the pattern search weighs it
k0 = GL._start(ref, car, zones, base, v_star)[2]
weight = STEERING_WEIGHT_S / float(np.sum((np.roll(k0, -1) - k0) ** 2) / ref.ds)
pattern = np.load(here / "pattern_car0.npz")
g = np.load(here / "global_car0.npz")
starts = {"min-curvature": base, "grid line": g["grid"], "fastest pattern draw (seed 3)": pattern["offsets"][3],
          "slowest pattern draw (seed 4)": pattern["offsets"][4]}
runs = [(name, a, GL.RATE_LIMIT) for name, a in starts.items()]
runs += [("min-curvature", base, r) for r in (1.0e-3, 2.0e-3, 3.0e-3)]
out = {}
for name, a, rate in runs:
    t0 = time.time()
    p = GL.polish(ref, car, zones, width, 0.3, a, v_star, rate_limit=rate, steering_weight=weight)
    line = T.line_from_offsets(ref, p.offsets, name)
    lap = simulate(line, car, GL._on_line(line, ref, zones))
    k = np.abs(line.kappa)
    rate_built = np.max(np.abs(np.diff(np.r_[line.kappa, line.kappa[0]]))) / line.ds
    print(f"{name:>31}, rate {rate:.1e}: {time.time() - t0:3.0f} s, {p.iterations:4d} it, solved {p.solved}; own "
          f"{p.lap_time_s:.4f} s; built {line.length:.1f} m, lap sim {lap.lap_time:.4f} s, objective "
          f"{objective(p.offsets):.4f} s; built line's sharpest curvature rate {rate_built:.2e} 1/m2, max k "
          f"{k.max():.4f}", flush=True)
    out[f"{name}|{rate:g}"] = p.offsets
np.savez(here / "polish_starts.npz", **out)
