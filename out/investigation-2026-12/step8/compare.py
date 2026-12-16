"""Step 8: the eight backtests with the rear-axle recovery limit on the revised path, against the eight base ones.

    python out/investigation-2026-12/step8/compare.py BASE_DIR NEW_DIR

Each directory holds backtest (draw 0) and backtest_1 to backtest_7. Reads their outputs only.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

pd.set_option("display.width", 200)
DRAWS = ["backtest"] + [f"backtest_{k}" for k in range(1, 8)]
HEAVY_BRAKING = ("T1–T3", "T4", "T5–T6", "T7–T8", "T10–T12")
CLOCKS = ("distance", "fixed", "race", "calibrated", "pace")


def spread(x):
    return f"{x.mean():+.3f} ({x.min():+.3f} to {x.max():+.3f})"


def lap_scores(root):
    rows = []
    for d in DRAWS:
        s = pd.read_csv(root / d / "scores.csv")
        rows.append(s[s.metric.isin(["lap_s", "lap_change_s", "work_mj"])].assign(draw=d))
    return pd.concat(rows)


def sections(root):
    rows = []
    for d in DRAWS:
        s = pd.read_csv(root / d / "section_predictions.csv")
        for clock in ("fixed", "race"):
            rows.append(s.assign(err=s[clock] - s.observed_s, clock=clock, draw=d)
                        .groupby(["draw", "clock", "split", "section"], sort=False).err.mean().reset_index())
    return pd.concat(rows)


def geometry(root):
    return pd.concat([pd.read_csv(root / d / "corner_geometry.csv").assign(draw=d) for d in DRAWS])


def main(base, new):
    base, new = Path(base), Path(new)
    a, b = lap_scores(base), lap_scores(new)
    print("Lap time on held-out laps [s], mean over the eight draws (min to max): MAE, then mean signed error\n")
    for split in ("driver", "stint"):
        for metric, label in (("lap_s", "lap"), ("lap_change_s", "early-to-late change")):
            for clock in CLOCKS:
                x = a[a.split.eq(split) & a.metric.eq(metric) & a.model.eq(clock)]
                y = b[b.split.eq(split) & b.metric.eq(metric) & b.model.eq(clock)]
                if x.empty or y.empty:
                    continue
                print(f"{split:6s} {label:20s} {clock:10s} MAE {spread(x.mae)} -> {spread(y.mae)}   "
                      f"bias {spread(x.bias)} -> {spread(y.bias)}")
        print()
    for split in ("driver", "stint"):
        for clock in ("fixed", "race"):
            x = a[a.split.eq(split) & a.metric.eq("work_mj") & a.model.eq(clock)]
            y = b[b.split.eq(split) & b.metric.eq("work_mj") & b.model.eq(clock)]
            if len(x) and len(y):
                print(f"{split:6s} brake work error {clock:6s} MAE {spread(x.mae)} -> {spread(y.mae)} MJ")
    sa, sb = sections(base), sections(new)
    print("\nMean signed section error [s], unseen drivers, mean over the draws: before -> after (min to max after)\n")
    for clock in ("fixed", "race"):
        x = sa[sa.clock.eq(clock) & sa.split.eq("driver")].pivot_table(index="draw", columns="section", values="err",
                                                                         sort=False)
        y = sb[sb.clock.eq(clock) & sb.split.eq("driver")].pivot_table(index="draw", columns="section", values="err",
                                                                         sort=False)
        x["heavy braking"], y["heavy braking"] = x[list(HEAVY_BRAKING)].sum(axis=1), y[list(HEAVY_BRAKING)].sum(axis=1)
        x["sum of |error|"], y["sum of |error|"] = (x.drop(columns="heavy braking").abs().sum(axis=1),
                                                    y.drop(columns="heavy braking").abs().sum(axis=1))
        print(f"{clock}:")
        for c in y.columns:
            print(f"  {c:22s} {x[c].mean():+.3f} -> {spread(y[c])}")
        print()
    for split in ("stint",):
        x = sa[sa.clock.eq("fixed") & sa.split.eq(split)].pivot_table(index="draw", columns="section", values="err")
        y = sb[sb.clock.eq("fixed") & sb.split.eq(split)].pivot_table(index="draw", columns="section", values="err")
        print(f"fixed, held-out stints: heavy braking {x[list(HEAVY_BRAKING)].sum(axis=1).mean():+.3f} -> "
              f"{spread(y[list(HEAVY_BRAKING)].sum(axis=1))}")
    ga, gb = geometry(base), geometry(new)
    ratio = pd.DataFrame({"before": ga.groupby("corner").effective_curvature_ratio.mean(),
                          "after": gb.groupby("corner").effective_curvature_ratio.mean(),
                          "after min": gb.groupby("corner").effective_curvature_ratio.min(),
                          "after max": gb.groupby("corner").effective_curvature_ratio.max()})
    print("\nFitted curvature ratio per corner, mean over the draws:\n")
    print(ratio.round(3).to_string())
    print("\nLargest change in any draw:", float(np.abs(
        ga.set_index(["draw", "corner"]).effective_curvature_ratio
        - gb.set_index(["draw", "corner"]).effective_curvature_ratio).max().round(3)))


if __name__ == "__main__":
    main(*sys.argv[1:3])
