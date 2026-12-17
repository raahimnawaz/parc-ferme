"""Pooled stop-time forecasts with and without an auxiliary corner phase observation."""

import numpy as np
import pandas as pd

from ..models import corner_phases, pace, state, tyres
from ..telemetry import placed_samples
from . import pit_exit, race_conditions, stint

MIN_DRIVER_LAPS = 3
PHASE_COLUMNS = ["entry_to_apex_s", "apex_to_exit_s"]
AGE_BREAKS = range(4, 13)


def measure_phases(session, panel, cutoff, circuit, corners):
    ref = circuit.reference
    samples = placed_samples(session.car_data[session.car_data.date <= cutoff],
                             session.location[session.location.date <= cutoff], panel, ref,
                             max_location_gap_s=state.MAX_GAP_S)
    fractions = pd.Series(circuit.corner_fraction)
    positions = (ref.start_s + fractions*ref.length) % ref.length
    gaps = panel.set_index(tyres.LAP_KEY)[[f"gap_c{n}" for n in corners]]
    gaps.columns = pd.Index(corners, name="corner")
    gaps = gaps.stack().rename("corner_gap").reset_index()
    phases = corner_phases.passages(panel, ref, positions, samples, gaps)
    return phases.loc[phases.status.eq("measured") & phases.corner.isin(corners)]


