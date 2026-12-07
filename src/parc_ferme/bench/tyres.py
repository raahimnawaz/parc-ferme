"""Paired S6 recovery experiments at Barcelona's observed stop times and with the first stops spread out.

This is a corner-minimum observation bench. It perturbs apex sampling, fuel, traffic and stint wear.
It does not independently validate the track reconstruction or the lap simulator's sensitivities.
"""

import numpy as np
import pandas as pd

from ..models import pace, tyres
from ..sim.stint import forecast, pace_change, pace_forecast, simulate_stint

TRAFFIC = ("under_1s", "1_to_2s")
MIN_BENCH_RACES = 20


def stagger(panel, starts, future):
    """Move first stops across the field; preserve tyre history, later stops and the held-out stop."""
    table = panel.copy()
    first = starts[starts.stint_number == 2].sort_values("driver")
    shifts = np.random.default_rng(420).permutation(np.linspace(-8, 8, len(first)).round().astype(int))
    for stop, shift in zip(first.itertuples(), shifts, strict=True):
        if stop.driver == future.driver.iloc[0] and future.stint_number.iloc[0] == 2:
            continue
        history = starts[starts.driver == stop.driver].set_index("stint_number")
        if 1 not in history.index:
            continue
        limit = int(history.loc[3].lap_number) if 3 in history.index else int(panel.lap_number.max()) + 1
        start = int(np.clip(stop.lap_number + shift, 5, limit - 3))
        mask = (table.driver == stop.driver) & table.stint_number.isin([1, 2])
        before = mask & (table.lap_number < start)
        after = mask & ~before
        old = history.loc[1]
        table.loc[before, ["stint_number", "compound"]] = [1, old.compound]
        table.loc[before, "tyre_age"] = table.loc[before, "lap_number"] - old.lap_number + old.tyre_age
        table.loc[after, ["stint_number", "compound"]] = [2, stop.compound]
        table.loc[after, "tyre_age"] = table.loc[after, "lap_number"] - start + stop.tyre_age
        table.loc[mask & table.lap_number.isin([start-1, start]), "pit_in"] = True
    return table


