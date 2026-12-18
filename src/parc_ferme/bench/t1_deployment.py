"""Transfer the energy-optimal deployment pattern to the held-out Barcelona race replay."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator
from scipy.optimize import brentq

from ..core.ers import deploy_fraction_array
from ..laps import LAP_KEY
from ..session import Session
from ..sim.barcelona import fuel, load_setup
from ..sim.barcelona_backtest import split_laps
from ..sim.barcelona_sections import section_observations
from ..sim.lapsim import VMAX, _flows, _path_steps, simulate
from ..sim.optimal_energy import EnergyLap
from .energy_split import line_speed, sections

FUEL = (6., 38., 70.)
AGE = (1., 15., 30.)
START = "Start to T1 braking"


def duty_map(trace, line, limit_kw):
    """Sample the solver's positive electrical duty at the midpoints of the QSS grid."""
    v = np.maximum(trace.entry_kph, trace.exit_kph).to_numpy()/3.6
    cap = limit_kw*deploy_fraction_array(v)
    power = np.maximum(0., trace.electric_kw.to_numpy())
    duty = np.divide(power, cap, out=np.zeros_like(cap), where=cap > 0.)
    duty = np.clip(duty, 0., trace.zone_limit_kw.to_numpy()/limit_kw)
    mid = (line.lap_distance(line.s)+.5*line.ds) % line.length
    knots = trace.line_m.to_numpy()
    if (not len(knots) or knots[0] != 0 or not np.isfinite(knots).all() or knots[-1] >= line.length
            or np.any(np.diff(knots) <= 0) or not np.isfinite(duty).all()):
        raise ValueError("invalid policy mesh")
    return duty[knots.searchsorted(mid, side="right")-1]


def policy_grid(cal, line, zones):
    """Keep the race replay's field drag and fit no parameters to the scored laps."""
    car = cal.car("", cal.reference_age, 35.)
    plans, records = [], []
    for kg, age in product(FUEL, AGE):
        plan = EnergyLap(cal, line, zones, kg, age)
        stats, trace = plan.solve(car.cda_straight)
        if abs(stats["deploy_mj"]-stats["recover_mj"]) > 1.e-5:
            raise ValueError("map source is not periodic")
        plans.append(duty_map(trace, line, car.mguk_w/1000))
        records.append(dict(fuel_kg=kg, tyre_age=age, **stats))
    grid = np.asarray(plans).reshape(len(FUEL), len(AGE), -1)
    return RegularGridInterpolator((FUEL, AGE), grid), pd.DataFrame(records)


def balance_recovery(lap, car):
    """Replace a small excess of rear recovery with equal wheel work from rear friction brakes."""
    surplus = lap.harvest_mj-lap.deploy_mj
    if not 0. < surplus <= .002 or lap.deploy_mj <= 0:
        raise ValueError("unexpected recovery adjustment")
    tr = lap.trace.copy()
    tr["unused_recovery_kw"] = tr.regen_kw*(surplus/lap.harvest_mj)
    tr["regen_kw"] -= tr.unused_recovery_kw
    tr["rear_friction_kw"] += tr.unused_recovery_kw/car.regen_eff
    soc = np.r_[0., ((tr.regen_kw-tr.deploy_kw)*tr.t_step/1000.).cumsum()]
    if np.ptp(soc) > car.rules["power_unit"]["energy_store_mj"]:
        raise ValueError("battery excursion exceeds store")
    tr["soc_mj"] = soc[:-1]-soc.min()
    return replace(lap, trace=tr, harvest_mj=float(tr.regen_kw@tr.t_step/1000.), soc_swing_mj=float(np.ptp(soc)))


