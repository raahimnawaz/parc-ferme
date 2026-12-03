"""Elapsed pace on the Barcelona compound replay, with a support check for late-starting sets."""

import numpy as np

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


def forecast(laps, conditions):
    gaps = conditions.filter(regex=r"^gap_t\d+$")
    exposure = (1 - gaps.clip(0, 2)/2).mean(axis=1).rename("corner_exposure")
    rows = laps.join(exposure, on=LAP, validate="many_to_one")
    training = rows.split.eq("train")
    typical = rows.loc[training, "corner_exposure"].mean()
    rows["corner_exposure"] = rows.corner_exposure.fillna(typical)-typical
    train = rows.loc[training].assign(calibrated=rows.loc[training, "compound_s"])
    model = barcelona_pace.fit(train, (*barcelona_pace.FEATURES, "corner_exposure"))
    raw = rows.compound_s + model.seconds(rows)
    if not np.isfinite(raw).all():
        raise ValueError("incomplete Barcelona compound pace forecast")
    latest = train.groupby(["compound", *SET]).lap_number.min().groupby("compound").max()
    return blend_late_starts(rows, raw, latest), latest
