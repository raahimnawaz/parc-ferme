"""Paired Barcelona FP2 tests of the main straight and T10–T12 on the same driver forecasts."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace

import numpy as np
import pandas as pd

from ..core.car import G
from ..core.track import Registration
from ..laps import LAP_KEY
from ..models.state import MAX_GAP_S
from ..session import Session
from ..sim.barcelona_sections import crossing_times, section_gates
from ..sim.driver_line import coordinates
from ..sim.lapsim import BRAKE_FORCE_G
from ..sim.stint_state import CarState
from ..telemetry import moving_fixes
from .barcelona_fp2 import FP2
from .driver_lines import fit_car
from .sensors import FOLDER
from .turn9_controls import key, prepare_job
from .turn9_stint import KNOWN, STINT, audit_transition, by_section, lap_sections, solve, trace_path
from .turn9_tyres import forecast_inputs

OUT = STINT/"sections"
MAIN = "Start to T1 braking"
BENDS = "T10–T12"
FINISH = "Run to finish"
MODES = ("move", "reserve", "path", "both")


def planes(model):
    ref = model.reference
    return section_gates(replace(model, line=ref, corner_s={k: v*ref.length for k, v in model.corner_fraction.items()}))


def finish_work(model, car, train):
    """Size the deployment scenario from the training residual in kinetic energy gain only."""
    if not train.split.eq("train").all():
        raise ValueError("work estimate requires earlier laps")
    observations = pd.read_csv(FOLDER/"sections.csv")
    rows = observations.loc[observations.section == FINISH].merge(train[LAP_KEY], validate="one_to_one")
    start = planes(model).start.iloc[-1]
    values = []
    for lap in rows.dropna(subset=["entry_kph", "exit_kph"]).itertuples():
        tr = pd.read_parquet(trace_path(lap, "train"))
        sim = tr.speed_ms.iloc[-1]**2-np.interp(start, tr.ref_m, tr.speed_ms**2)
        measured = (lap.exit_kph**2-lap.entry_kph**2)/3.6**2
        values.append(.0005*car.mass*(measured-sim)/car.driveline_eff)
    if len(values) < 2 or not np.isfinite(values).all():
        raise ValueError("no support for straight energy estimate")
    return float(np.median(values))


def allocate(budget, segment_s, finish, work, *, move):
    """Reassign work in kJ or add it against the same car's available charge."""
    result = np.asarray(budget, dtype=float).copy()
    weights = np.where(finish, segment_s, 0.)
    elsewhere = np.where(finish, 0., result)
    if (not np.isfinite([result, weights]).all() or weights.sum() <= 0 or (weights < 0).any()
            or (result < 0).any() or not np.isfinite(work) or work <= 0 or (move and work > elsewhere.sum())):
        raise ValueError("invalid deployment scenario")
    if move:
        result -= elsewhere*(work/elsewhere.sum())
    result += weights*(work/weights.sum())
    return result


def reference_preference(model, grid, gates):
    """Attract the continuous MPCC path toward the public reference, never pin the car to it."""
    ref = model.reference
    x, y = coordinates(ref, grid.ref_m.to_numpy(), 0.)
    _, offset = Registration.identity().project(model.line, x, y)
    bounds = gates.loc[gates.section == BENDS].iloc[0]
    ramp = np.interp(grid.ref_m, [bounds.start-60., bounds.start, bounds.end, bounds.end+60.], [0., 1., 1., 0.])
    return offset*.5*(1-np.cos(np.pi*ramp))


def batch(job):
    model, car, grid, laps, histories, corrections, mode, work = job
    gates = planes(model)
    preferred = reference_preference(model, grid, gates) if mode in ("path", "both") else None
    if mode in ("move", "reserve", "both"):
        station = np.unwrap(grid.ref_m.to_numpy(), period=model.reference.length)
        finish = np.r_[.5*(station[:-1]+station[1:]) >= gates.start.iloc[-1], False]
        seconds = np.r_[np.diff(grid.distance)/grid.qss_ms.to_numpy()[:-1], 0.]
        # Override the QSS speed switch only where an explicit budget exists.
        # The physical motor taper in horizon() still uses the solved speed.
        grid = grid.assign(deploy_ms=120.)
    previous = None
    for lap in laps.itertuples():
        start = CarState.start(lap, previous, initial_kg=35., initial_mj=car.rules["power_unit"]["energy_store_mj"]/2)
        pace, budget = histories[key(lap)]
        if mode in ("move", "reserve", "both"):
            budget = allocate(budget, seconds, finish, work, move=mode == "move")
        seed = pd.read_parquet(trace_path(lap, "state"))
        tr = solve(lap, model, car, grid, start, (pace, budget), seed, corrections[key(lap)],
                   preferred_offset=preferred)
        previous = audit_transition(lap, tr, previous, car)
        tr.to_parquet(OUT/f"{key(lap)}-{mode}.parquet", index=False)
        print("Solved", mode, key(lap), flush=True)