def generate(template, future, response, shares, seed, *, with_phases=False, allow_unresolved_air=False):
    """Same seeds give the paired layouts identical car, tyre, track, traffic and observation draws."""
    rng = np.random.default_rng(seed)
    driver = future.driver.iloc[0]
    previous = template[template.driver == driver]
    test = future.assign(driver_number=int(previous.driver_number.iloc[0]), pit_in=False)
    laps = pd.concat([template, test], ignore_index=True)
    drivers, car = np.unique(laps.driver, return_inverse=True)
    compounds, comp = np.unique(laps.compound, return_inverse=True)
    n, nc = len(laps), len(shares)
    race_lap, age = laps.lap_number.to_numpy(), laps.tyre_age.to_numpy()
    # Index set and stint draws by a stable Cartesian grid, including when a staggered set has no usable laps.
    stint = laps.stint_number.to_numpy(int)
    shape = (len(drivers), int(stint.max()) + 1)
    rate = rng.uniform(.0013, .0040, len(compounds))
    car_rate = rng.normal(0, .00045, (len(drivers), len(compounds)))[car, comp]
    set_rate = rng.normal(0, .00075, shape)[car, stint]
    offset = rng.normal(0, .003, shape)[car, stint] + rng.normal(0, .01, len(compounds))[comp]
    evolution = rng.uniform(.006, .030)*(1 - np.exp(-race_lap/rng.uniform(6., 24.)))
    evolution += rng.uniform(-.00015, .00035)*race_lap
    grip = offset + evolution - (rate[comp] + car_rate + set_rate)*age
    gap_cols = [f"gap_c{n}" for n in shares.index]
    # Resample short blocks from this driver's past traffic. Preserve correlations across adjacent corners.
    prior = previous.sort_values("lap_number")[gap_cols].to_numpy()
    blocks = rng.integers(0, len(prior), int(np.ceil(len(future)/4)))
    take = ((blocks[:, None] + np.arange(4)) % len(prior)).ravel()[:len(future)]
    gaps = np.vstack((template[gap_cols].to_numpy(), prior[take]))
    local_bands = tyres.traffic_bands(gaps.ravel()).reshape(*gaps.shape, 2)
    bands = tyres.traffic_bands(gaps.min(axis=1))
    exposure = np.average(local_bands, axis=1, weights=shares)
    dirty = -rng.uniform([.012, .001], [.06, .035])
    residual = rng.uniform([.02, -.03], [.22, .09])
    aero_cost = (exposure @ dirty) * response.cla
    traffic_cost = aero_cost + bands @ residual
    training = np.arange(n) < len(template)
    eligible = training & ~laps.pit_in.to_numpy()
    true_traffic = np.array([traffic_cost[eligible & (bands[:, j] == 1)].mean() for j in range(2)])
    burn = response.burn*rng.uniform(.85, 1.15)
    noise = rng.normal(0, .006, n)
    lap_time = (81 + rng.normal(0, .5, len(drivers))[car] + response.mu*np.expm1(grip + noise)
                - response.mass*burn*race_lap + traffic_cost + rng.normal(0, .18, n))
    for sector, fraction in zip(pace.SECTORS, [.30, .41, .29], strict=True):
        laps[sector] = fraction*lap_time
    # Nonlinear corner equilibrium including fuel mass, downforce and a stable driver/corner line.
    w = shares.to_numpy()
    effective = np.exp(grip + noise)[:, None]
    aero = np.exp(local_bands @ dirty) * response.car_mass / (response.car_mass - burn*(race_lap[:, None] - 25))
    denominator = 1 - w*effective*aero
    # The grip-only equilibrium has no finite speed where aero supports the turn on its own.
    # Treat those samples as missing, just like an unsupported speed measurement in the feed.
    v_ratio = np.sqrt(np.divide(effective * (1-w), denominator, out=np.full_like(denominator, np.nan),
                                where=denominator > 0))
    speed = np.linspace(32., 72., nc) * v_ratio * np.exp(rng.normal(0, .007, (len(drivers), nc))[car])
    # A missed apex biases a sampled minimum upward by a local speed slope times the random sample phase.
    speed += rng.uniform(0, .135, (n, nc)) * rng.uniform(2., 10., nc)
    # Following a car can also change a driver's line/commitment; the feed cannot separate that
    # from aero at individual corners. Include a variable part of the non-aero time cost here.
    speed *= np.exp(-rng.uniform(0., .014) * (local_bands @ np.array([1., .35])) * (1-w))
    speed += rng.normal(0, .25, (n, nc))
    speed = np.rint(speed*3.6)/3.6
    use = np.flatnonzero(~template.pit_in.to_numpy())
    long = laps.iloc[np.repeat(use, nc)][tyres.LAP_KEY].copy()
    long["corner"] = np.tile(shares.index, len(use))
    long["v"] = speed[use].ravel()
    long["corner_gap"] = gaps[use].ravel()
    obs, got_dirty = tyres.lap_grip(laps.iloc[use], long, shares, response.burn/response.car_mass,
                                   allow_unresolved_air=allow_unresolved_air)
    # Mimic observing only timed racing laps after the out-lap; no information from the real held-out stint.
    score = (np.arange(len(future)) > 0) & (rng.random(len(future)) > .06)
    score[[1, -1]] = True  # Calibrate a full horizon with both the first flying lap and final lap observed.
    truth = dict(zip(compounds, rate, strict=True))
    observed = pd.Series(lap_time[len(template):][score], index=future.lap_number[score])
    result = (obs, got_dirty, truth, dirty, true_traffic, observed)
    if not with_phases:
        return result

    # The synthetic phase clock shares grip and traffic with the speed clock, but has its own
    # line offsets, entry/exit sensitivities, gate noise, sampled apex and missing passages.
    phase_rng = np.random.default_rng(seed + 1_000_000)
    nominal = 100 / np.linspace(32., 72., nc)
    variation = np.log(v_ratio) + (local_bands @ np.array([-.014, -.004]))
    line = phase_rng.normal(0., .035, (len(drivers), nc))[car]
    entry = nominal * np.exp(line - phase_rng.uniform(.65, 1.2, nc) * variation)
    exit = nominal * np.exp(line - phase_rng.uniform(.4, 1., nc) * variation)
    split_error = phase_rng.uniform(-.125, .125, (n, nc))
    entry += split_error + phase_rng.normal(0., .025, (n, nc))
    exit -= split_error + phase_rng.normal(0., .025, (n, nc))
    measured = phase_rng.random((n, nc))[use].ravel() > .15
    phases = long[[*tyres.LAP_KEY, "corner", "corner_gap"]].assign(
        entry_to_apex_s=entry[use].ravel(), apex_to_exit_s=exit[use].ravel())
    return (*result, phases.loc[measured])


