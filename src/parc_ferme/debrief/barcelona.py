"""Barcelona's frozen-model replays and measured S6/S7 field study for the session debrief."""

import numpy as np
import pandas as pd

from ..models import stint_patterns as patterns
from ..paths import REPORTS
from ..sim import barcelona_backtest
from ..sim.barcelona import fuel, load_setup
from ..sim.barcelona_sections import section_budget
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
    ch = {}
    for key, col in columns.items():
        values = tr[col].to_numpy()
        end = lap.lap_time if key == "t" else values[0]
        ch[key] = np.interp(xg, np.r_[x, length_m], np.r_[values, end])
    ch["soc"] *= 100
    return _pack(ch)


def replays(session, telemetry, setup):
    cal, line, zones = setup
    if cal.path is None:
        raise ValueError("Barcelona replay requires the revised path calibration")
    selected = barcelona_backtest.split_laps(session)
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
            lap = cal.lap(line, zones, r.team, r.tyre_age, kg)
            result[code][mode] = {"lap": int(r.lap_number), "age": int(r.tyre_age), "compound": r.compound,
                                  "fuel_kg": kg, "time": lap.lap_time, "harvest_mj": lap.harvest_mj,
                                  "deploy_mj": lap.deploy_mj, "ch": replay_trace(lap, telemetry["L"], telemetry["dx"])}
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


def assemble(session, telemetry, out, phase, changes, windows, roster):
    sims = replays(session, telemetry, load_setup(out / "setup.npz"))
    scores = pd.read_csv(out / "scores.csv")
    scores = scores[scores.metric.isin(["lap_s", "work_mj", "lap_change_s"]) &
                    scores.model.isin(["current", "combined", "fixed"])]
    pred = pd.read_csv(out / "lap_predictions.csv")
    ham = pred[pred.driver.eq("HAM") & pred.lap_number.eq(44)].iloc[0]
    if not np.isclose(sims["HAM"]["fastest"]["time"], ham.fixed, rtol=0, atol=1e-6):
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
    budget = budget.loc[budget["sample"].eq("HAM 44"), ["section", "combined", "fixed"]]
    return {"ham_sections": budget.to_dict("records"), "replays": sims, "sets": stint_data(phase, changes, windows),
            "scores": scores.to_dict("records"), "ham44": ham[["lap_time", "current", "combined", "fixed"]].to_dict(),
            "tyres": tyres.to_dict("records"), "brakes": brake.to_dict(),
            "tyre_resets": {"count": len(resets), "faster": resets.lt(0).sum(), "median_s": resets.median()},
            "braking_change": fuel_change.to_dict("index"),
            "green_laps": phase[patterns.LAP].drop_duplicates().shape[0]}


def study(session, telemetry):
    out = REPORTS / str(session.key) / "lap_backtest"
    barcelona_backtest.run(session, out)
    phase, windows, roster = patterns.measure(session, fuel_cases=FUEL_CASES)
    return assemble(session, telemetry, out, phase, patterns.tyre_changes(phase), windows, roster)
