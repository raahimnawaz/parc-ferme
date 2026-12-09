"""Revised path's mean deceleration above 250 km/h into Turns 1, 4 and 10, over the first 40 unseen-driver laps of
each draw (sim side only). Usage: decel.py BACKTEST [BACKTEST ...]"""
import sys
W = float(sys.argv.pop(1))

import numpy as np
import pandas as pd

from parc_ferme.core.car import G
from parc_ferme.sim.barcelona import fuel, load_setup
from parc_ferme.sim.lapsim import simulate

for folder in sys.argv[1:]:
    cal, line, zones = load_setup(f"{folder}/setup.npz")
    corners = pd.read_csv(f"{folder}/corner_geometry.csv").set_index("corner").line_m
    laps = pd.read_csv(f"{folder}/lap_predictions.csv").dropna(subset=["published_physics"])
    rows = []
    for r in laps[laps.split.eq("driver")].head(40).itertuples():
        ln, car, brakes, steps, loads = cal.setup(line, r.team, r.tyre_age, fuel(r.lap_number))
        tr = simulate(ln, car, zones, braking_model=brakes, step_m=steps, loads=loads, wing_close_s=W).trace
        v = tr.v_kph.to_numpy() / 3.6
        a = (np.roll(v, -1) ** 2 - v ** 2) / (2 * tr.path_step_m.to_numpy())
        dist = tr.distance.to_numpy()
        row = {}
        for c in (1, 4, 10):
            fast = (dist > corners[c] - 400) & (dist < corners[c]) & (a < -.5 * G) & (v * 3.6 > 250)
            row[f"T{c}"] = float((-a[fast] / G).mean())
            row[f"T{c} peak"] = float((-a[fast] / G).max())
        rows.append(row)
    m = pd.DataFrame(rows).mean()
    print(folder.rsplit("/", 1)[-1], f"utilisation {cal.brake_utilisation:.2f}", " ".join(f"{k} {x:.2f}" for k, x in m.items()))
