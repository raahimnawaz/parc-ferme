"""Forecast the next 20 race laps at a tyre change using only completed laps."""

from dataclasses import dataclass, replace
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ..core.car import Car, air_density
from ..laps import OUTLIER_FACTOR, lap_table
from ..models import grip, pace, state, track_traffic, tyres
from ..telemetry import placed_samples
from .lapsim import simulate
from .model import circuit_model

HORIZON = 20


@dataclass
class Response:
    # Lap-time derivatives from the training car, in seconds per unit log grip/downforce and s/kg.
    mu: float
    cla: float
    mass: float
    burn: float
    car_mass: float


def physics(session, train, cutoff):
    weather = session.weather[session.weather.date < cutoff]
    air = air_density(weather.pressure.median(), weather.air_temperature.median(), weather.humidity.median())
    car = Car(fuel_kg=grip.FUEL_AVG_KG, rho=air)
    cd = session.car_data[session.car_data.date < cutoff]
    loc = session.location[session.location.date < cutoff]
    snapshot = SimpleNamespace(car_data=cd, location=loc, circuit=session.circuit, meta=session.meta)
    model = circuit_model(snapshot, car, train)
    samples = placed_samples(cd, loc, train, model.reference)
    minima = grip.grip_limited(grip.corner_minima(samples, model.corner_fraction))
    speeds = minima.groupby("corner").v.median()
    car = grip.fit_car(model.line, model.zones, car, model.corner_fraction, speeds).car
    w = pd.Series(grip.aero_share(speeds, car.mu, car.cla_corner, car.mass, air), index=speeds.index)

    def time(**params):
        return simulate(model.line, replace(car, **params), model.zones).lap_time

    mu = (time(mu=car.mu*np.exp(.01)) - time(mu=car.mu*np.exp(-.01))) / .02
    cla = (time(cla_corner=car.cla_corner*np.exp(.01)) - time(cla_corner=car.cla_corner*np.exp(-.01))) / .02
    mass = (time(fuel_kg=car.fuel_kg+2.5) - time(fuel_kg=car.fuel_kg-2.5)) / 5
    burns = []
    for driver, laps in train.groupby("driver_number"):
        trace = cd[cd.driver_number == driver].sort_values("date")
        for lap in laps.itertuples():
            start = lap.date_start
            delta = pd.Timedelta(seconds=state.MAX_GAP_S)
            lo, hi = trace.date.searchsorted([start-delta, start+pd.Timedelta(seconds=lap.lap_time)+delta])
            c = trace.iloc[lo:hi]
            if len(c) < 2:
                continue
            kg, _ = state.fuel((c.date-start).dt.total_seconds().to_numpy(), c.throttle, c.rpm, lap.lap_time)
            if kg is not None:
                burns.append(kg[1])
    if not burns:
        raise ValueError("no pre-stop laps with sufficient fuel telemetry")
    corners = {n: model.corner_fraction[n] for n in w.index}
    gaps = track_traffic.corner_gaps(loc, train, model.reference, corners)
    minima = minima.merge(gaps, on=[*tyres.LAP_KEY, "corner"], how="left", validate="one_to_one")
    return minima, w, Response(mu, cla, mass, float(np.median(burns)), car.mass), model, car, corners


def tyre_transitions(stints, pits):
    """Only a unique pit visit immediately before a reported set start confirms its timestamp."""
    keys = ["driver_number", "lap_start"]
    visits = pits.assign(lap_start=pits.lap_number + 1)
    unique = visits.loc[~visits.duplicated(keys, keep=False), [*keys, "date"]]
    sets = stints.merge(unique, on=keys, how="left", validate="many_to_one")
    ambiguous = sets.duplicated(keys, keep=False) | sets.duplicated(["driver_number", "stint_number"], keep=False)
    sets.loc[ambiguous, "date"] = pd.NaT
    return sets


def confirmed_laps(laps, sets, pits, race_control):
    """Bound each confirmed set by the next reported set or visit, including unmatched ones."""
    keys = ["driver_number", "lap_start"]
    visits = pits.assign(lap_start=pits.lap_number + 1)
    boundaries = pd.concat([sets[keys], visits[keys]]).drop_duplicates().sort_values(keys)
    last = laps.groupby("driver_number").lap_number.max()
    next_start = boundaries.groupby("driver_number").lap_start.shift(-1)
    boundaries["lap_end"] = (next_start - 1).fillna(boundaries.driver_number.map(last))
    initial = sets.stint_number.eq(1) & sets.lap_start.eq(1) & ~sets.duplicated(keys, keep=False)
    known = sets.loc[initial | sets.date.notna()].drop(columns="lap_end").merge(boundaries, on=keys)
    return lap_table(laps, known, pits, race_control, reconcile=False)


