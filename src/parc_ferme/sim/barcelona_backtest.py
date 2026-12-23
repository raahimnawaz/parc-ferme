"""Grouped Barcelona lap-model comparison on pit-confirmed tyre sets."""

from dataclasses import replace
from importlib.resources import files

import numpy as np
import pandas as pd

from ..bench import ggv
from ..core.car import Car
from ..core.track import Registration
from ..laps import OUTLIER_FACTOR, reconcile_stints, thirds
from ..models import brakes, corner_phases, grip
from ..models.state import MAX_GAP_S
from ..telemetry import placed_samples
from . import barcelona_pace, race_conditions
from .barcelona import CONDITIONED, RACE, VARIANTS, BarcelonaCalibration, fuel, save_setup
from .barcelona_conditions import factor_summary, fit_race_model, single_factor_runs
from .barcelona_fit import fit_path
from .barcelona_sections import (
    LAP,
    SET,
    brake_work,
    final_section_errors,
    gate_times,
    section_gates,
    section_observations,
    segment_sums,
)
from .lapsim import BrakingModel, simulate, straight_zones
from .model import circuit_model
from .stint import confirmed_laps, tyre_transitions

TYRE_CORNERS = (5, 10, 12)
# Lap clocks scored beside the variants: stint pace on the corrected replay, and the frozen 9bc83a4 release.
ARCHIVED = ["published_physics", "published_pace"]
CLOCKS = ("pace", *ARCHIVED)


def split_laps(session):
    stints, _ = reconcile_stints(session.stints, session.pit, session.laps)
    sets = tyre_transitions(stints, session.pit)
    rows = confirmed_laps(session.laps, sets, session.pit, session.race_control)
    rows = rows[(rows.lap_number > 1) & ~rows.pit_in & ~rows.pit_out].dropna(
        subset=["lap_time", "tyre_age", "compound"]).copy()
    rows["driver"] = rows.driver_number.map(session.acronyms)
    rows["team"] = rows.driver_number.map(session.teams)
    drivers = np.sort(rows.driver.unique())
    unseen = np.random.default_rng(7407).choice(drivers, 6, replace=False)
    groups = rows.groupby("driver").stint_number
    last = rows.stint_number.eq(groups.transform("max")) & groups.transform("nunique").ge(2)
    rows["split"] = np.select([rows.driver.isin(unseen), last], ["driver", "stint"], default="train")
    # Assign whole drivers and sets before applying race-control exclusions.
    rows = rows.loc[~rows.neutralised].copy()
    training = rows[rows.split.eq("train")]
    typical = training.groupby("driver").lap_time.median()
    threshold = rows.driver.map(typical).fillna(training.lap_time.median()) * OUTLIER_FACTOR
    rows["green"] = rows.lap_time.lt(threshold)
    return rows[rows.green].reset_index(drop=True)


def naive_clock(laps):
    """Each lap at the mean of the driver's earlier green laps on its set, a set's first lap at the previous set's
    mean: the baseline a lap clock has to beat. A driver's first green lap gets none."""
    ordered = laps.sort_values(LAP)
    by_set = ordered.groupby(SET).lap_time
    count = by_set.cumcount()
    clock = (by_set.cumsum() - ordered.lap_time) / count.where(count > 0)
    previous = by_set.mean().groupby(level=0).shift()
    first = previous.reindex(pd.MultiIndex.from_frame(ordered[SET])).to_numpy()
    return clock.where(count > 0, pd.Series(first, index=ordered.index))


def gates_and_markers(model):
    ref = model.reference
    markers = pd.Series({n: (fc * ref.length + ref.start_s) % ref.length
                         for n, fc in model.corner_fraction.items()}).sort_values()
    entry, exit_m = corner_phases.corner_gates(markers, ref.length)
    return markers, pd.DataFrame({"entry": entry, "exit": exit_m}, index=markers.index)


def project_distances(ref, line, s):
    """Map physical gates on the measured reference to timing-line distance on the simulated racing line."""
    x, y = (np.interp(s, ref.s, a, period=ref.length) for a in (ref.x, ref.y))
    along, _ = Registration.identity().project(line, x, y)
    return line.lap_distance(along)


