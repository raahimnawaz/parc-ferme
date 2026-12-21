"""Barcelona's frozen-model replays and measured S6/S7 field study for the session debrief."""

import numpy as np
import pandas as pd

from ..core.car import G
from ..models import stint_patterns as patterns
from ..paths import REPORTS
from ..sim import barcelona_backtest, compound_grip, pit_exit
from ..sim.barcelona import fuel, load_setup
from ..sim.barcelona_pace import PaceModel
from ..sim.barcelona_sections import section_budget
from ..sim.lapsim import RaceLoads
from ..sim.race_conditions import corner_inputs, load_inputs
from .channels import _pack, grid

FUEL_CASES = ("declining", "fixed_20")
CHANGE = ["corner", "early_timed", "late_timed", "early_split", "late_split", "change_corner_time_s",
          "change_entry_to_apex_s", "change_apex_to_exit_s", "change_apex_kph"]


def replay_trace(lap, length_m, dx):
    """Use the same normalised driven-distance axis as the measured laps in Lap analysis."""
    tr = lap.trace
    driven_m = tr.path_step_m.sum()
    x = tr.driven_distance_m.to_numpy()/driven_m * length_m
    xg = grid(length_m, dx)
    columns = {"t": "t", "v": "v_kph", "thr": "throttle", "brk": "brake", "sm": "straight_mode",
               "dep": "deploy_kw", "reg": "regen_kw", "soc": "soc_mj"}
    if "front_heat_mj" in tr:
        columns["heat"] = "front_heat_mj"
    ch = {}
    for key, col in columns.items():
        values = tr[col].to_numpy()
        end = lap.lap_time if key == "t" else values[0]
        ch[key] = np.interp(xg, np.r_[x, length_m], np.r_[values, end])
    if "heat" in ch:
        ch["heat"] *= 100
    ch["soc"] *= 100
    return _pack(ch)


def race_channels(lap, telemetry):
    tr = lap.trace
    return {"time": lap.lap_time, "harvest_mj": lap.harvest_mj, "deploy_mj": lap.deploy_mj,
            "front_brake_mj": (tr.front_brake_kw * tr.t_step).sum()/1000,
            "cooling_mj": (tr.front_cooling_kw * tr.t_step).sum()/1000,
            "ch": replay_trace(lap, telemetry["L"], telemetry["dx"])}


def longitudinal_g(lap, fraction):
    """Place native solver accelerations on lap fractions before rounding any replay channels."""
    tr = lap.trace
    speed = tr.v_kph.to_numpy()/3.6
    ax = (np.roll(speed, -1)-speed)/tr.t_step.to_numpy()/G
    f = tr.driven_distance_m.to_numpy()/tr.path_step_m.sum()
    return np.interp(fraction, f, ax, period=1.)


def replays(selected, telemetry, setup, conditions, pace, *, acceleration=None):
    cal, line, zones = setup
    if cal.path is None:
        raise ValueError("Barcelona replay requires the revised path calibration")
    result = {}
    for code, driver in telemetry["laps"].items():
        laps = selected[selected.driver.eq(code)]
        result[code] = {}
        if laps.empty:
            continue
        fastest = laps[laps.lap_number.eq(driver["fastest"]["lap"])]
        typical = laps.loc[[(laps.lap_time-driver["typical"]["time"]).abs().idxmin()]]
        for mode, match in (("fastest", fastest), ("typical", typical)):
            if match.empty:
                continue
            r = match.iloc[0]
            kg = float(fuel(r.lap_number))
            weather = conditions.loc[r.driver_number, r.lap_number]
            previous = cal.lap(line, zones, r.team, r.tyre_age, kg, revision="race", conditions=weather)
            lap = cal.lap(line, zones, r.team, r.tyre_age, kg, revision="calibrated", conditions=weather)
            if acceleration is not None:
                fraction = grid(telemetry["L"], telemetry["dx"])/telemetry["L"]
                acceleration[code, int(r.lap_number)] = longitudinal_g(lap, fraction)
            baseline = cal.lap(line, zones, r.team, r.tyre_age, kg)
            gaps = corner_inputs(weather, len(cal.path.corner_m))
            result[code][mode] = {"lap": int(r.lap_number), "age": int(r.tyre_age), "compound": r.compound,
                                  "fuel_kg": kg, "pace": lap.lap_time + pace.seconds(match)[0],
                                  **race_channels(lap, telemetry),
                                  "previous": race_channels(previous, telemetry),
                                  "air_c": weather.air_temperature, "hpa": weather.pressure,
                                  "humidity": weather.humidity,
                                  "close_corners": (gaps < 2).sum(), "covered_corners": np.isfinite(gaps).sum(),
                                  "finish_fuel_kg": float(fuel(r.lap_number+1)),
                                  "path": {"time": baseline.lap_time, "ch": replay_trace(baseline, telemetry["L"],
                                                                                       telemetry["dx"])}}
    return result


