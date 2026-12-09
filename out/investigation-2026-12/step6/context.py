"""Barcelona S3 context for the item-6 prototype: reference, zones on it, corner windows, targets and car0 (scratch)."""
import pickle
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

from parc_ferme import warmup
from parc_ferme.core import track as T
from parc_ferme.core.car import Car, air_density, rules
from parc_ferme.models import grip, pace
from parc_ferme.session import Session
from parc_ferme.sim.lapsim import zone_mask
from parc_ferme.sim.model import circuit_model
from parc_ferme.telemetry import placed_samples

out = Path(sys.argv[1])
s = Session(11307)
laps = warmup.laps(s)
laps["gap_ahead"] = pace.gap_ahead(laps, s.intervals)
wx = s.weather
rho = air_density(wx.pressure.median(), wx.air_temperature.median(), wx.humidity.median())
base = Car(fuel_kg=grip.FUEL_AVG_KG, rho=rho)
shape = circuit_model(s, None, laps)
ref = shape.reference
samples = placed_samples(s.car_data, s.location, laps[laps.green], ref)
apex = grip.apex_offsets(samples, shape.corner_fraction, ref.length)
all_minima = grip.corner_minima(samples, {n: (fc + apex.get(n, 0.0) / ref.length) % 1.0
                                          for n, fc in shape.corner_fraction.items()})
lifted = grip.grip_limited(all_minima)
minima = lifted[lifted.corner.isin(apex)]
minima = grip.with_dirty_air(minima, laps)
v_ref = minima.groupby("corner").v.median()
c = s.circuit.corners
s_ref, _ = T.Registration.identity().project(ref, c.x_m.to_numpy(), c.y_m.to_numpy())
zones_ref = zone_mask(ref, dict(zip(c.number.astype(int), s_ref, strict=True)),
                      rules()["active_aero"]["zones"][str(s.meta["circuit_key"])])
t0 = time.time()
fit0 = grip.fit_car(shape.line, shape.zones, base, {n: ((shape.line.lap_distance(shape.corner_s[n]) + apex[n])
                                                        / shape.line.length) % 1.0 for n in v_ref.index}, v_ref)
print(f"car0 fit on the min-curvature line in {time.time() - t0:.0f} s: mu {fit0.car.mu:.4f} ClA {fit0.car.cla_corner:.4f}"
      f" rms {fit0.rms_kph:.2f} km/h")
ctx = {"ref": ref, "zones_ref": zones_ref, "fractions": shape.corner_fraction, "apex": apex, "v_ref": v_ref,
       "car0": fit0.car, "base": base, "rho": rho, "mc": shape.line, "mc_zones": shape.zones,
       "corner_s_ref": dict(zip(c.number.astype(int), s_ref, strict=True)), "width": rules()["dimensions"]["width_m"]}
out.write_bytes(pickle.dumps(ctx))
print("ref", len(ref.s), "points, ds", ref.ds, "length", round(ref.length, 1), "| zones share", round(zones_ref.mean(), 3))