def observations(session, model, laps, car):
    ref, line = model.reference, model.line
    markers, gates = gates_and_markers(model)
    samples = placed_samples(session.car_data, session.location, laps, ref, max_location_gap_s=MAX_GAP_S)
    zones = straight_zones(ref, markers.to_dict(), session.meta["circuit_key"])
    phases, windows = [], []
    for (d, n), trace in samples.groupby(LAP, sort=False):
        meta = {"driver_number": d, "lap_number": n}
        for corner in (*TYRE_CORNERS, 6):
            gate = gates.loc[corner]
            phase = corner_phases.phase_window(trace, markers[corner], ref.length, gate.entry, gate.exit)
            if "corner_time_s" in phase:
                phases.append({**meta, "corner": corner, "time_s": phase["corner_time_s"],
                               "entry_to_apex_s": phase.get("entry_to_apex_s", np.nan),
                               "apex_to_exit_s": phase.get("apex_to_exit_s", np.nan)})
        work = brakes.windows(trace, ref, markers, replace(car, fuel_kg=fuel(n)), zones)
        if work.empty:
            continue
        usable = work[brakes.usable_windows(work, ["corner"]) & work.corner.isin(brakes.BRAKE_CORNERS)]
        for w in usable.itertuples():
            s = np.interp([w.brake_start_s, w.brake_end_s], trace.t, trace.s)
            if 0 < (s[1]-s[0]) % ref.length < 400:
                windows.append({**meta, "corner": int(w.corner), "start_s": s[0], "end_s": s[1],
                                "low_mj": w.brake_work_low_mj, "high_mj": w.brake_work_high_mj})
    windows = pd.DataFrame(windows)
    for which in ("start", "end"):
        windows[which] = project_distances(ref, line, windows[f"{which}_s"])
    phases = pd.DataFrame(phases)
    for which, offset in (("start", -gates.entry), ("end", gates.exit)):
        projected = project_distances(ref, line, (markers + offset).to_numpy())
        phases[which] = phases.corner.map(dict(zip(markers.index, projected, strict=True)))
    return phases, windows


def entry_to_minimum(model, trace, start, end):
    """Time to a unique interior minimum on the model trace between the two Turn 10 gates."""
    length = model.line.length
    offset = (trace.distance.to_numpy() - start) % length
    width = (end - start) % length
    points = np.flatnonzero((offset > 0) & (offset < width))
    points = points[np.argsort(offset[points])]
    if len(points) == 0:
        return np.nan
    v = trace.v_kph.to_numpy()
    minimum = v[points].min()
    gate_speeds = np.interp([start, end], trace.distance, v, period=length)
    bottom = np.flatnonzero(v[points] == minimum)
    if minimum >= gate_speeds.min() or np.any(np.diff(bottom) != 1):
        return np.nan
    ends = trace.distance.to_numpy()[points[bottom[[0, -1]]]]
    return float(segment_sums(trace, length, trace.t_step, start, ends).mean())


def interval_error(prediction, low, high):
    return np.maximum(0., np.maximum(low - prediction, prediction - high))


def fit_braking(model, car, windows, train):
    # Approximate the training field with one race fuel mass per third of the fuel distribution.
    # Both test arms subsequently simulate every exact declared fuel load and team.
    rows = windows.merge(train[[*LAP, "stint_number"]], on=LAP, validate="many_to_one")
    rows["mass_bin"] = pd.qcut(fuel(rows.lap_number), 3, labels=False)
    losses = {}
    for use in np.linspace(.55, 1., 10):
        pred = pd.Series(index=rows.index, dtype=float)
        for _, g in rows.groupby("mass_bin"):
            setup = replace(car, fuel_kg=float(fuel(g.lap_number).median()))
            trace = simulate(model.line, setup, model.zones, braking_model=BrakingModel(use, dc_cap=True)).trace
            pred.loc[g.index] = brake_work(model, trace, g)
        err = interval_error(pred, rows.low_mj, rows.high_mj)
        losses[float(use)] = err.groupby([rows[k] for k in [*SET, "corner"]]).mean().groupby("corner").mean().mean()
    return min(losses, key=losses.get), losses


