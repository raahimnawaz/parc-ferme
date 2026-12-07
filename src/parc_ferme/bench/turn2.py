"""Paired Barcelona Turn 2 timing and speed backtest on the original S2 holdouts."""

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from ..models import grip
from ..models.state import MAX_GAP_S
from ..sim.barcelona import RACE
from ..sim.barcelona_backtest import split_laps
from ..sim.barcelona_sections import section_observations
from ..sim.ggv import TwoTrack
from ..sim.lapsim import simulate
from ..sim.turn2_mpcc import TIME_TOLERANCE, drive, reference_grid
from ..telemetry import placed_samples
from .ggv import refitted_field_car


def predictions(model, car, lap, subdivision):
    grid = reference_grid(model, lap, subdivision)
    velocity = grid.qss_ms.to_numpy()
    qss = pd.DataFrame({"distance": grid.distance, "speed_ms": velocity, "offset_m": 0.,
                        "dt_s": np.r_[2*np.diff(grid.distance)/(velocity[:-1]+velocity[1:]), 0.]})
    matched = drive(grid, car, track_speed=True)
    error = abs(matched.dt_s.sum()/qss.dt_s.sum()-1)
    if error > TIME_TOLERANCE:
        raise ValueError(f"Turn 2 reference tracking missed QSS time by {error:.2%}")
    free = drive(grid, car, track_speed=False)
    traces, estimates = [], []
    for name, frame in (("qss", qss), ("mpcc_match", matched), ("mpcc", free)):
        if not np.allclose(frame.speed_ms.iloc[[0, -1]], velocity[[0, -1]], rtol=0, atol=1e-5):
            raise ValueError(f"Turn 2 {name} missed a boundary speed")
        traces.append(frame.assign(model=name, s2_sample=grid.s2_sample))
        estimates.append({"model": name, "corner_s": frame.dt_s.sum(), "gate_min_kph": 3.6*frame.speed_ms.min(),
                          "s2_min_kph": 3.6*frame.speed_ms[grid.s2_sample].min(),
                          "entry_kph": 3.6*frame.speed_ms.iloc[0], "exit_kph": 3.6*frame.speed_ms.iloc[-1],
                          "max_offset_m": frame.offset_m.abs().max()})
    return pd.concat(traces, ignore_index=True), pd.DataFrame(estimates)


def observations(session, model, holdout, limits):
    # Timing and gate-inclusive minimum use the very same two physical gates for both model and telemetry.
    lo, hi = limits
    gates = pd.DataFrame({"section": ["approach", "T2", "remainder"], "end": [lo, hi, model.line.length]})
    timed = section_observations(session, model, holdout, gates, controls=True)
    timed = timed.loc[timed.section.eq("T2"), [*LAP_KEY, "observed_s", "entry_kph", "min_kph", "exit_kph"]]
    # Preserve the published S2 metric as a separate cross-check: sampled minimum on the measured reference.
    samples = placed_samples(session.car_data, session.location, holdout, model.reference,
                             max_location_gap_s=MAX_GAP_S)
    mins = grip.corner_minima(samples, {2: model.corner_fraction[2]})
    mins["observed_s2_min_kph"] = 3.6*mins.v
    rows = holdout[[*LAP_KEY, "driver", "stint_number", "split"]].merge(timed, on=LAP_KEY, how="left",
                                                                        validate="one_to_one")
    return rows.merge(mins[[*LAP_KEY, "observed_s2_min_kph"]], on=LAP_KEY, how="left", validate="one_to_one")


def score(rows, predictions):
    stats = []
    for group, sample in rows.groupby("split"):
        paired = sample.dropna(subset=["observed_s", "min_kph", "observed_s2_min_kph"])
        for p in predictions.itertuples():
            stats.append({"split": group, "model": p.model, "assigned": len(sample), "paired": len(paired),
                          "observed_time_median_s": paired.observed_s.median(),
                          "observed_gate_min_median_kph": paired.min_kph.median(),
                          "observed_s2_min_median_kph": paired.observed_s2_min_kph.median(),
                          "observed_entry_median_kph": paired.entry_kph.median(),
                          "observed_exit_median_kph": paired.exit_kph.median(),
                          "corner_mae_s": (paired.observed_s-p.corner_s).abs().mean(),
                          "gate_min_mae_kph": (paired.min_kph-p.gate_min_kph).abs().mean(),
                          "s2_min_mae_kph": (paired.observed_s2_min_kph-p.s2_min_kph).abs().mean()})
    return pd.DataFrame(stats)


def run(session, out, *, plot=False):
    if session.key != RACE:
        raise ValueError("Turn 2 benchmark requires the Barcelona race")
    laps = split_laps(session)
    fit = grip.analyse(session, laps[laps.split.eq("train")])
    car = refitted_field_car(fit)
    model = fit.model
    lap = simulate(model.line, car, model.zones, two_track=TwoTrack())
    traces, estimates = predictions(model, car, lap, 1)
    _, refined = predictions(model, car, lap, 2)
    limits = traces.distance.agg(["min", "max"]).to_numpy()
    holdout = laps[~laps.split.eq("train")]
    rows = observations(session, model, holdout, limits)
    scores = score(rows, estimates)
    out.mkdir(parents=True, exist_ok=True)
    traces.to_csv(out/"traces.csv", index=False)
    pd.concat([estimates.assign(subdivision=1), refined.assign(subdivision=2)]).to_csv(out/"predictions.csv",
                                                                                      index=False)
    rows.to_csv(out/"heldout_laps.csv", index=False)
    scores.to_csv(out/"scores.csv", index=False)
    if plot:
        from ..sim.plot import plot_turn2

        supported = rows.dropna(subset=["observed_s", "min_kph", "observed_s2_min_kph"])
        selected = holdout.merge(supported[LAP_KEY], on=LAP_KEY, validate="one_to_one")
        edges = np.linspace(*limits, 12)
        gates = pd.DataFrame({"section": range(len(edges)+1), "end": np.r_[edges, model.line.length]})
        sections = section_observations(session, model, selected, gates, controls=True)
        profile = sections.merge(selected[[*LAP_KEY, "split"]], on=LAP_KEY, validate="many_to_one")
        intervals = profile[profile.section.between(1, len(edges)-1)]
        start = intervals.assign(distance_m=edges[intervals.section-1], speed=intervals.entry_kph)
        end = intervals[intervals.section.eq(len(edges)-1)]
        end = end.assign(distance_m=edges[-1], speed=end.exit_kph)
        groups = pd.concat([start, end]).groupby(["split", "distance_m"]).speed
        profile = groups.agg(laps="count", speed="median", lower=lambda x: x.quantile(.25),
                             upper=lambda x: x.quantile(.75)).reset_index()
        profile.to_csv(out/"speed_profile.csv", index=False)
        plot_turn2(traces, profile, out/"turn2_speed.png")
    return scores
