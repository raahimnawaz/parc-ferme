"""Matched scoring for the Barcelona T8 power and T9 braking trials."""

from dataclasses import replace

import numpy as np
import pandas as pd

from ..core.car import G
from ..laps import LAP_KEY
from ..models.pace import CLEAR_AIR_S
from ..sim.ggv import _AXLE_PEAK, TwoTrack
from ..sim.lapsim import BRAKE_FORCE_G
from .barcelona_section_trials import planes
from .sensors import FOLDER, t9_edges
from .turn9_actions import action_label
from .turn9_approach import DEST, MODES, START_M
from .turn9_controls import key, overlap, prepare_job
from .turn9_stint import audit_transition, by_section, compare, score_trace, trace_path
from .turn9_tyres import RESULTS

REFERENCES = ("predicted", "state")


def action_scores(laps, observations, edges):
    """Compare conditional forecasts to recorded marks, using a fixed resistance proxy across modes."""
    rows = []
    for lap in laps.itertuples():
        seed = pd.read_parquet(trace_path(lap, "state"))
        obs = observations.get_group((lap.driver_number, lap.lap_number))
        window = obs[(obs.section == "T9") & obs.bin.between(21, 40)]
        off, onset, duration, force = action_label(lap, window, seed, edges)
        rows.append(dict(driver_number=lap.driver_number, lap_number=lap.lap_number, driver=lap.driver,
                         brake=lap.phase == "brake", off_m=off, onset_m=onset if duration else np.nan,
                         duration_s=duration, force_kn=force, gap_s=lap.gap_t9_s))
    target = pd.DataFrame(rows).merge(pd.read_csv(DEST/"traffic.csv"), on=LAP_KEY, validate="one_to_one")
    target["close"] = target.gap_s.lt(CLEAR_AIR_S)
    detail = pd.read_csv(DEST/"plans.csv").merge(target, on=LAP_KEY, validate="many_to_one")
    stats = []
    for mode, frame in detail.groupby("mode"):
        if frame.duplicated(LAP_KEY).any() or len(frame) != len(laps):
            raise ValueError("incomplete action forecasts")
        actual, choice = frame.brake, frame.choice.eq("brake")
        stats.append(dict(mode=mode, correct=int((actual == choice).sum()), laps=len(frame),
                          brier=((frame.prob-actual)**2).mean(), true_brakes=int(actual.sum()),
                          detected=int((actual & choice).sum()), false_alarms=int((~actual & choice).sum()),
                          duration_all_mae_s=(frame.brake_duration_s*choice-frame.duration_s).abs().mean(),
                          force_all_mae_kn=(frame.brake_force_kn*choice-frame.force_kn).abs().mean()))
        for source in ("onset_m", "duration_s", "force_kn"):
            delta = frame.loc[actual, "brake_"+source]-frame.loc[actual, source]
            stats[-1]["conditional_"+source+"_mae"] = delta.abs().mean()
            stats[-1]["conditional_"+source+"_bias"] = delta.mean()
            stats[-1]["detected_"+source+"_mae"] = delta[choice[actual]].abs().mean()
    return detail, pd.DataFrame(stats)


def approach_balance(tr, observations, edges, lap, car):
    """Compare approach work, path, power saturation and errors on the same physical stations."""
    rows = []
    s = tr.ref_m.to_numpy()
    v = tr.speed_ms.to_numpy()
    seconds = tr.dt_s.to_numpy()[:-1]
    path = .5*(v[1:]+v[:-1])*seconds
    for name, lo, hi in (("T8 exit", START_M, edges[0]), ("T9 1–20", edges[0], edges[20]),
                         ("approach", START_M, edges[20])):
        w = overlap(s, lo, hi)
        sim = np.interp([lo, hi], s, v*v)
        measured = np.interp([lo, hi], observations.ref_m, observations.kph)
        if hi == edges[20]:
            measured[1] = lap.observed_20_kph
        bias = 3.6*np.sqrt(sim)-measured
        gain = .0005*car.mass*np.diff((measured/3.6)**2-sim).item()
        weighted = w*seconds
        engine = tr.ice_kw.to_numpy()[:-1]
        rows.append(dict(window=name, entry_kph=bias[0], exit_kph=bias[1], missing_gain_kj=gain,
                         sim_length_m=w@path, road_kj=(w*path)@tr.road_kn.to_numpy()[:-1],
                         drive_kj=(w*path)@np.maximum(0., tr.net_kn.to_numpy()[:-1]),
                         engine_limit_share=weighted@(engine >= .9975*car.ice_w/1000)/weighted.sum(),
                         ice_kj=weighted@engine, electric_kj=1000*w@tr.deployed_mj.to_numpy()[:-1]))
    return rows


