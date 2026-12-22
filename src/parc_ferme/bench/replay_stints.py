"""Consecutive lap drift, cumulative timing error and causal timing corrections."""

import numpy as np
import pandas as pd

from ..sim.barcelona import BACKTEST_DIR
from .driver_replay import DEST
from .driver_replay_scores import paired_change
from .turn9_stint import STINT


def streaks(frame):
    """Restart at each driver, model, stint or missing lap. Count from first scored lap."""
    by = ["mode", "driver", "stint_number"]
    s = frame.sort_values(by + ["lap"]).reset_index(drop=True)
    if s.duplicated(by + ["lap"]).any() or not np.isfinite(s.error_s).all():
        raise ValueError("expected unique laps with finite errors")
    gap = s.groupby(by).lap.diff()
    s["after_gap"] = gap.gt(1)
    s["run"] = gap.ne(1).cumsum()
    grouped = s.groupby("run")
    s["step"] = grouped.cumcount() + 1
    s["length"] = grouped.lap.transform("size")
    s["total_s"] = grouped.error_s.cumsum()
    s["prior_s"] = s.groupby("run").total_s.shift().fillna(0.0)
    # Two zero-error pseudo-laps temper noise. Update only once a lap has finished.
    s["adjusted_s"] = s.error_s - s.prior_s / (s.step - 1 + 2)
    s["mae_s"] = s.error_s.abs()
    s["gap_s"] = s.total_s.abs()
    s["adjusted_mae_s"] = s.adjusted_s.abs()
    s["adjusted_gap_s"] = s.groupby("run").adjusted_s.cumsum().abs()
    return s


def report(folder=DEST):
    lap = pd.read_csv(folder / "laps.csv")
    labels = pd.read_csv(STINT / "inputs.csv")[["driver", "lap_number", "stint_number"]].rename(
        columns={"lap_number": "lap"}
    )
    fp = lap.merge(labels, on=["driver", "lap"], validate="many_to_one")
    old = pd.read_csv(STINT / "laps.csv").query("mode in ['forecast','state']")
    old = old.rename(columns={"lap_number": "lap", "lap_error_s": "error_s"})
    old["mode"] = "original_" + old["mode"]
    race = pd.read_csv(BACKTEST_DIR / "lap_predictions.csv")
    race = race.rename(columns={"lap_number": "lap"}).assign(mode="race", error_s=race.calibrated - race.lap_time)
    cols = ["mode", "driver", "lap", "stint_number", "error_s"]
    data = streaks(pd.concat([x[cols] for x in [fp, old, race]], ignore_index=True))
    data.to_csv(folder / "runs.csv", index=False)
    output = []
    for mode, g in data.groupby("mode"):
        nxt = g[g.step > 1]
        compare = pd.concat([nxt.assign(mode="forecast"), nxt.assign(mode="replay", error_s=nxt.adjusted_s)])
        effect = paired_change(compare, "error_s")
        print(
            mode,
            "runs",
            g.run.nunique(),
            "after gaps",
            g.after_gap.sum(),
            "next laps",
            len(nxt),
            "next MAE",
            nxt.mae_s.mean(),
            nxt.adjusted_mae_s.mean(),
            "paired adjustment",
            effect,
        )
        for size in [2, 3, 4, 5, 10, 15, 20]:
            matched = g[(g.length >= size) & (g.step <= size)]
            if not len(matched):
                continue
            agg = matched.groupby("step")[["error_s", "mae_s", "gap_s", "adjusted_mae_s", "adjusted_gap_s"]].mean()
            agg["n"] = matched.run.nunique()
            agg["drivers"] = matched.driver.nunique()
            output.append(agg.reset_index().assign(mode=mode, horizon=size))
    summary = pd.concat(output)
    summary.to_csv(folder / "drift.csv", index=False)
    print(
        summary.query("(mode=='race' and horizon==10) or (mode=='replay' and horizon<=4)")
        .round(4)
        .to_string(index=False)
    )
    return data, summary


if __name__ == "__main__":
    report()