def run(model, car, laps, workers=5, modes=MODES, resume=False):
    OUT.mkdir(parents=True, exist_ok=True)
    field = laps[laps.split == "test"]
    grid, idx = prepare_job(model, car)
    features = forecast_inputs(model, grid, idx, field)
    work = finish_work(model, car, laps[laps.split == "train"])
    print("Training finish energy", work, "kJ", flush=True)
    actions = {key(r): r.predicted for r in pd.read_csv(STINT/"actions.csv").itertuples()}
    jobs = []
    for _, group in field[KNOWN].groupby("driver_number"):
        group = group.sort_values("lap_number")
        subset = {key(r): features[key(r)] for r in group.itertuples()}
        for mode in modes:
            if resume and all((OUT/f"{k}-{mode}.parquet").is_file() for k in subset):
                continue
            jobs.append((model, car, grid, group, subset, actions, mode, work))
    failed = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(batch, job): job for job in sorted(jobs, key=lambda j: -len(j[3]))}
        for future in as_completed(pending):
            job = pending[future]
            try:
                future.result()
            except (RuntimeError, ValueError, AssertionError) as exc:
                failed.append((job[6], job[3].driver.iloc[0]))
                print("Failed", failed[-1], str(exc)[-250:], flush=True)
    if failed:
        raise RuntimeError(f"Some car histories failed: {failed}")


def telemetry(model, laps):
    """One hundred equal-length intervals per section, with unsupported measurements left blank."""
    ref = model.reference
    gates = planes(model)
    planes_m = np.concatenate([np.linspace(row.start, row.end, 201)[:-1] for row in gates.itertuples()])
    planes_m = np.r_[planes_m, ref.length]
    session = Session(FP2)
    data = []
    for driver, group in laps.groupby("driver_number"):
        loc = moving_fixes(session.location[session.location.driver_number == driver]).sort_values("date")
        cd = session.car_data[session.car_data.driver_number == driver].sort_values("date")
        along, _ = Registration.identity().project(ref, loc.x, loc.y, feed=True)
        s = ref.lap_distance(along)
        for lap in group.itertuples():
            start = pd.Timestamp(lap.date_start)
            bounds = [start-pd.Timedelta(seconds=1.), start+pd.Timedelta(seconds=lap.lap_time+1.)]
            a, b = loc.date.searchsorted(bounds)
            t = (loc.date.iloc[a:b]-start).dt.total_seconds().to_numpy()
            pos = np.unwrap(s[a:b], period=ref.length)
            pos -= ref.length*np.round(np.interp(0., t, pos)/ref.length)
            times = crossing_times(t, pos, planes_m, lap.lap_time)
            a, b = cd.date.searchsorted(bounds)
            c = cd.iloc[a:b]
            tc = (c.date-start).dt.total_seconds().to_numpy()
            if len(tc) < 2 or (np.diff(tc) <= 0).any():
                raise ValueError("invalid car data times")
            j = np.clip(tc.searchsorted(times, side="right")-1, 0, len(tc)-2)
            valid = (times >= tc[0]) & (times <= tc[-1]) & (tc[j+1]-tc[j] <= MAX_GAP_S)
            speed = np.where(valid, np.interp(times, tc, c.speed), np.nan)
            edges = times[::2]
            duration = np.diff(edges)
            ticks = np.unique(np.r_[tc, edges[np.isfinite(edges)]])
            velocities = np.interp(ticks, tc, c.speed)/3.6
            cum = np.r_[0., np.cumsum(.5*(velocities[:-1]+velocities[1:])*np.diff(ticks))]
            distance = np.diff(np.interp(edges, ticks, cum))
            covered = (edges[:-1] >= tc[0]) & (edges[1:] <= tc[-1]) & (duration > 0)
            for index in np.flatnonzero(np.diff(tc) > MAX_GAP_S):
                covered &= (edges[1:] <= tc[index]) | (edges[:-1] >= tc[index+1])
            sample = j[1::2]
            observed = valid[1::2]
            brake = c.brake.to_numpy()[sample]
            throttle = c.throttle.to_numpy()[sample]
            info = dict(driver_number=driver, lap_number=lap.lap_number, phase=lap.phase, split=lap.split,
                        section=np.repeat(gates.section.to_numpy(), 100), bin=np.tile(np.arange(1, 101), len(gates)),
                        ref_m=planes_m[1::2], start_m=planes_m[:-1:2], end_m=planes_m[2::2],
                        time_s=np.where(duration > 0., duration, np.nan), kph=speed[1::2],
                        observed_m=np.where(covered, distance, np.nan),
                        brake=np.where(observed, brake == 100, np.nan),
                        lift=np.where(observed, (brake == 0) & (throttle < 95), np.nan),
                        throttle=np.where(observed, throttle, np.nan),
                        observed_loss_kj=-.0005*803.*np.diff((speed[::2]/3.6)**2))
            data.append(pd.DataFrame(info))
    return pd.concat(data, ignore_index=True)


