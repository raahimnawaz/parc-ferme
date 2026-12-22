"""Barcelona Sunday full-factorial test of electrical cut, engine power and drag."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from ..session import Session
from ..sim.barcelona import fuel, load_setup
from ..sim.barcelona_backtest import split_laps
from ..sim.barcelona_sections import section_observations, segment_sums
from ..sim.lapsim import simulate
from .s9_recovery import CUTOFF, permission
from .t1_deployment import START, balanced_lap, policy_grid

MODES = ("map", "cut", "power", "drag", "cut+power", "cut+drag", "power+drag", "cut+power+drag")
DRAWS = ["backtest", *[f"backtest_{i}" for i in range(1, 8)]]
POWER_DROP_KW = 20.
EXTRA_CDA = .05
KEY = ["draw", "split", *LAP_KEY]


def variant(car, mode):
    """Hold corner aerodynamics and all shared rule dictionaries fixed."""
    if mode not in MODES:
        raise ValueError("unknown S9 treatment")
    unit = car.rules["power_unit"]
    if "power" in mode:
        unit = {**unit, "ice_kw": unit["ice_kw"]-POWER_DROP_KW}
    area = car.cda_straight + (EXTRA_CDA if "drag" in mode else 0.)
    return replace(car, rules={**car.rules, "power_unit": unit}, cda_straight=area)


def observations(line, brake, apex, end):
    """Use independent telemetry at the cut, late straight, brake gate and T1 apex."""
    session = Session(11307)
    held = split_laps(session).query("split != 'train'")
    gates = pd.DataFrame(dict(section=["early", "late", "gate", "apex", "exit", "rest"],
                              end=[CUTOFF, 523., brake, apex, end, line.length]))
    points = section_observations(session, SimpleNamespace(line=line), held, gates, controls=True)
    speed = points.pivot(index=LAP_KEY, columns="section", values="exit_kph")
    times = points.pivot(index=LAP_KEY, columns="section", values="observed_s")
    # Retain all supported gate-to-exit times even if the intermediate apex crossing is missing.
    gates = gates[gates.section.isin(["gate", "exit", "rest"])]
    direct = section_observations(session, SimpleNamespace(line=line), held, gates, controls=True)
    direct = direct[direct.section == "exit"].set_index(LAP_KEY)
    return speed[["early", "late", "apex"]].assign(t1=direct.observed_s, braking=times.apex)


def draw(job):
    """Replay one frozen line and keep individual error pairs before any aggregation."""
    folder, control, out = job
    name = folder.name
    cal, line, zones = load_setup(folder/"setup.npz")
    gates = pd.read_csv(folder/"section_geometry.csv")
    brake = gates.end.iloc[0]
    apex = cal.path.corner_m[0]
    exit_m = np.mean(cal.path.corner_m[:2])
    if gates.section.iloc[0] != START or not np.isclose(brake+150., apex):
        raise ValueError("unexpected T1 gates")
    obs = observations(line, brake, apex, exit_m)
    conditions = pd.read_csv(folder/"race_conditions.csv").set_index(LAP_KEY)
    laps = pd.read_csv(folder/"lap_predictions.csv")
    known = pd.read_csv(control/f"{name}-laps.csv").set_index([*LAP_KEY, "mode"])
    raw = pd.read_csv(folder/"section_predictions.csv")
    section_times = raw.pivot(index=LAP_KEY, columns="section", values="observed_s")[gates.section]
    measured = raw[raw.section == START].set_index(LAP_KEY)
    policy, _ = policy_grid(cal, line, zones)
    mid = (line.lap_distance(line.s)+.5*line.ds) % line.length
    allowed = permission(mid, apex)
    starts, ends = np.r_[gates.start, brake, brake], np.r_[gates.end, exit_m, apex]
    stations = [0., CUTOFF, 523., brake, apex]
    records = []
    print(name, "ready", flush=True)
    for i, row in enumerate(laps.itertuples()):
        key = row.driver_number, row.lap_number
        kg = fuel(row.lap_number)
        path, car, brakes, steps, loads = cal.setup(
            line, row.team, row.tyre_age, kg, revision="race", conditions=conditions.loc[key])
        duty = policy((kg, row.tyre_age))
        speeds = measured.loc[key]
        actual = obs.loc[key]
        clock = section_times.loc[key].to_numpy()
        target = np.array([speeds.entry_kph, actual.early, actual.late, speeds.exit_kph, actual.apex])
        for mode in ("speed", *MODES):
            if mode == "speed":
                lap = simulate(path, car, zones, braking_model=brakes, step_m=steps, loads=loads)
                scale = np.nan
            else:
                mapped = duty*allowed if "cut" in mode else duty
                lap, scale = balanced_lap(path, variant(car, mode), zones, brakes, steps, loads, mapped,
                                          allow_spill=True)
            if mode in {"speed", "map"}:
                check = known.loc[(*key, mode), "predicted_s"]
                if abs(lap.lap_time-check) > 1.e-6:
                    raise ValueError(f"{name} {key} {mode} differs from the prior control")
            tr = lap.trace
            times = segment_sums(tr, line.length, tr.t_step, starts, ends)
            if abs(times[:-2].sum()-lap.lap_time) > 1.e-7:
                raise ValueError("incomplete lap time")
            delta = np.interp(stations, tr.distance, tr.v_kph, period=line.length)-target
            energy = tr.t_step.to_numpy()*tr.deploy_kw.to_numpy()/1000.
            spill = float(tr.unused_recovery_kw@tr.t_step) if "unused_recovery_kw" in tr else 0.
            cut_zone = ~permission((tr.distance.to_numpy()+line.ds/2) % line.length, apex)
            late_energy = energy[cut_zone].sum()
            if "cut" in mode and late_energy > 1.e-7:
                raise ValueError("late electrical deployment despite cut")
            records.append(dict(draw=name, driver_number=key[0], lap_number=key[1], split=row.split,
                                mode=mode, scale=scale, spent_mj=lap.deploy_mj, late_mj=late_energy, spill_kj=spill,
                                imbalance_mj=abs(lap.deploy_mj-lap.harvest_mj), swing_mj=lap.soc_swing_mj,
                                line_kph=delta[0], early_kph=delta[1], late_kph=delta[2], gate_kph=delta[3],
                                apex_kph=delta[4], t1_s=times[-2]-actual.t1, braking_s=times[-1]-actual.braking,
                                lap_s=lap.lap_time-row.lap_time,
                                **dict(zip(gates.section, times[:-2]-clock, strict=True))))
        if i % 100 == 99:
            print(name, i+1, flush=True)
    record = pd.DataFrame(records)
    record.to_parquet(out/f"{name}.parquet", index=False)
    return len(record)


def validate(table, metrics):
    """Require identical cohorts and telemetry support for both controls and all seven changes."""
    modes = ("speed", *MODES)
    n = table.groupby(["draw", "split", "mode"]).size()
    if (set(table.draw) != set(DRAWS) or set(table["mode"]) != set(modes)
            or table.duplicated([*KEY, "mode"]).any() or len(n) != len(DRAWS)*2*len(modes)):
        raise ValueError("wrong draws or duplicate treatment")
    for split, size in (("driver", 279), ("stint", 214)):
        if not n.xs(split, level="split").eq(size).all():
            raise ValueError("wrong cohort size")
    if (table.groupby(["split", *LAP_KEY]).size() != len(DRAWS)*len(modes)).any():
        raise ValueError("holdout changed between treatments")
    support = table.set_index(KEY)[metrics].notna().groupby(level=KEY).sum()
    if not support.isin([0, len(modes)]).all().all() or table.lap_s.isna().any():
        raise ValueError("unequal measurement support")
    if (not np.isfinite(table[["imbalance_mj", "swing_mj", "spent_mj", "spill_kj", "lap_s"]]).all().all()
            or table.imbalance_mj.max() > 1.e-5 or table.swing_mj.max() > 4. or table.spent_mj.max() > 8.5):
        raise ValueError("failed energy or clock check")


def paired(frame, metrics, draws=5000):
    """Resample whole drivers with their laps and all eight repeated racing lines together."""
    index = ["draw", "driver_number", "lap_number"]
    raw = frame.set_index([*index, "mode"])[metrics].abs().unstack("mode")
    drivers = raw.index.get_level_values("driver_number").unique()
    rng = np.random.default_rng(9209)
    counts = rng.multinomial(len(drivers), np.ones(len(drivers))/len(drivers), size=draws)
    rows = []
    for metric in metrics:
        points = raw[metric].dropna()
        by_draw = points.groupby(level="draw").mean()
        if len(by_draw) != len(DRAWS):
            raise ValueError("empty timing draw")
        group = points.groupby(level=["draw", "driver_number"])
        order = pd.MultiIndex.from_product([DRAWS, drivers])
        totals = group.sum().reindex(order, fill_value=0.).to_numpy().reshape(len(DRAWS), len(drivers), -1)
        sizes = group.size().reindex(order, fill_value=0.).to_numpy().reshape(len(DRAWS), len(drivers))
        denominator = counts@sizes.T
        good = (denominator > 0).all(axis=1)
        averages = np.einsum("bi,dij->bdj", counts[good], totals)/denominator[good, :, None]
        samples = averages.mean(axis=1)
        j = points.columns.get_loc("map")
        for i, mode in enumerate(points.columns):
            diff = by_draw[mode]-by_draw["map"]
            lo, hi = np.quantile(samples[:, i]-samples[:, j], [.025, .975])
            rows.append(dict(metric=metric, mode=mode, mae=by_draw[mode].mean(), change=diff.mean(),
                             low=lo, high=hi, better_draws=int((diff < 0).sum()),
                             min_n=points.groupby(level="draw").size().min(),
                             max_n=points.groupby(level="draw").size().max()))
    return pd.DataFrame(rows)


def pedal_groups(data, source):
    """Describe gate errors using observed actions only after completing every forecast."""
    support = []
    for name in DRAWS:
        rows = pd.read_csv(source/name/"section_predictions.csv")
        support.append(rows[rows.section == START].assign(draw=name))
    labels = pd.concat(support, ignore_index=True)
    panel = data.merge(labels[KEY+["brake_on_pct", "full_throttle_pct"]], on=KEY, validate="many_to_one")
    if len(panel) != len(data):
        raise ValueError("incomplete pedal comparison")
    panel = panel.dropna(subset=["gate_kph", "brake_on_pct", "full_throttle_pct"]).copy()
    panel["action"] = np.select([panel.brake_on_pct > 0., panel.full_throttle_pct >= 99.99],
                                ["brake", "full"], default="reduced throttle")
    stats = panel.groupby(["split", "mode", "action", "draw"]).gate_kph.agg(
        count="size", bias_kph="mean", mae_kph=lambda x: x.abs().mean())
    return stats.groupby(level=["split", "mode", "action"]).agg(
        min_laps=("count", "min"), max_laps=("count", "max"), draws=("count", "size"),
        bias_kph=("bias_kph", "mean"), mae_kph=("mae_kph", "mean"))


def score(out, source):
    data = pd.concat([pd.read_parquet(out/f"{name}.parquet") for name in DRAWS], ignore_index=True)
    sections = list(data.columns[data.columns.get_loc(START):])
    if len(sections) != 11:
        raise ValueError("expected all Barcelona sections")
    metrics = ["line_kph", "early_kph", "late_kph", "gate_kph", "apex_kph", "braking_s", "t1_s", "lap_s", *sections]
    validate(data, metrics)
    group = ["split", "draw", "mode"]
    means = data.groupby(group)[metrics].mean()
    mae = data.set_index(group)[metrics].abs().groupby(level=group).mean()
    combined = pd.concat([mae.add_suffix("_mae"), means.add_suffix("_bias")], axis=1)
    combined["sum_abs_bias_s"] = means[sections].abs().sum(axis=1)
    combined.to_csv(out/"draw_scores.csv")
    scores = pd.concat([paired(rows, metrics).assign(split=split) for split, rows in data.groupby("split")])
    scores.to_csv(out/"paired.csv", index=False)
    energy = data.groupby(["split", "mode"]).agg(spent_mj=("spent_mj", "mean"), late_mj=("late_mj", "mean"),
                                                  max_imbalance=("imbalance_mj", "max"), max_swing=("swing_mj", "max"),
                                                  spill_kj=("spill_kj", "sum"))
    energy.to_csv(out/"energy.csv")
    pedal_groups(data, source).to_csv(out/"pedals.csv")
    print(energy.round(6).to_string())
    print(scores.pivot(index=["split", "mode"], columns="metric", values="mae").round(4).to_string())
    print("Battery adjustments", data.loc[data.spill_kj > 0, [*KEY, "mode", "spill_kj"]].to_string(index=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="original Barcelona backtests")
    parser.add_argument("control", type=Path, help="S9 deployment experiment with both control clocks")
    parser.add_argument("out", type=Path)
    parser.add_argument("--score-only", action="store_true")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    if not args.score_only:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(draw, [(args.source/name, args.control, args.out) for name in DRAWS]))
    score(args.out, args.source)


if __name__ == "__main__":
    main()
