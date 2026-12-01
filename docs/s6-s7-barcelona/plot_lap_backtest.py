"""Plot the early-to-late lap-time change on each eligible held-out set."""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from parc_ferme.paths import REPORTS

rows = pd.read_csv(REPORTS / "11307" / "lap_backtest" / "stint_changes.csv")
rows = rows[rows.metric.eq("lap")]
fig, axes = plt.subplots(1, 2, figsize=(10, 6.6), sharex=True)
fig.subplots_adjust(left=.12, right=.98, top=.82, bottom=.14, wspace=.35)
for ax, (split, label) in zip(axes, [("driver", "Held-out drivers"), ("stint", "Held-out final stints")], strict=True):
    g = rows[rows.split.eq(split)].sort_values("measured")
    y = np.arange(len(g))
    ax.hlines(y, g[["current", "combined", "measured"]].min(axis=1),
              g[["current", "combined", "measured"]].max(axis=1), color="#c6cacf", linewidth=1.3)
    ax.scatter(g.current, y, marker="|", s=100, linewidth=2, color="#687380", label="Current sim", zorder=3)
    ax.scatter(g.combined, y, marker="o", s=38, facecolor="white", edgecolor="#076c73", linewidth=1.6,
               label="S6/S7 sim", zorder=4)
    ax.scatter(g.measured, y, marker="d", s=24, color="#aa4616", label="Observed", zorder=4)
    ax.set_yticks(y, [f"{d} · S{n}" for d, n in zip(g.driver, g.stint_number, strict=True)], fontsize=8.5)
    ax.set_ylim(max(rows.groupby("split").size())-.4, -.7)
    ax.axvline(0, color="#9a9a9a", linestyle="--", linewidth=.85)
    ax.grid(axis="x", alpha=.15)
    ax.spines[["left", "right", "top"]].set_visible(False)
    ax.tick_params(axis="y", length=0, pad=5)
    ax.set_title(f"{label} ({len(g)} sets)", fontsize=12, loc="left")
fig.suptitle("Barcelona race pace as the tyres aged", x=.12, y=.98, ha="left", fontsize=17, weight="bold")
fig.legend(*axes[0].get_legend_handles_labels(), loc="upper left", bbox_to_anchor=(.11, .94),
           frameon=False, ncol=3)
fig.supxlabel("Last third minus first third of the stint (s per lap)", y=.045, fontsize=11)
fig.savefig(Path(__file__).with_name("lap-model.png"), dpi=170)