def segment_profile(tr, obs, length):
    """Interpolate the periodic trace, handling the timing-line seam and partial energy segments."""
    ref = tr.ref_m.to_numpy()
    speed = tr.speed_ms.to_numpy()
    step = tr.dt_s.to_numpy()[:-1]
    edges = np.r_[obs.start_m.to_numpy(), obs.end_m.iloc[-1]]
    turns, d = np.divmod(edges-ref[0], length)
    d += ref[0]
    j = np.clip(ref.searchsorted(d, side="right")-1, 0, len(ref)-2)
    v = np.sqrt(np.interp(d, ref, speed**2))
    f = (d-ref[j])/(ref[j+1]-ref[j])
    partial_time = step[j]*f*(speed[j]+speed[j+1])/(speed[j]+v)
    time = np.r_[0., step.cumsum()]
    clock = time[j]+partial_time+turns*time[-1]
    path = np.r_[0., np.cumsum(.5*(speed[:-1]+speed[1:])*step)]
    distance = path[j]+.5*(speed[j]+v)*partial_time+turns*path[-1]
    model_v = np.sqrt(np.interp(obs.ref_m, ref, speed**2, period=length))
    loss = -.0005*803.*np.diff(v**2)
    out = obs.assign(error_kph=model_v*3.6-obs.kph, model_kph=model_v*3.6,
                     distance_error_m=np.diff(distance)-obs.observed_m,
                     time_error_ms=1000*(np.diff(clock)-obs.time_s), distance_m=np.diff(distance),
                     loss_error_kj=loss-obs.observed_loss_kj)
    if "net_kn" in tr:
        index = np.clip(ref.searchsorted(obs.ref_m, side="right")-1, 0, len(tr)-2)
        net = tr.net_kn.to_numpy()[index]
        out["model_brake"] = -net > BRAKE_FORCE_G*tr.mass_kg.to_numpy()[index]*G/1000
        out["drive_kw"] = np.maximum(0., net)*model_v
    for column in ("deployed_mj", "recovered_mj"):
        work = np.r_[0., tr[column].to_numpy()[:-1].cumsum()]
        out[column] = np.diff(np.interp(d, ref, work)+turns*work[-1])
        np.testing.assert_allclose(out[column].sum(), work[-1], atol=1e-8)
    np.testing.assert_allclose(np.diff(clock).sum(), time[-1], atol=1e-6)
    np.testing.assert_allclose(out.distance_m.sum(), path[-1], atol=1e-6)
    return out


def observed_profiles(model, laps):
    samples = telemetry(model, laps)
    OUT.mkdir(exist_ok=True)
    samples.to_parquet(OUT/"observed.parquet", index=False)
    return samples


