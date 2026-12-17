"""S3 at Barcelona with the global line search (scratch): the field car, its misfit per corner, the line's length and
lap time. The global search draws nothing, so this is one run."""
import time
from pathlib import Path

import numpy as np

from parc_ferme import warmup
from parc_ferme.models import grip, pace
from parc_ferme.session import Session
from parc_ferme.sim.lapsim import simulate

here = Path(__file__).parent
s = Session(11307)
laps = warmup.laps(s)
laps["gap_ahead"] = pace.gap_ahead(laps, s.intervals)
t0 = time.time()
res = grip.analyse(s, laps, method="global")
print(f"analyse with the global search: {time.time() - t0:.0f} s", flush=True)
f, m = res.field, res.model
lo, hi = np.exp(np.log(f.car.mu) - f.se[0]), np.exp(np.log(f.car.mu) + f.se[0])
print(f"field car: mu {f.car.mu:.3f} (+-{100 * f.se[0]:.0f}%), ClA {f.car.cla_corner:.3f} m2 (+-{100 * f.se[1]:.0f}%), "
      f"misfit {f.rms_kph:.2f} km/h rms over {len(f.corners)} corners")
print(f.corners.round(2).to_string(index=False))
lap = simulate(m.line, f.car, m.zones)
print(f"its line: {m.line.length:.1f} m, lap {lap.lap_time:.4f} s (v* {lap.deploy_below_kph:.1f} km/h); "
      f"stats {({k: (round(v, 3) if isinstance(v, float) else v) for k, v in m.stats.items()})}")
print(res.sections.round(1).to_string(index=False))
np.savez(here / "analyse_global.npz", x=m.line.x, y=m.line.y, mu=f.car.mu, cla=f.car.cla_corner,
         rms=f.rms_kph, length=m.line.length, lap=lap.lap_time)
