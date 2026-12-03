"""Controlled comparisons for the Barcelona race replay."""

from dataclasses import replace

import numpy as np
import pandas as pd

from ..core.car import Car
from .barcelona import RACE_FACTORS, SHOWCASE, fuel
from .barcelona_sections import LAP, brake_work
from .lapsim import simulate
from .powered_straights import replay
from .race_conditions import WEATHER

FACTORS = {"baseline": "Revised path alone", "air_temperature": "Air temperature", "pressure": "Air pressure",
           "humidity": "Humidity", "weather": "All weather inputs", "traffic": "Corner traffic",
           "fuel_burn": "Fuel burn within lap", "limit_deploy": "Deployment power limit",
           "rear_recovery": "Rear-axle recovery limit", "cool_discs": "Front-disc cooling", "all": "All together"}


def single_factor_runs(model, cal, test, inputs, weather, windows):
    """Turn on exactly one change from the revised path. Weather channels share one density calculation."""
    median = weather[WEATHER].median()
    by_lap = {key: g for key, g in windows.groupby(LAP)}
    records = []
    for r in test.itertuples():
        key = (r.driver_number, r.lap_number)
        row = inputs.loc[key]
        for name in FACTORS:
            cond = row
            if name in WEATHER:
                cond = median.copy()
                cond[name] = row[name]
                active = {"weather"}
            elif name == "all":
                active = RACE_FACTORS
            else:
                active = set() if name == "baseline" else {name}
            lap = cal.lap(model.line, model.zones, r.team, r.tyre_age, fuel(r.lap_number),
                          revision="race", conditions=cond, factors=active)
            g = by_lap.get(key)
            error = np.empty(0)
            if g is not None:
                work = brake_work(model, lap.trace, g)
                error = abs(work-np.clip(work, g.low_mj, g.high_mj))
            records.append(dict(driver=r.driver, lap_number=r.lap_number, split=r.split, factor=name,
                                prediction_s=lap.lap_time, observed_s=r.lap_time, harvest_mj=lap.harvest_mj,
                                deploy_mj=lap.deploy_mj, work_error_sum_mj=error.sum(), windows=len(error)))
    return pd.DataFrame(records)


def factor_summary(rows):
    driver, lap = SHOWCASE
    summaries = []
    for key, group in rows.groupby("factor", sort=False):
        ham = group[group.driver.eq(driver) & group.lap_number.eq(lap)].iloc[0]
        record = dict(factor=key, label=FACTORS[key], ham_s=ham.prediction_s, ham_harvest_mj=ham.harvest_mj,
                      ham_deploy_mj=ham.deploy_mj)
        for split, g in group.groupby("split"):
            record[f"{split}_mae_s"] = (g.prediction_s-g.observed_s).abs().mean()
            record[f"{split}_work_mj"] = g.work_error_sum_mj.sum()/g.windows.sum()
        summaries.append(record)
    return pd.DataFrame(summaries)


def fit_race_model(model, cal, train, inputs):
    """Select effective powered-straight drag by lap MAE on all training laps. Brake work is fixed by construction.

    Also returns each training lap's corrected replay time at the selected drag.
    """
    if train.empty or not train.split.eq("train").all():
        raise ValueError("race calibration requires training stints only")
    grid = Car().cda_straight*np.linspace(.6, 1., 9)
    times = {drag: [] for drag in grid}
    for r in train.itertuples():
        line, car, brakes, steps, loads = cal.setup(
            model.line, r.team, r.tyre_age, fuel(r.lap_number), revision="race",
            conditions=inputs.loc[r.driver_number, r.lap_number])
        base = simulate(line, car, model.zones, braking_model=brakes, step_m=steps, loads=loads)
        for drag in grid:
            times[drag].append(replay(base, line, car, drag, loads.cooling_half_distance_m).lap_time)
    errors = {drag: np.array(t) - train.lap_time.to_numpy() for drag, t in times.items()}
    audit = pd.DataFrame([dict(cda=drag, laps=len(e), lap_mae_s=np.abs(e).mean(), bias_s=np.mean(e))
                          for drag, e in errors.items()])
    selected = audit.lap_mae_s.idxmin()
    audit["selected"] = audit.index == selected
    return replace(cal, race_drag_m2=float(audit.loc[selected, "cda"])), audit, times[grid[selected]]
