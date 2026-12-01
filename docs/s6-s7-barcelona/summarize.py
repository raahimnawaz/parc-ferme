"""Summarize the non-Ferrari replication sample from field_study.py and draw the comparison."""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from parc_ferme.paths import REPORTS

OUT = REPORTS / "11307" / "stint_field"


def read(name):
    data = pd.read_csv(OUT / f"{name}.csv.gz")
    return data[~data.driver.isin(["HAM", "LEC"])]


def tyre_summary(changes):
    records = []
    metrics = [c for c in changes if c.startswith("change_")]
    for (traffic, corner), group in changes.groupby(["traffic", "corner"]):
        for metric in metrics:
            values = group.set_index("driver")[metric].dropna()
            drivers = values.groupby(level="driver").median()
            records.append({"corner": corner, "traffic": traffic, "metric": metric, "stints": len(values),
                            "up": values.gt(0).sum(), "down": values.lt(0).sum(), "stint_median": values.median(),
                            "drivers": len(drivers), "drivers_up": drivers.gt(0).sum(),
                            "drivers_down": drivers.lt(0).sum(), "driver_median": drivers.median(),
                            "driver_q25": drivers.quantile(.25), "driver_q75": drivers.quantile(.75)})
    return pd.DataFrame(records)


def pair_summary(pairs):
    records = []
    for fuel, g in pairs.groupby("fuel_case"):
        for a, b in [(1, 10), (10, 7), (1, 7)]:
            margin = g[f"brake_work_low_mj_t{a}"] - g[f"brake_work_high_mj_t{b}"]
            reverse = g[f"brake_work_low_mj_t{b}"] - g[f"brake_work_high_mj_t{a}"]
            sample = g.assign(margin=margin).dropna(subset=["margin"])
            stints = sample.groupby(["driver", "stint"]).margin.median()
            drivers = stints.groupby("driver").median()
            records.append({"fuel_case": fuel, "a": a, "b": b, "pairs": len(sample), "a_greater": margin.gt(0).sum(),
                            "overlap": ((margin <= 0) & (reverse <= 0)).sum(), "b_greater": reverse.gt(0).sum(),
                            "stints": len(stints), "stints_positive_margin": stints.gt(0).sum(),
                            "drivers": len(drivers), "drivers_positive_margin": drivers.gt(0).sum()})
    return pd.DataFrame(records)


def driver_summary(changes, windows, pairs):
    timed = changes[changes.corner.eq(10) & changes.traffic.eq("all")]
    result = timed.groupby("driver").agg(sets_with_green_laps=("stint", "size"), green_laps=("green_laps", "sum"),
                                         t10_comparable_sets=("change_corner_time_s", "count"),
                                         t10_change_s=("change_corner_time_s", "median"),
                                         t10_min_speed_change_kph=("change_apex_kph", "median"))
    result["t10_sets_slower"] = timed.change_corner_time_s.gt(0).groupby(timed.driver).sum()
    base = windows[windows.fuel_case.eq("fixed_20")].groupby(["driver", "stint"]).gain_mj.median()
    result["friction_floor_gain_mj"] = base.groupby("driver").median()
    base = pairs[pairs.fuel_case.eq("fixed_20")].set_index("driver")
    for a, b in [(1, 10), (10, 7)]:
        delta = (base[f"brake_work_low_mj_t{a}"] - base[f"brake_work_high_mj_t{b}"]).dropna()
        result[f"t{a}_over_t{b}_matched_laps"] = delta.groupby("driver").size()
        result[f"t{a}_over_t{b}_wins"] = delta.gt(0).groupby("driver").sum()
    return result


def figure(tyres, pairs):
    fig, (ax, bx) = plt.subplots(2, figsize=(9, 6.8), gridspec_kw={"height_ratios": [1.3, 1]}, layout="constrained")
    timing = tyres[tyres.metric.eq("change_corner_time_s")]
    all_gaps = timing[timing.traffic.eq("all")].sort_values("corner")
    clear = timing[timing.traffic.eq("clear")].sort_values("corner")
    ax.axhline(0, color="#7e868a", lw=1)
    ax.vlines(all_gaps.corner-.1, all_gaps.driver_q25, all_gaps.driver_q75, color="#26485e", lw=2)
    ax.scatter(all_gaps.corner-.1, all_gaps.driver_median, s=27, color="#26485e", label="All gaps, median and IQR")
    ax.scatter(clear.corner+.13, clear.driver_median, s=30, marker="D", color="#bf621a", label="Gap ≥2 s, median")
    ax.set(xticks=all_gaps.corner, xlabel="Barcelona turn", ylabel="Late minus early time (s)")
    ax.set_title("Within-stint corner time, with each driver weighted equally", loc="left", fontweight="bold")
    ax.legend(frameon=False, fontsize=9, loc="upper right")
    ax.margins(y=.22)
    selected = pairs[pairs.fuel_case.eq("fixed_20")].reset_index(drop=True)
    y = np.arange(len(selected))
    left = np.zeros(len(selected))
    for key, color, label in (("a_greater", "#28756d", "First turn higher"),
                              ("overlap", "#c5cdce", "Ranges overlap"), ("b_greater", "#bc703a", "Second turn higher")):
        widths = 100*selected[key]/selected.pairs
        bx.barh(y, widths, left=left, color=color, height=.52, label=label)
        left += widths
    bx.set(yticks=y, yticklabels=[f"T{r.a} vs T{r.b}   (n={r.pairs})" for r in selected.itertuples()],
           xlim=(0, 100), xlabel="Share of matched driver-laps (%)")
    bx.invert_yaxis()
    bx.set_title("Sampled braking work on the same lap, 20 kg fuel assumption", loc="left", fontweight="bold")
    bx.legend(loc="upper center", bbox_to_anchor=(.5, -.32), ncol=3, fontsize=9, frameon=False)
    for axis in (ax, bx):
        axis.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Barcelona 2026  |  20 drivers outside Ferrari", fontsize=15, fontweight="bold")
    fig.savefig(Path(__file__).with_name("field-patterns.png"), dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    changes, matched = read("stint_changes"), read("matched_braking")
    tyres, pairs = tyre_summary(changes), pair_summary(matched)
    driver_summary(changes, read("braking_windows"), matched).to_csv(OUT / "driver_summary.csv")
    tyres.to_csv(OUT / "tyre_summary.csv", index=False)
    pairs.to_csv(OUT / "brake_comparisons.csv", index=False)
    figure(tyres, pairs)
