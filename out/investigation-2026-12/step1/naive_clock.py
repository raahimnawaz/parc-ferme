"""energy-split step 1: a naive lap clock against the physics and expected pace on the backtest's held-out laps.

    naive_clock.py OUT.json DIR [DIR ...]      DIR = Barcelona backtest output folders, one per line-search draw

Naive clock: each lap = the mean of the driver's earlier green laps in the same stint. On a stint's first green lap
the clock carries the driver's previous stint mean; a driver's first green lap of the race has no forecast.
"strict" scores only laps with an earlier green lap in the same stint.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from parc_ferme.session import Session
from parc_ferme.sim.barcelona_backtest import split_laps

LAP = ["driver_number", "lap_number"]
CLOCKS = ["fixed", "race", "calibrated", "pace", "combined", "current", "published_physics", "published_pace"]


def naive(laps):
    rows = []
    for _, g in laps.sort_values(["driver", "lap_number"]).groupby("driver"):
        previous = np.nan
        for _, h in g.groupby("stint_number", sort=True):
            t = h.lap_time.to_numpy()
            earlier = np.r_[np.nan, np.cumsum(t)[:-1] / np.arange(1, len(t))]
            carry = earlier.copy()
            carry[0] = previous
            rows.append(pd.DataFrame({"driver_number": h.driver_number.to_numpy(),
                                      "lap_number": h.lap_number.to_numpy(), "naive_strict": earlier,
                                      "naive": carry, "hindsight": np.full(len(t), t.mean())}))
            previous = t.mean()
    return pd.concat(rows, ignore_index=True)


def score(frame, column):
    e = frame[column] - frame.lap_time
    return {"n": int(e.notna().sum()), "mae": float(e.abs().mean()), "bias": float(e.mean())}


def groups(frame, a, b):
    """Groups (unseen driver or final stint) where clock a has the lower mean absolute error than b."""
    key = ["driver"] if frame.split.iat[0] == "driver" else ["driver", "stint_number"]
    g = frame.assign(ea=(frame[a] - frame.lap_time).abs(), eb=(frame[b] - frame.lap_time).abs()).groupby(key)
    m = g[["ea", "eb"]].mean()
    return {"a_better": int((m.ea < m.eb).sum()), "groups": len(m), "equal_weight_gain": float((m.eb - m.ea).mean())}


def main(out, dirs):
    laps = split_laps(Session(11307))
    clock = naive(laps)
    result = {"draws": {}}
    for d in dirs:
        pred = pd.read_csv(Path(d) / "lap_predictions.csv").merge(clock, on=LAP, how="left", validate="one_to_one")
        check = pred.merge(laps[[*LAP, "lap_time"]], on=LAP, suffixes=("", "_split"))
        assert np.allclose(check.lap_time, check.lap_time_split), "lap times differ from split_laps"
        common = pred.dropna(subset=["published_physics"])
        draw = {}
        for split in ("driver", "stint"):
            c = common[common.split.eq(split)]
            sets = {"common": c, "naive": c.dropna(subset=["naive"]), "strict": c.dropna(subset=["naive_strict"])}
            draw[split] = {name: {col: score(s, col) for col in [*CLOCKS, "naive", "naive_strict", "hindsight"]}
                           for name, s in sets.items()}
            draw[split]["naive_vs_pace"] = groups(sets["naive"], "naive", "pace")
            draw[split]["naive_vs_fixed"] = groups(sets["naive"], "naive", "fixed")
            draw[split]["pace_vs_naive_bias_by_group"] = (
                sets["naive"].assign(e=sets["naive"].pace - sets["naive"].lap_time)
                .groupby("driver").e.mean().round(3).to_dict())
        result["draws"][Path(d).name] = draw
    Path(out).write_text(json.dumps(result, indent=1))
    names = list(result["draws"])
    for split in ("driver", "stint"):
        print(f"\n== {split}: laps common/naive/strict =",
              [result["draws"][names[0]][split][k]["fixed"]["n"] for k in ("common", "naive", "strict")])
        for setname in ("naive", "strict"):
            print(f"  -- scored on the '{setname}' set")
            for col in [*CLOCKS, "naive", "naive_strict", "hindsight"]:
                maes = np.array([result["draws"][n][split][setname][col]["mae"] for n in names])
                bias = np.array([result["draws"][n][split][setname][col]["bias"] for n in names])
                print(f"    {col:18s} MAE {maes.mean():.3f} ({maes.min():.3f}-{maes.max():.3f})  "
                      f"bias {bias.mean():+.3f} ({bias.min():+.3f}..{bias.max():+.3f})")
        for k in ("naive_vs_pace", "naive_vs_fixed"):
            v = [result["draws"][n][split][k] for n in names]
            print(f"  {k}: naive better in", [x["a_better"] for x in v], "of", v[0]["groups"],
                  "groups; equal-weight gain", [round(x["equal_weight_gain"], 3) for x in v])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