def axle_usage(tr, lap, car, straight):
    """Recover axle forces by yaw balance using the solved roll, pitch and final grip schedules."""
    g = TwoTrack()
    lf, lr = g.wheelbase*(1-g.front_weight), g.wheelbase*g.front_weight
    vehicle = replace(car, mu=car.mu*lap.team_mu, cla_corner=car.cla_corner*lap.team_cla)
    _, cla = vehicle.aero(straight[:-1])
    v = tr.speed_ms.to_numpy()
    mass = tr.mass_kg.to_numpy()[:-1]/1000
    moment = mass*lf*lr*np.diff(tr.yaw_rad_s.to_numpy())/tr.dt_s.to_numpy()[:-1]
    side = tr.side_kn.to_numpy()[:-1]
    rear_y = (lf*side-moment)/g.wheelbase
    steer = tr.steer_rad.to_numpy()
    angle = .5*(steer[1:]+steer[:-1])
    front_y = (side-rear_y-tr.front_kn.to_numpy()[:-1]*np.sin(angle))/np.cos(angle)
    pitch = tr.net_kn.to_numpy()[:-1]*g.cg_height/g.wheelbase
    aero = .0005*vehicle.rho*cla*(.5*(v[1:]+v[:-1]))**2
    usage = {}
    for axle, fy in (("front", front_y), ("rear", rear_y)):
        front = axle == "front"
        ref = ((g.front_weight if front else 1-g.front_weight)*mass*G
               + (g.front_aero if front else 1-g.front_aero)*aero)
        load = ref+(-pitch if front else pitch)
        roll = tr.load_shift_kn.to_numpy()[:-1]*(g.front_roll if front else 1-g.front_roll)
        peak = np.interp(2*abs(roll)/load, np.linspace(0., 1., len(_AXLE_PEAK)), _AXLE_PEAK)
        cap = vehicle.mu*tr["used_"+axle+"_grip_scale"].to_numpy()[:-1]*ref*(load/ref)**.88*peak
        usage[axle] = np.hypot(fy, tr[axle+"_kn"].to_numpy()[:-1])/cap
        if not np.isfinite(usage[axle]).all() or usage[axle].max() > 1.0001:
            raise ValueError("axle force outside solved grip limit")
    return usage


def grip_windows(tr, lap, car, straight, edges):
    usage = axle_usage(tr, lap, car, straight)
    rows = []
    for name, lo, hi in (("T8 exit", START_M, edges[0]), ("T9 1–20", edges[0], edges[20]),
                         ("T9 21–40", edges[20], edges[40]), ("T9 41–77", edges[40], edges[76:78].mean())):
        w = overlap(tr.ref_m.to_numpy(), lo, hi)*tr.dt_s.to_numpy()[:-1]
        for axle, values in usage.items():
            rows.append(dict(window=name, axle=axle, mean_usage=np.average(values, weights=w),
                             peak_usage=values[w > 0].max(), near_limit=np.average(values >= .99, weights=w)))
    return rows


def applied_brake(tr, edges):
    """Measure what the solver actually did, clipping every segment to the 21–40 window."""
    a, b = edges[[20, 40]]
    s = tr.ref_m.to_numpy()
    v = tr.speed_ms.to_numpy()
    net = tr.net_kn.to_numpy()[:-1]
    fraction = overlap(s, a, b)
    active = (fraction > 0) & (-net > BRAKE_FORCE_G*G*tr.mass_kg.to_numpy()[:-1]/1000)
    if not active.any():
        return dict(applied_onset_m=np.nan, applied_duration_s=0., applied_force_kn=0.)
    start = np.maximum(a, s[:-1][active])
    finish = np.minimum(b, s[1:][active])
    left, right = np.sqrt(np.interp([start, finish], s, v**2))
    path = .5*(v[1:]+v[:-1])*tr.dt_s.to_numpy()[:-1]*fraction
    return dict(applied_onset_m=start[0]-a, applied_duration_s=(2*path[active]/(left+right)).sum(),
                applied_force_kn=np.average(-net[active], weights=path[active]))


