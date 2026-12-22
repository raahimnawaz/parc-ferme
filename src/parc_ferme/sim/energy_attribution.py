"""Fit optimal energy policies to powered windows and decompose matched Barcelona straight times."""

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from ..core.car import G
from ..core.ers import deploy_fraction_array
from ..debrief.build import to_json
from ..debrief.profiles import STRAIGHTS, matched_pairs, timing_panel
from ..models.energy import held_out
from ..models.energy_fit import features
from . import ggv
from .barcelona_energy import CAPS, DRAGS

MIN_TRAIN_LAPS = 5


def exit_speeds(rows, trace, setup, drag, *, ice_offset_kw=0., aero_factor=1., session=None):
    """Forward from measured entry, position and duration. No exit speed/location used as input. session must be the
    LapSession the trace was solved with, if any: it sets the power curve and the losses. aero_factor scales the air
    load: drag, and with a session downforce too."""
    calibration, line, _ = setup
    car = calibration.car("", calibration.reference_age, 0.)
    path = calibration.path
    gate_d = np.r_[0., np.cumsum(path.section_lengths_m)]
    gate_s = np.r_[0., path.section_ends_m]
    position = np.interp(rows.line_m, gate_s, gate_d)
    speed = rows.entry_kph.to_numpy()/3.6
    mass = rows.mass_kg.to_numpy()
    dt = (rows.end_s-rows.start_s).to_numpy()/16
    knots = np.r_[trace.distance_m.to_numpy(), gate_d[-1]]
    z = np.interp(np.interp(knots, gate_d, gate_s), line.lap_distance(line.s), line.z, period=line.length)
    grade = np.diff(z)/np.diff(knots)
    power = trace.electric_kw.to_numpy()
    zone_limit = trace.zone_limit_kw.to_numpy()*1000
    overtake = session is not None and session.qualifying
    areas = np.where(trace.straight_mode, drag, car.cda_corner if session is None else drag + session.wing_gap_m2)
    if session is not None:
        loss, geometry, curvature = session.losses, ggv.TwoTrack(), trace.curvature.to_numpy()
        _, downforce_areas = car.aero(trace.straight_mode.to_numpy())
    for _ in range(16):
        ix = np.searchsorted(knots, (position+.5*dt*speed) % gate_d[-1], side="right")-1
        dc = np.minimum(power[ix]*1000, np.minimum(zone_limit[ix], car.mguk_w*deploy_fraction_array(speed, overtake)))
        air = .5*car.rho*aero_factor*speed**2
        if session is None:
            motor = car.driveline_eff*np.maximum(dc, 0.) + np.minimum(dc, 0.)/car.regen_eff
            wheel_power = car.driveline_eff*(car.ice_w + 1000*ice_offset_kw) + motor
            acc = (wheel_power/speed - .5*car.rho*areas[ix]*aero_factor*speed**2)/mass
            acc -= G*(car.crr+grade[ix])
        else:
            shaft = car.ice_w + 1000*ice_offset_kw + loss.motor*np.maximum(dc, 0.) + np.minimum(dc, 0.)/loss.motor
            drive = loss.gearbox*shaft/speed   # at full throttle the engine always outweighs the recovery
            resistance = loss.force(mass*G, air*downforce_areas[ix], mass*curvature[ix]*speed**2, drive, geometry)
            acc = (drive - resistance - air*areas[ix] - mass*G*grade[ix])/(mass*loss.inertia)
        position += dt*(speed+.5*dt*acc)
        speed += dt*acc
    return speed*3.6


def lap_losses(rows, prediction):
    """Mean absolute exit-speed error per lap, one vote per lap in the inverse fit."""
    group = rows.groupby(["driver", "lap"], sort=True)
    index = group.size().index
    err = np.abs(prediction - rows.exit_kph.to_numpy()[:, None, None])
    values = np.stack([err[ix].mean(axis=0) for ix in group.indices.values()])
    return index.to_frame(index=False), values