def fit_wear(model, car, braking_model, phases, train):
    """Infer a common log-grip loss from observed within-set traversal times and QSS sensitivities."""
    rows = phases[phases.corner.isin(TYRE_CORNERS)].merge(train[[*LAP, "stint_number", "tyre_age"]], on=LAP)
    gates = rows.drop_duplicates("corner").set_index("corner")
    median_fuel = float(fuel(train.lap_number).median())
    car = replace(car, fuel_kg=median_fuel)

    def times(**kwargs):
        lap = simulate(model.line, replace(car, **kwargs), model.zones, braking_model=braking_model)
        return pd.Series(gate_times(model, lap.trace, gates), index=gates.index)

    grip_response = (times(mu=car.mu*np.exp(.01)) - times(mu=car.mu*np.exp(-.01))) / .02
    fuel_response = (times(fuel_kg=median_fuel+5.) - times(fuel_kg=median_fuel-5.)) / 10.
    rows["adjusted"] = rows.time_s - (fuel(rows.lap_number)-median_fuel)*rows.corner.map(fuel_response)
    slopes = []
    for key, group in train.groupby(SET):
        early_laps, late_laps = thirds(group.lap_number)
        if len(early_laps) < 3:
            continue
        subset = rows[rows.driver_number.eq(key[0]) & rows.stint_number.eq(key[1])]
        for corner, g in subset.groupby("corner"):
            early, late = g[g.lap_number.isin(early_laps)], g[g.lap_number.isin(late_laps)]
            if min(len(early), len(late)) < 3 or grip_response[corner] >= 0:
                continue
            elapsed = late.tyre_age.median() - early.tyre_age.median()
            loss = -(late.adjusted.median()-early.adjusted.median()) / (elapsed*grip_response[corner])
            slopes.append({"driver_number": key[0], "stint_number": key[1], "corner": corner, "loss": loss})
    slopes = pd.DataFrame(slopes)
    rate = slopes.groupby(SET).loss.median().median()
    if not np.isfinite(rate):
        raise ValueError("insufficient within-set tyre observations for Barcelona calibration")
    return max(0., float(rate)), slopes


def calibrate(g, train, phases, windows):
    car = g.field.car
    use, losses = fit_braking(g.model, car, windows, train)
    rate, slopes = fit_wear(g.model, car, BrakingModel(use, dc_cap=True), phases, train)
    teams = {r.team: (r.mech_pct, r.downforce_pct) for r in g.relative.itertuples()}
    cal = BarcelonaCalibration(car.mu, car.cla_corner, car.rho, teams, float(train.tyre_age.median()), rate, use)
    return cal, losses, slopes


