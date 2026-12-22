"""Barcelona FP2. Split early Turn 9 pedal regimes and test downstream speed on later laps."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ..core.track import Registration
from ..laps import LAP_KEY
from ..models.state import estimate_fuel
from ..session import Session
from ..sim.barcelona import BURN_KG_PER_LAP
from ..sim.barcelona_hybrid import STATE_COLUMNS
from ..sim.barcelona_sections import crossing_times, section_gates
from ..sim.driver_line import solve_line
from ..telemetry import moving_fixes
from .barcelona_fp2 import FP2
from .driver_lines import fit_car, grid_for, prepare
from .reconstruction import timing_order, tyre_factor
from .sensors import FOLDER, t9_edges
from .turn9_energy import prediction

OUT = FOLDER/"controls"
CUTOFF = pd.Timestamp("2026-06-12T15:47:30Z")
PACE = ["target_ms", "target_throttle", "target_brake"]


def key(lap):
    return f"{lap.driver_number}-{lap.lap_number}"


def prior(lap):
    return pd.read_parquet(FOLDER/f"{key(lap)}-driver_traffic.parquet")


def split_phase(t, brake, throttle, lo, hi):
    """Pedal state inside bins 21–40. Use no samples after the end of the window."""
    last = t.searchsorted(hi, side="right")
    first = max(0, t.searchsorted(lo, side="right")-1)
    times = t[first:last]
    b, p = brake[first:last], throttle[first:last]
    if not len(times) or times[0] > lo or np.max(np.diff(np.r_[times, hi])) > .8:
        raise ValueError("unsupported pedal samples")
    # Hold the last known measurement until the next reading, including the end of the window.
    dt = np.diff(np.maximum(lo, np.r_[times, hi]))
    if not (np.isin(b, [0, 100]).all() and ((p >= 0) & (p <= 100)).all()):
        raise ValueError("invalid pedal state")
    pressed = b == 100
    lifting = ~pressed & (p < 95)
    brake_s, lift_s = dt[pressed].sum(), dt[lifting].sum()
    phase = "brake" if brake_s > 0 else "lift" if lift_s > 0 else "power"
    return dict(phase=phase, brake_s=brake_s, lift_s=lift_s, pedal_samples=int((times >= lo).sum()),
                zero_s=dt[lifting & (p == 0)].sum(), throttle_pct=np.average(p, weights=dt))


def pedal_intervals(t, brake, throttle, lo, hi, tp, pos):
    """Map held pedal readings onto the same public timing planes as the solver."""
    times = np.r_[lo, t[(t > lo) & (t < hi)], hi]
    stations = np.interp(times, tp, pos)
    at = t.searchsorted(times[:-1], side="right")-1
    return json.dumps([[a, b, float(dt), float(brake[i]), float(throttle[i])]
                       for a, b, dt, i in zip(stations[:-1], stations[1:], np.diff(times), at, strict=True)])


def fuel_history(session, number, cd):
    """Bound the integrated fuel use for every timed lap. Missing coverage stays explicit."""
    rows = {}
    for lap in session.laps.query("driver_number == @number").itertuples():
        # Exclude garage, out- and very slow laps from the flying-lap burn rate.
        if (pd.isna(lap.date_start) or not pd.notna(lap.lap_duration) or lap.is_pit_out_lap
                or not 75 <= lap.lap_duration <= 110):
            continue
        finish = lap.date_start+pd.Timedelta(seconds=lap.lap_duration).round("ms")
        a, b = cd.date.searchsorted([lap.date_start-pd.Timedelta(seconds=1), finish+pd.Timedelta(seconds=1)])
        c = cd.iloc[a:b]
        t = (c.date-lap.date_start).dt.total_seconds().to_numpy()
        kg, support, _ = estimate_fuel(t, c.throttle, c.rpm, lap.lap_duration)
        if kg is not None:
            rows[lap.lap_number] = (finish, *kg, support)
    return rows


def fuel_at(lap, history):
    """FP2 has unknown refills. Set a scenario at each stint start and use completed laps only."""
    past = [history[i][2] if i in history and history[i][0] <= lap.date_start else np.nan
            for i in range(lap.lap_start, lap.lap_number)]
    burn = np.nanmean(past) if np.isfinite(past).any() else BURN_KG_PER_LAP
    current = history.get(lap.lap_number, (None, *([np.nan]*4)))
    return dict(spent_kg=float(np.where(np.isfinite(past), past, burn).sum()), forecast_kg=burn,
                filled_laps=int(np.isnan(past).sum()), burn_low_kg=current[1], burn_kg=current[2],
                burn_high_kg=current[3], fuel_support=current[4])


def kinetic_loss(v, mass):
    return .0005*mass*(v[:-1]**2-v[1:]**2)


def inputs(model, car):
    session = Session(FP2)
    ref, edges = model.reference, t9_edges(model)
    hist, stations, _, _, _, _ = prepare(session, model)
    slow = [model.corner_fraction[k]*ref.length for k in (5, 10, 12)]
    laps = pd.read_csv(FOLDER/"t9/per-lap.csv")[LAP_KEY].merge(
        pd.read_csv(FOLDER/"observations.csv"), on=LAP_KEY, validate="one_to_one")
    laps["date_start"] = pd.to_datetime(laps.date_start, format="mixed")
    laps = laps.merge(session.drivers[["driver_number", "team_name"]], on="driver_number", validate="many_to_one")
    gates = np.r_[edges[20], edges[40], edges[60], edges[76:78].mean()]
    rows = []
    for number, group in laps.groupby("driver_number"):
        loc = moving_fixes(session.location[session.location.driver_number == number]).sort_values("date")
        cd = session.car_data[session.car_data.driver_number == number].sort_values("date")
        along, _ = Registration.identity().project(ref, loc.x, loc.y, feed=True)
        d = ref.lap_distance(along)
        fuel = fuel_history(session, number, cd)
        for lap in group.itertuples():
            end = lap.date_start+pd.Timedelta(seconds=lap.lap_time).round("ms")
            bounds = [lap.date_start-pd.Timedelta(seconds=1), end+pd.Timedelta(seconds=1)]
            a, b = loc.date.searchsorted(bounds)
            tp = (loc.date.iloc[a:b]-lap.date_start).dt.total_seconds().to_numpy()
            pos = np.unwrap(d[a:b], period=ref.length)
            pos -= ref.length*np.round(np.interp(0., tp, pos)/ref.length)
            when = crossing_times(tp, pos, np.r_[0., gates, ref.length], lap.lap_time)[1:-1]
            if not np.isfinite(when).all():
                raise ValueError(f"unsupported gate on {key(lap)}")
            a, b = cd.date.searchsorted(bounds)
            c = cd.iloc[a:b]
            t = (c.date-lap.date_start).dt.total_seconds().to_numpy()
            v = np.interp(when, t, c.speed)/3.6
            phase = split_phase(t, c.brake.to_numpy(), c.throttle.to_numpy(), *when[:2])
            intervals = pedal_intervals(t, c.brake.to_numpy(), c.throttle.to_numpy(), *when[:2], tp, pos)
            tr = prior(lap)
            _, pred, path = prediction(tr, ref, gates)
            pace = np.interp(gates, path[0], tr.target_ms)
            cut = "train" if end <= CUTOFF else "test" if lap.date_start >= CUTOFF else "overlap"
            info = {k: getattr(lap, k) for k in [*LAP_KEY, "driver", "team_name", "compound", "tyre_age",
                                                "stint_number", "date_start", "gap_t9_s", "brake_on_pct", "lap_time"]}
            row = dict(**info, split=cut, **phase, intervals=intervals, **fuel_at(lap, fuel),
                       grip_scale=tyre_factor(hist, lap.i, stations, slow), early_s=when[1]-when[0])
            for name, speed in (("observed", v), ("original", pred), ("history", pace)):
                for label, loss in zip(("early", "middle", "late"), kinetic_loss(speed, car.mass), strict=True):
                    row[f"{name}_{label}_kj"] = loss
                for label, value in zip(("20", "40", "60", "77"), speed, strict=True):
                    row[f"{name}_{label}_kph"] = value*3.6
            rows.append(row)
    data = pd.DataFrame(rows).sort_values("date_start").reset_index(drop=True)
    OUT.mkdir(exist_ok=True)
    data.to_csv(OUT/"inputs.csv", index=False)
    return data


def fit_correction(data):
    """Fit the work residual against active pedal duration in bins 21–40, separately by regime."""
    rates = {}
    for name in ("brake", "lift"):
        rows = data[(data.split == "train") & (data.phase == name)]
        duration = rows[name+"_s"].to_numpy()
        missing = (rows.observed_early_kj-rows.original_early_kj).to_numpy()
        if len(duration) < 2 or not np.ptp(duration):
            raise ValueError("no calibration laps for "+name)
        rates[name] = np.polyfit(duration, missing, 1)
    return rates


def gate_target(s, speed, gates, extra_kj, mass):
    """Convert an incremental net kinetic energy loss (kJ) to speed-squared at two stations."""
    if not (np.all(np.diff(s) > 0) and s[0] < gates[0] < gates[1] < s[-1]):
        raise ValueError("invalid intervention gates")
    i = np.searchsorted(s, gates)-1
    weight = (gates-s[i])/(s[i+1]-s[i])
    squared = np.interp(gates, s, speed**2)
    squared[1] -= 2000*extra_kj/mass
    return list(zip(i.tolist(), weight.tolist(), squared.tolist(), strict=True))


def prepare_job(model, car):
    grid, d, _ = grid_for(model, car, 12.)
    grid["ref_m"] = d % model.reference.length
    frame, idx = timing_order(grid, model.line)
    return frame, idx


def mass_profile(grid, car, lap, pace, stint_kg):
    """Distribute a past-lap fuel forecast by time and historical throttle, preserving total burn."""
    start = stint_kg-lap.spent_kg
    if start <= lap.forecast_kg:
        raise ValueError("starting fuel cannot cover the stint")
    speed, pedal = pace[:2]
    weights = np.diff(grid.distance)*(.015+.935*(pedal[1:]+pedal[:-1])/2)*2/(speed[1:]+speed[:-1])
    fraction = np.r_[0., np.cumsum(weights)/weights.sum()]
    fuel = start-lap.forecast_kg*fraction
    return car.rules["mass"]["minimum_kg"]+np.r_[.5*(fuel[1:]+fuel[:-1]), fuel[-1]]


def warm_start(trace):
    """Use a previously feasible control solution as a numerical hint only."""
    x = trace[STATE_COLUMNS].to_numpy().T
    net = trace.net_kn.to_numpy()[:-1]
    bias = np.divide(trace.front_kn.to_numpy()[:-1], net, out=np.full_like(net, .5), where=net < -.2)
    u = np.array([np.diff(x[5])/trace.dt_s.to_numpy()[:-1], bias, net, trace.side_kn.to_numpy()[:-1]])
    return x, u


def carry_work(pace, distance, edges, extra_kj, mass):
    """Change the prior's specific energy during the intervention. Preserve later energy increments
    to the T9 exit, then blend the speed target back over 150 m of the following straight.
    """
    weight = np.interp(distance, [edges[20], edges[40], edges[-1], edges[-1]+150.], [0., 1., 1., 0.])
    updated = pace.copy()
    squared = pace[0]**2-weight*2000*extra_kj/mass
    if (squared <= 0).any():
        raise ValueError("work target exceeds available energy")
    updated[0] = np.sqrt(squared)
    return updated


def shaft_mj_per_kg(car):
    """Constant-efficiency scenario implied by the configured full-flow engine power."""
    mass = car.rules["mass"]
    return car.ice_w/1e6/(mass["fuel_energy_flow_mj_per_h"]/3600)*mass["fuel_lhv_mj_per_kg"]


def replay(job):
    from ..sim.roll import Roll
    lap, model, car, grid, idx, rates, variants = job
    archive = prior(lap)
    pace = archive[PACE].to_numpy().T[:, idx]
    edges = t9_edges(model)
    gates = edges[[20, 40]]
    base = None
    saved = None
    if "full" not in variants:
        base = pd.read_parquet(OUT/f"{key(lap)}-full.parquet")
        saved = warm_start(base)
    for name in variants:
        local = grid.copy()
        targets = pace
        vehicle = car
        roll = None
        work = None
        if name != "fixed":
            load = {"light": 20., "heavy": 50.}.get(name, 35.)
            local["mass_kg"] = mass_profile(local, car, lap, pace, load)
            if name != "fuel":
                vehicle = replace(car, mu=car.mu*lap.grip_scale)
            if name not in ("fuel", "tyres"):
                roll = Roll()
        if name == "no_motor":
            # Remove MGU-K deployment in T9 only, retaining regeneration and the rest of the lap.
            d = local.ref_m.to_numpy().copy()
            d[-1] = model.reference.length
            mask = (d[1:] > edges[0]) & (d[:-1] < edges[-1])
            local.loc[np.flatnonzero(mask), "electric_budget_kj"] = 0.
        if name in ("corrected", "carry", "combined"):
            if base is None:
                base = pd.read_parquet(OUT/f"{key(lap)}-full.parquet")
            extra = np.polyval(rates.get(lap.phase, [0.]), getattr(lap, lap.phase+"_s", 0.))
            # The gate stations come from the unmodified simulation. No measured speeds enter this solve.
            distance = base.ref_m.to_numpy()
            mass = np.interp(gates.mean(), distance, local.mass_kg)
            work = gate_target(distance, base.speed_ms.to_numpy(), gates, extra, mass)
            if name in ("carry", "combined"):
                targets = carry_work(pace, distance, edges, extra, mass)
        params = dict(pace=targets, roll_model=roll, work_target=work, audit=True)
        if name in ("budget", "combined"):
            # Cap each segment at the reference run's actual deployment, so the fuel
            # limit cannot be hidden by spending more energy from the battery.
            local["electric_budget_kj"] = np.minimum(local.electric_budget_kj, base.deployed_mj*1000)
            params["ice_budget_mj"] = lap.forecast_kg*shaft_mj_per_kg(vehicle)
        try:
            tr, solved = solve_line(local, vehicle, model.line, saved, **params)
        except (RuntimeError, ValueError):
            if saved is None:
                raise
            tr, solved = solve_line(local, vehicle, model.line, **params)
        if work is None and name in ("fixed", "fuel", "tyres", "full", "budget"):
            saved = solved
        tr["mass_kg"] = local.mass_kg if "mass_kg" in local else car.mass
        tr["ref_m"] = prediction(tr, model.reference, gates)[2][0]
        tr["net_kn"] = tr.front_kn+tr.rear_kn
        tr["electric_budget_kj"] = local.electric_budget_kj
        tr["straight_mode"] = local.straight_mode
        if name == "full":
            base = tr
        if name == "budget":
            base = tr
        tr.to_parquet(OUT/f"{key(lap)}-{name}.parquet", index=False)
    return key(lap)


def run(model, car, data, variants, workers=5):
    grid, idx = prepare_job(model, car)
    rates = fit_correction(data)
    print("Early work coefficients", rates, flush=True)
    jobs = [(SimpleNamespace(**row), model, car, grid, idx, rates, variants)
            for row in data[data.split == "test"].to_dict("records")]
    failures = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        tasks = [pool.submit(replay, job) for job in jobs]
        for job, task in zip(jobs, tasks, strict=True):
            try:
                print("Done", task.result(), flush=True)
            except (RuntimeError, ValueError) as exc:
                print("Failure", key(job[0]), exc, flush=True)
                failures.append(key(job[0]))
    if failures:
        raise RuntimeError(f"Missing replays: {failures}")


def overlap(station, lo, hi):
    """Fractions of reference intervals within a timing window."""
    ds = np.diff(station)
    if not (ds > 0).all() or not station[0] <= lo < hi <= station[-1]:
        raise ValueError("invalid timing window")
    return np.maximum(0., np.minimum(station[1:], hi)-np.maximum(station[:-1], lo))/ds


def wheel_balance(tr, edges, intervals):
    """Work in kJ. Positive loss slows the car. The steering and slip term includes force projection."""
    s = tr.ref_m.to_numpy()
    def mid(series):
        x = series.to_numpy()
        return .5*(x[1:]+x[:-1])

    def col(name):
        return tr[name].to_numpy()[:-1]

    beta = mid(tr.beta_rad)
    path_m = mid(tr.speed_ms)*col("dt_s")
    net = col("net_kn")
    longitudinal = col("forward_kn")*np.cos(beta)+col("side_kn")*np.sin(beta)
    components = {
        "road": col("road_kn")*path_m,
        "projection": (net-longitudinal)*path_m,
        "drive": np.maximum(0., net)*path_m,
        "retard": np.maximum(0., -net)*path_m,
    }
    balance = components["road"]+components["projection"]+components["retard"]-components["drive"]
    # Integral of -m v dv. The mass of exhausted fuel carries its own kinetic energy away.
    kinetic = -.0005*col("mass_kg")*np.diff(tr.speed_ms.to_numpy()**2)
    np.testing.assert_allclose(balance, kinetic, atol=1e-3, rtol=1e-5)
    result = {}
    for label, lo, hi in (("early", edges[20], edges[40]), ("after", edges[40], edges[76:78].mean())):
        weights = overlap(s, lo, hi)
        for name, values in components.items():
            result[f"{label}_{name}_kj"] = float(weights@values)
        result[f"{label}_work_kj"] = weights@balance
        for field in ("deployed", "recovered"):
            result[f"{label}_{field}_kj"] = 1000*weights@col(field+"_mj")
    # Compare predicted effort against observed brake flags on their actual support.
    result["brake_drive_s"] = result["brake_retard_s"] = 0.
    for a, b, dt, brake, _ in json.loads(intervals):
        if brake == 100. and b > a:
            duration = dt*overlap(s, a, b)*np.diff(s)/(b-a)
            result["brake_drive_s"] += duration[net > .1].sum()
            result["brake_retard_s"] += duration[net < -.1].sum()
    peak = tr.ref_m.between(edges[0], edges[-1])
    result["peak_roll_deg"] = np.rad2deg(tr.roll_rad[peak]).abs().max() if "roll_rad" in tr else 0.
    result["t9_deployed_kj"] = 1000*overlap(s, edges[0], edges[-1])@col("deployed_mj")
    result["t9_recovered_kj"] = 1000*overlap(s, edges[0], edges[-1])@col("recovered_mj")
    result["lap_deploy_mj"] = tr.deployed_mj.sum()
    result["lap_recovery_mj"] = tr.recovered_mj.sum()
    result["soc_span_mj"] = tr.charge_mj.max()-tr.charge_mj.min()
    result["t9_mass_kg"] = np.interp(edges[20], s, tr.mass_kg)
    return result


def measure(model, car, lap, variant):
    edges = t9_edges(model)
    gates = np.r_[edges[0], edges[20], edges[40], edges[60], edges[76:78].mean(), edges[-1]]
    if variant == "original":
        tr = prior(lap)
        row = {}
    else:
        tr = pd.read_parquet(OUT/f"{key(lap)}-{variant}.parquet")
        row = wheel_balance(tr, edges, lap.intervals)
        ice = engine_work(tr, car)
        row["engine_mj"] = ice.sum()
        row["required_fuel_kg"] = ice.sum()/shaft_mj_per_kg(car)
        row["required_to_t9_kg"] = np.interp(edges[20], tr.ref_m, np.r_[0., ice.cumsum()])/shaft_mj_per_kg(car)
        if variant in ("budget", "combined"):
            if row["required_fuel_kg"] > lap.forecast_kg+1e-6:
                raise ValueError("combustion work exceeds the prior fuel allowance")
            if (1000*tr.deployed_mj-tr.electric_budget_kj).max() > 1e-3:
                raise ValueError("borrowed electrical energy")
    t, v, _ = prediction(tr, model.reference, gates)
    # Common 803 kg normalisation isolates differences in speed across fuel scenarios.
    loss = kinetic_loss(v[1:-1], car.mass)
    result = dict(variant=variant, lap_s=tr.dt_s.sum(), t9_s=t[-1]-t[0], **row)
    for group, kj in zip(("early", "middle", "late"), loss, strict=True):
        result[group+"_kj"] = kj
        result[group+"_error_kj"] = kj-getattr(lap, f"observed_{group}_kj")
    for label, value in zip(("20", "40", "60", "77"), v[1:-1], strict=True):
        result[f"speed_{label}_kph"] = value*3.6
        result[f"error_{label}_kph"] = value*3.6-getattr(lap, f"observed_{label}_kph")
    return result


def engine_work(trace, car):
    """Gross positive rear shaft work, with MGU-K deployment removed exactly once."""
    speed = trace.speed_ms.to_numpy()
    dt = trace.dt_s.to_numpy()[:-1]
    shaft = np.maximum(trace.rear_kn.to_numpy()[:-1], 0.)*.5*(speed[:-1]+speed[1:])/car.driveline_eff
    engine = shaft*dt/1000-trace.deployed_mj.to_numpy()[:-1]
    if "ice_kw" in trace:
        np.testing.assert_allclose(engine, trace.ice_kw.to_numpy()[:-1]*dt/1000, atol=1e-7)
    if (engine < -1e-7).any() or (engine > car.ice_w*dt/1e6+1e-6).any():
        raise ValueError("invalid combustion work")
    return np.maximum(0., engine)


VARIANTS = ("original", "fuel", "tyres", "full", "corrected", "carry", "no_motor", "budget", "combined")


def scores(model, car, data, variants=VARIANTS):
    test = data[data.split == "test"]
    rows = []
    for lap in test.itertuples(index=False):
        for variant in variants:
            rows.append({**{k: getattr(lap, k) for k in LAP_KEY}, **measure(model, car, lap, variant)})
    details = pd.DataFrame(rows).merge(test.drop(columns=["intervals"]), on=LAP_KEY, validate="many_to_one")
    expected = test.merge(pd.read_csv(FOLDER/"t9/per-lap.csv")[LAP_KEY+["observed_s"]], on=LAP_KEY)
    details = details.merge(expected[LAP_KEY+["observed_s"]], on=LAP_KEY, validate="many_to_one")
    if len(details) != len(variants)*len(test):
        raise ValueError("missing paired result")
    details["time_error_s"] = details.t9_s-details.observed_s
    details["lap_error_s"] = details.lap_s-details.lap_time
    summary = []
    for name, group in details.groupby("variant", sort=False):
        for label, part in [("all", group), *group.groupby("phase")]:
            row = dict(variant=name, phase=label, n=len(part), drivers=part.driver.nunique(),
                       early_bias_kj=part.early_error_kj.mean(), early_mae_kj=part.early_error_kj.abs().mean(),
                       bias_77_kph=part.error_77_kph.mean(), t9_mae_s=part.time_error_s.abs().mean(),
                       lap_mean_s=part.lap_s.mean(), lap_mae_s=part.lap_error_s.abs().mean(),
                       lap_bias_s=part.lap_error_s.mean(), fuel_kg=part.required_fuel_kg.mean())
            for k in (20, 40, 60, 77):
                row[f"mae_{k}_kph"] = part[f"error_{k}_kph"].abs().mean()
            summary.append(row)
    results = pd.DataFrame(summary)
    details.to_csv(OUT/"runs.csv", index=False)
    results.to_csv(OUT/"scores.csv", index=False)
    by_car = details.pivot(index=["driver", "team_name", *LAP_KEY, "stint_number", "compound", "tyre_age",
                                  "phase", "grip_scale", "forecast_kg", "observed_77_kph"],
                           columns="variant", values="error_77_kph").reset_index()
    by_car.to_csv(OUT/"per-car.csv", index=False)
    print(results.round(4).to_string(index=False))
    return details, results


def section_audit(model, car, data):
    """Compare timing and inferred fuel on common track sections. Observations are only for scoring."""
    ref = model.reference
    public = replace(model, line=ref, corner_s={k: v*ref.length for k, v in model.corner_fraction.items()})
    gates = section_gates(public)
    edges = np.r_[0., gates.end]
    session = Session(FP2)
    rows = []
    for number, group in data[data.split == "test"].groupby("driver_number"):
        loc = moving_fixes(session.location[session.location.driver_number == number]).sort_values("date")
        cd = session.car_data[session.car_data.driver_number == number].sort_values("date")
        along, _ = Registration.identity().project(ref, loc.x, loc.y, feed=True)
        d = ref.lap_distance(along)
        for lap in group.itertuples():
            start = pd.Timestamp(lap.date_start)
            end = start+pd.Timedelta(seconds=lap.lap_time).round("ms")
            bounds = [start-pd.Timedelta(seconds=1), end+pd.Timedelta(seconds=1)]
            a, b = loc.date.searchsorted(bounds)
            tp = (loc.date.iloc[a:b]-start).dt.total_seconds().to_numpy()
            pos = np.unwrap(d[a:b], period=ref.length)
            pos -= ref.length*np.round(np.interp(0., tp, pos)/ref.length)
            times = crossing_times(tp, pos, edges, lap.lap_time)
            a, b = cd.date.searchsorted(bounds)
            c = cd.iloc[a:b]
            t = (c.date-start).dt.total_seconds().to_numpy()
            observed = []
            for lo, hi in zip(times[:-1], times[1:], strict=True):
                kg = None
                if hi > lo:
                    kg, _, _ = estimate_fuel(t-lo, c.throttle, c.rpm, hi-lo)
                observed.append(1000*kg[1] if kg is not None else np.nan)
            for variant in ("full", "carry", "budget", "combined"):
                tr = pd.read_parquet(OUT/f"{key(lap)}-{variant}.parquet")
                clock, _, _ = prediction(tr, ref, edges[1:-1])
                clock = np.r_[0., clock, tr.dt_s.sum()]
                fuel = engine_work(tr, car)/shaft_mj_per_kg(car)

                def section_sums(amount, station=tr.ref_m):
                    curve = np.r_[0., np.cumsum(amount)]
                    inner = np.interp(edges[1:-1], station, curve)
                    return np.diff(np.r_[0., inner, curve[-1]])

                table = gates.assign(driver=lap.driver, driver_number=number, lap_number=lap.lap_number,
                                     variant=variant, observed_s=np.diff(times), simulated_s=np.diff(clock),
                                     estimated_g=observed, engine_g=1000*section_sums(fuel),
                                     deploy_kj=1000*section_sums(tr.deployed_mj.to_numpy()[:-1]),
                                     recovered_kj=1000*section_sums(tr.recovered_mj.to_numpy()[:-1]))
                rows.append(table)
    results = pd.concat(rows, ignore_index=True)
    results["fuel_error_g"] = results.engine_g-results.estimated_g
    results["time_error_s"] = results.simulated_s-results.observed_s
    results.to_csv(OUT/"section-audit.csv", index=False)
    summary = results.dropna(subset=["fuel_error_g", "time_error_s"]).groupby(
        ["variant", "section"], sort=False).agg(
        n=("driver", "size"), start_m=("start", "first"), end_m=("end", "first"),
        estimated_g=("estimated_g", "mean"), engine_g=("engine_g", "mean"), fuel_error_g=("fuel_error_g", "mean"),
        observed_s=("observed_s", "mean"), simulated_s=("simulated_s", "mean"), bias_s=("time_error_s", "mean"),
        mae_s=("time_error_s", lambda x: x.abs().mean()), deploy_kj=("deploy_kj", "mean"),
        recovered_kj=("recovered_kj", "mean"))
    summary.to_csv(OUT/"fuel-by-section.csv")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--score-only", action="store_true")
    args = parser.parse_args()
    model, car = fit_car(0)
    data = inputs(model, car)
    if not args.score_only:
        for variants in (("full", "corrected"), ("carry",), ("fuel", "tyres", "no_motor"), ("budget", "combined")):
            run(model, car, data, variants, args.workers)
    scores(model, car, data)
    section_audit(model, car, data)


if __name__ == "__main__":
    main()

