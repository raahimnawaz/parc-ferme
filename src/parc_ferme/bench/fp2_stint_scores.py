"""Paired FP2 errors by tyre stint and headway on the frozen Barcelona draws."""
import numpy as np
import pandas as pd

from ..laps import LAP_KEY

METRICS = ("time_s", "apex_kph", "entry_kph", "min_kph")
MODELS = {"qss": "qss_feed", "hybrid": "feed"}
GAPS = ["gap_0_s", "gap_1_s", "gap_2_s"]


def paired_laps(runs, seeds):
    keys = runs.groupby(LAP_KEY, sort=False)
    if (runs.duplicated([*LAP_KEY, "seed"]).any() or set(runs.seed) != set(seeds)
            or not keys.seed.size().eq(len(seeds)).all()):
        raise ValueError("each assigned lap must have exactly one record for every requested draw")
    if runs.primary.any():
        raise ValueError("the original FP2 stint belongs to the previous comparison")
    columns = [*METRICS, "input_kph", *(f"{m}_{k}" for m in MODELS.values() for k in METRICS)]
    valid = runs.feed_status.eq("solved") & np.isfinite(runs[columns]).all(axis=1)
    matched = valid.groupby([runs[k] for k in LAP_KEY]).transform("all")
    frame = runs[matched].copy()
    gaps = frame[GAPS]
    near = gaps.le(1.5).any(axis=1)
    far = gaps.notna().all(axis=1) & ~near
    by_lap = [frame[k] for k in LAP_KEY]
    frame["traffic"] = np.select([near.groupby(by_lap).transform("all"), far.groupby(by_lap).transform("all")],
                                 ["nearby", "no nearby observed"], default="uncertain")
    return frame


def score_group(frame):
    # Each lap has the same draws in both models. Compute absolute error before averaging.
    errors = pd.DataFrame({f"{name}_{metric}_mae": (frame[f"{prefix}_{metric}"]-frame[metric]).abs()
                           for name, prefix in MODELS.items() for metric in METRICS})
    for k in METRICS:
        errors[f"delta_{k}"] = errors[f"hybrid_{k}_mae"]-errors[f"qss_{k}_mae"]
    mean = errors.mean()
    by_draw = errors.groupby(frame.seed).mean()
    speed_cols = [f"delta_{k}" for k in METRICS[1:]]
    time_win = by_draw.delta_time_s.lt(0)
    speed_win = by_draw[speed_cols].le(0).all(axis=1)
    passes = mean.delta_time_s < 0 and mean[speed_cols].le(0).all()
    return {**mean.to_dict(), "laps": len(frame[LAP_KEY].drop_duplicates()), "draws": len(by_draw),
            "time_closer": bool(mean.delta_time_s < 0), "passes": bool(passes),
            "draws_passing": int((time_win & speed_win).sum()), "draws_time_closer": int(time_win.sum())}


def summarise_stints(root):
    seeds = (0, 1, 2)
    runs = pd.concat([pd.read_csv(root/f"seed-{s}.csv") for s in seeds], ignore_index=True)
    paired = paired_laps(runs, seeds)
    assigned = runs.groupby(["driver", "stint_number"]).lap_number.nunique()
    rows = []
    def add(frame, driver, stint, compound, eligible):
        for name, subset in [("all", frame), *frame.groupby("traffic")]:
            rows.append({"driver": driver, "stint": stint, "compound": compound, "traffic": name,
                         "eligible_stint_laps": eligible, **score_group(subset)})

    add(paired, "Field", 0, "all", int(assigned.sum()))
    for (driver, stint, compound), group in paired.groupby(["driver", "stint_number", "compound"]):
        add(group, driver, stint, compound, int(assigned.loc[driver, stint]))
    pd.DataFrame(rows).to_csv(root/"stint-scores.csv", index=False, float_format="%.7f")
    columns = ["seed", "driver", *LAP_KEY, "stint_number", "compound", "input_kph", *GAPS, "traffic",
               *METRICS, *(f"{m}_{k}" for m in MODELS.values() for k in METRICS)]
    paired.sort_values(["driver", "lap_number", "seed"])[columns].to_csv(
        root/"paired-laps.csv", index=False, float_format="%.7f")