def predict(model, calibration, test, phases, windows, sections, nominal_time, conditions):
    gates = section_gates(model)
    sections = sections.copy()
    section_index = sections.set_index([*LAP, "section"]).index
    laps = test[[*LAP, "driver", "stint_number", "team", "compound", "tyre_age", "split", "lap_time"]].copy()
    laps["nominal"] = nominal_time
    phases, windows = phases.copy(), windows.copy()
    corners = phases.groupby(LAP).indices
    braking = windows.groupby(LAP).indices
    phase10 = phases.corner.eq(10) & phases.entry_to_apex_s.notna()
    for variant, (tyres, brakes_on, revision) in VARIANTS.items():
        all_sections = []
        times = []
        entry_pred = np.full(len(phases), np.nan)
        phase_pred, work_pred = np.full(len(phases), np.nan), np.full(len(windows), np.nan)
        for r in laps.itertuples():
            key = (r.driver_number, r.lap_number)
            row = conditions.loc[key] if revision in CONDITIONED else None
            lap = calibration.lap(model.line, model.zones, r.team, r.tyre_age, fuel(r.lap_number),
                                  tyres=tyres, braking=brakes_on, revision=revision, conditions=row)
            times.append(lap.lap_time)
            all_sections.append(gate_times(model, lap.trace, gates))
            if key in corners:
                indices = corners[key]
                phase_pred[indices] = gate_times(model, lap.trace, phases.iloc[indices])
                for i in indices[phase10.to_numpy()[indices]]:
                    entry_pred[i] = entry_to_minimum(model, lap.trace, phases.start.iat[i], phases.end.iat[i])
            if key in braking:
                indices = braking[key]
                work_pred[indices] = brake_work(model, lap.trace, windows.iloc[indices])
        laps[variant], phases[variant], windows[variant] = times, phase_pred, work_pred
        wide = pd.DataFrame(all_sections, index=laps.set_index(LAP).index,
                            columns=pd.Index(gates.section, name="section"))
        sections[variant] = wide.stack().reindex(section_index).to_numpy()
        phases[f"{variant}_entry"] = entry_pred
        phases[f"{variant}_exit"] = phase_pred - entry_pred
    metadata = laps[[*LAP, "split", "stint_number", "driver", "compound", "tyre_age"]]
    return laps, phases.merge(metadata, on=LAP), windows.merge(metadata, on=LAP), sections.merge(metadata, on=LAP)


def stint_changes(laps, phases):
    """Late minus early median. Keep actual and model predictions on identical laps."""
    observed = pd.concat([
        laps.assign(metric="lap", measured=laps.lap_time),
        phases.assign(metric="T" + phases.corner.astype(str), measured=phases.time_s)], ignore_index=True)
    turn = phases[phases.corner.eq(10)]
    parts = [observed]
    for phase, target in (("entry", "entry_to_apex_s"), ("exit", "apex_to_exit_s")):
        predictions = {name: turn[f"{name}_{phase}"] for name in VARIANTS}
        timed = turn.assign(metric=f"T10_{phase}", measured=turn[target], **predictions)
        parts.append(timed.dropna(subset=["measured", *VARIANTS]))
    observed = pd.concat(parts, ignore_index=True)
    metrics = ["measured", *VARIANTS]
    data = []
    for (d, stint), laps_on_set in laps.groupby(SET):
        early_laps, late_laps = thirds(laps_on_set.lap_number)
        if len(early_laps) < 3:
            continue
        rows = observed[observed.driver_number.eq(d) & observed.stint_number.eq(stint)]
        for metric, g in rows.groupby("metric"):
            early, late = g[g.lap_number.isin(early_laps)], g[g.lap_number.isin(late_laps)]
            if min(len(early), len(late)) >= 3:
                columns = [*metrics, *CLOCKS] if metric == "lap" else metrics
                changes = late[columns].median() - early[columns].median()
                data.append({"driver_number": d, "driver": g.driver.iloc[0], "stint_number": stint,
                             "split": g.split.iloc[0], "compound": g.compound.iloc[0], "metric": metric,
                             "early_count": len(early), "late_count": len(late), **changes.to_dict()})
    return pd.DataFrame(data)


def scores(laps, phases, windows, changes):
    records = []
    for split, test in laps.groupby("split"):
        def record(metric, name, residual, *, split=split):
            values = np.asarray(residual, dtype=float)
            records.append({"split": split, "metric": metric, "model": name, "n": len(values),
                            "mae": np.abs(values).mean(), "bias": values.mean(), "rmse": np.sqrt(np.mean(values**2))})

        for name in ("nominal", *VARIANTS):
            record("lap_s", name, test[name] - test.lap_time)
        delta = changes[changes.split.eq(split) & changes.metric.eq("lap")]
        record("lap_s", "pace", test.pace - test.lap_time)
        record("lap_change_s", "pace", delta.pace - delta.measured)
        # The archived release, and the current clocks beside it, only where that release made a forecast.
        same, same_delta = test.dropna(subset=ARCHIVED), delta.dropna(subset=ARCHIVED)
        for name, clock in (*zip(ARCHIVED, ARCHIVED, strict=True), ("calibrated_same_laps", "calibrated"),
                            ("pace_same_laps", "pace")):
            record("lap_s", name, same[clock] - same.lap_time)
            record("lap_change_s", name, same_delta[clock] - same_delta.measured)
        for name in VARIANTS:
            for corner, g in phases[phases.split.eq(split)].groupby("corner"):
                record(f"T{corner}_s", name, g[name] - g.time_s)
            work = windows[windows.split.eq(split)]
            for corner, g in work.groupby("corner"):
                record(f"T{corner}_work_mj", name, g[name] - np.clip(g[name], g.low_mj, g.high_mj))
            record("work_mj", name, work[name] - np.clip(work[name], work.low_mj, work.high_mj))
            for m, g in changes[changes.split.eq(split)].groupby("metric"):
                record(f"{m}_change_s", name, g[name] - g.measured)
    return pd.DataFrame(records)


