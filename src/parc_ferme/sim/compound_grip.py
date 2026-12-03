"""Barcelona compound-specific effective grip, conditional on the frozen racing line and car."""
from dataclasses import replace

import numpy as np
import pandas as pd
from scipy.optimize import least_squares

from .barcelona import fuel
from .barcelona_sections import LAP, SET, segment_sums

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

    def replay(r, offset):
        model = replace(cal, field_mu=cal.field_mu*np.exp(offset))
        return model.lap(line, zones, r.team, r.tyre_age, fuel(r.lap_number), revision="calibrated",
                         conditions=conditions.loc[r.driver_number, r.lap_number])

    def seconds(r, offset):
        trace = replay(r, offset).trace
        return segment_sums(trace, line.length, trace.t_step, gates.start, gates.end)

    residuals, responses = [], []
    for r in train.itertuples():
        base = seconds(r, 0.)
        residuals.append(observed.loc[(r.driver_number, r.lap_number), list(CORNERS)].to_numpy()-base)
        responses.append((seconds(r, .01)-base)/.01)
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
    test = selected[~selected.split.eq("train")].copy()
    windows = pd.read_csv(out / "brake_predictions.csv")
    window_groups = windows.groupby(LAP).indices
    work = np.full(len(windows), np.nan)
    results = []
    for r in test.itertuples():
        curve = curves[r.compound]
        a = np.clip(r.tyre_age, curve["age"][0], curve["age"][-1])
        lap = replay(r, curve["offset"]+curve["slope"]*(a-curve["pivot"]))
        results.append(lap.lap_time)
        indices = window_groups.get((r.driver_number, r.lap_number))
        if indices is not None:
            w = windows.iloc[indices]
            work[indices] = segment_sums(lap.trace, line.length, lap.trace.wheel_brake_kw*lap.trace.t_step/1000,
                                         w.start, w.end)
    if not np.isfinite(work).all():
        raise ValueError("missing held-out brake window predictions")
    windows["candidate"] = work
    test["compound_s"] = results
    keys = LAP + ["split", "stint_number", "compound"]
    baseline = pd.read_csv(out / "lap_predictions.csv")[keys+["calibrated"]]
    test = test.merge(baseline, on=keys, how="outer", validate="one_to_one")
    if test[["calibrated", "compound_s"]].isna().any().any():
        raise ValueError("missing frozen baseline laps")
    scores = []
    for split, group in test.groupby("split"):
        metrics = ["lap_time", "calibrated", "compound_s"]
        changes = []
        for _, g in group.sort_values("lap_number").groupby(SET):
            n = len(g)//3
            if n >= 3:
                changes.append(g[metrics].tail(n).median()-g[metrics].head(n).median())
        for metric, sample in [("Lap time", group), ("Early-to-late change", pd.DataFrame(changes))]:
            scores.append(dict(split=split, metric=metric, n=len(sample),
                               shared=(sample.calibrated-sample.lap_time).abs().mean(),
                               compound=(sample.compound_s-sample.lap_time).abs().mean()))
        w = windows[windows.split.eq(split)]
        scores.append(dict(split=split, metric="Brake work", n=len(w), shared=brake_error(w.calibrated, w),
                           compound=brake_error(w.candidate, w)))
    by_compound = []
    for (split, compound), group in test.groupby(["split", "compound"]):
        by_compound.append(dict(split=split, tyre=compound, n=len(group),
                                shared=(group.calibrated-group.lap_time).abs().mean(),
                                compound=(group.compound_s-group.lap_time).abs().mean()))
    return dict(curves=curves, scores=scores, by_compound=by_compound)