def profiles(samples):
    """Keep T9 action groups separate through the preceding corners and report per-bin coverage."""
    filtered = samples[samples.section.isin(["T7–T8", "T9"])]
    field = pd.concat([samples.assign(phase="all"), filtered], ignore_index=True)
    field["abs_kph"] = field.error_kph.abs()
    field["slow"] = field.error_kph.lt(0)
    return field.groupby(["mode", "section", "phase", "bin"], sort=False).agg(
        ref_m=("ref_m", "first"), laps=("error_kph", "count"), slower_laps=("slow", "sum"),
        observed_kph=("kph", "mean"),
        bias_kph=("error_kph", "mean"), mae_kph=("abs_kph", "mean"), brake_share=("brake", "mean"),
        lift_share=("lift", "mean"), throttle_pct=("throttle", "mean"), loss_error_kj=("loss_error_kj", "mean"),
        deployed_mj=("deployed_mj", "mean"), time_error_ms=("time_error_ms", "mean"),
        distance_error_m=("distance_error_m", "mean")).reset_index()


def blocks(samples):
    """Require coverage of all 20 intervals within each lap before summing a local discrepancy."""
    frame = samples.assign(block=(samples.bin-1)//20+1)
    totals = frame.groupby(["mode", "section", *LAP_KEY, "block"])[
        ["time_error_ms", "distance_error_m", "loss_error_kj", "deployed_mj", "recovered_mj"]].sum(min_count=20)
    return totals.groupby(["mode", "section", "block"]).agg(
        timed=("time_error_ms", "count"), time_error_ms=("time_error_ms", "mean"),
        distances=("distance_error_m", "count"), distance_error_m=("distance_error_m", "mean"),
        energy_laps=("loss_error_kj", "count"), loss_error_kj=("loss_error_kj", "mean"),
        deployed_mj=("deployed_mj", "mean"), recovered_mj=("recovered_mj", "mean")).reset_index()


def braking(samples):
    """Compare recorded flags to simulated net braking above the existing force threshold."""
    rows = []
    for name, zone, lo, hi in [("T7", "T7–T8", 1, 40), ("T10", BENDS, 1, 30), ("T12", BENDS, 51, 80)]:
        sub = samples[(samples.section == zone) & samples.bin.between(lo, hi)]
        for mode, traces in sub.groupby("mode"):
            series = traces.dropna(subset=["brake"]).copy()
            series["agreement"] = series.brake.eq(series.model_brake)
            encounters = series.groupby(LAP_KEY)
            observed, simulated = encounters.brake.sum(), encounters.model_brake.sum()
            measured_start = series[series.brake.eq(1)].groupby(LAP_KEY).ref_m.min()
            model_start = series[series.model_brake].groupby(LAP_KEY).ref_m.min()
            onset = (model_start-measured_start).dropna()
            # Require each end of the window and every intermediate interval for work totals.
            work = encounters[["observed_loss_kj", "loss_error_kj"]].sum(min_count=hi-lo+1).dropna()
            rows.append(dict(mode=mode, corner=name, start=lo, end=hi, laps=len(observed),
                             onset_laps=len(onset), first_brake_bias_m=onset.mean(),
                             first_brake_mae_m=onset.abs().mean(), energy_laps=len(work),
                             observed_loss_kj=work.observed_loss_kj.mean(), loss_error_kj=work.loss_error_kj.mean(),
                             supported_bins=len(series), brake_laps=int((observed > 0).sum()),
                             simulated_brake_laps=int((simulated > 0).sum()), flag_share=series.brake.mean(),
                             model_brake_share=series.model_brake.mean(), agreement=series.agreement.mean(),
                             throttle_pct=series.throttle.mean(),
                             entry_bias_kph=series[series.bin == lo].error_kph.mean(),
                             exit_bias_kph=series[series.bin == hi].error_kph.mean()))
    return pd.DataFrame(rows)


def transitions(profile):
    """First persistent slow readings after the T7 apex, through T9 bin 20."""
    rows = []
    for (mode, phase), sub in profile.groupby(["mode", "phase"]):
        approach = pd.concat([sub[sub.section == name].sort_values("bin") for name in ("T7–T8", "T9")])
        if len(approach) != 200:
            raise ValueError("incomplete bin sequence")
        errors = approach.bias_kph.to_numpy()
        for threshold in [0., 1., 2., 3., 4.]:
            hits = [i for i in range(45, 116) if (errors[i:i+5] < -threshold).all()]
            if hits:
                first = approach.iloc[hits[0]]
                rows.append(dict(mode=mode, phase=phase, threshold_kph=threshold, section=first.section,
                                 bin=first.bin, bias_kph=first.bias_kph, laps=first.laps, ref_m=first.ref_m))
    return pd.DataFrame(rows)


def approach_coverage(samples, per_bin):
    """Repeat the onset test with exactly the same laps throughout the approach."""
    approach = samples[samples.section.isin(["T7–T8", "T9"])]
    window = ((approach.section == "T7–T8") & (approach.bin >= 46)) | (
        (approach.section == "T9") & (approach.bin <= 20))
    valid = (window & approach.error_kph.notna()).groupby(
        [approach[col] for col in ["mode", *LAP_KEY]]).transform("sum")
    return pd.concat([transitions(per_bin).assign(coverage="available"),
                      transitions(profiles(approach[valid == 75])).assign(coverage="complete")], ignore_index=True)


def entry_reset(samples):
    """Re-anchor speed at a measured bin centre, retaining simulated specific work. Diagnostic only."""
    t9 = samples[samples.section.eq("T9")]
    cols = ["mode", *LAP_KEY, "phase"]
    data = t9.pivot(index=cols, columns="bin", values=["kph", "model_kph"])
    measured = data["kph"]
    simulated = data["model_kph"]
    frames = []
    for start, end in ((1, 20), (20, 40), (40, 77), (1, 77), (20, 77)):
        change = simulated[end]**2-simulated[start]**2
        corrected = measured[start]**2+change
        if (corrected <= 0).any():
            raise ValueError("insufficient specific energy at the start of the window")
        frame = pd.DataFrame(dict(start=start, end=end, bias_kph=simulated[end]-measured[end],
                                  reset_bias_kph=np.sqrt(corrected)-measured[end],
                                  loss_error_kj=.0005*803.*(measured[end]**2-corrected)/3.6**2)).reset_index()
        frames.append(frame)
    return pd.concat(frames).groupby(["mode", "phase", "start", "end"]).agg(
        laps=("reset_bias_kph", "count"), bias_kph=("bias_kph", "mean"), reset_bias_kph=("reset_bias_kph", "mean"),
        loss_error_kj=("loss_error_kj", "mean")).reset_index()


def paired_changes(detail):
    """Cluster bootstrap absolute error changes at identical gates on the same laps."""
    rows = []
    for section, group in detail.groupby("section"):
        table = group.pivot(index=LAP_KEY, columns="mode", values="error_s").abs()
        for mode in table.columns.difference(["forecast", "predicted"]):
            delta = (table[mode]-table.predicted).dropna()
            agg = delta.groupby(level=0).agg(["sum", "count"])
            i = np.random.default_rng(0).integers(len(agg), size=(10000, len(agg)))
            change = agg["sum"].to_numpy()[i].sum(axis=1)/agg["count"].to_numpy()[i].sum(axis=1)
            low, high = np.quantile(change, [.025, .975])
            rows.append(dict(section=section, mode=mode, laps=len(delta), better=(delta < 0).sum(),
                             delta_mae_s=delta.mean(), low_s=low, high_s=high))
    return pd.DataFrame(rows)


def score(model, car, laps, samples, modes=("forecast", "predicted", *MODES)):
    observations = pd.read_csv(FOLDER/"sections.csv").groupby(LAP_KEY)
    samples = samples.groupby(LAP_KEY)
    summary, details, traces = [], [], []
    gates = planes(model)
    test = laps[laps.split == "test"]
    for mode in modes:
        for _, group in test.groupby("driver_number"):
            previous = None
            for lap in group.sort_values("lap_number").itertuples():
                keys = (lap.driver_number, lap.lap_number)
                src = trace_path(lap, mode) if mode in ("forecast", "predicted") else OUT/f"{key(lap)}-{mode}.parquet"
                tr = pd.read_parquet(src)
                if mode != "forecast":
                    previous = audit_transition(lap, tr, previous, car)
                sec = lap_sections(tr, model, gates, observations.get_group(keys))
                seg = segment_profile(tr, samples.get_group(keys), model.reference.length)
                check = seg.groupby("section").time_error_ms.sum(min_count=100).dropna()/1000
                np.testing.assert_allclose(check, sec.set_index("section").loc[check.index, "error_s"], atol=1e-6)
                info = dict(mode=mode, driver_number=lap.driver_number, lap_number=lap.lap_number)
                details.append(sec.assign(**info))
                traces.append(seg.assign(mode=mode))
                summary.append(dict(**info, section="Full lap", error_s=tr.dt_s.sum()-lap.lap_time,
                                    phase=lap.phase, deployed_mj=tr.deployed_mj.sum(),
                                    recovery_mj=tr.recovered_mj.sum(),
                                    fuel_kg=tr.fuel_kg.iloc[0]-tr.fuel_kg.iloc[-1],
                                    charge_start_mj=tr.charge_mj.iloc[0], charge_end_mj=tr.charge_mj.iloc[-1],
                                    planned_mj=tr.electric_budget_kj.sum()/1000, margin_m=tr.margin_m.min()))
    parts = pd.concat(details, ignore_index=True)
    frame = pd.concat(traces, ignore_index=True)
    records = pd.DataFrame(summary)
    if len(records) != len(modes)*len(test) or records.duplicated([*LAP_KEY, "mode"]).any():
        raise ValueError("unpaired experiment")
    tables = pd.concat([parts, records], ignore_index=True)
    stats = by_section(tables)
    per_bin = profiles(frame)
    full = records.assign(abs_s=records.error_s.abs()).groupby("mode").agg(
        laps=("lap_number", "size"), mae_s=("abs_s", "mean"), bias_s=("error_s", "mean"),
        fuel_kg=("fuel_kg", "mean"), deployment_mj=("deployed_mj", "mean"),
        recovery_mj=("recovery_mj", "mean"), budget_mj=("planned_mj", "mean"), margin_m=("margin_m", "min"))
    clock = parts.assign(abs_s=parts.error_s.abs()).groupby(["mode", *LAP_KEY]).abs_s.agg(["count", "sum"])
    complete = clock[clock["count"] == len(gates)].groupby(level=0)["sum"]
    full["complete_laps"] = complete.size()
    full["sum_section_mae_s"] = complete.mean()
    mean_speed = per_bin[per_bin.phase == "all"].groupby(["mode", "section"]).mae_kph.mean()
    stats = stats.join(mean_speed.rename("mean_bin_mae_kph"), on=["mode", "section"])
    files = dict(sections=stats, bins=per_bin, blocks=blocks(frame),
                 transitions=approach_coverage(frame, per_bin), brakes=braking(frame),
                 comparisons=paired_changes(tables), laps=records, summary=full.reset_index(), reset=entry_reset(frame))
    parts.to_csv(OUT/"per-lap-sections.csv", index=False)
    for name, table in files.items():
        table.to_csv(OUT/(name+".csv"), index=False, float_format="%.7f")
    print(full.round(4).to_string(), flush=True)
    return files


def plot_entry(profile):
    """Show where the final approach deficit starts, retaining the two recorded T9 action groups."""
    import matplotlib.pyplot as plt

    navy, red, blue = "#162f45", "#b94718", "#006a80"
    fig, ax = plt.subplots(figsize=(11.2, 5.1))
    fig.subplots_adjust(left=.09, right=.965, top=.75, bottom=.22)
    fig.text(.09, .91, "The speed deficit starts on the exit of Turn 8", fontsize=17, color=navy, weight="bold")
    fig.text(.09, .83, "Barcelona FP2   /   Original forward simulation   /   Negative means slower than telemetry",
             fontsize=10.5, color=navy)
    ax.axvspan(20.5, 40.5, color="#f9ebdd", zorder=0)
    ax.axhline(0, color="#8799a7", lw=1.)
    ax.axvline(.5, color=navy, lw=1.2)
    for phase, colour, label in [("brake", red, "Brake at T9"), ("lift", blue, "Lift at T9")]:
        curves = profile[(profile["mode"] == "forecast") & (profile.phase == phase)]
        y = np.concatenate([curves[curves.section == section].sort_values("bin").bias_kph
                            for section in ("T7–T8", "T9")])
        ax.plot(np.arange(-99, 101), y, color=colour, lw=2.5, label=label)
        for pos in ([-2, 33, 77] if phase == "brake" else [-45, 35]):
            ax.scatter(pos, y[pos+99], color=colour, s=32, zorder=4)
            ax.annotate(str(pos if pos > 0 else pos+100), (pos, y[pos+99]), color=colour,
                        xytext=(0, 10 if phase == "brake" else -17), textcoords="offset points",
                        ha="center", weight="bold")
    ax.legend(loc="lower right", frameon=False, fontsize=10)
    ax.set_xlim(-60, 100)
    ax.set_ylim(-12, 9)
    ax.set_xticks([-60, -40, -20, 0, 20, 40, 60, 80, 100], ["40", "60", "80", "100", "20", "40", "60", "80", "100"])
    ax.set_ylabel("Speed error (km/h)")
    ax.text(.18, -.22, "T7–T8 bins", transform=ax.transAxes, ha="center", color=navy, weight="bold")
    ax.text(.68, -.22, "T9 bins", transform=ax.transAxes, ha="center", color=navy, weight="bold")
    ax.text(30, 7., "21–40", ha="center", color="#844820", size=10)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#d6dfe5", lw=.6)
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=5)
    fig.text(.09, .025, "The vertical line marks entry to T9. Groups use recorded T9 pedals for scoring. "
             "Nearby bins share telemetry samples.", fontsize=9, color=navy)
    fig.savefig(OUT/"approach.png", dpi=145)
    plt.close(fig)


