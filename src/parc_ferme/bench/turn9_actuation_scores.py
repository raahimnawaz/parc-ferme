"""Independent scoring and retrospective traffic audit for the T9 actuator trials."""

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from ..models.pace import CLEAR_AIR_S
from ..session import Session
from .barcelona_fp2 import FP2
from .barcelona_section_trials import planes
from .sensors import FOLDER, t9_edges
from .turn9_actuation import CONTROL, OUT, TRIALS
from .turn9_approach import DEST
from .turn9_approach_scores import applied_brake, grip_windows, metrics
from .turn9_controls import key, overlap, prepare_job
from .turn9_stint import audit_transition, by_section, compare, score_trace, trace_path
from .turn9_traffic import measured_traffic, pedal_review, review_errors


def braking_work(tr, car, edges):
    """Account for motor absorption before efficiency, electrical storage and residual friction work."""
    v = tr.speed_ms.to_numpy()
    dt = tr.dt_s.to_numpy()[:-1]
    path = .5*(v[1:]+v[:-1])*dt
    front = np.maximum(0., -tr.front_kn.to_numpy()[:-1])*path
    rear = np.maximum(0., -tr.rear_kn.to_numpy()[:-1])*path
    stored = tr.recovered_mj.to_numpy()[:-1]*1000
    absorbed = stored/car.regen_eff
    if ((absorbed > rear+1.e-4).any() or (absorbed > dt*car.mguk_w/1000+1.e-4).any()
            or ("regen_limit_kw" in tr and (absorbed > dt*tr.regen_limit_kw.to_numpy()[:-1]+1.e-4).any())):
        raise ValueError("recovery exceeds motor, requested or available rear brake work")
    friction = front+np.maximum(0., rear-absorbed)
    np.testing.assert_allclose(friction+absorbed, np.maximum(0., -tr.net_kn.to_numpy()[:-1])*path, atol=1.e-4)
    w = overlap(tr.ref_m.to_numpy(), edges[20], edges[40])
    return dict(front_friction_kj=w@front, rear_friction_kj=w@(friction-front), friction_kj=w@friction,
                regen_absorbed_kj=w@absorbed, stored_kj=w@stored, conversion_loss_kj=w@(absorbed-stored))


def collect(model, car, laps, modes):
    """Recheck every driver history and compare each forecast to fixed timing and speed observations."""
    test = laps[laps.split == "test"]
    train = laps[laps.split == "train"]
    seen = set(train.driver_number)
    stints = set(zip(train.driver_number, train.stint_number, strict=True))
    observations = pd.read_csv(FOLDER/"sections.csv").groupby(LAP_KEY)
    bins = pd.read_csv(FOLDER/"t9/per-lap-bins.csv").groupby(LAP_KEY)
    edges, gates = t9_edges(model), planes(model)
    grid, _ = prepare_job(model, car)
    rows, curves, parts, grip = [], [], [], []
    for mode in modes:
        for _, group in test.groupby("driver_number"):
            previous = None
            for lap in group.sort_values("lap_number").itertuples():
                pair = (lap.driver_number, lap.lap_number)
                folder = DEST if mode == CONTROL else OUT
                source = trace_path(lap, mode) if mode == "predicted" else folder/f"{key(lap)}-{mode}.parquet"
                tr = pd.read_parquet(source)
                previous = audit_transition(lap, tr, previous, car)
                np.testing.assert_allclose(tr.distance, grid.distance, atol=1.e-6)
                info, curve, section = score_trace(model, car, lap, tr, mode, observations.get_group(pair),
                                                   gates, bins.get_group(pair))
                if section.error_s.notna().all():
                    np.testing.assert_allclose(section.error_s.sum(), info["lap_error_s"], atol=1.e-5)
                active = tr.ref_m.between(edges[20], edges[40])
                if mode in ("slip", "all"):
                    if (tr.beta_rad.abs() > tr.beta_cap_rad+1.e-6).any():
                        raise ValueError("body sideslip exceeds forecast bound")
                info.update(**applied_brake(tr, edges), **braking_work(tr, car, edges),
                            peak_steer_deg=np.rad2deg(tr.steer_rad[active].abs().max()),
                            peak_beta_deg=np.rad2deg(tr.beta_rad[active].abs().max()),
                            max_t9_beta_deg=np.rad2deg(tr.beta_rad[tr.ref_m.between(edges[0], edges[-1])].abs().max()),
                            exit_error_kph=section.loc[section.section == "T9", "exit_kph_error"].item(),
                            bin_mae_kph=curve.error_kph.abs().mean(),
                            sum_sections_s=section.error_s.abs().sum(min_count=len(gates)),
                            new_driver=lap.driver_number not in seen,
                            new_stint=(lap.driver_number, lap.stint_number) not in stints,
                            traffic="close" if lap.gap_t9_s < CLEAR_AIR_S else "clear",
                            burn_kg=info["fuel_start_kg"]-info["fuel_end_kg"])
                np.testing.assert_allclose(info["early_retard_kj"], info["friction_kj"]+info["regen_absorbed_kj"],
                                           atol=1.e-4)
                rows.append(info)
                curves.append(curve)
                parts.append(section)
                for window in grip_windows(tr, lap, car, grid.straight_mode.to_numpy(), edges):
                    grip.append(dict(mode=mode, driver_number=lap.driver_number, lap_number=lap.lap_number, **window))
    detail = pd.DataFrame(rows)
    if (len(detail) != len(test)*len(modes) or detail.duplicated(["mode", *LAP_KEY]).any()
            or detail[["error_77_kph", "lap_error_s", "t9_error_s"]].isna().any().any()):
        raise ValueError("incomplete forecast pairs")
    return detail, pd.concat(curves), pd.concat(parts), pd.DataFrame(grip)