def metrics(detail):
    rows = []
    for mode, runs in detail.groupby("mode", sort=False):
        splits = [("all", runs), *runs.groupby("phase"), *runs.groupby("traffic"),
                  ("new_driver", runs[runs.new_driver]), ("new_stint", runs[runs.new_stint]),
                  *runs.groupby("driver")]
        for name, group in splits:
            row = dict(mode=mode, group=name, laps=len(group), drivers=group.driver.nunique(),
                       bin_mae_kph=group.bin_mae_kph.mean(), sum_sections_s=group.sum_sections_s.mean(),
                       complete=group.sum_sections_s.count(), braking_laps=group.applied_onset_m.count(),
                       applied_onset_m=group.applied_onset_m.mean(), applied_duration_s=group.applied_duration_s.mean(),
                       applied_force_kn=group.applied_force_kn.mean())
            for column in ("error_20_kph", "error_40_kph", "error_77_kph", "exit_error_kph", "lap_error_s",
                           "t9_error_s", "loss_error_early_kj", "loss_error_middle_kj", "loss_error_late_kj"):
                row[column.replace("error", "mae")] = group[column].abs().mean()
                row[column.replace("error", "bias")] = group[column].mean()
            for column in ("early_drive_kj", "early_retard_kj", "brake_drive_s", "brake_retard_s",
                           "early_projection_kj", "peak_steer_deg", "peak_beta_deg",
                           "lap_deploy_mj", "lap_recovery_mj", "burn_kg"):
                row[column] = group[column].mean()
            rows.append(row)
    return pd.DataFrame(rows)


def score(model, car, laps, samples, modes=MODES):
    train, test = laps[laps.split == "train"], laps[laps.split == "test"]
    drivers = set(train.driver_number)
    stints = set(zip(train.driver_number, train.stint_number, strict=True))
    obs = pd.read_csv(FOLDER/"sections.csv").groupby(LAP_KEY)
    bins = pd.read_csv(FOLDER/"t9/per-lap-bins.csv").groupby(LAP_KEY)
    samples = samples.groupby(LAP_KEY)
    edges, gates = t9_edges(model), planes(model)
    grid, _ = prepare_job(model, car)
    results, sections, curves, power, tyres = [], [], [], [], []
    for mode in (*REFERENCES, *modes):
        for _, group in test.groupby("driver_number"):
            previous = None
            for lap in group.sort_values("lap_number").itertuples():
                pair = (lap.driver_number, lap.lap_number)
                source = trace_path(lap, mode) if mode in REFERENCES else DEST/f"{key(lap)}-{mode}.parquet"
                tr = pd.read_parquet(source)
                previous = audit_transition(lap, tr, previous, car)
                info, curve, sec = score_trace(model, car, lap, tr, mode, obs.get_group(pair),
                                               gates, bins.get_group(pair))
                if sec.error_s.notna().all():
                    np.testing.assert_allclose(sec.error_s.sum(), info["lap_error_s"], atol=1.e-5)
                active = tr.ref_m.between(edges[20], edges[40])
                info.update(**applied_brake(tr, edges),
                            peak_steer_deg=np.rad2deg(tr.steer_rad[active].abs().max()),
                            peak_beta_deg=np.rad2deg(tr.beta_rad[active].abs().max()),
                            exit_error_kph=sec.loc[sec.section == "T9", "exit_kph_error"].item(),
                            bin_mae_kph=curve.error_kph.abs().mean(),
                            sum_sections_s=sec.error_s.abs().sum(min_count=len(gates)),
                            new_driver=lap.driver_number not in drivers,
                            new_stint=(lap.driver_number, lap.stint_number) not in stints,
                            traffic="close" if lap.gap_t9_s < CLEAR_AIR_S else "clear",
                            burn_kg=info["fuel_start_kg"]-info["fuel_end_kg"])
                results.append(info)
                curves.append(curve)
                sections.append(sec)
                for row in approach_balance(tr, samples.get_group(pair), edges, lap, car):
                    power.append(dict(mode=mode, driver_number=lap.driver_number, lap_number=lap.lap_number,
                                      phase=lap.phase, **row))
                np.testing.assert_allclose(tr.distance, grid.distance, atol=1.e-6)
                for row in grip_windows(tr, lap, car, grid.straight_mode.to_numpy(), edges):
                    tyres.append(dict(mode=mode, driver_number=lap.driver_number, lap_number=lap.lap_number, **row))
    detail = pd.DataFrame(results)
    if (detail.duplicated(["mode", *LAP_KEY]).any() or len(detail) != (len(REFERENCES)+len(modes))*len(test)
            or detail[["error_77_kph", "t9_error_s", "lap_error_s"]].isna().any().any()):
        raise ValueError("missing or duplicate paired scores")
    prior = pd.read_csv(RESULTS/"laps.csv").query("mode == 'combined'")
    prior = test[LAP_KEY].merge(prior, on=LAP_KEY, how="left", validate="one_to_one")
    prior["error_77_kph"] = prior.prior_77_kph-prior.observed_77_kph
    prior["lap_error_s"] = prior.prior_lap_s-prior.observed_s
    prior["mode"] = "history"
    if prior[["lap_error_s", "error_77_kph"]].isna().any().any():
        raise ValueError("missing history comparator")
    paired = [("predicted", "state")] + [(base, mode) for base in REFERENCES for mode in modes]
    for prefix in ("", "keep_"):
        for a, b in (("pedal", "both"), ("approach", "both"), ("both", "traffic"), ("traffic", "replay")):
            if prefix+a in modes and prefix+b in modes:
                paired.append((prefix+a, prefix+b))
    physical = compare(detail, paired, ("lap_error_s", "t9_error_s", "error_77_kph", "error_20_kph",
                                        "error_40_kph", "exit_error_kph", "bin_mae_kph"))
    history = compare(pd.concat([detail, prior], ignore_index=True), [("history", mode) for mode in modes],
                      ("lap_error_s", "error_77_kph"))
    changes = pd.concat([physical, history], ignore_index=True)
    profile = pd.concat(curves)
    profile = pd.concat([profile, profile.assign(phase="all")]).groupby(["mode", "phase", "bin"]).agg(
        ref_m=("ref_m", "mean"), bias_kph=("error_kph", "mean"), mae_kph=("error_kph", lambda v: v.abs().mean()))
    actions, summary = action_scores(test, samples, edges)
    grip = pd.DataFrame(tyres).groupby(["mode", "window", "axle"], sort=False).agg(
        laps=("lap_number", "count"), mean_usage=("mean_usage", "mean"), peak_usage=("peak_usage", "max"),
        near_limit=("near_limit", "mean"))
    files = dict(laps=detail, profiles=profile.reset_index(), scores=metrics(detail), changes=changes,
                 grip=grip.reset_index(),
                 sections=by_section(pd.concat(sections)), power=pd.DataFrame(power),
                 actions=actions, controls=summary)
    for name, table in files.items():
        table.to_csv(DEST/f"{name}.csv", index=False, float_format="%.8f")
    return files