def plot_trials(files):
    import matplotlib.pyplot as plt

    navy, teal, orange = "#172e45", "#04776e", "#b64615"
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.2), gridspec_kw=dict(width_ratios=[1.25, 1]))
    fig.subplots_adjust(left=.075, right=.96, top=.78, bottom=.25, wspace=.32)
    fig.text(.075, .91, "Barcelona FP2  |  Main straight and Turns 10–12", fontsize=17, weight="bold", color=navy)
    n = int(files["summary"].laps.iloc[0])
    fig.text(.075, .83, f"{n} matched laps   /   The baseline includes the T9 braking forecast",
             fontsize=11, color=navy)
    ax, bars = axes
    bins = files["bins"]
    for mode, colour, style, label in [("predicted", navy, "--", "Baseline"), ("move", orange, "-", "Reallocate"),
                                       ("reserve", teal, "-", "Use reserve")]:
        active = bins[(bins["mode"] == mode) & (bins.phase == "all")]
        s = pd.concat([active[active.section == sec].sort_values("bin") for sec in (FINISH, MAIN)])
        station = s.ref_m.to_numpy(copy=True)
        station[:100] -= station[99]+.5*(station[99]-station[98])
        ax.plot(station, s.bias_kph, lw=2.1, ls=style, c=colour, label=label)
    ax.axvline(0, color="#97a8b4", lw=1.)
    ax.axhline(0, color="#97a8b4", lw=1.)
    ax.set(xlabel="Metres from the timing line", ylabel="Speed error (km/h)", xlim=(-200, 655))
    ax.legend(frameon=False, ncol=3, fontsize=9, loc="lower center", bbox_to_anchor=(.5, -.41))
    sub = files["blocks"].query("section == @BENDS").copy()
    for mode, label, colour, shift in [("predicted", "Baseline", navy, -.18), ("path", "Reference guide", teal, .18)]:
        section = sub[sub["mode"] == mode].sort_values("block")
        bars.bar(section.block+shift, section.time_error_ms, color=colour, width=.34, label=label)
    bars.axhline(0, color="#97a8b4", lw=1.)
    bars.set_xticks(range(1, 6), ["1–20", "21–40", "41–60", "61–80", "81–100"])
    bars.set(xlabel="T10–T12 bins", ylabel="Time error (ms)")
    bars.legend(frameon=False, ncol=2, fontsize=9, loc="lower center", bbox_to_anchor=(.5, -.41))
    for a in axes:
        a.set_axisbelow(True)
        a.grid(axis="y", lw=.65, color="#d6dfe5")
        a.spines[:].set_visible(False)
        a.tick_params(length=0, pad=5)
    fig.savefig(OUT/"trials.png", dpi=145)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--resume", action="store_true", help="reuse completed car histories from this run")
    parser.add_argument("--score-only", action="store_true")
    parser.add_argument("--plot", action="store_true")
    args = parser.parse_args()
    model, car = fit_car(0)
    laps = pd.read_csv(STINT/"inputs.csv", parse_dates=["date_start"])
    if not args.score_only:
        run(model, car, laps, args.workers, resume=args.resume)
    files = score(model, car, laps, observed_profiles(model, laps))
    if args.plot:
        plot_entry(files["bins"])
        plot_trials(files)


if __name__ == "__main__":
    main()
