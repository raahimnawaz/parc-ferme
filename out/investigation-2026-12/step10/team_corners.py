"""Step 10: does the replay run slow in the corners on the teams whose braking grip beats their corner minima?
Each team's held-out laps, the revised path's error summed over the corner sections, less the other teams' mean,
beside braking-alone minus minima-alone team grip from `barcelona_shape.py`. Reads backtest folders only.

    python out/investigation-2026-12/step10/team_corners.py SHAPE_CSV BACKTEST [BACKTEST ...]
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

STRAIGHTS = ("Start to T1 braking", "Approach to T4", "Back straight", "Run to finish")

shape = pd.read_csv(sys.argv[1])
g = shape[shape.team.notna() & np.isclose(shape.u, 0.90)]
mu = g.pivot_table(index=["draw", "team"], columns="variant", values="mu_rel")
gap = (mu["braking"] - mu["minima"]).rename("braking_minus_minima_mu")
rows = []
for folder in map(Path, sys.argv[2:]):
    laps = pd.read_csv(folder / "lap_predictions.csv")[["driver_number", "lap_number", "team"]]
    s = pd.read_csv(folder / "section_predictions.csv")
    s = s[s.split.notna() & ~s.section.isin(STRAIGHTS)].merge(laps, on=["driver_number", "lap_number"])
    per_lap = s.assign(err=s.fixed - s.observed_s).groupby(["team", "driver", "driver_number", "lap_number"]).err.sum()
    per_lap = per_lap.reset_index()
    for team, t in per_lap.groupby("team"):
        rest = per_lap[per_lap.team.ne(team)].err.mean()
        rows.append(dict(draw=folder.name, team=team, laps=len(t), drivers=", ".join(sorted(t.driver.unique())),
                         corner_excess_s=t.err.mean() - rest))
r = pd.DataFrame(rows).merge(gap.reset_index(), on=["draw", "team"], how="left")
m = r.groupby("team").agg(laps=("laps", "first"), drivers=("drivers", "first"),
                          corner_excess_s=("corner_excess_s", "mean"), excess_min=("corner_excess_s", "min"),
                          excess_max=("corner_excess_s", "max"),
                          braking_minus_minima_mu=("braking_minus_minima_mu", "mean"))
print("Revised path, corner sections summed, held-out laps, each team less the other teams [s], mean (min to max)"
      " over the draws; beside braking-alone minus minima-alone team log mu:\n")
print(m.sort_values("braking_minus_minima_mu").round(3).to_string())
ok = m.dropna()
print(f"\nrank correlation over {len(ok)} teams:", round(float(ok.corner_excess_s.rank().corr(
    ok.braking_minus_minima_mu.rank())), 3))
