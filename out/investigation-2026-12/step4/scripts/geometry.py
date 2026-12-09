"""Draw 0: section gates, corner apexes, straight-mode zones and the revised path's braking runs on one lap."""
import numpy as np
import pandas as pd
from parc_ferme.sim.barcelona import fuel, load_setup
from parc_ferme.sim.lapsim import simulate

O = "/private/tmp/claude-501/s/134738899477/scratchpad/out/after/backtest"
cal, line, zones = load_setup(f"{O}/setup.npz")
gates = pd.read_csv(f"{O}/section_geometry.csv")
corners = pd.read_csv(f"{O}/corner_geometry.csv")
laps = pd.read_csv(f"{O}/lap_predictions.csv").dropna(subset=["published_physics"])
print("line length", round(line.length, 1), "segments", len(line.s))
print(gates.to_string(index=False))
print(corners.to_string(index=False))
z = np.asarray(zones, bool)
edges = np.flatnonzero(np.diff(np.r_[z[-1], z].astype(int)))
s = line.s
for e in edges:
    print(f"zone {'starts' if z[e] else 'ends'} at s={s[e]:.0f}")
r = laps[laps.split.eq("driver")].iloc[0]
ln, car, brakes, steps, loads = cal.setup(line, r.team, r.tyre_age, fuel(r.lap_number), revision="fixed")
lap = simulate(ln, car, zones, braking_model=brakes, step_m=steps, loads=loads)
tr = lap.trace
print("reproduces stored fixed lap:", round(lap.lap_time, 6), round(float(r.fixed), 6))
brk = (tr.wheel_brake_kw.to_numpy() > 0)
d = tr.distance.to_numpy(); v = tr.v_kph.to_numpy()
runs = np.split(np.flatnonzero(brk), np.flatnonzero(np.diff(np.flatnonzero(brk)) != 1) + 1)
for g in runs:
    if len(g) < 3:
        continue
    a, b = g[0], g[-1]
    inzone = bool(np.interp(d[a] - 1, s, z.astype(float), period=line.length) > .5)
    print(f"braking {d[a]:7.0f} -> {d[b]:7.0f} m  {v[a]:5.0f} -> {v[b]:4.0f} km/h  from straight mode just before: {inzone}")
print(brakes)
