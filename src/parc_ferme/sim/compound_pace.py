"""Elapsed pace on the Barcelona compound replay, with a support check for late-starting sets."""

import numpy as np
import pandas as pd

from . import barcelona_pace
from .barcelona_sections import LAP, SET


def blend_late_starts(laps, raw, latest):
    """Anchor at the first supported lap. Both subsequent clock changes are model predictions."""
    rows = laps.assign(raw=raw).sort_values("lap_number")
    first = rows.drop_duplicates(SET).set_index(SET)
    first["late_start"] = first.lap_number > first.compound.map(latest)
    first["offset"] = first.raw - first.shared
    rows = rows.join(first[["late_start", "offset"]], on=SET, validate="many_to_one")
    anchored = rows.shared + rows.offset
    return rows.raw.where(~rows.late_start, (rows.raw+anchored)/2).reindex(laps.index)


def compare_clocks(train, laps, *, validation=False):
    """Estimate the clock offset at set start using only the opening inputs and training reference sets."""
    typical = train.exposure.mean()
    train = train.assign(corner_exposure=train.exposure.fillna(typical)-typical)
    rows = laps.assign(corner_exposure=laps.exposure.fillna(typical)-typical).copy()
    compound = barcelona_pace.fit(train.assign(calibrated=train.compound_s),
                                  (*barcelona_pace.FEATURES, "corner_exposure"))
    shared = barcelona_pace.fit(train.assign(calibrated=train.shared))
    latest = train.groupby(["compound", *SET]).lap_number.min().groupby("compound").max()
    # In internal validation, treat the held training sets as unsupported starts to exercise the fallback.
    cutoff = latest*0 if validation else latest
    rows["raw"] = rows.compound_s + compound.seconds(rows)
    rows["shared_pace"] = rows.shared + shared.seconds(rows)
    rows["previous"] = blend_late_starts(rows, rows.raw, cutoff)
    rows["running"] = correct_stint_level(rows, rows.previous, rows.shared_pace, cutoff)
    starts = rows.sort_values("lap_number").drop_duplicates(SET)
    starts["level_s"] = 0.
    starts["supported"] = False
    for i, first in starts.iterrows():
        if first.lap_number <= cutoff.get(first.compound, 0) or first.stint_number == 1:
            continue
        reference = train[train.compound.eq(first.compound) & train.stint_number.gt(1)
                          & train.tyre_age.ge(first.tyre_age)]
        if reference.driver.nunique() < 2:
            continue
        # Re-evaluate the two fitted pace clocks on earlier sets' ages and exposures.
        # The driver's identity and opening race lap come only from the first supported lap.
        scenario = reference.assign(driver=first.driver, stint_number=first.stint_number,
                                    lap_number=first.lap_number+reference.tyre_age-first.tyre_age)
        physical_gap = reference.compound_s-reference.shared
        expected_gap = (.5*(compound.seconds(scenario) + physical_gap + first.raw-first.shared)
                        - shared.seconds(scenario))
        per_set = expected_gap.groupby([reference[k] for k in SET]).mean()
        starts.loc[i, ["level_s", "supported"]] = [per_set.median(), True]
    rows = rows.join(starts.set_index(SET)[["level_s", "supported"]], on=SET, validate="many_to_one")
    return rows, latest


def level_study(laps, conditions):
    gaps = conditions.filter(regex=r"^gap_t\d+$")
    exposure = (1-gaps.clip(0, 2)/2).mean(axis=1).rename("exposure")
    rows = laps.join(exposure, on=LAP, validate="many_to_one")
    train = rows[rows.split.eq("train")]
    # Choose by set-weighted lap MAE on training-only, leave-one-driver-out folds.
    folds = []
    for driver, held in train[train.stint_number.gt(1)].groupby("driver"):
        fold, _ = compare_clocks(train[train.driver.ne(driver)], held, validation=True)
        fold = fold[fold.supported].copy()
        fold["gain"] = (fold.previous-fold.lap_time).abs() - (fold.previous-fold.level_s-fold.lap_time).abs()
        folds.append(fold)
    validated = pd.concat(folds).groupby(["compound", *SET]).gain.mean()
    audit = validated.groupby("compound").agg(["mean", "sem", "count"])
    # A compound's offset is enabled only when its set-averaged gain is resolved from zero.
    audit["approved"] = (audit["mean"]-1.96*audit["sem"]).gt(0)
    clocks, latest = compare_clocks(train, rows)
    approved = clocks.compound.map(audit["approved"]).eq(True)
    clocks["forecast"] = clocks.previous-clocks.level_s.where(approved, 0.)
    if not np.isfinite(clocks.forecast).all():
        raise ValueError("incomplete Barcelona compound pace forecast")
    return clocks, latest, audit.to_dict("index")


def forecast(laps, conditions):
    clocks, latest, _ = level_study(laps, conditions)
    return clocks.forecast, latest


def correct_stint_level(rows, blended, shared_pace, latest):
    """Remove persistent clock disagreement on unsupported starts using only predictions to date."""
    ordered = rows.assign(difference=blended-shared_pace).sort_values("lap_number")
    starts = ordered.groupby(SET).lap_number.transform("min")
    late = starts > ordered.compound.map(latest)
    grouped = ordered.groupby(SET)
    mean_difference = grouped.difference.cumsum() / (grouped.cumcount() + 1)
    return blended - mean_difference.where(late, 0.).reindex(rows.index)