def race_laps(session):
    """The session's tyre sets, and every lap on a pit-confirmed set with its driver code."""
    sets = tyre_transitions(session.stints, session.pit)
    laps = confirmed_laps(session.laps, sets, session.pit, session.race_control)
    laps["driver"] = laps.driver_number.map(session.acronyms)
    return sets, laps


def green_stint_laps(session, driver, stint):
    """Retrospective green laps on the selected set with pit-confirmed boundaries."""
    _, laps = race_laps(session)
    selected = laps[laps.green & laps.driver.eq(driver) & laps.stint_number.eq(stint)]
    if selected.empty:
        raise ValueError(f"no confirmed green laps for {driver} on stint {stint}")
    return selected


def prepare(session, driver, stint, *, min_driver_laps=pace.MIN_LAPS, require_seen_compound=True):
    number = next((n for n, name in session.acronyms.items() if name == driver), None)
    sets = tyre_transitions(session.stints, session.pit)
    target_set = sets[(sets.driver_number == number) & (sets.stint_number == stint)]
    if stint < 2 or len(target_set) != 1 or target_set.date.isna().any():
        raise ValueError(f"no unique pit visit matching the tyre change for {driver} stint {stint}")
    stop = target_set.iloc[0]
    if pd.isna(stop.compound) or pd.isna(stop.tyre_age_at_start):
        raise ValueError("missing compound or initial age at the selected stop")
    first_lap, cutoff = int(stop.lap_start), stop.date
    raw = session.laps
    end = raw.date_start + pd.to_timedelta(raw.lap_duration, unit="s")
    completed = raw[end <= cutoff]
    pits = session.pit[session.pit.date <= cutoff]
    reported = session.stints
    last_lap = completed.groupby("driver_number").lap_number.max()
    prior_sets = tyre_transitions(reported[reported.lap_start <= reported.driver_number.map(last_lap)], pits)
    history = confirmed_laps(completed, prior_sets, pits, session.race_control[session.race_control.date <= cutoff])
    history["driver"] = history.driver_number.map(session.acronyms)
    history["team"] = history.driver_number.map(session.teams)
    eligible = history[(history.lap_number > 1) & ~history.pit_in & ~history.pit_out & ~history.neutralised]
    medians = eligible.groupby("driver_number").lap_time.median()
    train = history[history.green & history[list(pace.SECTORS)].notna().all(axis=1)].copy()
    train["standings_gap"] = pace.gap_ahead(train, session.intervals[session.intervals.date < cutoff])
    train = train.dropna(subset=["standings_gap", "tyre_age", "compound"])
    train = train[train.groupby("driver").driver.transform("size") >= min_driver_laps]
    if driver not in train.driver.unique() or (require_seen_compound and stop.compound not in train.compound.unique()):
        raise ValueError("driver or target compound has insufficient pre-stop observations")
    offset = np.arange(HORIZON)
    future = pd.DataFrame({"driver": driver, "stint_number": stint, "compound": stop.compound,
                           "lap_number": first_lap + offset, "tyre_age": float(stop.tyre_age_at_start) + offset})
    # Future laps enter only the score. Missing, neutralised, slow and pit laps retain their place in the horizon.
    laps = confirmed_laps(raw, sets, session.pit, session.race_control)
    target = laps[(laps.driver_number == number) & (laps.stint_number == stint)]
    score = target[(target.lap_number > 1) & ~target.pit_in & ~target.pit_out & ~target.neutralised
                   & (target.lap_time < OUTLIER_FACTOR * medians[stop.driver_number])
                   & target[list(pace.SECTORS)].notna().all(axis=1)]
    actual = score[score.lap_number.isin(future.lap_number)].copy()
    starts = history.sort_values("lap_number").drop_duplicates(["driver", "stint_number"])
    return train, future, actual, cutoff, starts


def pace_forecast(train, future, mix):
    """Use the production sector GLS fits. Marginalise over the same pre-stop traffic mix as S6."""
    cars, comps = sorted(train.driver.unique()), sorted(train.compound.unique())
    steep = pace.compound_steepness(train, cars, comps)
    design = pace._design(train, cars, comps, steep)
    new = pace._design(future.assign(gap_ahead=np.inf), cars, comps, steep)
    new[:, -2:] = mix
    groups = (train.driver.astype(str) + "/" + train.stint_number.astype(str)).to_numpy()
    coef = sum(pace.gls_random_groups(design, train[s].to_numpy(), groups)[0] for s in pace.SECTORS)
    return new @ coef, coef[-2:]


