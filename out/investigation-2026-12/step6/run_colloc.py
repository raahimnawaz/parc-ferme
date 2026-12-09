"""Polish a line by collocation and simulate the result (scratch).
usage: run_colloc.py context.pkl start(mc|file.npz[:key]) rate_max [car_key]"""
import pickle
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import colloc_proto as cp  # noqa: E402

from parc_ferme.core.track import line_from_offsets, min_curvature_offsets, offset_bounds  # noqa: E402
from parc_ferme.sim.lapsim import deploy_threshold, simulate  # noqa: E402
from parc_ferme.sim.model import _on_line  # noqa: E402
from parc_ferme.sim.raceline import OffsetLapTime  # noqa: E402

ctx = pickle.loads(Path(sys.argv[1]).read_bytes())
start, rate_max = sys.argv[2], float(sys.argv[3])
car_key = sys.argv[4] if len(sys.argv) > 4 else "car0"
ref, zones_ref, car, width = ctx["ref"], ctx["zones_ref"], ctx[car_key], ctx["width"]
lo, hi = offset_bounds(ref, width, 0.3)
a_mc = min_curvature_offsets(ref, width, 0.3)
mc = line_from_offsets(ref, a_mc, f"{ref.name} min-curvature")
share = np.interp(mc.s / mc.length, ref.s / ref.length, zones_ref.astype(float), period=1.0)
v_star = deploy_threshold(mc, car, share)
objective = OffsetLapTime(ref, car, zones_ref, v_star, start=a_mc)
if start == "mc":
    a0 = a_mc
else:
    path, _, key = start.partition(":")
    a0 = np.load(path)[key or "a_dp"]
    if a0.ndim > 1:
        a0 = a0[0]
res = cp.collocate(ref, car, zones_ref, width, a0, v_star, rate_max, print_level=5)
a1 = np.clip(res["N"], lo, hi)
line = line_from_offsets(ref, a1, f"{ref.name} collocated")
lap = simulate(line, car, _on_line(line, ref, zones_ref))
print(f"start lap {res['start_lap']:.4f} s; collocation {'solved' if res['ok'] else 'NOT solved'} in "
      f"{res['took']:.0f} s, its lap {res['T']:.4f} s; built line {line.length:.1f} m, simulated "
      f"{lap.lap_time:.4f} s (v* {lap.deploy_below_kph:.1f} km/h), search objective {objective(a1):.4f} s")
tag = "mc" if start == "mc" else Path(start.partition(":")[0]).stem
np.savez(Path(sys.argv[1]).with_name(f"colloc_{car_key}_{tag}_{rate_max:g}.npz"), a=a1, lap=lap.lap_time,
         T=res["T"], V=res["V"], K=res["K"], ok=res["ok"])