def score(model, car, laps):
    modes = ("predicted", CONTROL, *TRIALS)
    detail, curves, parts, grip = collect(model, car, laps, modes)
    pairs = [(base, mode) for base in ("predicted", CONTROL) for mode in TRIALS]
    pairs.extend((name, "all") for name in TRIALS if name != "all")
    changes = compare(detail, pairs, ("error_77_kph", "lap_error_s", "t9_error_s", "bin_mae_kph", "exit_error_kph"))
    bins = pd.concat([curves, curves.assign(phase="all")]).groupby(["mode", "phase", "bin"]).agg(
        bias_kph=("error_kph", "mean"), mae_kph=("error_kph", lambda x: x.abs().mean()), ref_m=("ref_m", "mean"))
    files = dict(scores=metrics(detail), laps=detail, comparisons=changes, sections=by_section(parts),
                 bins=bins.reset_index(), grip=grip)
    # Only now read actual relative positions and recorded pedal use for residual analysis.
    test = laps[laps.split == "test"]
    session = Session(FP2)
    field = measured_traffic(model, session, test)
    pedals = pedal_review(test, field, session.car_data)
    files.update(field=field, pedals=pedals)
    files.update(review_errors(detail, parts, field, pedals))
    for name, table in files.items():
        table.to_csv(OUT/(name+".csv"), index=False, float_format="%.8f")
    print(files["scores"].query("group == 'all'")[["mode", "mae_77_kph", "lap_mae_s", "bin_mae_kph",
                                                    "peak_beta_deg", "peak_steer_deg"]].round(5).to_string(index=False))
    return files


def plot(files):
    """Show paired actuator changes and measured gaps before the new brake schedules."""
    import matplotlib.pyplot as plt

    navy, teal, orange, gold = "#122f47", "#04766e", "#bc4923", "#be831b"
    fig, (left, right) = plt.subplots(1, 2, figsize=(12.4, 5.6), gridspec_kw={"width_ratios": [1, 1.25]})
    fig.subplots_adjust(left=.156, right=.965, bottom=.25, top=.74, wspace=.34)
    fig.text(.05, .91, "Barcelona FP2   /   Turn 9, bin 77", fontsize=18, weight="bold", color=navy)
    fig.text(.05, .836, "55 matched laps   •   Previous best pedal forecast as the control",
             fontsize=11, color=navy)
    change = files["comparisons"]
    effects = change[(change.baseline == CONTROL) & (change.metric == "error_77_kph")]
    for i, point in enumerate(effects.set_index("candidate").loc[list(TRIALS)].itertuples()):
        colour = teal if point.delta_mae < 0 else orange
        left.plot([point.low, point.high], [i, i], color=colour, lw=2)
        left.scatter(point.delta_mae, i, s=47, color=colour, zorder=4)
    left.axvline(0., color=navy, ls="--", lw=1.)
    left.set_yticks(range(6), ["Throttle release", "Torque decay", "Regeneration", "Mechanical brakes",
                              "Sideslip limit", "All five"])
    left.set_ylim(5.55, -.55)
    left.set_xlabel("Change in mean absolute error (km/h)", color=navy, labelpad=10)
    left.set_title("Left of zero is better", weight="bold", color=navy, fontsize=11, pad=12)
    field = pd.read_csv(OUT/"field.csv", dtype={"gate": str})
    laps = files["laps"].query("mode == 'all'").merge(field.query("gate == '20'")[LAP_KEY+["gap_s"]],
                                                     on=LAP_KEY, validate="one_to_one")
    right.axhline(0, color=navy, lw=1.)
    right.axvspan(0, 2, color="#f8eada", alpha=.75)
    for row in laps.itertuples():
        colour = orange if row.gap_s < 1 else gold if row.gap_s < 2 else teal
        right.scatter(min(9., row.gap_s), row.error_77_kph, color=colour, s=34, edgecolor="white", lw=.5, zorder=3)
        if (row.driver, row.lap_number) in {("GAS", 22), ("HAD", 26), ("PER", 25)}:
            right.annotate(f"{row.driver} {row.lap_number}", (row.gap_s, row.error_77_kph),
                           xytext=(6, 4) if row.gap_s < 2 else (-8, 4), textcoords="offset points",
                           ha="left" if row.gap_s < 2 else "right", fontsize=9, color=navy, weight="bold")
    right.set_xlim(-.18, 9.3)
    right.set_ylim(laps.error_77_kph.min()-1.7, laps.error_77_kph.max()+3.)
    right.set_xticks([0, 1, 2, 4, 6, 8, 9], ["0", "1", "2", "4", "6", "8", "9+"])
    right.set_xlabel("Measured gap ahead at bin 20 (s)", color=navy, labelpad=10)
    right.set_ylabel("Simulated minus measured (km/h)", color=navy)
    right.set_title("All five changes together", weight="bold", color=navy, fontsize=11, pad=12)
    for ax in (left, right):
        ax.spines[:].set_visible(False)
        ax.grid(axis="y", color="#d7dfe4", lw=.6)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=7, labelcolor=navy)
    fig.text(.05, .069, "Lines show 95% ranges from 10,000 driver resamples. Shading marks gaps under two seconds.",
             fontsize=10, color=navy)
    fig.savefig(OUT/"trials.png", dpi=145)
    plt.close(fig)