def forecast(train, future, response, dirty, *, piecewise=True, traffic_history=None):
    wear = tyres.fit_wear(train, piecewise)
    bands = tyres.traffic_bands(train.gap_ahead)
    history = train[train.driver == future.driver.iloc[0]] if traffic_history is None else traffic_history
    mix = tyres.traffic_bands(history.gap_ahead).mean(axis=0)
    # Corner grip and fuel set the change in clean-air pace. The remaining timing offset is driver-specific.
    clean = response.mu * wear.predict(train, known_stints=True) - response.mass * response.burn * train.lap_number
    aero_s = response.cla * dirty
    exposure = train[["air_under", "air_near"]].to_numpy()
    timing = train[list(pace.SECTORS)].sum(axis=1) - clean - exposure @ aero_s
    driver = train.driver.to_numpy()[:, None] == np.array(wear.drivers)
    design = np.column_stack((driver, bands))
    if np.linalg.matrix_rank(design) < design.shape[1]:
        raise ValueError("pre-stop timing cannot separate both traffic bands from clear running")
    fit = pace._robust_lstsq(design, timing.to_numpy())
    residual_traffic = fit[-2:]
    level = fit[wear.drivers.index(future.driver.iloc[0])]
    mean_aero = history[["air_under", "air_near"]].mean().to_numpy() @ aero_s
    predicted = (level + response.mu * wear.predict(future) - response.mass * response.burn * future.lap_number
                 + mean_aero + mix @ residual_traffic)
    total = np.array([(exposure[bands[:, j] == 1] @ aero_s).mean() for j in range(2)]) + residual_traffic
    return predicted.to_numpy(), wear, total


def simulate_stint(model, car, response, wear, train, future, dirty, start_time, *, traffic_history=None):
    """Run the energy-neutral lap solver at each age. Anchor the first lap to the stop-time forecast
    so the comparison isolates the effect of the nonlinear physics on pace change. Fuel starts at
    an assumed 70 kg, and the expected traffic exposure stays fixed at the supplied pre-stop mix.
    """
    relative_grip = wear.predict(future) - np.median(wear.predict(train, known_stints=True))
    history = train[train.driver == future.driver.iloc[0]] if traffic_history is None else traffic_history
    exposure = history[["air_under", "air_near"]].mean().to_numpy()
    cla = car.cla_corner * np.exp(exposure @ dirty)
    fuel = state.race_fuel(future.lap_number.to_numpy(), response.burn)
    times = []
    for log_mu, load in zip(relative_grip, fuel, strict=True):
        current = replace(car, mu=car.mu*np.exp(log_mu), fuel_kg=load, cla_corner=cla)
        times.append(simulate(model.line, current, model.zones).lap_time)
    return start_time + (np.asarray(times) - times[0])


def pace_change(lap_numbers, times, span=HORIZON - 1):
    """Fitted lap-time change in seconds over the specified number of lap intervals."""
    if len(times) < 3 or np.ptp(lap_numbers) == 0:
        raise ValueError("insufficient laps to measure a pace trend")
    return float(np.polyfit(lap_numbers, times, 1)[0] * span)


def change_scores(predictions, models):
    """Fix the forecast on the full grid. Compare observed trends over their own supported span."""
    scored = predictions.dropna(subset=["actual_s"])
    span = int(scored.lap_number.max() - scored.lap_number.min())
    forecast = {m: pace_change(predictions.lap_number, predictions[m]) for m in models}
    observed = {m: pace_change(scored.lap_number, scored[m], span) if len(scored) >= 3 else None
                for m in ("actual_s", *models)}
    # Lap one on the new set is normally an out-lap. Require coverage from the first flying lap to lap 20.
    full = (len(scored) >= 10 and scored.lap_number.min() <= predictions.lap_number.min() + 1
            and scored.lap_number.max() == predictions.lap_number.max())
    forecast["actual_s"] = pace_change(scored.lap_number, scored.actual_s) if full else None
    return forecast, observed, span


def traffic_check(scored):
    """Held-out contrast in lap time at a fixed age, using only observed gap bands with a clear-air reference."""
    rows = scored.dropna(subset=["observed_gap_s"])
    bands = tyres.traffic_bands(rows.observed_gap_s)
    counts = bands.sum(axis=0).astype(int)
    clear = len(rows) - int(counts.sum())
    result = {"under_1s": int(counts[0]), "1_to_2s": int(counts[1]), "clear": clear,
              "missing": len(scored) - len(rows), "cost_s": [None, None]}
    present = counts > 0
    x = np.column_stack((np.ones(len(rows)), rows.lap_number, bands[:, present]))
    if clear and len(rows) > x.shape[1] and np.linalg.matrix_rank(x) == x.shape[1]:
        coef = np.linalg.lstsq(x, rows.actual_s, rcond=None)[0][2:]
        for i, cost in zip(np.flatnonzero(present), coef, strict=True):
            result["cost_s"][i] = float(cost)
    return result


