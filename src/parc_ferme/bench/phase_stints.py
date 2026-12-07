"""Paired synthetic and real-stint comparisons of stop-time tyre forecasts."""

from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np
import pandas as pd

from ..models import pace
from ..sim import stint
from ..sim import stint_comparison as models
from .stint_field import stop_list
from .tyres import generate

MODELS = ("pace", "s6", "pooled", "phases")


def synthetic(panel, future, response, shares, circuit, car, races, *, allow_unresolved_air):
    errors = {model: [] for model in MODELS}
    for start in (300000, 900000):
        for seed in range(start, start + races):
            try:
                history, air, _, _, _, held, phases = generate(panel, future, response, shares, seed, with_phases=True,
                                                              allow_unresolved_air=allow_unresolved_air)
                predictions, _, _ = models.compare(history, future, response, air, shares, phases, circuit, car)
                change = stint.pace_change(held.index, held)
            except ValueError:
                predictions = {}
            for name in MODELS:
                error = np.inf
                if name in predictions:
                    error = abs(stint.pace_change(future.lap_number, predictions[name]) - change)
                errors[name].append(error if np.isfinite(error) else np.inf)
    return {name: interval_scores(values, races) for name, values in errors.items()}


def interval_scores(values, races):
    cal, audit = np.split(np.asarray(values, float), [races])
    rank = int(np.ceil(.95*(races+1))) - 1
    radius = np.sort(cal)[rank]
    finite = audit[np.isfinite(audit)]
    return {"radius95_s": radius, "calibration_failures": int(np.isinf(cal).sum()),
            "audit_failures": int(np.isinf(audit).sum()),
            "audit_median_error_s": np.median(finite) if len(finite) else np.nan,
            "audit_covered": int((finite <= radius).sum()) if np.isfinite(radius) else 0}


def evaluate(session, stop, races):
    driver, number, first, cutoff = stop
    group = "later stop" if number != 2 else "first stop before lap 17" if first < 17 else "first stop from lap 17"
    record = {"driver": driver, "stint_number": number, "first_lap": first, "cutoff": cutoff, "group": group}
    predictions, reasons, checks = {}, {}, {}
    laps = None
    measured = 0
    actual_count = 0
    actual_change = np.nan
    air_fallback = False
    try:
        train, future, actual, cutoff, _ = stint.prepare(session, driver, number,
                                                        min_driver_laps=models.MIN_DRIVER_LAPS,
                                                        require_seen_compound=False)
        actual_times = actual.set_index("lap_number")[list(pace.SECTORS)].sum(axis=1)
        laps = future.assign(actual_s=future.lap_number.map(actual_times))
        observed = laps.dropna(subset=["actual_s"])
        actual_count = len(observed)
        if (actual_count >= 10 and observed.lap_number.min() <= first + 1
                and observed.lap_number.max() == first + stint.HORIZON - 1):
            actual_change = stint.pace_change(observed.lap_number, observed.actual_s)
        panel, dirty, shares, response, circuit, car, corners = stint.prepare_panel(
            session, train, cutoff, min_driver_laps=models.MIN_DRIVER_LAPS, allow_unresolved_air=True)
        if not panel.driver.eq(driver).any():
            raise ValueError("insufficient complete corner panels for the target driver")
        phases = models.measure_phases(session, panel, cutoff, circuit, corners)
        air_fallback = dirty is None
        if races:
            checks = synthetic(panel, future, response, shares, circuit, car, races, allow_unresolved_air=air_fallback)
        predictions, reasons, measured = models.compare(panel, future, response, dirty, shares, phases, circuit, car)
    except ValueError as error:
        reasons = dict.fromkeys(MODELS, str(error))

    rows = []
    for name in MODELS:
        row = {**record, "model": name, "reason": reasons.get(name), "phase_laps": measured if name == "phases" else 0,
               "issued": name in predictions, "scored_laps": actual_count, "actual_20lap_change_s": actual_change,
               "air_fallback": air_fallback and name in ("pooled", "phases"),
               "predicted_20lap_change_s": np.nan, "change_error_s": np.nan, "observed_span_error_s": np.nan,
               "radius95_s": np.inf if races else np.nan, "audit_covered": 0,
               "audit_failures": races, "calibration_failures": races, "audit_median_error_s": np.nan}
        row.update(checks.get(name, {}))
        if name in predictions:
            laps[name] = predictions[name]
            change = stint.pace_change(laps.lap_number, laps[name])
            row.update(predicted_20lap_change_s=change, change_error_s=abs(change - actual_change))
            part = laps.dropna(subset=["actual_s"])
            if len(part) >= 3:
                span = part.lap_number.max() - part.lap_number.min()
                row["observed_span_error_s"] = abs(stint.pace_change(part.lap_number, part[name]-part.actual_s, span))
        rows.append(row)
    return rows, laps