def audit(panel, future, starts, response, shares, circuit, car, races, *, staggered=True):
    """Split-conformal 95% radii from paired synthetic races. Seeds do not depend on the layout, so leaving out
    the staggered stops does not change the clustered results."""
    if races < MIN_BENCH_RACES:
        raise ValueError(f"at least {MIN_BENCH_RACES} calibration races are needed for a finite split-conformal "
                         "95% interval")
    layouts = {"clustered": panel}
    if staggered:
        layouts["staggered"] = stagger(panel, starts, future)
    rows = []
    for layout, template in layouts.items():
        for i in range(2*races):
            audit_race = i >= races
            seed = (900000 if audit_race else 300000) + i % races
            laps, dirty, rates, actual_dirty, true_traffic, held = generate(template, future, response, shares, seed)
            change = pace_change(held.index, held)
            mix = tyres.traffic_bands(laps.loc[laps.driver == future.driver.iloc[0], "gap_ahead"]).mean(axis=0)
            _, pace_traffic = pace_forecast(laps, future, mix)
            for piecewise in (False, True):
                row = {"layout": layout, "track": "two_slope" if piecewise else "linear", "audit": audit_race}
                for j, name in enumerate(TRAFFIC):
                    row[f"{name}_downforce_pct"] = 100*(dirty[j] - actual_dirty[j])
                    row[f"{name}_pace_s"] = pace_traffic[j] - true_traffic[j]
                try:
                    pred, wear, traffic = forecast(laps, future, response, dirty, piecewise=piecewise)
                except ValueError:
                    # Dropping a race the fit cannot handle would narrow the interval. Its change error is unbounded.
                    row["pace_change_s"] = np.inf
                    if piecewise:
                        row["simulated_change_s"] = np.inf
                    rows.append(row)
                    continue
                row["pace_change_s"] = pace_change(future.lap_number, pred) - change
                if piecewise:
                    rollout = simulate_stint(circuit, car, response, wear, laps, future, dirty, pred[0])
                    row["simulated_change_s"] = pace_change(future.lap_number, rollout) - change
                for comp, fit in wear.wear_rates().items():
                    row[f"{comp}_wear_pct_per_lap"] = 100*(fit - rates[comp])
                for j, name in enumerate(TRAFFIC):
                    row[f"{name}_combined_s"] = traffic[j] - true_traffic[j]
                rows.append(row)
    data = pd.DataFrame(rows)
    metrics = [k for k in data if k not in ("layout", "track", "audit")]
    out = {}
    for (layout, track), g in data.groupby(["layout", "track"]):
        checks = {}
        for key in metrics:
            if g[key].isna().all():
                continue
            cal = np.sort(np.abs(g.loc[~g.audit, key]))
            radius = float(cal[int(np.ceil(.95*(races+1))) - 1])
            error = g.loc[g.audit, key]
            known = error[np.isfinite(error)]
            checks[key] = {"radius95": radius, "mae": float(known.abs().mean()), "bias": float(known.mean()),
                           "covered": int((error.abs() <= radius).sum()), "failed": int(np.isinf(g[key]).sum())}
        out.setdefault(layout, {})[track] = checks
    return {"races_per_split": races, "checks": out}