def balanced_lap(line, car, zones, brakes, steps, loads, duty, *, allow_spill=False):
    """Apply one common multiplier to the policy, balancing the replay's own rear recovery."""
    if np.shape(duty) != line.s.shape or not np.isfinite(duty).all() or np.any((duty < 0.) | (duty > 1.)):
        raise ValueError("invalid deployment fractions")
    ds, grade = _path_steps(line, steps)
    cap = car.rules["power_unit"]["harvest_per_lap_mj"]

    def difference(scale):
        trial = replace(loads, deploy_map=scale*duty)
        flow = _flows(line, car, zones, VMAX, brakes, ds, grade, loads=trial)
        spent = flow["deploy_kw"]@flow["t_step"]/1000
        recovered = flow["regen_kw"]@flow["t_step"]/1000
        return spent-min(recovered, cap)

    scale = brentq(difference, 0., 1., xtol=1.e-8)
    lap = simulate(line, car, zones, v_star=VMAX, braking_model=brakes, step_m=steps,
                   loads=replace(loads, deploy_map=scale*duty))
    if allow_spill and abs(lap.deploy_mj-lap.harvest_mj) > 1.e-5:
        # The binary aero switch can jump across zero. Verify the bracket before using the lower side.
        lo, hi = scale-1.e-7, scale+1.e-7
        if not (loads.rear_recovery and 0. < lo < hi < 1. and difference(lo) < 0. < difference(hi)):
            raise ValueError("energy imbalance without a bracketed switch")
        scale = lo
        lap = simulate(line, car, zones, v_star=VMAX, braking_model=brakes, step_m=steps,
                       loads=replace(loads, deploy_map=scale*duty))
        lap = balance_recovery(lap, car)
    if abs(lap.deploy_mj-lap.harvest_mj) > 1.e-5 or lap.deploy_mj > cap+1.e-5:
        raise ValueError("mapped lap failed energy audit")
    return lap, scale


def draw(folder, out):
    """Replay each lap twice and retain every model clock, energy balance and speed at the gates."""
    name = folder.name
    cal, line, zones = load_setup(folder/"setup.npz")
    gates = pd.read_csv(folder/"section_geometry.csv")
    conditions = pd.read_csv(folder/"race_conditions.csv").set_index(LAP_KEY)
    observed = pd.read_csv(folder/"section_predictions.csv")
    laps = pd.read_csv(folder/"lap_predictions.csv")
    if laps.duplicated(LAP_KEY).any() or laps.groupby("split").size().to_dict() != {"driver": 279, "stint": 214}:
        raise ValueError("unexpected Barcelona race cohort")
    policy, grid = policy_grid(cal, line, zones)
    print("Solved", name, "maps", flush=True)
    data, clocks = [], []
    for row in laps.itertuples():
        weather = conditions.loc[(row.driver_number, row.lap_number)]
        kg = fuel(row.lap_number)
        path, car, brakes, steps, loads = cal.setup(
            line, row.team, row.tyre_age, kg, revision="race", conditions=weather)
        base = simulate(path, car, zones, braking_model=brakes, step_m=steps, loads=loads)
        np.testing.assert_allclose(base.lap_time, row.race, atol=1.e-6, rtol=0.)
        mapped, scale = balanced_lap(path, car, zones, brakes, steps, loads, policy((kg, row.tyre_age)))
        for mode, lap in (("speed", base), ("map", mapped)):
            ident = dict(driver_number=row.driver_number, lap_number=row.lap_number, draw=name, mode=mode)
            tr = lap.trace
            if abs(lap.deploy_mj-lap.harvest_mj) > 1.e-4:
                raise ValueError("unbalanced electrical flows")
            times = sections(lap, line.length, gates).assign(**ident)
            times["model_exit_kph"] = np.interp(gates.end, tr.distance, tr.v_kph, period=line.length)
            np.testing.assert_allclose(times.time_s.sum(), lap.lap_time, atol=1.e-7)
            data.append(dict(**ident, split=row.split, driver=row.driver, measured_s=row.lap_time,
                             predicted_s=lap.lap_time, error_s=lap.lap_time-row.lap_time,
                             scale=scale if mode == "map" else np.nan, line_kph=line_speed(lap, line.length),
                             threshold_kph=base.deploy_below_kph, deployed_mj=lap.deploy_mj,
                             recovered_mj=lap.harvest_mj, swing_mj=lap.soc_swing_mj))
            clocks.append(times)
    raw = pd.concat(clocks, ignore_index=True)
    cols = [*LAP_KEY, "section", "split", "observed_s", "entry_kph", "exit_kph", "race"]
    part = raw.merge(observed[cols], on=[*LAP_KEY, "section"], validate="many_to_one")
    if len(part) != len(raw):
        raise ValueError("missing section rows")
    old = part[part["mode"] == "speed"]
    np.testing.assert_allclose(old.time_s, old.race, atol=1.e-6, rtol=0.)
    part["error_s"] = part.time_s-part.observed_s
    grid.assign(draw=name).to_csv(out/f"{name}-grid.csv", index=False)
    pd.DataFrame(data).to_csv(out/f"{name}-laps.csv", index=False)
    part.to_csv(out/f"{name}-sections.csv", index=False)
    print("Checked", name, len(data), "laps", flush=True)
    return name