def prepare_panel(session, train, cutoff, *, min_driver_laps=pace.MIN_LAPS, allow_unresolved_air=False):
    minima, shares, response, circuit, car, corners = physics(session, train, cutoff)
    panel, dirty = tyres.lap_grip(train, minima, shares, response.burn/response.car_mass,
                                 allow_unresolved_air=allow_unresolved_air)
    enough = panel.groupby("driver").driver.transform("size") >= min_driver_laps
    return panel[enough].copy(), dirty, shares, response, circuit, car, corners


def run(session, driver, stint, bench_races):
    from ..bench.tyres import MIN_BENCH_RACES, audit

    if bench_races < MIN_BENCH_RACES:
        raise ValueError(f"at least {MIN_BENCH_RACES} races per calibration and audit split are required")
    train, future, actual, cutoff, starts = prepare(session, driver, stint)
    panel, dirty, shares, response, circuit, car, corners = prepare_panel(session, train, cutoff)
    if future.driver.iloc[0] not in panel.driver.unique():
        raise ValueError("insufficient complete corner panels for the target driver")
    s6, wear, total = forecast(panel, future, response, dirty)
    mix = tyres.traffic_bands(panel.loc[panel.driver == driver, "gap_ahead"]).mean(axis=0)
    baseline, traffic = pace_forecast(panel, future, mix)
    legacy = panel.assign(gap_ahead=panel.standings_gap)
    legacy_mix = tyres.traffic_bands(legacy.loc[legacy.driver == driver, "gap_ahead"]).mean(axis=0)
    original, _ = pace_forecast(legacy, future, legacy_mix)
    rollout = simulate_stint(circuit, car, response, wear, panel, future, dirty, s6[0])
    predictions = future.assign(s6_s=s6, simulated_s=rollout, race_pace_s=baseline, standings_pace_s=original,
                                combined_s=baseline[0] + (rollout - rollout[0]))
    predictions["actual_s"] = predictions.lap_number.map(actual.set_index("lap_number")[list(pace.SECTORS)].sum(axis=1))
    # Diagnostic only. Neither model gets the traffic actually encountered on the held-out stint.
    if actual.empty:
        raise ValueError("no eligible laps to score in the selected stint")
    held_gaps = track_traffic.corner_gaps(session.location, actual, circuit.reference, corners)
    wide = held_gaps.pivot(index="lap_number", columns="corner", values="corner_gap").reindex(columns=shares.index)
    predictions["observed_gap_s"] = predictions.lap_number.map(wide.dropna().min(axis=1))
    predictions["standings_gap_s"] = predictions.lap_number.map(
        actual.assign(gap=pace.gap_ahead(actual, session.intervals)).set_index("lap_number").gap)

    scored = predictions.dropna(subset=["actual_s"])
    models = ("s6_s", "simulated_s", "race_pace_s", "standings_pace_s", "combined_s")
    change, observed, span = change_scores(predictions, models)
    errors = {key: float(np.median(abs(scored.actual_s - scored[key]))) for key in models}
    bench = audit(panel, future, starts, response, shares, circuit, car, bench_races)
    intervals = {}
    for model, key in (("s6_s", "pace_change_s"), ("simulated_s", "simulated_change_s")):
        radius = bench["checks"]["clustered"]["two_slope"][key]["radius95"]
        intervals[model] = [change[model] - radius, change[model] + radius]
    result = {"session_key": session.key, "first_lap": int(future.lap_number.min()), "horizon_laps": HORIZON,
              "cutoff": str(cutoff), "driver": driver, "stint": stint, "compound": str(future.compound.iloc[0]),
              "training_laps": len(panel), "scored_laps": len(scored), "response": vars(response),
              "median_absolute_error_s": errors, "pace_change_s": change,
              "observed_span_laps": span, "observed_span_change_s": observed,
              "change_intervals_s": intervals,
              "traffic_mix": mix.tolist(), "aero_log_change": dirty.tolist(),
              "heldout_traffic": traffic_check(scored),
              "traffic_s": {"s6_combined": total.tolist(), "race_pace": traffic.tolist()},
              "wear_fraction_per_lap": wear.wear_rates(), "stint_slope_sd": float(wear.sd[-1]), "bench": bench}
    return predictions, result
