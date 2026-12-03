"""Account for the whole-lap residual using the frozen Barcelona backtest predictions."""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from parc_ferme.sim.barcelona import BACKTEST_DIR
from parc_ferme.sim.barcelona_sections import section_budget


def plot(data, names):
    fig, axes = plt.subplots(1, 2, sharex=True, sharey=True, figsize=(9, 5.8))
    fig.subplots_adjust(left=.20, right=.97, bottom=.17, top=.80, wspace=.13)
    y = np.arange(len(names))
    laps = int(data.loc[data["sample"].eq("all held-out laps"), "laps"].iloc[0])
    panels = [("HAM 44", "Hamilton · lap 44"), ("all held-out laps", f"{laps} held-out laps")]
    for ax, (sample, title) in zip(axes, panels, strict=True):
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
    laps = pd.read_csv(BACKTEST_DIR / "lap_predictions.csv")
    sections = pd.read_csv(BACKTEST_DIR / "section_predictions.csv")
    data = section_budget(laps, sections)
    data.to_csv(BACKTEST_DIR / "time_budget.csv", index=False)
    names = pd.read_csv(BACKTEST_DIR / "section_geometry.csv").section.tolist()
    plot(data, names + ["Unallocated"])
