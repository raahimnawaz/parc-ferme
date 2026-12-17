"""Fit Barcelona path distance, corner speed and the contribution of S6 on training tyre sets."""

from dataclasses import replace

import numpy as np
import pandas as pd
from scipy.optimize import least_squares

from ..laps import thirds
from ..models.grip import WINDOW, corner_minima
from ..models.state import MAX_GAP_S
from ..telemetry import placed_samples
from .barcelona import BarcelonaPath, fuel, revised_loads
from .barcelona_sections import LAP, SET, gate_times, section_gates, section_observations
from .lapsim import BrakingModel, deploy_threshold, simulate


def wear_blend(rows):
    """Weight the two predicted within-set changes by minimising absolute error over complete thirds."""
    changes = []
    for (driver, stint), g in rows.groupby(SET):
        early, late = (g.lap_number.isin(laps) for laps in thirds(g.lap_number))
        if early.sum() < 3:
            continue
        observed = g.lap_time[late].median() - g.lap_time[early].median()
        # The median of a blended lap is evaluated at each weight below.
        for weight in np.linspace(0., 1., 21):
            pred = g.constant + weight*(g.full-g.constant)
            changes.append((driver, stint, weight, abs(observed - (pred[late].median() - pred[early].median()))))
    errors = pd.DataFrame(changes, columns=["driver_number", "stint_number", "weight", "error_s"])
    if errors.empty:
        raise ValueError("no training stints support a Barcelona wear blend")
    loss = errors.groupby("weight").error_s.mean()
    return float(loss.idxmin()), loss


def fit_path(session, model, cal, train):
    if not train.split.eq("train").all():
        raise ValueError("Barcelona path calibration requires training stints only")

    line = model.line
    gates = section_gates(model)
    measured = section_observations(session, model, train, gates)
    measured = measured.merge(train[[*LAP, "stint_number"]], on=LAP, validate="many_to_one")
    lengths = measured.groupby([*SET, "section"]).driven_m.median().groupby("section").median().reindex(gates.section)
    if not np.all(np.isfinite(lengths) & (lengths > 0)):
        raise ValueError("missing training distance for a Barcelona section")

    # Use actual interpolated mixtures for the training selection, then mix log grip inside the solver.
    timing = train[[*LAP, "stint_number", "lap_time"]].copy()
    for label, tyres in (("constant", False), ("full", True)):
        timing[label] = [cal.lap(line, model.zones, r.team, r.tyre_age, fuel(r.lap_number),
                                 tyres=tyres, revision="original").lap_time for r in train.itertuples()]
    weight, blend_loss = wear_blend(timing)
    numbers = sorted(model.corner_s)
    positions = np.array([line.lap_distance(model.corner_s[n]) for n in numbers])
    path = BarcelonaPath(gates.end.tolist(), lengths.tolist(), positions.tolist(), [0.]*len(positions), weight)
    dist_cal = replace(cal, path=path)
    samples = placed_samples(session.car_data, session.location, train, line, max_location_gap_s=MAX_GAP_S)
    obs_v = corner_minima(samples, {n: model.corner_s[n] / line.length for n in numbers})
    obs_v["real_kph"] = obs_v.v * 3.6
    observed_v = obs_v.pivot(index=LAP, columns="corner", values="real_kph").reindex(columns=numbers)
    observed_t = measured.pivot(index=LAP, columns="section", values="observed_s").reindex(columns=gates.section)
    distances = np.sort(line.lap_distance(line.s))
    near = [abs((distances-p+line.length/2) % line.length-line.length/2) < WINDOW*line.length for p in positions]

    def features(trace):
        speed = trace.v_kph.to_numpy()
        return np.r_[gate_times(model, trace, gates), [speed[ix].min() for ix in near]]

    # Account for each training lap's own team, tyre age and fuel. Fit the shared response about a field car.
    real = np.c_[observed_t.reindex(train.set_index(LAP).index), observed_v.reindex(train.set_index(LAP).index)]
    predictions = []
    for r in train.itertuples():
        lap = dist_cal.lap(line, model.zones, r.team, r.tyre_age, fuel(r.lap_number), revision="distance")
        predictions.append(features(lap.trace))
    residuals = pd.DataFrame(real-np.asarray(predictions), index=train.set_index(SET).index)
    target_change = residuals.groupby(level=SET).median().median().to_numpy()
    valid = np.isfinite(target_change)
    car = cal.car(None, cal.reference_age, float(np.median(fuel(train.lap_number))))
    brakes = BrakingModel(cal.brake_utilisation, dc_cap=True)
    _, steps = path.apply(line, curvature=False)
    loads = revised_loads(car, steps)
    v_star = deploy_threshold(line, car, model.zones, step_m=steps, braking_model=brakes, loads=loads)

    def predict_change(params):
        revised, _ = replace(path, log_curvature_scale=params.tolist()).apply(line)
        return features(simulate(revised, car, model.zones, v_star, step_m=steps, braking_model=brakes,
                                 loads=loads).trace)

    original = predict_change(np.zeros(len(numbers)))
    # Balance typical local timing and minimum-speed errors and shrink poorly constrained corrections toward zero.
    scale = np.r_[np.full(len(gates), .15), np.full(len(numbers), 5.)]

    def residual(params):
        delta = predict_change(params) - original - target_change
        return np.r_[delta[valid]/scale[valid], params / .20]

    result = least_squares(residual, np.zeros(len(numbers)), bounds=(-np.log(1.5), np.log(1.5)),
                           loss="soft_l1", max_nfev=160)
    if not result.success:
        raise ValueError(f"Barcelona curvature fit failed: {result.message}")
    path = replace(path, log_curvature_scale=result.x.tolist())
    return replace(cal, path=path), blend_loss, measured
