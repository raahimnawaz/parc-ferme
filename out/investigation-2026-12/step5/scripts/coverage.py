"""Why laps fall off the bench's grids on draw 0: count the first failing condition per lap and region."""
import numpy as np
import pandas as pd

from parc_ferme.bench import speed_profiles as sp
from parc_ferme.models.state import MAX_GAP_S
from parc_ferme.session import Session
from parc_ferme.sim.barcelona import RACE, load_setup
from parc_ferme.sim.barcelona_backtest import split_laps
from parc_ferme.telemetry import placed_samples

F = "/private/tmp/claude-501/s/134738899477/scratchpad/out/after/backtest"
cal, line, zones = load_setup(f"{F}/setup.npz")
corners = pd.read_csv(f"{F}/corner_geometry.csv").set_index("corner").line_m
laps = pd.read_csv(f"{F}/lap_predictions.csv").dropna(subset=["published_physics"])
session = Session(RACE)
laps = laps.merge(split_laps(session)[[*sp.LAP, "date_start"]], on=sp.LAP)
samples = placed_samples(session.car_data, session.location, laps, line, max_location_gap_s=MAX_GAP_S)
print("laps", len(laps), "placed", samples.groupby(sp.LAP).ngroups)
for region, (grid, _) in sp.regions(corners).items():
    why = {}
    for key, lap in samples.groupby(sp.LAP):
        d = line.lap_distance(lap.s.to_numpy(float))
        t = lap.t.to_numpy(float)
        inside = np.flatnonzero(np.isfinite(d) & (d >= grid[0]) & (d <= grid[-1]))
        a, b = inside[0] - 1, inside[-1] + 1
        w = slice(a, b + 1)
        dw, tw = d[w], t[w]
        if not np.isfinite(dw).all():
            r = "location gap (NaN)"
        elif not np.all(np.diff(tw) <= MAX_GAP_S):
            r = f"car-data gap, longest {np.diff(tw).max():.2f} s"
            r = "car-data gap"
        elif not np.all(np.diff(dw) > -1.):
            r = "backward step"
        elif not (dw[0] <= grid[0] and dw[-1] >= grid[-1]):
            r = "no bracketing sample"
        else:
            near = np.flatnonzero(np.isfinite(d) & (d > grid[0] - 30) & (d < grid[-1] + 30))
            ww = slice(near[0], near[-1] + 1)
            r = "ok" if (d[ww][0] <= grid[0] and d[ww][-1] >= grid[-1]) else "ok, but the 30 m margin drops it"
        why[r] = why.get(r, 0) + 1
    print(region, len(grid), dict(sorted(why.items())))
