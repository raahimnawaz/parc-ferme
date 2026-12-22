"""Barcelona FP2 forward experiment with separate per-car histories and T9 action predictions."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit

from ..laps import LAP_KEY
from ..session import Session
from ..sim.barcelona import BACKTEST_DIR
from ..sim.barcelona_sections import section_gates
from ..sim.driver_line import projected_distance, solve_tyre_lap
from ..sim.roll import Roll
from ..sim.stint_state import CarState, funded_budget
from .barcelona_fp2 import FP2
from .driver_lines import fit_car, prepare, read_trace
from .sensors import FOLDER, t9_edges
from .turn9_controls import (
    OUT,
    carry_work,
    engine_work,
    gate_target,
    key,
    kinetic_loss,
    mass_profile,
    prediction,
    prepare_job,
    shaft_mj_per_kg,
    warm_start,
    wheel_balance,
)
from .turn9_tyres import RESULTS, forecast_inputs, lap_inputs, parameters, train_wear

STINT = RESULTS/"stint"
# Restrict the simulator to information known before each lap. Targets and observed pedals stay in scoring.
KNOWN = [*LAP_KEY, "driver", "stint_number", "compound", "tyre_age", "team_mu", "team_cla", "wear_rate",
         "log_fresh", "air_temperature", "track_temperature", "previous_s", "forecast_kg", "spent_kg"]


def read_laps(model, car):
    raw = pd.read_csv(OUT/"inputs.csv", parse_dates=["date_start"])
    wear, panel = train_wear(model, car)
    laps = lap_inputs(raw[raw.split.isin(["train", "test"])].copy(), wear, panel, require_time=False)
    STINT.mkdir(parents=True, exist_ok=True)
    laps.to_csv(STINT/"inputs.csv", index=False)
    return laps


def trace_path(lap, mode):
    return (RESULTS if mode == "forecast" else STINT)/f"{key(lap)}-{mode}.parquet"


def solve(lap, model, car, grid, start, history, seed, correction, *, preferred_offset=None):
    """Keep the guide, engine map and per-station electrical plan fixed for paired comparisons."""
    vehicle, tyres = parameters(car, lap, "forecast", start.tyres)
    pace, budget = history
    local = grid.assign(electric_budget_kj=budget)
    if start.fuel_kg <= lap.forecast_kg:
        raise ValueError("insufficient fuel for this flying lap")
    if seed is None:
        mass = mass_profile(local, vehicle, lap, pace, start.fuel_kg+lap.spent_kg)
    else:
        mass = seed.mass_kg.to_numpy()+start.fuel_kg-seed.fuel_kg.iloc[0]
    work = None
    if correction is not None or "motor_fraction" not in local:
        edges = t9_edges(model)
        gates = edges[[20, 40]]
    if isinstance(correction, tuple):
        correction, shape = correction
        pace = split_prior(pace, seed.ref_m.to_numpy(), edges, shape)
    if correction is not None:
        station = seed.ref_m.to_numpy()
        kg = np.interp(gates.mean(), station, mass)
        work = gate_target(station, seed.speed_ms.to_numpy(), gates, correction, kg)
        pace = carry_work(pace, station, edges, correction, kg)
    # At convergence the forces see the fuel actually required by the engine.
    # Start every iteration from the same lap boundary, including the tyre and battery states.
    conversion = shaft_mj_per_kg(vehicle)
    for iteration in range(1, 5):
        local["mass_kg"] = mass
        tr = solve_tyre_lap(local, vehicle, model.line, tyres, warm_start(seed) if seed is not None else None,
                            seed=seed, pace=pace, roll_model=Roll(), work_target=work,
                            initial_charge_mj=start.charge_mj, ice_budget_mj=lap.forecast_kg*conversion,
                            preferred_offset=preferred_offset,
                            prior_lap_s=lap.previous_s if pd.notna(lap.previous_s) else None)
        tr["net_kn"] = tr.front_kn+tr.rear_kn
        tr["fuel_kg"] = start.fuel_kg-np.r_[0., engine_work(tr, vehicle).cumsum()]/conversion
        fuel = tr.fuel_kg.to_numpy()
        if start.fuel_kg-fuel[-1] > lap.forecast_kg+1e-5:
            raise ValueError("engine overspent fuel allowance")
        updated = vehicle.rules["mass"]["minimum_kg"]+np.r_[.5*(fuel[1:]+fuel[:-1]), fuel[-1]]
        gap = np.max(abs(updated-mass))
        tr["mass_passes"] = iteration
        if gap <= .005:
            break
        seed, mass = tr, updated
    else:
        raise ValueError(f"mass and fuel disagree by {gap:g} kg")
    tr["mass_kg"] = mass
    tr["mass_residual_kg"] = gap
    if "motor_fraction" in local:
        tr["ref_m"] = projected_distance(model.reference, tr.x_m.to_numpy(), tr.y_m.to_numpy())
    else:
        tr["ref_m"] = prediction(tr, model.reference, gates)[2][0]
        tr["electric_budget_kj"] = funded_budget(budget, start.charge_mj)
    return tr


def batch(job):
    model, car, grid, records, histories, mode, corrections = job
    previous = None
    for record in records:
        lap = SimpleNamespace(**record)
        start = CarState.start(lap, previous, initial_kg=35., initial_mj=car.rules["power_unit"]["energy_store_mj"]/2)
        source = "forecast" if mode == "state" else "state"
        seed = None if mode == "train" else pd.read_parquet(trace_path(lap, source))
        tr = solve(lap, model, car, grid, start, histories[key(lap)], seed, corrections.get(key(lap)))
        previous = start.finish(tr)
        tr.to_parquet(trace_path(lap, mode), index=False)
        print("Solved", mode, key(lap), flush=True)


def run(model, car, laps, modes, workers):
    grid, idx = prepare_job(model, car)
    histories = forecast_inputs(model, grid, idx, laps)
    jobs = []
    for mode, corrections in modes.items():
        target = "train" if mode == "train" else "test"
        field = laps.loc[laps.split == target, KNOWN]
        for _, frame in field.groupby("driver_number"):
            records = frame.sort_values("lap_number").to_dict("records")
            keys = [key(row) for row in frame.itertuples()]
            if mode not in ("state", "train") and not all(k in corrections for k in keys):
                raise ValueError("missing action for lap")
            jobs.append((model, car, grid, records, {k: histories[k] for k in keys}, mode, corrections))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        work = {pool.submit(batch, job): job for job in sorted(jobs, key=lambda j: len(j[3]), reverse=True)}
        errors = []
        for future in as_completed(work):
            try:
                future.result()
            except (ValueError, RuntimeError) as exc:
                job = work[future]
                errors.append((job[5], job[3][0]["driver"]))
                print("Failed", errors[-1], exc, flush=True)
    if errors:
        raise RuntimeError(f"unresolved car histories: {errors}")



def action_features(model, grid, histories, laps):
    """Features from the pre-lap, traffic-blind profile only. No current pedal or gate measurement."""
    edges = t9_edges(model)
    points = np.linspace(edges[20], edges[40], 21)
    rows = []
    for lap in laps.itertuples():
        pace = histories[key(lap)][0]
        speed, throttle, brake = [np.interp(points, grid.ref_m, channel, period=model.reference.length)
                                  for channel in pace]
        rows.append((brake.mean(), throttle.mean(), speed[0]*3.6))
    return np.asarray(rows)


def brake_probability(features, train, labels):
    """Ridge logistic regression, with centring and scaling learned only from training laps."""
    x = np.asarray(features)
    mu, scale = x[train].mean(axis=0), x[train].std(axis=0)
    design = np.column_stack([np.ones(len(x)), (x-mu)/np.where(scale > 1e-8, scale, 1.)])
    xt, y = design[train], (np.asarray(labels)[train] == "brake").astype(float)
    if not 0 < y.sum() < len(y):
        raise ValueError("need brake and non-brake training laps")

    def objective(beta):
        z = xt@beta
        penalty = np.r_[0., beta[1:]]
        loss = (np.logaddexp(0., z)-z*y).sum() + penalty@penalty
        return loss, xt.T@(expit(z)-y)+2*penalty

    fit = minimize(objective, np.zeros(design.shape[1]), jac=True, method="BFGS")
    if not fit.success:
        raise ValueError(fit.message)
    return expit(design@fit.x)


def work_map(train):
    """Separate the cost of choosing a phase from the pooled correction. Skip full power for work."""
    eligible = train[train.phase.isin(["brake", "lift"])]
    means = eligible.groupby("phase").missing_kj.mean()
    if not all(k in means for k in ("brake", "lift")):
        raise ValueError("missing training regime")
    return {"brake": means["brake"], "lift": means["lift"], "pool": eligible.missing_kj.mean()}


def phase_profiles(model, train):
    """Estimate separate speed and pedal shapes at public stations using earlier lap IDs only."""
    if not train.split.eq("train").all():
        raise ValueError("expected only training laps")
    history, stations, answer, _, _, _ = prepare(Session(FP2), model)
    pairs = train.merge(answer[[*LAP_KEY, "i"]], on=LAP_KEY, how="left", validate="one_to_one")
    edges = t9_edges(model)
    inside = (stations >= edges[20]-10.) & (stations <= edges[-1]+10.)
    profiles = {}
    for phase in ("brake", "lift"):
        samples = history.controls[pairs.loc[pairs.phase == phase, "i"].to_numpy(), :, :][:, :, inside]
        if len(samples) < 2 or np.min(np.isfinite(samples).sum(axis=0)) < 2:
            raise ValueError("insufficient phase coverage")
        profiles[phase] = (stations[inside], np.nanmedian(samples, axis=0))
    return profiles


def split_prior(pace, station, edges, profile):
    """Use a single action's speed shape, preserving this driver's pace at gates 20 and 40."""
    x, shape = profile
    a, b = edges[[20, 40]]
    weights = np.interp(station, [a, b, edges[77], edges[-1]], [0., 1., 1., 0.])
    original = np.interp([a, b], station, pace[0]**2)
    template = np.interp([a, b], x, shape[0]**2)
    aligned = np.interp(station, x, shape[0]**2)+np.interp(station, [a, b], original-template)
    adjusted = pace.copy()
    adjusted[0] = np.sqrt((1-weights)*pace[0]**2+weights*aligned)
    for j in (1, 2):
        adjusted[j] = (1-weights)*pace[j]+weights*np.interp(station, x, shape[j])
    return adjusted


def interventions(model, car, laps):
    grid, idx = prepare_job(model, car)
    histories = forecast_inputs(model, grid, idx, laps)
    features = action_features(model, grid, histories, laps)
    early = laps.split.eq("train").to_numpy()
    prob = brake_probability(features, early, laps.phase)
    train = laps[early].copy()
    residuals = []
    for lap in train.itertuples():
        tr = pd.read_parquet(trace_path(lap, "train"))
        edges = t9_edges(model)[[20, 40]]
        _, v, _ = prediction(tr, model.reference, edges)
        residuals.append(lap.observed_early_kj-.0005*car.mass*(v[0]**2-v[1]**2))
    train["missing_kj"] = residuals
    fit = work_map(train)
    train[[*LAP_KEY, "phase", "missing_kj"]].to_csv(STINT/"training.csv", index=False)
    test = laps[~early][[*LAP_KEY, "driver", "phase"]].copy()
    test[["prior_brake", "prior_throttle", "prior_entry_kph"]] = features[~early]
    test["prob_brake"] = prob[~early]
    test["choice"] = np.where(test.prob_brake >= .5, "brake", "lift")
    test["pooled"] = fit["pool"]
    test["predicted"] = test.prob_brake*fit["brake"]+(1-test.prob_brake)*fit["lift"]
    test["switch"] = test.choice.map(fit)
    # This final comparator reveals the phase label only. Keep it out of the forecasting modes.
    test["revealed"] = test.phase.map(fit)
    test.to_csv(STINT/"actions.csv", index=False)
    print("Training work (kJ)", fit, flush=True)
    print(pd.crosstab(test.phase, test.choice), flush=True)
    actions = {name: {key(r): getattr(r, name) for r in test.itertuples()}
               for name in ("pooled", "predicted", "switch", "revealed")}
    profiles = phase_profiles(model, train)
    actions["separate"] = {key(r): (r.switch, profiles[r.choice]) for r in test.itertuples()}
    return actions



def lap_sections(tr, model, gates, obs):
    """Split time differences into distance at observed mean speed and remaining speed effects."""
    simulated = read_trace(tr, model.reference, gates)
    match = simulated.merge(obs, on="section", validate="one_to_one", suffixes=("", "_obs"))
    if len(match) != len(gates):
        raise ValueError("expected a complete section index, with unsupported measurements left blank")
    match["error_s"] = match.time_s-match.observed_s
    # Integrate speed over each interval, splitting partially covered segments in time.
    t = np.r_[0., tr.dt_s.to_numpy()[:-1].cumsum()]
    v = tr.speed_ms.to_numpy()
    arc = np.r_[0., np.cumsum(.5*(v[1:]+v[:-1])*np.diff(t))]
    # Locate the public start/finish crossing even if the closed path starts just beyond it.
    ref = tr.ref_m.to_numpy()
    offset = np.interp(0., ref, t) if ref[0] <= 0 else np.interp(model.reference.length, ref, t)-t[-1]
    clock = np.r_[0., match.time_s.cumsum()]+offset
    turns, local = np.divmod(clock, t[-1])
    i = np.clip(t.searchsorted(local, side="right")-1, 0, len(v)-2)
    end = arc[i]+.5*(v[i]+np.interp(local, t, v))*(local-t[i])+turns*arc[-1]
    match["distance_m"] = np.diff(end)
    match["length_error_m"] = match.distance_m-match.driven_m
    np.testing.assert_allclose(match.distance_m.sum(), arc[-1], atol=1e-5)
    supported = (match.driven_m > 0) & (match.observed_s > 0)
    match["length_s"] = (match.distance_m/match.driven_m.where(supported)-1)*match.observed_s
    match["speed_s"] = match.error_s-match.length_s
    for name in ("entry_kph", "min_kph", "exit_kph"):
        match[name+"_error"] = match[name]-match[name+"_obs"]
    return match


def audit_transition(lap, tr, previous, car):
    power = car.rules["power_unit"]
    start = CarState.start(lap, previous, initial_kg=35., initial_mj=power["energy_store_mj"]/2)
    for name, value in vars(start.tyres).items():
        np.testing.assert_allclose(tr[name].iloc[0], value, atol=1e-7)
    if (tr.charge_mj.max() > power["energy_store_mj"]+1e-6
            or tr.recovered_mj.sum() > power["harvest_per_lap_mj"]+1e-6
            or (tr.recovered_mj > tr.recoverable_mj+1e-7).any()
            or (tr.deployed_mj*1000 > tr.electric_budget_kj+1e-3).any()
            or tr.fuel_kg.iloc[0]-tr.fuel_kg.iloc[-1] > lap.forecast_kg+1e-5
            or tr.grip_residual.max() > .001):
        raise ValueError("battery, grip or fuel audit failed")
    np.testing.assert_allclose(-np.diff(tr.fuel_kg), engine_work(tr, car)/shaft_mj_per_kg(car), atol=1e-7)
    fuel = tr.fuel_kg.to_numpy()
    np.testing.assert_allclose(tr.mass_kg.iloc[:-1]-car.rules["mass"]["minimum_kg"],
                               .5*(fuel[1:]+fuel[:-1]), rtol=0, atol=.005)
    return start.finish(tr)


def score_trace(model, car, lap, tr, mode, obs, gates, bins):
    edges = t9_edges(model)
    centres = .5*(edges[1:]+edges[:-1])
    at = np.r_[edges[[20, 40, 60]], centres[76]]
    _, speed, _ = prediction(tr, model.reference, at)
    _, profile, _ = prediction(tr, model.reference, centres)
    np.testing.assert_allclose(3.6*profile[76], 3.6*speed[-1])
    base = dict(mode=mode, driver=lap.driver, driver_number=lap.driver_number, lap_number=lap.lap_number,
                phase=lap.phase, compound=lap.compound, stint_number=lap.stint_number)
    sections = lap_sections(tr, model, gates, obs).assign(**base)
    t9 = sections.loc[sections.section == "T9", "error_s"].item()
    detail = dict(**base, lap_error_s=tr.dt_s.sum()-lap.lap_time, t9_error_s=t9, fuel_start_kg=tr.fuel_kg.iloc[0],
                  fuel_end_kg=tr.fuel_kg.iloc[-1], soc_start_mj=tr.charge_mj.iloc[0], soc_end_mj=tr.charge_mj.iloc[-1],
                  **wheel_balance(tr, edges, lap.intervals))
    for label, v in zip([20, 40, 60, 77], speed, strict=True):
        detail[f"error_{label}_kph"] = 3.6*v-getattr(lap, f"observed_{label}_kph")
    for name, loss in zip(["early", "middle", "late"], kinetic_loss(speed, car.mass), strict=True):
        detail[f"loss_error_{name}_kj"] = loss-getattr(lap, f"observed_{name}_kj")
    actual = bins.sort_values("bin").observed_kph.to_numpy()
    np.testing.assert_allclose(actual[76], lap.observed_77_kph)
    curve = pd.DataFrame(dict(**base, bin=np.arange(1, 101), ref_m=centres, error_kph=3.6*profile-actual))
    return detail, curve, sections


def performance(laps):
    rows = []
    for mode, group in laps.groupby("mode", sort=False):
        for name, frame in [("all", group), *group.groupby("phase"), *group.groupby("compound"),
                            ("carried", group[group.carried]), ("consecutive", group[group.consecutive]),
                            ("new_driver", group[group.new_driver]), ("new_stint", group[group.new_stint])]:
            out = dict(mode=mode, group=name, laps=len(frame))
            for label in ("lap_error_s", "t9_error_s", "error_20_kph", "error_40_kph", "error_60_kph", "error_77_kph"):
                out[label.replace("error", "mae")] = frame[label].abs().mean()
                out[label.replace("error", "bias")] = frame[label].mean()
            for metric in ("loss_error_early_kj", "loss_error_middle_kj", "loss_error_late_kj", "early_drive_kj",
                           "early_retard_kj", "early_deployed_kj", "after_deployed_kj"):
                out[metric] = frame[metric].mean()
            rows.append(out)
    return pd.DataFrame(rows)


def by_section(sections):
    groups = sections.groupby(["mode", "section"])
    scores = groups.agg(laps=("error_s", "count"), bias_s=("error_s", "mean"),
                        mae_s=("error_s", lambda x: x.abs().mean()), distance_laps=("length_s", "count"),
                        length_error_m=("length_error_m", "mean"), length_s=("length_s", "mean"),
                        speed_s=("speed_s", "mean"),
                        entry_bias_kph=("entry_kph_error", "mean"), min_bias_kph=("min_kph_error", "mean"),
                        exit_bias_kph=("exit_kph_error", "mean"))
    scores["contribution_s"] = groups.error_s.sum()/groups.size()
    scores["length_contribution_s"] = groups.length_s.sum()/groups.size()
    scores["speed_contribution_s"] = groups.speed_s.sum()/groups.size()
    return scores.reset_index().sort_values(["mode", "mae_s"], ascending=[True, False])



def race_scores():
    """Keep the existing Sunday calibrated race backtest separate from the new FP2 trajectories."""
    sections = pd.read_csv(BACKTEST_DIR/"section_predictions.csv")
    lap = pd.read_csv(BACKTEST_DIR/"lap_predictions.csv")
    full = lap.assign(section="Full lap", observed_s=lap.lap_time)
    race = pd.concat([full, sections], ignore_index=True)
    race["error_s"] = race.calibrated-race.observed_s
    race["period"] = pd.cut(race.lap_number, [0, 22, 44, 66], labels=["1-22", "23-44", "45-66"])
    frames = [race, race.assign(period="all")]
    for frame in list(frames):
        frames.append(frame.assign(split="both"))
    rows = pd.concat(frames, ignore_index=True).dropna(subset=["error_s"])
    return rows.groupby(["split", "period", "section"], observed=True).agg(
        laps=("error_s", "size"), drivers=("driver_number", "nunique"),
        bias_s=("error_s", "mean"), mae_s=("error_s", lambda v: v.abs().mean())).reset_index()


def compare(laps, pairs, metrics=("lap_error_s", "t9_error_s", "error_77_kph")):
    """Bootstrap matched absolute error changes, resampling whole drivers together."""
    out = []
    for metric in metrics:
        table = laps.pivot(index=LAP_KEY, columns="mode", values=metric).abs()
        for base, candidate in pairs:
            delta = table[candidate]-table[base]
            stats = delta.groupby(level=0).agg(["sum", "count"])
            idx = np.random.default_rng(0).integers(len(stats), size=(10000, len(stats)))
            boot = stats["sum"].to_numpy()[idx].sum(axis=1)/stats["count"].to_numpy()[idx].sum(axis=1)
            low, high = np.quantile(boot, [.025, .975])
            out.append(dict(metric=metric, baseline=base, candidate=candidate, laps=len(delta),
                            better=int((delta < 0).sum()), delta_mae=delta.mean(), low=low, high=high))
    return pd.DataFrame(out)


def score(model, car, laps, modes=("forecast", "state", "pooled", "predicted", "switch", "separate", "revealed")):
    test = laps[laps.split == "test"]
    training = laps[laps.split == "train"]
    drivers = set(training.driver_number)
    stints = set(zip(training.driver_number, training.stint_number, strict=True))
    ref = replace(model, line=model.reference,
                  corner_s={k: v*model.reference.length for k, v in model.corner_fraction.items()})
    gates = section_gates(ref)
    obs = pd.read_csv(FOLDER/"sections.csv").groupby(LAP_KEY)
    bins = pd.read_csv(FOLDER/"t9/per-lap-bins.csv").groupby(LAP_KEY)
    details, profiles, sections = [], [], []
    for mode in modes:
        for _, runs in test.groupby("driver_number"):
            previous = last = None
            for lap in runs.sort_values("lap_number").itertuples():
                pair = (lap.driver_number, lap.lap_number)
                tr = pd.read_parquet(trace_path(lap, mode))
                if mode != "forecast":
                    previous = audit_transition(lap, tr, previous, car)
                detail, curve, sec = score_trace(model, car, lap, tr, mode, obs.get_group(pair),
                                                 gates, bins.get_group(pair))
                detail["carried"] = last is not None and lap.stint_number == last.stint_number
                detail["consecutive"] = detail["carried"] and lap.lap_number == last.lap_number+1
                detail["new_driver"] = lap.driver_number not in drivers
                detail["new_stint"] = (lap.driver_number, lap.stint_number) not in stints
                detail["unobserved_error_s"] = detail["lap_error_s"]-sec.error_s.sum()
                if sec.error_s.notna().all() and abs(detail["unobserved_error_s"]) > 1e-5:
                    raise ValueError("section clocks do not add up")
                last = lap
                details.append(detail)
                profiles.append(curve)
                sections.append(sec)
    detail = pd.DataFrame(details)
    if detail.duplicated([*LAP_KEY, "mode"]).any() or len(detail) != len(test)*len(modes):
        raise ValueError("incomplete paired sample")
    profile = pd.concat(profiles, ignore_index=True)
    curves = pd.concat([profile, profile.assign(phase="all")]).groupby(["mode", "phase", "bin"]).agg(
        ref_m=("ref_m", "mean"), bias_kph=("error_kph", "mean"), mae_kph=("error_kph", lambda x: x.abs().mean()))
    result = performance(detail)
    section = pd.concat(sections, ignore_index=True)
    paired = [(a, b) for a, b in (("forecast", "state"), ("forecast", "predicted"), ("state", "predicted"),
                                  ("pooled", "predicted"), ("predicted", "revealed"), ("predicted", "switch"),
                                  ("switch", "separate"), ("forecast", "separate")) if a in modes and b in modes]
    files = dict(laps=detail, scores=result, sections=by_section(section), profile=curves.reset_index(),
                 comparisons=compare(detail, paired), race=race_scores())
    section.to_csv(STINT/"per-lap-sections.csv", index=False)
    for name, table in files.items():
        table.to_csv(STINT/(name+".csv"), index=False, float_format="%.8f")
    print(result[result.group == "all"][["mode", "laps", "lap_mae_s", "lap_bias_s", "t9_mae_s", "mae_77_kph",
                                          "bias_77_kph"]].round(5).to_string(index=False))
    return files


def plot(files):
    import matplotlib.pyplot as plt

    navy, teal, amber = "#172e45", "#04776e", "#b64615"
    fig = plt.figure(figsize=(12, 7.3))
    grid = fig.add_gridspec(2, 2, left=.075, right=.965, bottom=.13, top=.79, wspace=.55, hspace=.48,
                            width_ratios=[1.18, 1])
    fig.text(.075, .935, "Barcelona  |  Where the simulation gains and loses time",
             weight="bold", fontsize=18, color=navy)
    fig.text(.075, .884, "55 FP2 laps   /   Signed error = simulation minus telemetry   /   "
             "Shading marks the early pedal window", color=navy, size=11)
    series = files["profile"]
    axes = []
    for i, (phase, label) in enumerate([("brake", "Braking  ·  38 laps"), ("lift", "Lifting  ·  17 laps")]):
        ax = fig.add_subplot(grid[i, 0])
        axes.append(ax)
        ax.axvspan(20.5, 40.5, color="#e8eff3")
        ax.axhline(0, color="#879aab", lw=1.)
        ax.axvline(77, ymin=.38 if not i else 0., color=navy, ls=":", lw=1.)
        for mode, colour, style, name in [("forecast", navy, "--", "Original forward model"),
                                           ("predicted", teal, "-", "With state and action forecast")]:
            sub = series[(series.phase == phase) & (series["mode"] == mode)]
            ax.plot(sub.bin, sub.bias_kph, color=colour, ls=style, lw=2., label=name)
            ax.scatter(77, sub.loc[sub.bin == 77, "bias_kph"], color=colour, s=23, zorder=3)
        ax.set(title=label, ylabel="Speed error (km/h)", xlim=(1, 100), ylim=(-11, 9))
        ax.set_xticks([1, 20, 40, 60, 77, 100])
        ax.set_yticks([-10, -5, 0, 5])
        ax.grid(axis="y", color="#d9e3e9", lw=.7)
        if i:
            ax.set_xlabel("Turn 9 section")
        else:
            ax.legend(loc="lower right", frameon=False, fontsize=9)
    ax = fig.add_subplot(grid[:, 1])
    axes.append(ax)
    section = files["sections"]
    sub = section[section["mode"] == "forecast"].sort_values("bias_s")
    ax.barh(sub.section, sub.bias_s, color=[amber if e < 0 else teal for e in sub.bias_s], height=.62)
    ax.set(xlim=(-.63, .79), xlabel="Time error (s)    ·    Fast  ←   0   →  Slow",
           title="Original forward model  ·  mean by section")
    ax.axvline(0, color=navy, lw=1)
    ax.grid(axis="x", color="#d9e3e9", lw=.7)
    for i, error in enumerate(sub.bias_s):
        ax.text(error+np.sign(error)*.02, i, f"{error:+.3f}", ha="left" if error > 0 else "right",
                va="center", fontsize=9, color=navy)
    for ax in axes:
        ax.title.set(color=navy, weight="bold", size=11)
        ax.set_axisbelow(True)
        ax.spines[["top", "right", "bottom", "left"]].set_visible(False)
        ax.tick_params(length=0, pad=5, labelcolor=navy)
    fig.text(.075, .025, "Groups use recorded pedals for scoring only. Each full-lap section has 51–55 supported "
             "timing measurements.", fontsize=9.5, color=navy)
    fig.savefig(STINT/"errors.png", dpi=150)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--score-only", action="store_true")
    parser.add_argument("--plot", action="store_true", help="plot signed T9 and full-lap section errors")
    args = parser.parse_args()
    model, car = fit_car(0)
    laps = read_laps(model, car)
    if not args.score_only:
        run(model, car, laps, {"train": {}, "state": {}}, args.workers)
    modes = interventions(model, car, laps)
    if not args.score_only:
        run(model, car, laps, modes, args.workers)
    files = score(model, car, laps)
    if args.plot:
        plot(files)


if __name__ == "__main__":
    main()