def mae_gain(laps, base, model):
    """Mean reduction in absolute lap error from `base` to `model` on the same laps."""
    return ((laps[base]-laps.lap_time).abs() - (laps[model]-laps.lap_time).abs()).mean()


def paired_results(laps, windows):
    """Lap MAE gains for individual held-out units and same-lap T10 vs T7 brake-work order."""
    group_rows, pairs = [], []
    for split, g in laps.groupby("split"):
        keys = ["driver"] if split == "driver" else ["driver", "stint_number"]
        for key, h in g.groupby(keys):
            group_rows.append({"split": split, **dict(zip(keys, key, strict=True)), "laps": len(h),
                               "mae_reduction_s": mae_gain(h, "current", "combined"),
                               "calibrated_vs_race_s": mae_gain(h, "race", "calibrated"),
                               "fixed_vs_combined_s": mae_gain(h, "combined", "fixed"),
                               "fixed_vs_current_s": mae_gain(h, "current", "fixed")})
        work = windows[windows.split.eq(split)]
        joined = work[work.corner.eq(10)].merge(work[work.corner.eq(7)], on=LAP, suffixes=("_10", "_7"),
                                                validate="one_to_one")
        high = joined.low_mj_10 > joined.high_mj_7
        low = joined.high_mj_10 < joined.low_mj_7
        for model in VARIANTS:
            diff = joined[f"{model}_10"] - joined[f"{model}_7"]
            pairs.append({"split": split, "model": model, "pairs": len(joined), "observed_T10_higher": high.sum(),
                          "observed_T7_higher": low.sum(), "overlap": (~(high | low)).sum(),
                          "correct_decisive": ((high & diff.gt(0)) | (low & diff.lt(0))).sum()})
    return pd.DataFrame(group_rows), pd.DataFrame(pairs)