def stint_data(phase, changes, windows):
    sets = {}
    for (driver, stint, compound), g in phase.groupby(patterns.SET):
        laps = {int(r.lap_number): {"age": r.tyre_age, "fuel": round(float(fuel(r.lap_number)), 2)}
                for r in g.drop_duplicates("lap_number").itertuples()}
        sets.setdefault(driver, {})[int(stint)] = {"compound": compound, "laps": laps, "changes": {}}
    for (driver, stint, traffic), g in changes.groupby(["driver", "stint", "traffic"]):
        sets[driver][stint]["changes"][traffic] = g[CHANGE].round(3).values.tolist()
    for (driver, stint, number, case), g in windows[windows.fuel_case.isin(FUEL_CASES)].groupby(
            ["driver", "stint", "lap_number", "fuel_case"], sort=False):
        cols = ["corner", "brake_work_low_mj", "brake_work_high_mj", "conditional_friction_low_mj",
                "conditional_friction_high_mj"]
        values = g[cols].round(3).copy()
        values["interrupted"] = g.gap_before | g.gap_after
        sets[driver][stint]["laps"][number][case] = values.values.tolist()
    return sets


def front_heat_summary(trace, start_mj):
    """Carry the linear cooling model across timing lines using the periodic replay as a reference."""
    heat = trace.front_heat_mj.to_numpy()
    delta = 0. if start_mj is None else start_mj - heat[0]
    # Two trajectories receiving the same braking power differ only by their decaying initial heat.
    half_distance = RaceLoads.cooling_half_distance_m
    carried = heat + delta * np.exp2(-trace.driven_distance_m.to_numpy() / half_distance)
    finish = heat[0] + delta * np.exp2(-trace.path_step_m.sum() / half_distance)
    return max(carried.max(), finish), finish


def stint_trends(timeline, selected, setup, conditions):
    cal, line, zones = setup
    confirmed = selected.set_index(["driver", "lap_number"])
    loss_by_age, result = {}, {}
    fresh = cal.car(None, 0, 0., age_weight=cal.path.age_weight).mu
    for driver, records in timeline.items():
        series = result[driver] = {}
        finish, previous_lap = None, None
        for record in sorted(records, key=lambda row: row["lap"]):
            n, age = record["lap"], record["age"]
            if pd.isna(record["stint"]) or pd.isna(age) or age < 0:
                continue
            if age not in loss_by_age:
                grip = cal.car(None, age, 0., age_weight=cal.path.age_weight).mu
                loss_by_age[age] = round(100 * (1 - grip / fresh), 5)
            point = series[n] = {"grip_loss_pct": loss_by_age[age]}
            if not record["green"] or (driver, n) not in confirmed.index:
                continue
            row = confirmed.loc[driver, n]
            lap = cal.lap(line, zones, row.team, row.tyre_age, fuel(n), revision="calibrated",
                          conditions=conditions.loc[row.driver_number, n])
            peak, finish = front_heat_summary(lap.trace, finish if previous_lap == n - 1 else None)
            point.update(peak_mj=round(peak, 5), finish_mj=round(finish, 5))
            previous_lap = n
    return result