def summarise(stops, laps, races):
    summaries = []
    for group, selection in [("all stops", stops), *stops.groupby("group", sort=False)]:
        keys = selection[["driver", "stint_number"]].drop_duplicates()
        lap_rows = laps.merge(keys, on=["driver", "stint_number"], validate="many_to_one")
        for name, rows in selection.groupby("model", sort=False):
            limited = rows[np.isfinite(rows.radius95_s) & rows.issued]
            eligible = rows.actual_20lap_change_s.notna()
            tested = limited.dropna(subset=["actual_20lap_change_s"])
            lap_error = (lap_rows[name] - lap_rows.actual_s).abs()
            summaries.append({"group": group, "model": name, "stops": len(rows), "issued": int(rows.issued.sum()),
                              "scored_laps": int(lap_error.count()), "median_lap_error_s": lap_error.median(),
                              "observed_span_stints": int(rows.observed_span_error_s.count()),
                              "median_observed_span_error_s": rows.observed_span_error_s.median(),
                              "observed_20lap_stints": int(eligible.sum()), "tested_20lap_stints": len(tested),
                              "covered_20lap_stints": int(tested.change_error_s.le(tested.radius95_s).sum()),
                              "median_20lap_error_s": rows.change_error_s.median(),
                              "finite_intervals": len(limited),
                              "median_interval_width_s": 2*limited.radius95_s.median(),
                              "air_fallback_stops": int((rows.air_fallback & rows.issued).sum()),
                              "audit_races": len(rows)*races, "audit_failures": int(rows.audit_failures.sum()),
                              "audit_on_finite_intervals": int(np.isfinite(rows.radius95_s).sum())*races,
                              "audit_covered": int(rows.audit_covered.sum()),
                              "median_stop_audit_error_s": rows.audit_median_error_s.median()})
    return pd.DataFrame(summaries)


def run(session, out, races, workers, driver=None):
    listed = stop_list(session, None)
    if driver:
        listed = listed[listed.driver.eq(driver)]
    if listed.empty:
        raise ValueError("no tyre changes in the selected sample")
    args = list(listed.itertuples(index=False, name=None))
    run_stop = partial(evaluate, session, races=races)
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            results = list(pool.map(run_stop, args))
    else:
        results = list(map(run_stop, args))
    stops = pd.DataFrame(row for rows, _ in results for row in rows)
    predictions = [laps for _, laps in results if laps is not None]
    laps = pd.concat(predictions, ignore_index=True) if predictions else pd.DataFrame(
        columns=["driver", "stint_number", "actual_s"])
    laps = laps.reindex(columns=laps.columns.union(MODELS, sort=False))
    summary = summarise(stops, laps, races)
    out.mkdir(parents=True, exist_ok=True)
    prefix = "s6_phase_backtest" + (f"_{driver}" if driver else "")
    for suffix, data in (("stops", stops), ("laps", laps), ("summary", summary)):
        data.to_csv(out / f"{prefix}_{suffix}.csv", index=False)
    return summary