def fit(laps, loss):
    """One effective area per car and a discrete energy shadow price (throughput cap) per training lap."""
    training = ~held_out(laps.lap.to_numpy())
    common = loss[training].min(axis=2).mean(axis=0).argmin()
    shared_drag, fixed_cap = np.unravel_index(loss[training].mean(axis=0).argmin(), loss.shape[1:])
    # Choose the common throughput of the drag-only alternative on its own training objective.
    by_driver = laps[training].groupby("driver").groups
    common_cap = np.mean([loss[ix].mean(axis=0).min(axis=0) for ix in by_driver.values()], axis=0).argmin()
    fitted, indices = [], []
    for code, group in laps.groupby("driver"):
        train = group.index[training[group.index]]
        if len(train) < MIN_TRAIN_LAPS:
            continue
        costs = loss[train].min(axis=2).mean(axis=0)
        drag = costs.argmin()
        # Freeze a driver's usual budget for future laps using training losses only.
        typical = loss[train, drag, :].mean(axis=0).argmin()
        shared_typical = loss[train, common, :].mean(axis=0).argmin()
        drag_only = loss[train, :, common_cap].mean(axis=0).argmin()
        for i in group.index:
            cap = loss[i, drag].argmin() if training[i] else typical
            shared_cap = loss[i, common].argmin() if training[i] else shared_typical
            indices.append(dict(driver=code, lap=int(laps.lap[i]), drag=drag, cap=cap,
                                shared_cap=shared_cap, typical=typical, shared_typical=shared_typical,
                                drag_only=drag_only, held_out=not training[i]))
        fitted.append(dict(driver=code, train_laps=len(train), held_laps=len(group)-len(train), cda_m2=DRAGS[drag],
                           usual_cap_mj=CAPS[typical], drag_grid_edge=bool(drag in (0, len(DRAGS)-1))))
    return pd.DataFrame(fitted), pd.DataFrame(indices), common, (shared_drag, fixed_cap, common_cap)


def validation(rows, predictions, indices, common, baselines):
    shared_drag, fixed_cap, common_cap = baselines
    selected = rows.reset_index(names="row").merge(indices[indices.held_out], on=["driver", "lap"])
    pred = predictions[selected.row]
    ix = np.arange(len(selected))
    actual = selected.exit_kph.to_numpy()
    scores = {}
    for label, values in (("shared", pred[:, shared_drag, fixed_cap]),
                          ("drag_only", pred[ix, selected.drag_only, common_cap]),
                          ("deployment_only", pred[ix, common, selected.shared_cap]),
                          ("joint", pred[ix, selected.drag, selected.cap])):
        selected[label+"_error_kph"] = values - actual
        scores[label] = float(np.mean(abs(values-actual)))
    for (driver, zone), held in selected.groupby(["driver", "zone"]):
        train = rows[rows.driver.eq(driver) & rows.zone.eq(zone) & ~held_out(rows.lap)]
        if train.empty:
            continue
        length = train.track_m.iloc[0]
        tree = cKDTree(features(train.line_m, train.entry_kph, length))
        dist, ix = tree.query(features(held.line_m, held.entry_kph, length), k=list(range(1, min(20, len(train))+1)))
        weight = 1/(.25 + dist**2)
        rate = (train.exit_kph-train.entry_kph)/(train.end_s-train.start_s)
        gain = (rate.to_numpy()[ix]*weight).sum(axis=1)/weight.sum(axis=1)
        error = held.entry_kph + (held.end_s-held.start_s)*gain - held.exit_kph
        selected.loc[held.index, "local_speed_error_kph"] = error
    scores["local_speed"] = float(selected.local_speed_error_kph.abs().mean())
    return selected, scores


def components(times, da, pa, db, pb):
    """Split the drag × policy interaction equally. Always sums to the simulated time difference."""
    aa, ab = times[da, pa], times[da, pb]
    ba, bb = times[db, pa], times[db, pb]
    return .5*((aa-ba)+(ab-bb)), .5*((aa-ab)+(ba-bb))


