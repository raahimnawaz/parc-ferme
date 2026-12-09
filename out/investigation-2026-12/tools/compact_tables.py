"""The record's per-step section tables: unseen drivers, the sections the investigation follows, chosen replays.

    python compact_tables.py ROOT > compact_tables.md

Same arithmetic as section_tables.py (which prints every replay, both held-out sets)."""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(sys.argv[1])
DRAWS = ["backtest", *[f"backtest_{k}" for k in range(1, 8)]]
ROWS = [("Start to T1 braking", "Main straight, line to T1 braking"), ("Approach to T4", "Approach to T4"),
        ("T9", "T9"), ("T13–T14", "T13–T14"), ("T1–T3", "Braking zone T1–T3"), ("T4", "Braking zone T4"),
        ("T5–T6", "Braking zone T5–T6"), ("T7–T8", "Braking zone T7–T8"), ("T10–T12", "Braking zone T10–T12"),
        ("Back straight", "Back straight"), ("Run to finish", "Run to finish"), ("Whole lap", "Whole lap")]
LAP = ["driver_number", "lap_number"]


def scored(d):
    laps = pd.read_csv(ROOT / "base" / d / "lap_predictions.csv")
    return laps[laps.published_physics.notna() & (laps.split == "driver")]


def observed(d):
    sec = pd.read_csv(ROOT / "base" / d / "section_predictions.csv")
    o = sec.merge(scored(d)[LAP], on=LAP)
    return o[o.observed_s.notna()]


def base(col):
    out = {}
    for d in DRAWS:
        o = observed(d)
        s = (o[col] - o.observed_s).groupby(o.section).mean()
        laps = scored(d)
        s["Whole lap"] = (laps[col] - laps.lap_time).mean()
        out[d] = s
    return out


def bench(folder, policy):
    out = {}
    for d in DRAWS:
        sec = pd.read_csv(ROOT / folder / d / "sections.csv")
        lap = pd.read_csv(ROOT / folder / d / "laps.csv")
        m = sec[sec.policy == policy].merge(observed(d)[LAP + ["section", "observed_s"]], on=LAP + ["section"])
        s = (m.time_s - m.observed_s).groupby(m.section).mean()
        lp = lap[lap.policy == policy].merge(scored(d)[LAP + ["lap_time"]], on=LAP, suffixes=("_sim", ""))
        s["Whole lap"] = (lp.lap_time_sim - lp.lap_time).mean()
        out[d] = s
    return out


def agg(path, variant):
    df = pd.read_csv(path)
    g = df[(df.split == "driver") & (df.variant == variant)]
    return {d: g[g.draw == d].set_index("section").error_s for d in DRAWS}


def fmt(vals):
    s = pd.Series(vals, dtype=float)
    return f"{s.mean():+.3f} ({s.min():+.3f} to {s.max():+.3f})"


def table(title, cols):
    print(f"\n<!-- {title} -->\n")
    print("| Unseen drivers, mean signed error [s] | " + " | ".join(cols) + " |")
    print("|---|" + "---:|" * len(cols))
    for key, label in ROWS:
        print(f"| {label} | " + " | ".join(fmt([cols[c][d].get(key) for d in DRAWS]) for c in cols) + " |")


race = base("race")
table("step1", {"Revised path": base("fixed"), "Race replay": race, "Corrected replay": base("calibrated")})
table("step2", {"Race replay": race, "Same energy, straights only": bench("step2/relocate", "straights"),
                "Straights, spending only what it recovers": bench("step2/relocate", "straights_own_harvest")})
table("step3", {"Race replay": race, "With the rear-axle limit": bench("step3/traction", "traction"),
                "Limit, at the replay's energy": bench("step3/traction", "traction_same_energy")})
p4 = ROOT / "step4/braking_split2/sections.csv"
table("step4", {"Revised path": agg(p4, "revised"), "Utilisation 0.85": agg(p4, "utilisation 0.85"),
                "Utilisation 0.90": agg(p4, "utilisation 0.90"), "Wings closing 0.4 s": agg(p4, "wings 0.4 s"),
                "Rear-axle recovery only": agg(p4, "only rear_recovery")})
p5 = ROOT / "step5/speed_profiles5/sections.csv"
table("step5", {"Race replay": agg(p5, "race"), "T3 on the line's curvature": agg(p5, "race, T3 unscaled"),
                "T7 on the line's curvature": agg(p5, "race, T7 unscaled"),
                "T9 on the line's curvature": agg(p5, "race, T9 unscaled")})
