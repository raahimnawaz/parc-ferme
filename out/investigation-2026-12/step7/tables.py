"""Step 7's tables from the bench's raw outputs: the coverage gate per world, variant and quantity, the per-race
resolution verdicts, and the fit diagnostics.

    python out/investigation-2026-12/step7/tables.py out/investigation-2026-12/step7 > out/investigation-2026-12/step7/tables.md
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

WORLDS = ("clean", "confounded", "u_unknown")
VARIANTS = ("braking+minima", "braking", "minima")
QUANTITIES = ("shape", "mu_rel", "cla_rel", "line", "scale", "mu_field", "cla_field")

root = Path(sys.argv[1])


def cell(r) -> str:
    if r is None or not r.n:
        return "—"
    gate = "calibrated" if r.calibrated else "not calibrated"
    return f"{r.cover_95:.2f} / {r.sd_z:.2f}, {gate}"


print("## Coverage gate: cover_95 / sd_z (calibrated needs cover_95 >= 0.90 and sd_z <= 1.25)\n")
for w in WORLDS:
    s = pd.read_csv(root / w / "summary.csv").set_index(["variant", "quantity"])
    n_races = len(list((root / w).glob("scores_*.csv")))
    print(f"### {w} ({n_races} races)\n")
    print("| Quantity | " + " | ".join(VARIANTS) + " |")
    print("|---|" + "---|" * len(VARIANTS))
    for q in QUANTITIES:
        row = [cell(s.loc[(v, q)]) if (v, q) in s.index else "—" for v in VARIANTS]
        print(f"| {q} | " + " | ".join(row) + " |")
    print()
    print("| Quantity | Design spread | " + " | ".join(f"{v}: median SE, RMS error, mean z" for v in VARIANTS) + " |")
    print("|---|---:|" + "---|" * len(VARIANTS))
    for q in QUANTITIES:
        sd = s.loc[(VARIANTS[0], q), "design_sd"] if (VARIANTS[0], q) in s.index else np.nan
        parts = []
        for v in VARIANTS:
            if (v, q) not in s.index or not s.loc[(v, q)].n:
                parts.append("—")
                continue
            r = s.loc[(v, q)]
            parts.append(f"{r.median_se:.4f}, {r.rms_error:.4f}, {r.mean_z:+.2f}")
        sd_txt = "—" if not np.isfinite(sd) else f"{sd:.4f}"
        print(f"| {q} | {sd_txt} | " + " | ".join(parts) + " |")
    print()

print("## Per-race resolution verdicts (count of races)\n")
print("| World | Variant | Quantity | resolved | interval only | not resolved |")
print("|---|---|---|---:|---:|---:|")
for w in WORLDS:
    r = pd.read_csv(root / w / "resolution.csv")
    for (v, q), g in r.groupby(["variant", "quantity"], sort=False):
        c = g.verdict.value_counts()
        print(f"| {w} | {v} | {q} | {c.get('resolved', 0)} | {c.get('interval only', 0)} | {c.get('not resolved', 0)} |")
print()

print("## Fit diagnostics, median over races\n")
cols = ["rows", "corners_fitted", "rms_kph", "minima_mean_resid_kph", "braking_mean_resid_kph", "nfev", "seconds"]
print("| World | Variant | " + " | ".join(cols) + " |")
print("|---|---|" + "---:|" * len(cols))
for w in WORLDS:
    info = pd.concat([pd.read_csv(p) for p in sorted((root / w).glob("info_*.csv"))], ignore_index=True)
    med = info.groupby("variant")[cols].median()
    for v in VARIANTS:
        if v in med.index:
            print(f"| {w} | {v} | " + " | ".join(f"{med.loc[v, c]:.3g}" for c in cols) + " |")
    if "free_u_sv_ratio" in info:
        sv = info.free_u_sv_ratio.dropna()
        print(f"| {w} | u freed: smallest/largest singular value | median {sv.median():.2e} "
              f"(range {sv.min():.2e}–{sv.max():.2e}) |" + " |" * (len(cols) - 1))
    print(f"| {w} | race seconds (median) | {info.race_seconds.median():.1f} |" + " |" * (len(cols) - 1))
