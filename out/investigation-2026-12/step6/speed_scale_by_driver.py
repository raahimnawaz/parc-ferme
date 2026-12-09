"""The speed channel against speed from positions on straights, per driver, as checks.speed_scale does it for the
field (scratch); and each driver's speed-integrated fastest green lap rescaled by it."""
import numpy as np
import pandas as pd

from parc_ferme import warmup
from parc_ferme.checks import lap_distances
from parc_ferme.core import track
from parc_ferme.session import Session

s = Session(11307)
loc = s.location[(s.location.x != 0) | (s.location.y != 0)]
names = s.drivers.set_index("driver_number").name_acronym if hasattr(s, "drivers") else None
rows = {}
for drv, cd in s.car_data.groupby("driver_number"):
    p = loc[loc.driver_number == drv].sort_values("date")
    cd = cd.sort_values("date")
    if len(p) < 100:
        continue
    t0 = min(p.date.iloc[0], cd.date.iloc[0])
    tp = (p.date - t0).dt.total_seconds().to_numpy()
    tc = (cd.date - t0).dt.total_seconds().to_numpy()
    x, y = p.x.to_numpy() / track.FEED_UNITS_PER_M, p.y.to_numpy() / track.FEED_UNITS_PER_M
    dist, dt = np.hypot(np.diff(x), np.diff(y)), np.diff(tp)
    heading = np.arctan2(np.diff(y), np.diff(x))
    straight = np.abs(np.angle(np.exp(1j * np.diff(heading)))) < 0.01
    straight = np.r_[False, straight] & np.r_[straight, False]
    v = np.interp(0.5 * (tp[1:] + tp[:-1]), tc, cd.speed.to_numpy(float))
    ok = straight & (dt > 0.15) & (dt < 0.45) & (v > 150)
    r = dist[ok] / dt[ok] * 3.6 / v[ok]
    r = r[np.abs(r - 1) < 0.1]
    rows[int(drv)] = (float(np.median(r)), len(r))
laps = warmup.laps(s)
dist = lap_distances(s, laps)
num = laps.groupby("driver").driver_number.first()
out = pd.DataFrame({"integrated_m": dist})
out["scale"] = [rows.get(int(num[d]), (np.nan, 0))[0] for d in out.index]
out["pairs"] = [rows.get(int(num[d]), (np.nan, 0))[1] for d in out.index]
out["rescaled_m"] = out.integrated_m * out.scale
print(out.sort_values("integrated_m").round(4).to_string())
print(f"integrated: median {out.integrated_m.median():.1f} m, range {out.integrated_m.min():.1f}-{out.integrated_m.max():.1f}"
      f" (sd {out.integrated_m.std():.1f}); rescaled: median {out.rescaled_m.median():.1f} m, range "
      f"{out.rescaled_m.min():.1f}-{out.rescaled_m.max():.1f} (sd {out.rescaled_m.std():.1f}); "
      f"scale {out.scale.min():.4f}-{out.scale.max():.4f}")