def plot(files):
    """Display paired gains over the saved T9 forecast, including driver resampling uncertainty."""
    import matplotlib.pyplot as plt

    navy, teal, amber = "#132f48", "#047167", "#b74d20"
    modes = ["keep_approach", "keep_pedal", "keep_both", "keep_traffic", "state",
             "approach", "move", "pedal", "both", "traffic", "replay"]
    labels = ["Extra T8 power", "Predicted pedals", "Power + pedals", "Both + traffic",
              "No T9 correction", "Extra T8 power", "Move existing power", "Predicted pedals",
              "Power + pedals", "Both + traffic", "Recorded timing*"]
    fig, axes = plt.subplots(1, 2, figsize=(11.6, 7.5))
    fig.subplots_adjust(left=.24, right=.94, top=.80, bottom=.17, wspace=.21)
    fig.text(.045, .936, "Barcelona FP2   /   T8 exit and T9 braking", color=navy, weight="bold", fontsize=17)
    fig.text(.045, .88, "Change in mean absolute error versus the saved T9 forecast. Left of zero is better.",
             color=navy, fontsize=11)
    positions = np.r_[np.arange(4), np.arange(5, 12)]
    for label, y in [("Keep energy correction", .822), ("Remove correction", .563)]:
        fig.text(.035, y, label, fontsize=11, weight="bold", color=navy)
    changes = files["changes"].query("baseline == 'predicted'")
    for i, (metric, unit, scale) in enumerate([("error_77_kph", "T9 bin 77   (km/h)", 1.),
                                                ("lap_error_s", "Full lap   (ms)", 1000.)]):
        ax = axes[i]
        data = changes[changes.metric == metric].set_index("candidate").loc[modes]
        ax.axvline(0, color=navy, lw=1.1, ls="--")
        ax.set_title(unit, fontsize=11, color=navy, weight="bold", pad=12)
        for j, row in enumerate(data.itertuples()):
            colour = "#68738d" if modes[j] == "replay" else (teal if row.delta_mae < 0 else amber)
            ax.plot([scale*row.low, scale*row.high], [positions[j]]*2, lw=2, c=colour)
            ax.scatter(row.delta_mae*scale, positions[j], color=colour, s=47, zorder=4)
        ax.set_yticks(positions, labels if i == 0 else [""]*len(labels))
        ax.set_ylim(positions[-1]+.5, -.5)
        ax.tick_params(length=0, pad=8, labelcolor=navy)
        ax.grid(axis="y", lw=.6, color="#dbe1e5")
        ax.set_axisbelow(True)
        ax.spines[:].set_visible(False)
    n = int(changes.laps.iloc[0])
    fig.text(.045, .07, f"{n} matched laps. Lines show 95% ranges from 10,000 driver resamples.",
             color=navy, fontsize=10)
    fig.text(.045, .03, "*Replay uses recorded pedal timing with predicted brake force. Forecasts use earlier data.",
             color=navy, fontsize=10)
    fig.savefig(DEST/"changes.png", dpi=145)
    plt.close(fig)
