"""Paired S2 corner-speed comparisons on one fitted line, car and set of circuit gates."""

import numpy as np
import pandas as pd

from ..models import grip
from ..models.state import MAX_GAP_S
from ..sim.ggv import TwoTrack
from ..telemetry import placed_samples


def refitted_field_car(analysis):
    """Refit the S2 two-track car to corner targets from the training laps."""
    model = analysis.model
    targets = analysis.field.corners.set_index("corner").real_kph/3.6
    return grip.fit_car(model.line, model.zones, analysis.field.car, model.corner_fraction, targets,
                        two_track=TwoTrack()).car


def score(analysis, observed):
    model, car = analysis.model, analysis.field.car
    geometry = TwoTrack()
    training_target = analysis.field.corners.set_index("corner").real_kph/3.6
    refit = refitted_field_car(analysis)
    predicted = {}
    for name, vehicle, envelope in (("point_mass", car, None), ("two_track", car, geometry),
                                    ("two_track_refit", refit, geometry)):
        minima = grip.sim_corner_minima(model.line, vehicle, model.zones, model.corner_fraction, two_track=envelope)
        predicted[name] = (3.6*minima).reindex(training_target.index)
    rows = []
    for (sample, corner), group in observed.groupby(["split", "corner"]):
        if corner not in predicted["point_mass"]:
            continue
        measured = 3.6*group.v.median()
        rows.append({"sample": sample, "corner": corner, "laps": group.v.count(), "observed_kph": measured,
                     **{name: values[corner] for name, values in predicted.items()}})
    return pd.DataFrame(rows)


def held_out(session, analysis, laps):
    samples = placed_samples(session.car_data, session.location, laps, analysis.model.reference,
                             max_location_gap_s=MAX_GAP_S)
    observed = grip.corner_minima(samples, analysis.model.corner_fraction)
    observed = observed.merge(laps[["driver_number", "lap_number", "split"]], on=["driver_number", "lap_number"],
                              validate="many_to_one")
    return score(analysis, observed)


def summary(rows):
    results = []
    for sample, corners in rows.groupby("sample"):
        for name in ("point_mass", "two_track", "two_track_refit"):
            error = corners[name] - corners.observed_kph
            focus = error[corners.corner.isin([2, 8, 9])]
            results.append({"sample": sample, "model": name, "corners": len(corners),
                            "rms_kph": np.sqrt(np.mean(error**2)), "focus_rms_kph": np.sqrt(np.mean(focus**2))})
    return results
