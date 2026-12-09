"""Split each clock's held-out error into a per-stint level and the within-stint remainder, over draws."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from naive_clock import naive, LAP
from parc_ferme.session import Session
from parc_ferme.sim.barcelona_backtest import split_laps

clock = naive(split_laps(Session(11307)))
rows = []
for d in sys.argv[1:]:
    p = pd.read_csv(Path(d) / "lap_predictions.csv").merge(clock, on=LAP).dropna(subset=["published_physics", "naive"])
    for split, g in p.groupby("split"):
        for c in ("naive", "fixed", "race", "pace", "published_pace"):
            r = g[c] - g.lap_time
            level = r.groupby([g.driver, g.stint_number]).transform("mean")
            rows.append({"draw": Path(d).name, "split": split, "clock": c, "n": len(g), "mae": r.abs().mean(),
                         "level_abs": level.abs().mean(), "within_mae": (r - level).abs().mean(),
                         "stints": g.groupby(["driver", "stint_number"]).ngroups})
t = pd.DataFrame(rows)
s = t.groupby(["split", "clock"])[["n", "stints", "mae", "level_abs", "within_mae"]].agg(["mean", "min", "max"])
pd.set_option("display.width", 200)
print(s.round(3).to_string())