def assemble(session, telemetry, timeline, out, phase, changes, windows, roster, *, acceleration=None):
    selected = barcelona_backtest.split_laps(session)
    setup, conditions = load_setup(out / "setup.npz"), load_inputs(out)
    sims = replays(selected, telemetry, setup, conditions, PaceModel.load(out / "stint_pace.json"),
                   acceleration=acceleration)
    scores = pd.read_csv(out / "scores.csv")
    scores = scores[scores.metric.isin(["lap_s", "work_mj", "lap_change_s"]) &
                    scores.model.isin(["current", "combined", "fixed", "race", "calibrated", "pace",
                                        "published_physics", "published_pace", "calibrated_same_laps",
                                        "pace_same_laps"])]
    pred = pd.read_csv(out / "lap_predictions.csv")
    ham = pred[pred.driver.eq("HAM") & pred.lap_number.eq(44)].iloc[0]
    replay = sims["HAM"]["fastest"]
    actual = [replay["time"], replay["previous"]["time"], replay["path"]["time"], replay["pace"]]
    if not np.allclose(actual, [ham.calibrated, ham.race, ham.fixed, ham.pace], rtol=0, atol=1e-6):
        raise ValueError("Hamilton's replay and held-out model prediction disagree")
    others = changes[~changes.driver.isin(["HAM", "LEC"])]
    tyres = patterns.tyre_summary(others)
    tyres = tyres[tyres.metric.eq("change_corner_time_s") & tyres.corner.isin([5, 6, 10, 12])]
    brakes = patterns.pair_summary(patterns.brake_pairs(windows[~windows.driver.isin(["HAM", "LEC"])]))
    brake = brakes[brakes.a.eq(10) & brakes.b.eq(7) & brakes.fuel_case.eq("fixed_20")].iloc[0]
    non_ferrari = phase[~phase.driver.isin(["HAM", "LEC"])]
    resets = patterns.tyre_resets(non_ferrari, roster)
    resets = resets.loc[resets.traffic.eq("all"), "change_corner_time_s"]
    work_change = patterns.braking_changes(windows, non_ferrari)
    fuel_change = work_change.groupby("fuel_case").change_brake_work_low_mj.agg(["count", "median"])
    budget = section_budget(pred, pd.read_csv(out / "section_predictions.csv"))
    budget = budget.loc[budget["sample"].eq("HAM 44"), ["section", "combined", "fixed", "race", "calibrated"]]
    training = pd.read_csv(out / "training_race_fit.csv")
    stints = pd.read_csv(out / "stint_changes.csv")
    final = stints[stints.split.eq("stint") & stints.metric.eq("lap")]
    final_laps = pred[pred.split.eq("stint")]
    path_gap = (final_laps.calibrated - final_laps.fixed).median()
    closer = ((final.pace - final.measured).abs() < (final.calibrated - final.measured).abs()).sum()
    change_cols = ["driver", "compound", "measured", "fixed", "calibrated", "pace"]
    return {"compound_grip": compound_grip.study(selected, setup, conditions, out),
            "pit_exit": pit_exit.study(session, selected),
            "replay_car": {"mu": setup[0].field_mu, "cla": setup[0].field_cla,
                           "laps": int(selected.split.eq("train").sum())},
            "phase_backtest": phase_backtest(),
            "median_final_time_added_s": path_gap, "final_changes_improved": int(closer),
            "final_sections": pd.read_csv(out / "final_sections.csv").to_dict("records"),
            "final_changes": final[change_cols].to_dict("records"),
            "pace_validation": pd.read_csv(out / "training_pace.csv").to_dict("records"),
            "race_fit": training[training.selected].iloc[0].to_dict(),
            "conditions": pd.read_csv(out / "condition_summary.csv").to_dict("records"),
            "ham_sections": budget.to_dict("records"), "replays": sims, "sets": stint_data(phase, changes, windows),
            "trends": stint_trends(timeline, selected, setup, conditions), "scores": scores.to_dict("records"),
            "ham44": ham[["lap_time", "current", "combined", "fixed", "race", "calibrated", "pace"]].to_dict(),
            "tyres": tyres.to_dict("records"), "brakes": brake.to_dict(),
            "tyre_resets": {"count": len(resets), "faster": resets.lt(0).sum(), "median_s": resets.median()},
            "braking_change": fuel_change.to_dict("index"),
            "green_laps": phase[patterns.LAP].drop_duplicates().shape[0]}


def phase_backtest():
    """Embed completed comparison summaries in the debrief snapshot."""
    summaries = {}
    for key, label in ((11307, "Barcelona"), (11315, "Spielberg")):
        path = REPORTS / str(key) / "s6_phase_backtest_summary.csv"
        if path.is_file():
            summaries[label] = pd.read_csv(path).to_dict("records")
    return summaries


def study(session, telemetry, timeline, *, acceleration=None):
    out = REPORTS / str(session.key) / "lap_backtest"
    barcelona_backtest.run(session, out)
    phase, windows, roster = patterns.measure(session, fuel_cases=FUEL_CASES)
    return assemble(session, telemetry, timeline, out, phase, patterns.tyre_changes(phase), windows, roster,
                    acceleration=acceleration)