def summarise(laps, parts):
    """Score each split and draw first so repeated line draws do not inflate the lap count."""
    group = ["split", "draw", "mode"]
    index = [*group, *LAP_KEY]
    if laps.duplicated(index).any() or parts.duplicated([*index, "section"]).any():
        raise ValueError("duplicate lap or section")
    expected = laps.groupby([*LAP_KEY, "split"]).size()
    if not expected.eq(2*laps.draw.nunique()).all() or set(laps["mode"]) != {"speed", "map"}:
        raise ValueError("unpaired holdouts")
    if (len(parts) != 11*len(laps) or parts.section.nunique() != 11
            or not parts.groupby(index).size().reindex(laps.set_index(index).index).eq(11).all()):
        raise ValueError("incomplete section table")
    sections_by_draw = parts.groupby([*group, "section"]).agg(
        timed=("error_s", "count"), bias_s=("error_s", "mean"), mae_s=("error_s", lambda x: x.abs().mean()),
        deploy_mj=("deploy_mj", "mean"), recovery_mj=("regen_mj", "mean")).reset_index()
    timing = parts[parts.section == START][index+["entry_kph", "exit_kph", "model_exit_kph"]]
    paired = laps.merge(timing, on=index, how="left", validate="one_to_one")
    paired["line_error"] = paired.line_kph-paired.entry_kph
    paired["exit_error"] = paired.model_exit_kph-paired.exit_kph
    paired["line_on_measured"] = paired.line_kph.where(paired.entry_kph.notna())
    paired["exit_on_measured"] = paired.model_exit_kph.where(paired.exit_kph.notna())
    paired["balance_mj"] = (paired.deployed_mj-paired.recovered_mj).abs()
    summary = paired.groupby(group).agg(
        laps=("error_s", "size"), lap_bias_s=("error_s", "mean"), lap_mae_s=("error_s", lambda x: x.abs().mean()),
        line_n=("entry_kph", "count"), line_kph=("line_on_measured", "mean"), actual_line=("entry_kph", "mean"),
        line_mae=("line_error", lambda x: x.abs().mean()), exit_kph=("exit_on_measured", "mean"),
        actual_exit=("exit_kph", "mean"), exit_mae=("exit_error", lambda x: x.abs().mean()),
        deployed_mj=("deployed_mj", "mean"), balance_max_mj=("balance_mj", "max"), swing_max_mj=("swing_mj", "max"))
    summary["section_sum_s"] = sections_by_draw.groupby(group).bias_s.agg(lambda x: x.abs().sum())
    if summary.isna().any().any() or sections_by_draw.isna().any().any():
        raise ValueError("missing timing or energy comparison")
    return summary.reset_index(), sections_by_draw


def checks(summary, detail):
    """Predeclared S9 checks for the unseen-driver split, over the same eight line-search draws."""
    table = detail[detail.split == "driver"].pivot(index=["section", "draw"], columns="mode", values="bias_s")
    by_section = table.groupby(level="section")
    test = by_section.agg(lambda x: x.abs().mean())
    test["allowed_s"] = by_section.speed.max()-by_section.speed.min()
    test["worse_s"] = test["map"]-test.speed
    test["within_range"] = test.worse_s <= test.allowed_s
    drivers = summary[summary.split == "driver"].groupby("mode").mean(numeric_only=True)
    line = (drivers.line_kph-drivers.actual_line).abs()
    verdict = dict(below_reference=bool(drivers.loc["map", "section_sum_s"] < 1.666),
                   closer_at_line=bool(line["map"] < line.speed), within_ranges=bool(test.within_range.all()))
    return test.reset_index(), verdict


