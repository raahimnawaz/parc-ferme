"""Held-out Barcelona T2 and whole-lap section comparisons for the QSS/MPCC hybrid."""

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from ..models import grip
from ..sim.barcelona import RACE
from ..sim.barcelona_backtest import split_laps
from ..sim.barcelona_hybrid import charge_neutral_plan, course, interval, qss_trace, replay_plan, upstream, warm_start
from ..sim.barcelona_sections import section_gates, section_observations
from ..sim.ggv import TwoTrack
from ..sim.lapsim import simulate
from ..sim.turn2_mpcc import ControllerFailure
from .ggv import refitted_field_car
from .turn2 import observations


def summaries(rows, estimates):
    measures = {"time_s": "observed_s", "entry_kph": "entry_kph", "min_kph": "min_kph"}
    results = []
    for (split, section), group in rows.groupby(["split", "section"], sort=False):
        paired = group.dropna(subset=list(measures.values()))
        for pred in estimates[estimates.section.eq(section)].itertuples():
            row = {"split": split, "section": section, "model": pred.model,
                   "assigned": len(group), "paired": len(paired)}
            for key, obs in measures.items():
                row[f"measured_{key}"] = paired[obs].median()
                row[f"predicted_{key}"] = getattr(pred, key)
                row[f"mae_{key}"] = (paired[obs]-getattr(pred, key)).abs().mean()
            results.append(row)
    return pd.DataFrame(results)


def run(session, out, *, plot=False):
    if session.key != RACE:
        raise ValueError("Barcelona hybrid benchmark requires the Barcelona race")
    laps = split_laps(session)
    fit = grip.analyse(session, laps[laps.split.eq("train")])
    car = refitted_field_car(fit)
    model = fit.model
    lap = simulate(model.line, car, model.zones, two_track=TwoTrack())
    return compare(session, out, model, car, lap, laps, plot=plot)


