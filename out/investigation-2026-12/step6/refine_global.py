"""Does the lap sim's own objective find time the collocation left (scratch)? The pattern search's loop, as
min_time_line runs it (same objective, steering weight and spacings), started from the global line for car0."""
import pickle
import sys
import time
from pathlib import Path

import numpy as np

from parc_ferme.core.track import line_from_offsets, min_curvature_offsets, offset_bounds
from parc_ferme.sim import global_line as GL
from parc_ferme.sim.lapsim import deploy_threshold, simulate
from parc_ferme.sim.raceline import (PENALTY_S_PER_M2, STEERING_WEIGHT_S, OffsetLapTime, pattern_search,
                                     periodic_basis)

here = Path(__file__).parent
ctx = pickle.loads((here / "context.pkl").read_bytes())
ref, zones, car, width = ctx["ref"], ctx["zones_ref"], ctx["car0"], ctx["width"]
lo, hi = offset_bounds(ref, width, 0.3)
a0 = min_curvature_offsets(ref, width, 0.3)
start = line_from_offsets(ref, a0, "mc")
v_star = deploy_threshold(start, car, np.interp(start.s / start.length, ref.s / ref.length, zones.astype(float),
                                                period=1.0))
lap_time = OffsetLapTime(ref, car, zones, v_star, start=a0)
steer_w = STEERING_WEIGHT_S / lap_time.time_and_steering(a0)[1]
g = np.load(here / "global_car0.npz")
a_global = g["final"] if "final" in g.files and g["final"].shape == a0.shape else g["polished"]


def score(a):
    t, st = lap_time.time_and_steering(a)
    line = line_from_offsets(ref, a, "x")
    return t, t + steer_w * st, simulate(line, car, GL._on_line(line, ref, zones)).lap_time, line.length


t, obj, sim, length = score(a_global)
print(f"global line: search lap {t:.4f} s, objective {obj:.4f} s, lap sim {sim:.4f} s, {length:.1f} m", flush=True)
for seed in (None, 1, 2):
    rng = None if seed is None else np.random.default_rng(seed)
    a, evals, t0 = a_global.copy(), 0, time.time()
    for spacing in (80.0, 40.0, 20.0):
        basis = periodic_basis(len(ref.s), max(2, int(round(spacing / ref.ds))))
        base = a.copy()

        def objective(p, base=base, basis=basis):
            x = base + basis @ p
            over = np.maximum(x - hi, 0.0) + np.maximum(lo - x, 0.0)
            tt, st = lap_time.time_and_steering(x)
            return tt + steer_w * st + PENALTY_S_PER_M2 * float(np.sum(over * over))

        p, _, n = pattern_search(objective, np.zeros(basis.shape[1]), rng=rng)
        evals += n
        a = np.clip(base + basis @ p, lo, hi)
    t, obj, sim, length = score(a)
    print(f"refined from it, seed {seed}: search lap {t:.4f} s, objective {obj:.4f} s, lap sim {sim:.4f} s, "
          f"{length:.1f} m, moved {np.abs(a - a_global).max():.2f} m at most, {evals} evals, {time.time() - t0:.0f} s",
          flush=True)