def phase_grip(panel, phases, shares, response, dirty):
    """Use passage times as a noisy grip proxy, centred within driver and corner.

    To first order, speed varies inversely with travel time over a fixed window. Weight the
    two phase clocks by their typical durations so apex sample jitter largely cancels.
    Leave the speed observation alone on laps with too few measured splits.
    """
    phases = phases.loc[phases[PHASE_COLUMNS].gt(0).all(axis=1)].copy()
    if phases.empty:
        return panel.grip, 0
    groups = [phases.driver_number, phases.corner]
    times = phases[PHASE_COLUMNS]
    typical = times.groupby(groups).transform("median")
    log_time = (typical*np.log(times/typical)).sum(axis=1) / typical.sum(axis=1)
    share = phases.corner.map(shares)
    lap = phases.lap_number - phases.lap_number.groupby(groups).transform("median")
    air = 0.
    if dirty is not None:
        air = pd.Series(tyres.traffic_bands(phases.corner_gap) @ dirty, index=phases.index)
        air -= air.groupby(groups).transform("median")
    proxy = -2 * (1-share) * log_time - share * (response.burn/response.car_mass*lap + air)
    by_lap = proxy.groupby([phases[k] for k in tyres.LAP_KEY])
    supported = by_lap.median().where(by_lap.size() >= max(2, (len(shares)+1)//2))
    proxy = pd.Series(panel.set_index(tyres.LAP_KEY).index.map(supported), index=panel.index, dtype=float)
    proxy += panel.grip.groupby(panel.driver).transform("median")
    return .75*panel.grip + .25*proxy.fillna(panel.grip), int(proxy.notna().sum())


def age_pieces(age, k):
    """Tyre age as two straight pieces meeting at age k, in 10-lap units."""
    age = np.asarray(age, float)
    return np.minimum(age, k)/10, np.maximum(age - k, 0)/10


def age_breaks(panel):
    # A fresh set loses pace fast and then levels off. A break the pre-stop tyres never reached would only cap
    # the forecast, so with none left the term stays a straight line (an infinite break).
    return [k for k in AGE_BREAKS if k < panel.tyre_age.max()] or [np.inf]


def pooled_change(panel, future, response, observed_grip):
    """Shrink unsupported compound slopes to the field and the track slopes toward zero."""
    drivers = panel.driver.drop_duplicates().to_numpy()
    compounds = panel.compound.drop_duplicates().to_numpy()

    def design(laps, k):
        car = laps.driver.to_numpy()[:, None] == drivers
        compound = laps.compound.to_numpy()[:, None] == compounds
        age = laps.tyre_age.to_numpy()/10
        progress = laps.lap_number.to_numpy()
        return np.column_stack((np.ones(len(laps)), car, compound, *age_pieces(laps.tyre_age, k),
                                compound * age[:, None], progress/10,
                                np.maximum(0, progress - tyres.TRACK_KNOT)/10))

    penalty = np.diag(np.r_[0., np.full(len(drivers), 2.), np.full(len(compounds), 6.), 2., 2.,
                            np.full(len(compounds), 12.), 24., 24.])
    y = np.asarray(observed_grip, float)
    fits = {}
    for k in age_breaks(panel):
        x = design(panel, k)
        coef = np.linalg.solve(x.T @ x + penalty, x.T @ y)
        fits[k] = np.sum((y - x @ coef)**2), coef
    k = min(fits, key=lambda b: fits[b][0])
    grip = design(future, k) @ fits[k][1]
    fuel = response.mass * response.burn * (future.lap_number - future.lap_number.iloc[0])
    return response.mu * np.expm1(grip - grip[0]) - fuel.to_numpy()


def two_phase_design(rows, cats, k):
    x, penalty = pit_exit.design(rows, cats)
    return np.column_stack((x[:, 0], *age_pieces(rows.tyre_age, k), x[:, 2:])), np.r_[penalty[:2], penalty[1:]]


def fit_two_phase_pace(history, k):
    """pit_exit.fit_pace with its tyre-age column split at k; also returns the weighted residual."""
    cats = {key: history[key].unique() for key in ("team", "driver_number", "compound")}
    x, penalties = two_phase_design(history, cats, k)
    prior = np.zeros(x.shape[1])
    prior[3] = -.3
    y = history.lap_time.to_numpy()
    w = np.ones(len(y))
    for _ in range(4):
        coef = np.linalg.solve((x.T*w) @ x + np.diag(penalties), (x.T*w) @ y + penalties*prior)
        err = abs(y-x @ coef)
        scale = max(.15, 1.5*np.median(err))
        w = np.minimum(1., scale/np.maximum(err, .001))
    return (cats, coef), np.sum(w*err**2)


def pace_prediction(panel, future, shares):
    gaps = panel[[f"gap_c{n}" for n in shares.index]].to_numpy()
    proximity = race_conditions.exposure(gaps).mean(axis=1)
    history = panel.assign(exposure=proximity, lap_time=panel[list(pace.SECTORS)].sum(axis=1))
    driver = history[history.driver.eq(future.driver.iloc[0])]
    if driver.empty or len(history) < 12:
        raise ValueError("too few complete pre-stop laps for the pooled forecast")
    new = future.assign(exposure=driver.exposure.mean(), team=driver.team.iloc[0],
                        driver_number=driver.driver_number.iloc[0])
    fits = {k: fit_two_phase_pace(history, k) for k in age_breaks(history)}
    k = min(fits, key=lambda b: fits[b][1])
    cats, coef = fits[k][0]
    return two_phase_design(new, cats, k)[0] @ coef


def legacy_prediction(panel, future, response, dirty, circuit, car):
    """Original S6 combined forecast on the common telemetry, retaining its minimum support rules."""
    if dirty is None:
        raise ValueError("pre-stop corner observations cannot resolve the S6 dirty-air correction")
    original = panel[panel.groupby("driver").driver.transform("size") >= pace.MIN_LAPS]
    own = original[original.driver.eq(future.driver.iloc[0])]
    if own.empty or future.compound.iloc[0] not in original.compound.unique():
        raise ValueError("driver or target compound has insufficient pre-stop observations for original S6")
    local, wear, _ = stint.forecast(original, future, response, dirty)
    rollout = stint.simulate_stint(circuit, car, response, wear, original, future, dirty, local[0])
    mix = tyres.traffic_bands(own.gap_ahead).mean(axis=0)
    reference, _ = stint.pace_forecast(original, future, mix)
    return reference[0] + rollout - rollout[0]


def compare(panel, future, response, dirty, shares, phases, circuit, car):
    pace_only = pace_prediction(panel, future, shares)
    grip, measured = phase_grip(panel, phases, shares, response, dirty)
    pooled = pace_only[0] + pooled_change(panel, future, response, panel.grip)
    with_phases = pace_only[0] + pooled_change(panel, future, response, grip) if measured else pooled
    predictions = {"pace": pace_only, "pooled": pooled, "phases": with_phases}
    reasons = {}
    try:
        original = legacy_prediction(panel, future, response, dirty, circuit, car)
    except ValueError as error:
        reasons["s6"] = str(error)
    else:
        predictions["s6"] = original
    return predictions, reasons, measured