def car_budgets(session, source, indices, times, roster, common):
    wide = timing_panel(source)
    wide["team"] = wide.driver_number.map(session.teams)
    # Maintain the original profile's strict same-lap, compound, age and traffic matches.
    pairs = matched_pairs(wide)
    pairs = pairs[pairs.matched & pairs.team.ne(pairs.team_other)].copy()
    pairs["observed_s"] = pairs[STRAIGHTS].sum(axis=1)
    keys = ["driver", "lap_number"]
    params = indices.rename(columns={"lap": "lap_number"})[keys+["drag", "cap", "shared_cap"]]
    pairs = pairs.merge(params, on=keys, validate="many_to_one")
    other = params.rename(columns={k: k+"_other" for k in ("driver", "drag", "cap", "shared_cap")})
    pairs = pairs.merge(other, on=["driver_other", "lap_number"], validate="many_to_one")
    pairs["drag_s"], pairs["deployment_s"] = components(times, pairs.drag, pairs.cap, pairs.drag_other, pairs.cap_other)
    pairs["residual_s"] = pairs.observed_s - pairs.drag_s - pairs.deployment_s
    pairs["shared_drag_deployment_s"] = times[common, pairs.shared_cap] - times[common, pairs.shared_cap_other]
    columns = ["observed_s", "drag_s", "deployment_s", "residual_s", "shared_drag_deployment_s"]
    per_lap = pairs.groupby(keys)[columns].mean().reset_index()
    results = []
    for label, sample in (("all", per_lap), ("held", per_lap[held_out(per_lap.lap_number)])):
        means = sample.groupby("driver")[columns].mean()
        means["matched_laps"] = sample.groupby("driver").size()
        part = roster.merge(means, on="driver", how="left")
        part["matched_laps"] = part.matched_laps.fillna(0).astype(int)
        results.append(part.assign(sample=label))
    return pd.concat(results, ignore_index=True), per_lap


def synthetic_audit(rows, traces, grid_predictions, setup):
    """Blind, off-grid drag recovery. Compare optimal laps with feasible speed-restricted policies."""
    rng = np.random.default_rng(70411)
    audit = traces[traces.study.str.startswith("audit")]
    records = []
    for (label, drag, cap), trace in audit.groupby(["study", "cda_m2", "harvest_cap_mj"]):
        for trial in range(20):
            # A second audit hides engine output and the effective air load from the inverse model.
            altered = trial >= 10
            ice_kw = rng.uniform(-35, 35) if altered else 0.
            air = rng.uniform(.85, 1.15) if altered else 1.
            generated = exit_speeds(rows, trace, setup, drag, ice_offset_kw=ice_kw, aero_factor=air)
            # Whole laps sampled together. Add a per-lap speed offset and independent feed rounding.
            choices = rng.choice(rows.lap.unique(), min(18, rows.lap.nunique()), replace=False)
            use = rows.lap.isin(choices).to_numpy()
            data = rows[use].copy()
            bias = dict(zip(choices, rng.normal(0., .6, len(choices)), strict=True))
            observed = np.rint(generated[use] + data.lap.map(bias) + rng.normal(0., .6, len(data)))
            data["exit_kph"] = observed
            _, loss = lap_losses(data, grid_predictions[use])
            chosen = DRAGS[loss.min(axis=2).mean(axis=0).argmin()]
            records.append(dict(policy=label, truth_m2=drag, cap_mj=cap, trial=trial, fitted_m2=chosen,
                                error_m2=chosen-drag, hidden_engine_air=altered, ice_offset_kw=ice_kw, aero_factor=air))
    return pd.DataFrame(records)