def profile(folder, out):
    """Locate the speed divergence on draw zero, using the same supported laps at every station."""
    cal, line, zones = load_setup(folder/"setup.npz")
    first = pd.read_csv(folder/"section_geometry.csv").iloc[0]
    assert first.section == START
    edges = np.linspace(0., first.end, 101)
    gates = pd.DataFrame(dict(section=np.arange(1, 102), end=np.r_[edges[1:], line.length]))
    session = Session(11307)
    held = split_laps(session).query("split == 'driver'")
    obs = section_observations(session, SimpleNamespace(line=line), held, gates, controls=True)
    obs = obs[obs.section <= 100]
    speeds = obs.pivot(index=LAP_KEY, columns="section", values="exit_kph")
    speeds[0] = obs[obs.section == 1].set_index(LAP_KEY).entry_kph
    speeds = speeds.sort_index(axis=1).dropna()
    if speeds.empty:
        raise ValueError("no fully supported T1 approaches")
    pedals = obs.set_index(LAP_KEY).loc[speeds.index].groupby("section")[["brake_on_pct", "full_throttle_pct"]].mean()
    fitted = pd.read_csv(out/f"{folder.name}-laps.csv").set_index([*LAP_KEY, "mode"])
    conditions = pd.read_csv(folder/"race_conditions.csv").set_index(LAP_KEY)
    policy, _ = policy_grid(cal, line, zones)
    result = pd.DataFrame(dict(distance_m=edges, laps=len(speeds), observed_kph=speeds.mean()))
    drivers = held.set_index(LAP_KEY)
    simulated = {"speed": [], "map": []}
    for key in speeds.index:
        row = drivers.loc[key]
        kg = fuel(key[1])
        path, car, brakes, steps, loads = cal.setup(
            line, row.team, row.tyre_age, kg, revision="race", conditions=conditions.loc[key])
        for mode in simulated:
            saved = fitted.loc[(*key, mode)]
            if mode == "speed":
                lap = simulate(path, car, zones, braking_model=brakes, step_m=steps, loads=loads)
            else:
                mapped = replace(loads, deploy_map=saved.scale*policy((kg, row.tyre_age)))
                lap = simulate(path, car, zones, v_star=VMAX, braking_model=brakes, step_m=steps, loads=mapped)
            np.testing.assert_allclose(lap.lap_time, saved.predicted_s, rtol=0., atol=1.e-6)
            simulated[mode].append(np.interp(edges, lap.trace.distance, lap.trace.v_kph, period=line.length))
    for mode, samples in simulated.items():
        result[f"{mode}_kph"] = np.mean(samples, axis=0)
        result[f"{mode}_mae"] = np.mean(np.abs(samples-speeds.to_numpy()), axis=0)
    result.join(pedals).to_csv(out/"approach.csv", index_label="station")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="folder containing backtest and backtest_1 through backtest_7")
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--score-only", action="store_true")
    parser.add_argument("--profile", action="store_true", help="also inspect draw zero using ingested session 11307")
    args = parser.parse_args()
    folders = [args.source/("backtest" if i == 0 else f"backtest_{i}") for i in range(8)]
    args.out.mkdir(exist_ok=True, parents=True)
    if not args.score_only:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(draw, folders, [args.out]*len(folders)))
    laps, parts = [pd.concat([pd.read_csv(args.out/f"{f.name}-{suffix}.csv") for f in folders], ignore_index=True)
                   for suffix in ("laps", "sections")]
    if set(laps.draw) != {f.name for f in folders} or len(laps) != len(folders)*493*2:
        raise ValueError("expected eight complete Barcelona comparisons")
    summary, detail = summarise(laps, parts)
    tests, verdict = checks(summary, detail)
    for name, values in (("scores", summary), ("sections", detail), ("checks", tests)):
        values.to_csv(args.out/f"{name}.csv", index=False)
    print(summary.groupby(["split", "mode"]).mean(numeric_only=True).round(5).to_string())
    print(tests.round(5).to_string(index=False))
    print(verdict)
    if args.profile:
        profile(folders[0], args.out)


if __name__ == "__main__":
    main()
