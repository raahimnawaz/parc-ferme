"""Walk forward, forecasting each new set of tyres at its own pit timestamp."""

from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

from .. import warmup
from ..core import track
from ..models import grip, pace, track_traffic, tyres
from ..sim import stint
from ..telemetry import placed_samples
from .tyres import audit

MODELS = ("s6", "pace", "combined", "standings_pace", "position_s6", "position_pace")


def position_at(updates, number, times):
    """Last classification recorded for a driver at or before each requested timestamp."""
    g = updates[updates.driver_number == number].dropna(subset=["position"]).sort_values("date", kind="stable")
    i = g.date.searchsorted(times, side="right") - 1
    out = np.full(len(times), np.nan)
    valid = i >= 0
    out[valid] = g.position.to_numpy()[i[valid]]
    return out


def race_group(position):
    return pd.cut(position, [0, 1, 5, 10, np.inf], labels=["P1", "P2–5", "P6–10", "P11+"])


def lap_positions(updates, laps):
    rank = pd.Series(np.nan, index=laps.index)
    for number, group in laps.groupby("driver_number"):
        rank.loc[group.index] = position_at(updates, number, group.date_start)
    return rank


def expected_traffic(panel, updates, driver, number, cutoff):
    """Use historical physical gaps at the current rank group; fall back to field history at that rank."""
    updates = updates[updates.date <= cutoff]
    rank = position_at(updates, number, [cutoff])[0]
    own = panel[panel.driver == driver]
    group = race_group([rank])[0]
    if pd.notna(group):
        same = panel[race_group(lap_positions(updates, panel)) == group]
        same_car = same[same.driver == driver]
        if len(same_car):
            return rank, same_car, "driver in rank group"
        if len(same):
            return rank, same, "field in rank group"
    return rank, own, "driver across ranks"


def observed_traffic(session, actual, reference, corners):
    """Assessment only. Score against timed physical gaps and classify laps that stayed P1 throughout."""
    gaps = track_traffic.corner_gaps(session.location, actual, reference, corners)
    wide = gaps.pivot(index=tyres.LAP_KEY, columns="corner", values="corner_gap").reindex(columns=list(corners))
    out = actual[tyres.LAP_KEY + ["date_start", "lap_time"]].copy()
    out["rank_at_start"] = lap_positions(session.position, actual)
    # Prefix counts of transitions out of P1 distinguish uninterrupted leading from a mid-lap lead change.
    out["led_whole_lap"] = False
    for number, group in out[out.rank_at_start.eq(1)].groupby("driver_number"):
        lost = session.position[(session.position.driver_number == number) & (session.position.position > 1)]
        dates = lost.date.sort_values()
        end = group.date_start + pd.to_timedelta(group.lap_time, unit="s")
        out.loc[group.index, "led_whole_lap"] = dates.searchsorted(end, "left") == dates.searchsorted(
            group.date_start, "right")
    return out.set_index(tyres.LAP_KEY).join(wide.dropna().min(axis=1).rename("observed_gap_s")).reset_index()


def race_traffic(session):
    """Post-race description of all green laps. Never used to fit or select a stop-time forecast."""
    laps = warmup.laps(session)
    laps = laps[laps.green]
    ref, _ = track.driven_line(session.circuit.name, session.location, laps)
    markers = session.circuit.corners
    dist, _ = track.Registration.identity().project(ref, markers.x_m.to_numpy(), markers.y_m.to_numpy())
    fractions = dict(zip(markers.number.astype(int), ref.lap_distance(dist)/ref.length, strict=True))
    samples = placed_samples(session.car_data, session.location, laps, ref)
    lifted = grip.grip_limited(grip.corner_minima(samples, fractions)).corner.unique()
    observed = observed_traffic(session, laps, ref, {n: fractions[n] for n in lifted})
    observed["group"] = race_group(observed.rank_at_start).astype(object)
    observed.loc[observed.led_whole_lap, "group"] = "P1 throughout"
    observed.loc[observed.rank_at_start.eq(1) & ~observed.led_whole_lap, "group"] = "lost lead"
    observed["group"] = observed.group.fillna("unknown rank")
    rows = []
    for group, g in observed.groupby("group"):
        gap = g.observed_gap_s.dropna()
        rows.append({"group": group, "drivers": g.driver_number.nunique(), "green_laps": len(g),
                     "complete_gap_laps": len(gap), "lifted_corners": len(lifted), "under_1s": int((gap < 1).sum()),
                     "1_to_2s": int(((gap >= 1) & (gap < 2)).sum()), "clear": int((gap >= 2).sum())})
    return pd.DataFrame(rows)


