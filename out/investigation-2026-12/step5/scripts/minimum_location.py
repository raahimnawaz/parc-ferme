"""Where the race replay's and the drivers' slowest points sit around Turns 3, 7 and 9 on one draw (scratch)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from parc_ferme.bench import braking_split, speed_profiles as sp
from parc_ferme.models.state import MAX_GAP_S
from parc_ferme.session import Session
from parc_ferme.sim.barcelona import RACE, RACE_FACTORS, load_setup
from parc_ferme.sim.barcelona_backtest import split_laps
from parc_ferme.telemetry import placed_samples

folder = Path(sys.argv[1])
cal, line, zones = load_setup(folder / "setup.npz")
corners = pd.read_csv(folder / "corner_geometry.csv").set_index("corner").line_m
conditions = pd.read_csv(folder / "race_conditions.csv").set_index(sp.LAP)
laps = pd.read_csv(folder / "lap_predictions.csv").dropna(subset=["published_physics"])
laps = laps[laps.split.eq("driver")]
session = Session(RACE)
laps = laps.merge(split_laps(session)[[*sp.LAP, "date_start"]], on=sp.LAP, validate="one_to_one")
samples = placed_samples(session.car_data, session.location, laps, line, max_location_gap_s=MAX_GAP_S)
grids = sp.regions(corners)
seen = {name: dict(list(sp.drivers_on_grid(samples, line, grid).groupby(sp.LAP))) for name, (grid, _) in grids.items()}
lo, hi = sp.MINIMUM_WINDOW_M
rows = []
for r in laps.itertuples():
    c = conditions.loc[(r.driver_number, r.lap_number)]
    sims = {"race": braking_split.replay(cal, line, zones, r, c, factors=RACE_FACTORS),
            "T9 unscaled": braking_split.replay(sp.unscaled(cal, float(corners[9])), line, zones, r, c,
                                                factors=RACE_FACTORS),
            "T7 unscaled": braking_split.replay(sp.unscaled(cal, float(corners[7])), line, zones, r, c,
                                                factors=RACE_FACTORS)}
    for corner, region in sp.MINIMA.items():
        grid = grids[region][0]
        d = seen[region].get((r.driver_number, r.lap_number))
        if d is None:
            continue
        apex = float(corners[corner])
        w = (grid >= apex + lo) & (grid <= apex + hi)
        profiles = {"drivers": d.v_kph.to_numpy()} | {k: sp.sim_on_grid(v, grid)["v_kph"] for k, v in sims.items()}
        for name, v in profiles.items():
            i = np.flatnonzero(w)[np.argmin(v[w])]
            rows.append({"corner": corner, "variant": name, "at_m": grid[i] - apex, "v_kph": v[i]})
t = pd.DataFrame(rows)
print(t.groupby(["corner", "variant"]).agg(laps=("v_kph", "size"), at_median=("at_m", "median"),
                                          at_p10=("at_m", lambda x: x.quantile(.1)),
                                          at_p90=("at_m", lambda x: x.quantile(.9)), v_kph=("v_kph", "mean")).round(1))
