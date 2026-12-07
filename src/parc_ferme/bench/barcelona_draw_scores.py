"""Summarise all line draws on identical supported lap IDs within each scored section."""

from functools import reduce
from importlib.resources import files

import pandas as pd

from ..laps import LAP_KEY
from . import ggv, hybrid, t1_braking, turn2

KEYS = ["split", *LAP_KEY]


def common_keys(frames, keys):
    return reduce(lambda a, b: a.merge(b, on=keys, validate="one_to_one"), (f[keys] for f in frames))


def summarise(root, seeds):
    historical = pd.read_csv(files(__package__).joinpath("barcelona_t2_holdout.csv"))
    original = historical[historical.t2_supported]
    t2, sectors, brakes, laps = {}, {}, {}, {}
    s2, parity = [], []
    for seed in seeds:
        path = root/f"seed-{seed}"
        s2.append(pd.DataFrame(ggv.summary(pd.read_csv(path/"s2.csv"))).assign(seed=seed))
        parity.append(pd.read_csv(path/"turn2/parity.csv").assign(seed=seed))
        rows = pd.read_csv(path/"hybrid/heldout_sections.csv").dropna(subset=["observed_s", "entry_kph", "min_kph"])
        t2[seed] = original[KEYS].merge(rows[rows.section.eq("T2 window")], on=KEYS, validate="one_to_one")
        sectors[seed] = rows[rows.section.ne("T2 window")].merge(historical[KEYS], on=KEYS, validate="many_to_one")
        br = pd.read_csv(path/"braking/lap_predictions.csv")
        required = [*t1_braking.METRICS, *(f"{m}_{k}" for m in ("qss", "hybrid") for k in t1_braking.METRICS)]
        brakes[seed] = br[br.t2_pair].dropna(subset=required).merge(t2[seed][KEYS], on=KEYS, validate="one_to_one")
        laps[seed] = pd.read_csv(path/"hybrid/heldout_laps.csv").merge(historical[KEYS], on=KEYS, validate="one_to_one")

    corner_keys = common_keys(t2.values(), KEYS)
    section_keys = common_keys(sectors.values(), [*KEYS, "section"])
    brake_keys = common_keys(brakes.values(), KEYS)
    lap_keys = common_keys(laps.values(), KEYS)
    t2_scores, fixed_scores, section_scores, brake_scores, lap_scores = [], [], [], [], []
    for seed in seeds:
        path = root/f"seed-{seed}"
        pred = pd.read_csv(path/"hybrid/section_predictions.csv")
        rows = corner_keys.merge(t2[seed], on=KEYS, validate="one_to_one")
        t2_scores.append(hybrid.summaries(rows, pred).assign(seed=seed))
        native = pd.read_csv(path/"turn2/predictions.csv").query("subdivision == 1")
        fixed_scores.append(turn2.score(rows, native).assign(seed=seed))
        section_rows = section_keys.merge(sectors[seed], on=[*KEYS, "section"], validate="one_to_one")
        section_scores.append(hybrid.summaries(section_rows, pred).assign(seed=seed))
        brake_rows = brake_keys.merge(brakes[seed], on=KEYS, validate="one_to_one")
        scored = t1_braking.score(brake_rows).query("selection == 'supported T2 pairs'").drop(columns="selection")
        brake_scores.append(scored.assign(seed=seed))
        for split, sub in lap_keys.merge(laps[seed], on=KEYS, validate="one_to_one").groupby("split"):
            times = pd.read_csv(path/"hybrid/lap_scores.csv")
            for row in times[times.split.eq(split)].itertuples():
                lap_scores.append({"split": split, "model": row.model, "seed": seed, "paired": len(sub),
                                   "predicted_s": row.predicted_s, "observed_s": sub.lap_time.median(),
                                   "mae_s": (sub.lap_time-row.predicted_s).abs().mean()})

    out = root/"common_laps"
    out.mkdir(exist_ok=True)
    for name, tables in (("s2", s2), ("parity", parity), ("fixed_turn2", fixed_scores), ("turn2", t2_scores),
                         ("sections", section_scores), ("braking", brake_scores), ("laps", [pd.DataFrame(lap_scores)])):
        pd.concat(tables, ignore_index=True).to_csv(out/f"{name}.csv", index=False)
    corner_keys.to_csv(out/"turn2_keys.csv", index=False)
    brake_keys.to_csv(out/"braking_keys.csv", index=False)
    return out