def compare(session, panel, dirty, response, circuit, car, corners, future, actual, cutoff):
    driver = future.driver.iloc[0]
    own = panel[panel.driver == driver]
    if own.empty:
        raise ValueError("insufficient complete corner panels for the target driver")
    if (own.stint_number >= future.stint_number.iloc[0]).any():
        raise ValueError("target tyre set appears in pre-stop history")
    ended = panel.date_start + pd.to_timedelta(panel.lap_time, unit="s")
    if not ended.le(cutoff).all():
        raise ValueError("training lap ends after the forecast timestamp")

    rank, history, source = expected_traffic(panel, session.position, driver, own.driver_number.iloc[0], cutoff)
    usual_mix = tyres.traffic_bands(own.gap_ahead).mean(axis=0)
    rank_mix = tyres.traffic_bands(history.gap_ahead).mean(axis=0)
    base, traffic = stint.pace_forecast(panel, future, usual_mix)
    legacy = panel.assign(gap_ahead=panel.standings_gap)
    legacy_mix = tyres.traffic_bands(own.standings_gap).mean(axis=0)
    legacy_base, _ = stint.pace_forecast(legacy, future, legacy_mix)
    local, wear, _ = stint.forecast(panel, future, response, dirty)
    s6 = stint.simulate_stint(circuit, car, response, wear, panel, future, dirty, local[0])
    if history.index.equals(own.index):
        rank_s6 = s6
    else:
        rank_local, _, _ = stint.forecast(panel, future, response, dirty, traffic_history=history)
        rank_s6 = stint.simulate_stint(circuit, car, response, wear, panel, future, dirty, rank_local[0],
                                       traffic_history=history)
    pred = future.assign(s6=s6, pace=base, combined=base[0] + (s6 - s6[0]),
                         standings_pace=legacy_base, position_s6=rank_s6,
                         position_pace=base + (rank_mix-usual_mix) @ traffic)
    if not np.isfinite(pred[list(MODELS)].to_numpy()).all():
        raise ValueError("non-finite forecast")
    pred["actual_s"] = pred.lap_number.map(actual.set_index("lap_number")[list(pace.SECTORS)].sum(axis=1))
    if not actual.empty:
        obs = observed_traffic(session, actual, circuit.reference, corners)
        pred = pred.merge(obs[["lap_number", "rank_at_start", "led_whole_lap", "observed_gap_s"]],
                          how="left", on="lap_number", validate="one_to_one")
    stats = {"cutoff": cutoff, "last_training_end": ended.max(), "training_laps": len(panel),
             "rank_at_stop": rank, "rank_history": source, "rank_history_laps": len(history), "driver_laps": len(own),
             "usual_clear_share": 1-usual_mix.sum(), "rank_clear_share": 1-rank_mix.sum()}
    return pred, stats


def stop_list(session, exclude_driver):
    sets = stint.tyre_transitions(session.stints, session.pit)
    stops = sets[sets.stint_number > 1].drop_duplicates(["driver_number", "stint_number"]).sort_values("date").copy()
    stops["driver"] = stops.driver_number.map(session.acronyms)
    stops["first_lap"] = stops.lap_start
    return stops.loc[stops.driver != exclude_driver, ["driver", "stint_number", "first_lap", "date"]]


def interval_stats(bench):
    """The backtest's S6 column is the full solver on the two-slope track model, at the stops as they happened."""
    check = bench["checks"]["clustered"]["two_slope"]["simulated_change_s"]
    return {"s6_radius95_s": check["radius95"], "s6_bench_covered": check["covered"],
            "bench_races": bench["races_per_split"]}


def fit_stop(session, driver, number, bench_races=0):
    """With bench races, also calibrate the 95% interval that `parc-ferme tyres` would issue at this stop."""
    train, future, actual, cutoff, starts = stint.prepare(session, driver, number)
    panel, dirty, shares, response, circuit, car, corners = stint.prepare_panel(session, train, cutoff)
    pred, stats = compare(session, panel, dirty, response, circuit, car, corners, future, actual, cutoff)
    if bench_races:
        # The point forecast stands without an interval, so a failed calibration must not unscore the stop.
        try:
            bench = audit(panel, future, starts, response, shares, circuit, car, bench_races, staggered=False)
        except ValueError as error:
            stats["interval_unavailable"] = str(error)
        else:
            stats.update(interval_stats(bench))
    return pred, stats


def model_summary(stints, scored):
    """Pooled lap accuracy and one vote per qualifying stint for pace-loss accuracy."""
    matched = stints[stints.status == "scored"]
    long = matched[matched.scored_laps >= 10]
    full = long[long.full_horizon.eq(True)]
    rows = []
    for model in MODELS:
        lap = model + "_lap_error_s"
        change = model + "_change_error_s"
        full_change = model + "_20lap_error_s"
        # Constant traffic shifts cancel from a slope; ignore sub-microsecond numerical ties.
        paired = full.pace_20lap_error_s - full[full_change] if len(full) else pd.Series(dtype=float)
        lap_wins = ((matched.pace_lap_error_s - matched[lap]) > 1e-6).sum()
        rows.append({"model": model, "drivers": matched.driver.nunique(), "matched_stints": len(matched),
                     "matched_laps": len(scored),
                     "median_abs_lap_error_s": (scored[model]-scored.actual_s).abs().median(),
                     "median_stint_lap_error_s": matched[lap].median(),
                     "stints_closer_on_lap_time_than_pace": lap_wins,
                     "stints_with_10_scored_laps": len(long),
                     "median_observed_change_error_s": long[change].median() if len(long) else np.nan,
                     "full_horizon_stints": len(full),
                     "median_20lap_change_error_s": full[full_change].median() if len(full) else np.nan,
                     "median_paired_20lap_advantage_over_pace_s": paired.median(),
                     "full_stints_closer_on_change_than_pace": (paired > 1e-6).sum()})
    return pd.DataFrame(rows)


