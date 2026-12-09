"""Does the race replay slow down where the straight-mode zones start inside Turn 3's and Turn 9's exits, as the
pre-S1 line did (straight-line branch, 12-04)? Every scored lap, both held-out sets, each draw.
Usage: zone_starts.py BACKTEST [BACKTEST ...]"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from parc_ferme.bench import braking_split
from parc_ferme.sim.barcelona import RACE_FACTORS, load_setup

LAP = ["driver_number", "lap_number"]


def draw(folder):
    folder = Path(folder)
    cal, line, zones = load_setup(folder / "setup.npz")
    corners = pd.read_csv(folder / "corner_geometry.csv").set_index("corner").line_m
    cond = pd.read_csv(folder / "race_conditions.csv").set_index(LAP)
    laps = pd.read_csv(folder / "lap_predictions.csv").dropna(subset=["published_physics"])
    d = line.lap_distance(line.s)
    into = d[np.flatnonzero(np.diff(np.r_[zones[-1], zones].astype(int)) == 1)]
    edges = {c: float(into[(into > corners[c]) & (into < corners[c] + 160)][0]) for c in (3, 9)}
    rows = []
    for r in laps.itertuples():
        tr = braking_split.replay(cal, line, zones, r, cond.loc[(r.driver_number, r.lap_number)],
                                  factors=RACE_FACTORS).trace
        x, v = tr.distance.to_numpy(), tr.v_kph.to_numpy()
        for c, e in edges.items():
            w = (x >= e - 20) & (x <= e + 60)
            rows.append(dict(draw=folder.name, split=r.split, corner=c, edge_past_apex=e - corners[c],
                             largest_drop_kph=float(max(0., -np.diff(v[w]).min())),
                             gain_kph=float(v[w][-1] - v[w][0]),
                             deploy_kw=float(tr.deploy_kw.to_numpy()[w].mean()),
                             throttle=float(tr.throttle.to_numpy()[w].mean())))
    return pd.DataFrame(rows)


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        t = pd.concat(pool.map(draw, sys.argv[1:]), ignore_index=True)
    pd.set_option("display.width", 200)
    g = t.groupby(["split", "corner"])
    print(g.agg(laps=("largest_drop_kph", "size"), slowing=("largest_drop_kph", lambda s: int((s > .1).sum())),
                worst_drop=("largest_drop_kph", "max"), edge_past_apex_min=("edge_past_apex", "min"),
                edge_past_apex_max=("edge_past_apex", "max"), gain=("gain_kph", "mean"),
                deploy_kw=("deploy_kw", "mean"), throttle=("throttle", "mean")).round(2).to_string())
