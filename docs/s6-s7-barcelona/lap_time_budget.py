"""Account for the whole-lap residual using the frozen Barcelona backtest predictions."""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from parc_ferme.paths import REPORTS
from parc_ferme.sim.barcelona_sections import LAP

OUT = REPORTS / "11307" / "lap_backtest"
MODELS = ("current", "combined", "blend", "distance", "fixed")


def budget(laps, sections):
    """Include the residual over unobserved sections so each split adds to its actual mean lap error."""
    tables = []
    subsets = {"held-out drivers": laps[laps.split.eq("driver")], "held-out stints": laps[laps.split.eq("stint")],
               "all held-out laps": laps, "HAM 44": laps[laps.driver.eq("HAM") & laps.lap_number.eq(44)]}
    for label, g in subsets.items():
        selection = sections.merge(g[LAP], on=LAP, validate="many_to_one")
        known = selection.dropna(subset=["observed_s"])
        groups = known.groupby("section", sort=False)
        table = groups.size().rename("timed_laps").to_frame()
        for model in MODELS:
            table[model] = (known.observed_s-known[model]).groupby(known.section).sum()/len(g)
        unresolved = {}
        for model in MODELS:
            unresolved[model] = (g.lap_time-g[model]).mean()-table[model].sum()
        # Count laps with at least one unsupported gate.
        unresolved["timed_laps"] = len(g)-int(known.groupby(LAP).size().eq(sections.section.nunique()).sum())
        table.loc["Unallocated", :] = unresolved
        tables.append(table.reset_index().assign(sample=label, laps=len(g)))
    return pd.concat(tables, ignore_index=True)


def plot(data, names):
    fig, axes = plt.subplots(1, 2, sharex=True, sharey=True, figsize=(9, 5.8))
    fig.subplots_adjust(left=.20, right=.97, bottom=.17, top=.80, wspace=.13)
    y = np.arange(len(names))
    for ax, (sample, title) in zip(axes, [("HAM 44", "Hamilton · lap 44"), ("all held-out laps", "505 held-out laps")],
                                   strict=True):
        g = data[data["sample"].eq(sample)].set_index("section").reindex(names)
        ax.axvline(0, color="#555", lw=.8)
        ax.hlines(y, g.combined, g.fixed, color="#aeb5bb", lw=1.4)
        ax.scatter(g.combined, y, s=38, marker="o", facecolors="white", edgecolors="#ae591d",
                   lw=1.7, label="Previous S6/S7", zorder=3)
        ax.scatter(g.fixed, y, s=31, marker="D", color="#006c70", label="Revised", zorder=4)
        ax.grid(axis="x", alpha=.15)
        ax.spines[["top", "left", "right"]].set_visible(False)
        ax.tick_params(axis="y", length=0, pad=6)
        ax.set_yticks(y, names)
        ax.set_title(title, loc="left", fontsize=12)
    axes[0].invert_yaxis()
    fig.suptitle("Where the Barcelona sim gains time", x=.20, ha="left", y=.98, fontsize=17, weight="bold")
    fig.legend(*axes[0].get_legend_handles_labels(), bbox_to_anchor=(.19, .935), loc="upper left", ncol=2,
               frameon=False)
    fig.supxlabel("Observed − simulated seconds per lap  ·  positive = sim faster", y=.05, fontsize=10)
    fig.savefig(Path(__file__).with_name("lap-time-budget.png"), dpi=165)
    plt.close(fig)


if __name__ == "__main__":
    laps = pd.read_csv(OUT / "lap_predictions.csv")
    sections = pd.read_csv(OUT / "section_predictions.csv")
    data = budget(laps, sections)
    data.to_csv(OUT / "time_budget.csv", index=False)
    names = pd.read_csv(OUT / "section_geometry.csv").section.tolist()
    plot(data, names + ["Unallocated"])