def write_scores(stops, predictions, path: Path):
    """Compare only matched laps. Use actual span for shorter stints and the original metric for 20-lap forecasts."""
    stints = pd.DataFrame(stops)
    if not predictions:
        stints.to_csv(path.with_name(path.name + "_stops.csv"), index=False)
        raise ValueError("no forecasts available for field comparison")
    laps = pd.concat(predictions, ignore_index=True)
    scored = laps.dropna(subset=["actual_s"]).copy()
    by_stint = []
    for (driver, number), pred in laps.groupby(["driver", "stint_number"]):
        g = pred.dropna(subset=["actual_s"])
        if g.empty:
            continue
        forecast, observed, span = stint.change_scores(pred, MODELS)
        row = {"driver": driver, "stint_number": number, "scored_laps": len(g), "observed_span_laps": span,
               "reached_lap20": bool(g.lap_number.max() == pred.lap_number.max()),
               "full_horizon": forecast["actual_s"] is not None,
               "s6_20lap_change_s": forecast["s6"], "actual_20lap_change_s": forecast["actual_s"]}
        for model in MODELS:
            error = g[model] - g.actual_s
            row[model + "_lap_error_s"] = error.abs().median()
            if len(g) >= 3:
                row[model + "_change_error_s"] = abs(observed[model] - observed["actual_s"])
                if forecast["actual_s"] is not None:
                    row[model + "_20lap_error_s"] = abs(forecast[model] - forecast["actual_s"])
        by_stint.append(row)
    if by_stint:
        stints = stints.merge(pd.DataFrame(by_stint), how="left", on=["driver", "stint_number"], validate="one_to_one")
    if {"s6_radius95_s", "s6_20lap_change_s"} <= set(stints):
        # The interval is fixed at the stop. Only a stint observed across the whole horizon can test it.
        stints["s6_20lap_low_s"] = stints.s6_20lap_change_s - stints.s6_radius95_s
        stints["s6_20lap_high_s"] = stints.s6_20lap_change_s + stints.s6_radius95_s
        inside = stints.actual_20lap_change_s.between(stints.s6_20lap_low_s, stints.s6_20lap_high_s)
        stints["s6_interval_covers"] = inside.where(stints.actual_20lap_change_s.notna()
                                                    & stints.s6_radius95_s.notna())
    stints.to_csv(path.with_name(path.name + "_stops.csv"), index=False)
    laps.to_csv(path.with_name(path.name + "_laps.csv"), index=False)
    if not scored.empty:
        model_summary(stints, scored).to_csv(path.with_name(path.name + "_summary.csv"), index=False)
    return stints, scored


def attempt(evaluate, session, driver, number):
    """Return a stop's failure reason instead of raising it, so a worker process can report it."""
    try:
        return evaluate(session, driver, number), None
    except ValueError as error:
        return None, str(error)


def field_test(session, exclude_driver, output_dir, evaluate=fit_stop, workers=1):
    stops, predictions = [], []
    numbers = {name: number for number, name in session.acronyms.items()}
    listed = stop_list(session, exclude_driver)
    timed = listed.dropna(subset=["date"])
    args = (timed.driver.tolist(), timed.stint_number.tolist())
    run = partial(attempt, evaluate, session)
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            outcomes = list(pool.map(run, *args))
    else:
        outcomes = list(map(run, *args))
    outcome = dict(zip(zip(*args, strict=True), outcomes, strict=True))
    for stop in listed.itertuples():
        record = {"driver": stop.driver, "stint_number": stop.stint_number, "first_lap": stop.first_lap,
                  "cutoff": stop.date, "status": "scored"}
        if pd.isna(stop.date):
            record.update(status="unavailable", reason="no unique pit visit matching the tyre change")
            stops.append(record)
            continue
        record["rank_at_stop"] = position_at(session.position, numbers[stop.driver], [stop.date])[0]
        result, reason = outcome[stop.driver, stop.stint_number]
        if reason is not None:
            record.update(status="unavailable", reason=reason)
        else:
            pred, stats = result
            record.update(stats)
            if pred.actual_s.isna().all():
                record["status"] = "no eligible laps"
            predictions.append(pred)
        stops.append(record)
    output_dir.mkdir(parents=True, exist_ok=True)
    suffix = "" if exclude_driver is None else f"_without_{exclude_driver}"
    return write_scores(stops, predictions, output_dir / ("s6_field" + suffix))
