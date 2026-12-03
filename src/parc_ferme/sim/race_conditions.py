"""Observed lap-start weather and corner traffic for conditional Barcelona race replays."""

import numpy as np
import pandas as pd

from ..laps import LAP_KEY as LAP
from ..models.pace import CLEAR_AIR_S, _robust_lstsq
from ..models.track_traffic import corner_gaps

WEATHER = ["air_temperature", "pressure", "humidity"]


def exposure(gap):
    """Linear proximity from one at zero gap to zero at the S6 clear-air threshold."""
    return np.clip(1 - gap/CLEAR_AIR_S, 0, 1)


def fit_traffic(minima, gaps, train, numbers):
    """Fit within each driver/set/corner, controlling for tyre age on the same set."""
    if not train.split.eq("train").all():
        raise ValueError("traffic fit requires training stints only")
    keys = [*LAP, "corner"]
    rows = minima[[*keys, "v"]].merge(train[[*LAP, "stint_number", "tyre_age"]], on=LAP, validate="many_to_one")
    rows = rows.merge(gaps, on=keys, validate="one_to_one").dropna(subset=["corner_gap", "v", "tyre_age"])
    rows = rows[rows.v > 0].copy()
    rows["exposure"] = exposure(rows.corner_gap)
    rows["log_speed"] = np.log(rows.v)
    cols = ["log_speed", "exposure", "tyre_age"]
    deviations = rows[cols] - rows.groupby(["driver_number", "stint_number", "corner"])[cols].transform("mean")
    slope = _robust_lstsq(deviations[["exposure", "tyre_age"]].to_numpy(), deviations.log_speed.to_numpy())[0]
    reference = rows.groupby("corner").exposure.mean().reindex(numbers)
    # A corner excluded by the grip fit has no calibrated traffic response.
    return max(0., float(-slope)), reference.to_numpy()


def prepare(session, grip, laps):
    numbers = sorted(grip.model.corner_fraction)
    gaps = corner_gaps(session.location, laps, grip.model.reference, grip.model.corner_fraction)
    loss, reference = fit_traffic(grip.minima, gaps, laps[laps.split.eq("train")], numbers)
    weather = session.weather.dropna(subset=WEATHER).sort_values("date")
    rows = pd.merge_asof(laps[[*LAP, "date_start"]].sort_values("date_start"), weather[["date", *WEATHER]],
                         left_on="date_start", right_on="date", direction="backward", tolerance=pd.Timedelta("3min"))
    if rows[WEATHER].isna().any().any():
        raise ValueError("missing recent lap-start weather for a Barcelona replay")
    wide = gaps.pivot(index=LAP, columns="corner", values="corner_gap").reindex(columns=numbers)
    wide.columns = [f"gap_t{n}" for n in numbers]
    return rows.set_index(LAP).join(wide).sort_index(), loss, [None if np.isnan(x) else x for x in reference]


def load_inputs(out):
    return pd.read_csv(out / "race_conditions.csv").set_index(LAP)


def corner_inputs(row, count):
    return np.array([row[f"gap_t{n}"] for n in range(1, count+1)], float)
