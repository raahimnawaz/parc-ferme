"""Barcelona compound-specific effective grip, conditional on the frozen racing line and car."""
from dataclasses import replace

import numpy as np
import pandas as pd
from scipy.optimize import least_squares

from ..models.pace import CLEAR_AIR_S
from . import compound_pace
from .barcelona import fuel
from .barcelona_sections import LAP, SET, segment_sums
from .race_conditions import exposure

CORNERS = ("T4", "T5–T6", "T7–T8", "T9", "T10–T12")


def fit_response(design, target):
    if np.linalg.matrix_rank(design) < 2:
        raise ValueError("insufficient tyre-age variation to estimate the level and slope")
    return least_squares(lambda b: design @ b - target, [0., 0.], loss="soft_l1", f_scale=.15).x


def brake_error(work, windows):
    return (work - work.clip(windows.low_mj, windows.high_mj)).abs().mean()


def study(selected, setup, conditions, out):
    cal, line, zones = setup
    gates = pd.read_csv(out / "section_geometry.csv").set_index("section").loc[list(CORNERS)]
    observed = pd.read_csv(out / "training_sections.csv").pivot(index=LAP, columns="section", values="observed_s")
    train = selected[selected.split.eq("train")].reset_index(drop=True)

    def replay(r, offset, inputs=conditions):
        model = replace(cal, field_mu=cal.field_mu*np.exp(offset))
        return model.lap(line, zones, r.team, r.tyre_age, fuel(r.lap_number), revision="calibrated",
                         conditions=inputs.loc[r.driver_number, r.lap_number])

    def seconds(lap):
        return segment_sums(lap.trace, line.length, lap.trace.t_step, gates.start, gates.end)

    residuals, responses = [], []
    shared = []
    for r in train.itertuples():
        lap = replay(r, 0.)
        shared.append(lap.lap_time)
        base = seconds(lap)
        residuals.append(observed.loc[(r.driver_number, r.lap_number), list(CORNERS)].to_numpy()-base)
        responses.append((seconds(replay(r, .01))-base)/.01)
    # Remove persistent section timing bias before attributing differences to tyre grip.
    residual = np.asarray(residuals)
    residual -= np.nanmedian(residual, axis=0)
    response = np.asarray(responses)
    curves = {}
    for compound, group in train.groupby("compound"):
        idx = group.index.to_numpy()
        mask = np.isfinite(residual[idx]) & np.isfinite(response[idx]) & (response[idx] < -.1)
        row, corner = np.where(mask)
        used = group.iloc[np.unique(row)]
        age = group.tyre_age.to_numpy()[row]
        pivot = float(np.median(used.tyre_age))
        scale = response[idx[row], corner]
        design = np.column_stack([scale, scale*(age-pivot)/10])
        target = residual[idx[row], corner]
        intercept, slope = fit_response(design, target)
        set_id = group.groupby(SET).ngroup().to_numpy()[row]
        # Remove an entire set at a time so that adjacent laps stay together.
        slopes = [fit_response(design[set_id != k], target[set_id != k])[1] for k in np.unique(set_id)]
        shared_rate = -cal.wear_per_lap * cal.path.age_weight
        loss_pct = -100 * np.expm1(shared_rate + slope / 10)
        sensitivity = -100 * np.expm1(shared_rate + np.asarray(slopes) / 10)
        ages = np.arange(used.tyre_age.min(), used.tyre_age.max()+1)
        mu = [cal.car(None, a, 0., age_weight=cal.path.age_weight).mu *
              np.exp(intercept+slope*(a-pivot)/10) for a in ages]
        curves[compound] = dict(age=ages.tolist(), mu=mu, pivot=pivot, offset=intercept, slope=slope/10,
                                sets=len(used[SET].drop_duplicates()), laps=len(used), loss_pct=loss_pct,
                                loss_range=[sensitivity.min(), sensitivity.max()])

    def compound_lap(r, inputs=conditions):
        curve = curves[r.compound]
        a = np.clip(r.tyre_age, curve["age"][0], curve["age"][-1])
        return replay(r, curve["offset"]+curve["slope"]*(a-curve["pivot"]), inputs)

    train["shared"] = shared
    train["compound_s"] = [compound_lap(r).lap_time for r in train.itertuples()]
    test = selected[~selected.split.eq("train")].copy()
    windows = pd.read_csv(out / "brake_predictions.csv")
    window_groups = windows.groupby(LAP).indices
    work = np.full(len(windows), np.nan)
    results, levels = [], []
    for r in test.itertuples():
        lap = compound_lap(r)
        levels.append(replay(r, curves[r.compound]["offset"]).lap_time if r.split == "stint" else np.nan)
        results.append(lap.lap_time)
        indices = window_groups.get((r.driver_number, r.lap_number))
        if indices is not None:
            w = windows.iloc[indices]
            work[indices] = segment_sums(lap.trace, line.length, lap.trace.wheel_brake_kw*lap.trace.t_step/1000,
                                         w.start, w.end)
    if not np.isfinite(work).all():
        raise ValueError("missing held-out brake window predictions")
    windows["candidate"] = work
    test["compound_s"], test["level"] = results, levels
    keys = LAP + ["split", "stint_number", "compound"]
    baseline = pd.read_csv(out / "lap_predictions.csv")[keys+["calibrated", "pace"]]
    test = test.merge(baseline, on=keys, how="outer", validate="one_to_one")
    if test[["calibrated", "compound_s", "pace"]].isna().any().any():
        raise ValueError("missing frozen baseline laps")
    all_laps = pd.concat([train, test.rename(columns={"calibrated": "shared"})], ignore_index=True)
    clocks, latest, validation = compound_pace.level_study(all_laps, conditions)
    variants = ["previous", "running", "forecast"]
    all_laps[variants] = clocks[variants]
    gaps = conditions.filter(regex=r"^gap_t\d+$").sort_index(axis=1, key=lambda names: names.str[5:].astype(int))
    # Replace only held-out traffic. Keep training observations, weather and track geometry identical.
    typical = conditions.copy()
    held = ~all_laps.split.eq("train")
    # Each turn's gap gives the training mean exposure there; a median gap above the cut-off would mean clear air.
    reference = CLEAR_AIR_S*(1-exposure(gaps.loc[train.set_index(LAP).index]).mean())
    typical.loc[all_laps.loc[held].set_index(LAP).index, gaps.columns] = reference.to_numpy()
    control = all_laps.copy()
    control.loc[held, ["shared", "compound_s"]] = [
        [replay(r, 0., typical).lap_time, compound_lap(r, typical).lap_time]
        for r in all_laps.loc[held].itertuples()]
    control["typical"], _ = compound_pace.forecast(control, typical)
    traffic_scores = []
    for split, g in control[held].groupby("split"):
        traffic_scores.append(dict(split=split, n=len(g), telemetry=(g.forecast-g.lap_time).abs().mean(),
                                   typical=(g.typical-g.lap_time).abs().mean()))
    traffic = {code: {int(n): gaps.loc[number, n].round(3).tolist() for number, n in g[LAP].itertuples(index=False)}
               for code, g in all_laps.groupby("driver")}
    predictions = {code: dict(zip(g.lap_number, g.forecast.round(4), strict=True))
                   for code, g in all_laps.groupby("driver")}
    shared_predictions = {code: dict(zip(g.lap_number, g.shared_pace.round(4), strict=True))
                          for code, g in clocks.groupby("driver")}
    test = all_laps.loc[~all_laps.split.eq("train")].rename(columns={"shared": "calibrated"})
    scores, final_sets = [], []
    for split, group in test.groupby("split"):
        metrics = ["lap_time", "calibrated", "compound_s", "level", "pace", *variants]
        changes = []
        for _, g in group.sort_values("lap_number").groupby(SET):
            n = len(g)//3
            if n >= 3:
                delta = g[metrics].tail(n).median()-g[metrics].head(n).median()
                changes.append(delta)
                if split == "stint":
                    first = g.iloc[0]
                    final_sets.append(dict(driver=first.driver, tyre=first.compound, start=first.lap_number,
                                           n=len(g), **delta.to_dict()))
        for metric, sample in [("Lap time", group), ("Early-to-late change", pd.DataFrame(changes))]:
            scores.append(dict(split=split, metric=metric, n=len(sample),
                               shared=(sample.calibrated-sample.lap_time).abs().mean(),
                               compound=(sample.compound_s-sample.lap_time).abs().mean(),
                               corrected=(sample.forecast-sample.lap_time).abs().mean(),
                               previous=(sample.previous-sample.lap_time).abs().mean(),
                               running=(sample.running-sample.lap_time).abs().mean(),
                               shared_pace=(sample.pace-sample.lap_time).abs().mean()))
        w = windows[windows.split.eq(split)]
        scores.append(dict(split=split, metric="Brake work", n=len(w), shared=brake_error(w.calibrated, w),
                           compound=brake_error(w.candidate, w), corrected=brake_error(w.candidate, w)))
    by_compound = []
    for (split, compound), group in test.groupby(["split", "compound"]):
        by_compound.append(dict(split=split, tyre=compound, n=len(group),
                                shared=(group.calibrated-group.lap_time).abs().mean(),
                                compound=(group.compound_s-group.lap_time).abs().mean(),
                                corrected=(group.forecast-group.lap_time).abs().mean(),
                                previous=(group.previous-group.lap_time).abs().mean(),
                                shared_pace=(group.pace-group.lap_time).abs().mean()))
    # Descriptive only: remove each set's measured median residual to distinguish level from shape.
    final = test[test.split.eq("stint")]
    offsets = {}
    for clock in ["pace", "previous", "running", "forecast"]:
        residual = final[clock]-final.lap_time
        center = residual.groupby([final[k] for k in SET]).transform("median")
        offsets[clock] = dict(level=center.abs().mean(), centered_mae=(residual-center).abs().mean())
    return dict(curves=curves, scores=scores, by_compound=by_compound, final_sets=final_sets, offsets=offsets,
                predictions=predictions, shared_predictions=shared_predictions,
                latest_training_start=latest.to_dict(), level_validation=validation,
                traffic_scores=traffic_scores, corner_gaps=traffic)