def fit_mesh(session, setup, source, traces, rows):
    prediction = np.full((len(rows), len(DRAGS), len(CAPS)), np.nan)
    times = np.full((len(DRAGS), len(CAPS)), np.nan)
    for (drag, cap), trace in traces.groupby(["cda_m2", "harvest_cap_mj"]):
        i, j = np.searchsorted(DRAGS, drag), np.searchsorted(CAPS, cap)
        prediction[:, i, j] = exit_speeds(rows, trace, setup, drag)
        times[i, j] = trace.loc[trace.section.isin(STRAIGHTS), "dt_s"].sum()
    if not np.isfinite(prediction).all():
        raise ValueError("incomplete optimal policy grid")
    laps, loss = lap_losses(rows, prediction)
    fitted, indices, common, baselines = fit(laps, loss)
    held, scores = validation(rows, prediction, indices, common, baselines)
    roster = session.drivers[["name_acronym", "team_name"]].set_axis(["driver", "team"], axis=1)
    budgets, lap_budget = car_budgets(session, source, indices, times, roster, common)
    budgets = budgets.merge(fitted, on="driver", how="left")
    return budgets, lap_budget, held, scores, indices, prediction, common, baselines


def timing_score(lap_budget):
    h = lap_budget[held_out(lap_budget.lap_number)]
    return dict(matches=len(h), zero_delta_mae_s=h.observed_s.abs().mean(),
                joint_mae_s=h.residual_s.abs().mean(),
                improvement_squared=1-h.residual_s.pow(2).sum()/h.observed_s.pow(2).sum())


def analyse(session, setup, source, out, scenarios, traces, rows):
    rows = rows.reset_index(drop=True)
    main = fit_mesh(session, setup, source, traces[traces.study.eq("grid")], rows)
    budgets, lap_budget, held, scores, indices, prediction, common, baselines = main
    fine = fit_mesh(session, setup, source, traces[traces.study.eq("fine mesh")], rows)
    measures = ["drag_s", "deployment_s", "residual_s", "cda_m2"]
    secondary = fine[0][["driver", "sample", *measures]].rename(columns={k: "fine_"+k for k in measures})
    budgets = budgets.merge(secondary, on=["driver", "sample"], validate="one_to_one")
    policy = scenarios[scenarios.study.eq("grid")][["cda_m2", "harvest_cap_mj", "price_s_per_mj"]]
    indices = indices.assign(cda_m2=DRAGS[indices.drag], harvest_cap_mj=CAPS[indices.cap]).merge(
        policy, on=["cda_m2", "harvest_cap_mj"], validate="many_to_one")
    audit = synthetic_audit(rows[rows.driver.eq("HAM")], traces, prediction[rows.driver.eq("HAM")], setup)
    untouched = held[held.split.ne("train")]
    audit_summary = audit.groupby(["policy", "hidden_engine_air"]).error_m2.agg(median_abs=lambda a: a.abs().median(),
                                                          max_abs=lambda a: a.abs().max()).reset_index()
    for frame, name in ((budgets, "driver_attribution"), (indices, "lap_policy_indices"),
                        (held, "heldout_windows"), (audit, "recovery_audit"), (lap_budget, "matched_laps")):
        frame.to_csv(out/(name+".csv"), index=False)
    report = dict(held_times=timing_score(lap_budget), fine_held_times=timing_score(fine[1]), fine_validation=fine[3],
                  local_speed_windows=int(held.local_speed_error_kph.count()),
                  scenarios=scenarios.to_dict("records"), drivers=budgets.to_dict("records"),
                  validation=scores, held_windows=len(held), held_laps=held.groupby(["driver", "lap"]).ngroups,
                  train_windows=int((~held_out(rows.lap)).sum()), shared_drag_m2=DRAGS[baselines[0]],
                  deployment_only_drag_m2=DRAGS[common],
                  shared_cap_mj=CAPS[baselines[1]], drag_only_cap_mj=CAPS[baselines[2]],
                  recovery=audit_summary.to_dict("records"),
                  unseen_geometry_windows=len(untouched),
                  unseen_geometry_mae=untouched.filter(like="_error_kph").abs().mean().to_dict())
    (out/"summary.json").write_text(to_json(report))
    return report