def compare(session, out, model, car, lap, laps, *, plot=False):
    length = model.line.length
    sections = section_gates(model)
    qss = qss_trace(lap, length)
    prev = None
    checks = []
    fraction = 1.
    for spacing in (12., 4., 2.):
        grid, gates = course(model, lap, spacing, full=True)
        init = warm_start(*prev, grid) if prev is not None else None
        full, x, u, fraction = charge_neutral_plan(grid, car, init, fraction)
        checks.append({"model": "hybrid", "mesh_m": spacing, "lap_s": full.dt_s.sum(), "budget_fraction": fraction,
                       "energy_mj": full.deployed_mj.sum(), "store_swing_mj": full.charge_mj.max(),
                       **interval(full, *gates, length)})
        prev = grid, x, u
    full = replay_plan(grid, car, x, u, fraction)
    checks.append({"model": "hybrid_replay", "mesh_m": spacing, "lap_s": full.dt_s.sum(), "budget_fraction": fraction,
                   "energy_mj": full.deployed_mj.sum(), "store_swing_mj": full.charge_mj.max(),
                   **interval(full, *gates, length)})
    out.mkdir(parents=True, exist_ok=True)
    full.to_csv(out/"hybrid_lap.csv", index=False)
    local = None
    for spacing, extra in ((2., 0.), (1., 0.), (2., 150.)):
        name = "mpcc_150m_earlier" if extra else "upstream_mpcc"
        check = {"model": name, "mesh_m": spacing}
        try:
            trace = upstream(model, car, lap, spacing, upstream_m=extra)
        except ControllerFailure as exc:
            check["status"] = str(exc)
        else:
            check.update(interval(trace, *gates, length), status="solved")
            if extra == 0. and spacing == 1.:
                local = trace
        checks.append(check)
    predictions = []
    models = [("qss", qss), ("hybrid", full)]
    if local is not None:
        models.append(("upstream_mpcc", local))
    for label, tr in models:
        predictions.append({"section": "T2 window", "model": label, **interval(tr, *gates, length)})
        if label != "upstream_mpcc":
            for s in sections.itertuples():
                predictions.append({"section": s.section, "model": label, **interval(tr, s.start, s.end, length)})
    predictions = pd.DataFrame(predictions)
    held = laps[~laps.split.eq("train")]
    original = observations(session, model, held, gates)
    t2 = original.dropna(subset=["observed_s2_min_kph"]).assign(section="T2 window")
    measured = section_observations(session, model, held, sections, controls=True)
    # Retain even a lap with entirely missing position data in the assigned denominator.
    keys = held[[*LAP_KEY, "split"]].merge(sections[["section"]], how="cross")
    measured = keys.merge(measured, on=[*LAP_KEY, "section"], how="left", validate="one_to_one")
    rows = pd.concat([t2, measured], ignore_index=True)
    scores = summaries(rows, predictions)
    full_laps = []
    for group, sample in held.groupby("split"):
        for label, tr in [("qss", qss), ("hybrid", full)]:
            t = tr.dt_s.sum()
            full_laps.append({"split": group, "model": label, "laps": len(sample), "predicted_s": t,
                              "observed_median_s": sample.lap_time.median(), "mae_s": (sample.lap_time-t).abs().mean()})
    out.mkdir(parents=True, exist_ok=True)
    rows.to_csv(out/"heldout_sections.csv", index=False)
    held[[*LAP_KEY, "split", "lap_time"]].to_csv(out/"heldout_laps.csv", index=False)
    predictions.to_csv(out/"section_predictions.csv", index=False)
    scores.to_csv(out/"section_scores.csv", index=False)
    pd.DataFrame(full_laps).to_csv(out/"lap_scores.csv", index=False)
    pd.DataFrame(checks).to_csv(out/"mesh_checks.csv", index=False)
    if local is not None:
        local.to_csv(out/"upstream_turn2.csv", index=False)
    else:
        (out/"upstream_turn2.csv").unlink(missing_ok=True)
    qss.to_csv(out/"qss_lap.csv", index=False)
    if plot:
        from ..sim.plot import plot_hybrid_sections, plot_upstream_speed

        plot_hybrid_sections(model, sections, scores, out/"barcelona_sections.png")
        if local is not None:
            profile = approach_profile(session, model, held, t2, local.distance.iloc[0], gates)
            profile.to_csv(out/"approach_speeds.csv", index=False)
            plot_upstream_speed(profile, qss, local, full, gates, out/"t1_t2_speed.png")
    return scores


def approach_profile(session, model, held, t2, start, gates):
    """Gate speeds from the same supported T2 laps, sampled through the preceding braking zone."""
    supported = t2.dropna(subset=["observed_s", "min_kph", "entry_kph"])
    selected = held.merge(supported[LAP_KEY], on=LAP_KEY, validate="one_to_one")
    marks = model.line.lap_distance(np.array([model.corner_s[1], model.corner_s[2]]))
    edges = np.unique(np.round(np.r_[np.arange(start, gates[1], 10.), marks, gates], 6))
    sections = pd.DataFrame({"section": range(len(edges)+1), "end": np.r_[edges, model.line.length]})
    timed = section_observations(session, model, selected, sections, controls=True)
    timed = timed.merge(selected[[*LAP_KEY, "split"]], on=LAP_KEY, validate="many_to_one")
    interior = timed[timed.section.between(1, len(edges)-1)]
    entries = interior.assign(distance_m=edges[interior.section-1], speed=interior.entry_kph)
    end = interior[interior.section.eq(len(edges)-1)].assign(distance_m=edges[-1], speed=interior.exit_kph)
    speeds = pd.concat([entries, end]).groupby(["split", "distance_m"]).speed
    return speeds.agg(laps="count", median_kph="median", lower=lambda a: a.quantile(.25),
                      upper=lambda a: a.quantile(.75)).reset_index()