def run(session, out):
    if session.key != RACE:
        raise ValueError(f"Barcelona calibration uses race session {RACE}")
    out.mkdir(parents=True, exist_ok=True)
    laps = split_laps(session)
    train, test = laps[laps.split.eq("train")], laps[~laps.split.eq("train")]
    laps[[*LAP, "driver", "stint_number", "compound", "tyre_age", "split"]].to_csv(out / "split.csv", index=False)
    print(f"Fitting geometry and team cars on {len(train)} training laps", flush=True)
    g = grip.analyse(session, train)
    ggv.held_out(session, g, test).to_csv(out / "s2_heldout_corners.csv", index=False)
    base = Car(fuel_kg=20.)
    nom = circuit_model(session, base, train)
    nominal_time = simulate(nom.line, base, nom.zones).lap_time
    phases, windows = observations(session, g.model, train, g.field.car)
    cal, losses, slopes = calibrate(g, train, phases, windows)
    print("Fitting section distances, corner speeds and the tyre-age blend on training sets", flush=True)
    cal, blend_loss, train_sections = fit_path(session, g.model, cal, train)
    blend_loss.rename("stint_change_mae_s").to_csv(out / "training_blend.csv")
    gates = section_gates(g.model)
    path = cal.path
    gates.assign(line_m=gates.end-gates.start, fitted_m=path.section_lengths_m).to_csv(
        out / "section_geometry.csv", index=False)
    pd.DataFrame({"corner": sorted(g.model.corner_s), "line_m": path.corner_m,
                  "effective_curvature_ratio": np.exp(path.log_curvature_scale)}).to_csv(
                      out / "corner_geometry.csv", index=False)
    train_sections.to_csv(out / "training_sections.csv", index=False)
    conditions, traffic_loss, reference = race_conditions.prepare(session, g, laps)
    conditions.to_csv(out / "race_conditions.csv")
    cal = replace(cal, traffic_loss=traffic_loss, traffic_reference=reference)
    print("Fitting powered-straight drag on training laps with fixed braking boundaries", flush=True)
    cal, race_fit, physical = fit_race_model(g.model, cal, train, conditions)
    race_fit.to_csv(out / "training_race_fit.csv", index=False)
    pace, audit = barcelona_pace.fit_replay_pace(train, physical)
    pace.save(out / "stint_pace.json")
    audit.to_csv(out / "training_pace.csv", index=False)
    save_setup(out / "setup.npz", cal, g.model.line, g.model.zones)
    slopes.to_csv(out / "training_wear.csv", index=False)
    pd.Series(losses, name="interval_mae_mj").rename_axis("brake_utilisation").to_csv(out / "training_braking.csv")
    print(f"Frozen fit: grip loss {cal.wear_per_lap:.5f}/lap, brake utilisation {cal.brake_utilisation:.2f}. "
          f"Scoring {len(test)} held-out laps", flush=True)
    phases, windows = observations(session, g.model, test, g.field.car)
    sections = section_observations(session, g.model, test, gates, controls=True)
    pred, phases, windows, sections = predict(g.model, cal, test, phases, windows, sections,
                                                  nominal_time, conditions)
    pred["pace"] = pred.calibrated + pace.seconds(pred)
    pred = pred.merge(laps[LAP].assign(naive=naive_clock(laps)), on=LAP, validate="one_to_one")
    # Score the preceding release on precisely the surviving laps and recomputed stint thirds.
    archived = pd.read_csv(files("parc_ferme.bench").joinpath("barcelona_9bc83a4.csv"))
    pred = pred.merge(archived, on=[*LAP, "split", "stint_number"], how="left", validate="one_to_one")
    # That release never forecast the sets whose boundaries the pit log has since moved; any other gap is a change.
    _, moved = reconcile_stints(session.stints, session.pit, session.laps)
    if not pred.driver_number[pred[ARCHIVED].isna().any(axis=1)].isin(list(moved)).all():
        raise ValueError("the Barcelona benchmark driver or stint assignments changed")
    final_section_errors(pred, sections).to_csv(out / "final_sections.csv", index=False)
    print("Isolating race conditions on the same held-out laps and braking windows", flush=True)
    factors = single_factor_runs(g.model, cal, test, conditions, session.weather, windows)
    reproduced = factors.pivot(index=["driver", "lap_number"], columns="factor", values="prediction_s")
    original = pred.set_index(["driver", "lap_number"]).reindex(reproduced.index)
    if not np.allclose(reproduced[["baseline", "all"]], original[["fixed", "race"]], atol=1e-8, rtol=0):
        raise ValueError("one-condition controls do not reproduce both reference laps")
    if not np.allclose(windows.race, windows.calibrated, atol=1e-8, rtol=0):
        raise ValueError("powered-straight calibration changed a measured brake window")
    factors.to_csv(out / "condition_laps.csv", index=False)
    factor_summary(factors).to_csv(out / "condition_summary.csv", index=False)
    changes = stint_changes(pred, phases)
    results = scores(pred, phases, windows, changes)
    groups, pairs = paired_results(pred, windows)
    for key, frame in [("group_errors", groups), ("brake_order", pairs), ("lap_predictions", pred),
                       ("corner_predictions", phases), ("section_predictions", sections),
                       ("brake_predictions", windows), ("stint_changes", changes), ("scores", results)]:
        frame.to_csv(out / f"{key}.csv", index=False)
    print(results[results.metric.eq("lap_s")].to_string(index=False))
    return results
