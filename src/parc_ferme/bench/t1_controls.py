"""Paired Barcelona Sunday T1 intervention and driver prediction tests."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator

from ..laps import LAP_KEY
from ..sim.barcelona import fuel, load_setup
from .t1_actions import ACTIONS, BINS, centres, forecasts, panel
from .t1_deployment import AGE, FUEL, START, policy_grid
from .t1_factors import DRAWS, paired
from .t1_response import inputs, neutral

MECHANISMS = ["map", "lift", "regen", "lift+regen", "friction", "lift+friction", "regen+friction", "all"]
TIMING = ["median", "onset", "duration", "onset+duration", "intensity", "onset+intensity", "duration+intensity", "all"]
METRICS = ["gate_kph", "apex_kph", "bin_mae_kph", "approach_s", "t1_s", "t9_s", "lap_s"]


def variants(prediction, typical):
    """Change the physical channels first. Then use all channels and vary the three pulse parameters."""
    for mask, name in enumerate(MECHANISMS):
        yield name, mask, prediction
    for bits, name in enumerate(TIMING[:-1]):
        action = prediction.copy()
        for i in range(3):
            if not bits & (1 << i):
                action[i+1] = typical[i+1]
        yield name, 7, action


def run(job):
    folder, control, out, reuse = job
    name = folder.name
    cal, line, zones = load_setup(folder/"setup.npz")
    apex = cal.path.corner_m[0]
    gate, end = apex-150., np.mean(cal.path.corner_m[:2])
    ticks = centres(apex, end)
    gates = [gate, end, *cal.path.section_ends_m[5:7]]
    cache = out/f"{name}-panel.parquet"
    grid = out/f"{name}-grid.npy"
    if reuse and cache.exists() and grid.exists():
        rows = pd.read_parquet(cache)
        policy = RegularGridInterpolator((FUEL, AGE), np.load(grid, allow_pickle=False))
    else:
        rows = panel(cal, line, folder)
        rows.to_parquet(cache, index=False)
        policy, _ = policy_grid(cal, line, zones)
        np.save(grid, policy.values)
    prediction, median, shape = forecasts(rows)
    weather = pd.read_csv(folder/"race_conditions.csv").set_index(LAP_KEY)
    known = pd.read_csv(control/f"{name}-laps.csv").query("mode == 'map'").set_index(LAP_KEY)
    baseline = pd.read_csv(folder/"section_predictions.csv")
    gate_speed = baseline[baseline.section == START].set_index(LAP_KEY).exit_kph
    t9_time = baseline[baseline.section == "T9"].set_index(LAP_KEY).observed_s
    held = rows[rows.split != "train"]
    if not known.index.sort_values().equals(held.set_index(LAP_KEY).index.sort_values()):
        raise ValueError("changed control cohort")
    print(name, "ready", flush=True)
    actions = held[[*LAP_KEY, "split", *ACTIONS, "bracket_m"]].copy()
    for target in ACTIONS:
        actions["pred_"+target] = prediction[target]
        actions["median_"+target] = median[target]
    actions.to_csv(out/f"{name}-actions.csv", index=False)
    records, errors = [], []
    for count, row in enumerate(held.itertuples()):
        key = row.driver_number, row.lap_number
        kg = fuel(row.lap_number)
        path, car, brakes, steps, loads = cal.setup(
            line, row.team, row.tyre_age, kg, revision="race", conditions=weather.loc[key])
        setup = inputs(path, car, zones, brakes, steps, loads, policy((kg, row.tyre_age)))
        s = setup[0]
        clock_s = np.r_[s, s[0]+line.length]
        region = (s >= apex-350.) & (s < end)
        target = rows.loc[row.Index, BINS].to_numpy(float)
        scale, control_time = known.loc[key, ["scale", "predicted_s"]]
        actual_gate = gate_speed.loc[key]
        actual_t9 = t9_time.loc[key]
        options = variants(prediction.loc[row.Index].to_numpy(), median.to_numpy())
        for mode, switches, action in options:
            try:
                trace, audit = neutral(setup, apex, action, shape, switches, scale)
            except ValueError as exc:
                raise ValueError(f"{name} {key} {mode}: {exc}") from exc
            v, dt, drive, regen, friction = trace
            clock = np.r_[0., np.cumsum(dt)]
            if not switches and abs(clock[-1]-control_time) > 1.e-6:
                raise ValueError("control time changed")
            start_t, end_t, start9, end9 = np.interp(gates, clock_s, clock)
            line_time = np.interp(line.length, clock_s, clock)-clock[-1]
            speed = np.interp(np.r_[gate, apex, ticks], s, 3.6*v)
            err = speed[2:]-target
            errors.append(err)
            # Use the same position-supported speed bins to interpolate the measured apex independently.
            observed_apex = np.interp(apex, ticks, target)
            records.append(dict(draw=name, driver_number=key[0], lap_number=key[1], split=row.split, mode=mode,
                                lap_s=clock[-1]-row.lap_time, t1_s=end_t-start_t-row.t1,
                                approach_s=start_t-line_time-row.approach, t9_s=end9-start9-actual_t9,
                                gate_kph=speed[0]-actual_gate, apex_kph=speed[1]-observed_apex,
                                bin_mae_kph=np.nanmean(abs(err)) if np.isfinite(err).any() else np.nan,
                                scale=audit[0], imbalance_mj=audit[1], swing_mj=audit[2], spill_j=audit[3],
                                spent_mj=drive@dt/1.e6, regen_mj=regen[region]@dt[region]/1.e6,
                                friction_mj=friction[region]@dt[region]/1.e6))
        if (count+1) % 150 == 0:
            print(name, count+1, flush=True)
    result = pd.concat([pd.DataFrame(records), pd.DataFrame(errors, columns=BINS)], axis=1)
    result.to_parquet(out/f"{name}-results.parquet", index=False)
    return len(result)


def action_scores(actions):
    """Compare frozen forecasts with training medians, including onset error outside the switch bracket."""
    group = ["draw", "split"]
    records = []
    for name in ACTIONS:
        for method in ("median", "pred"):
            delta = actions[method+"_"+name]-actions[name]
            frame = actions[group].assign(error=delta, absolute=abs(delta))
            if name == "onset_m":
                frame["outside"] = (abs(delta)-actions.bracket_m/2).clip(lower=0.)
            else:
                frame["outside"] = np.nan
            scores = frame.groupby(group).agg(laps=("error", "count"), bias=("error", "mean"),
                                              mae=("absolute", "mean"), bracket_mae=("outside", "mean"))
            records.append(scores.reset_index().assign(target=name, method=method))
    return pd.concat(records, ignore_index=True)


def check_pairs(data):
    """Reject incomplete forecasts, mismatched support and mixed driver panels."""
    keys = [*LAP_KEY, "split", "draw"]
    modes = set(MECHANISMS+TIMING)
    if (set(data["mode"]) != modes or set(data.draw) != set(DRAWS)
            or data.duplicated([*keys, "mode"]).any() or data.lap_s.isna().any()):
        raise ValueError("incomplete T1 experiment")
    counts = data.groupby(["draw", "mode", "split"]).size().unstack("split")
    if (len(counts) != len(DRAWS)*len(modes) or not counts.driver.eq(279).all() or not counts.stint.eq(214).all()
            or not data.groupby([*LAP_KEY, "split"]).size().eq(len(modes)*len(DRAWS)).all()):
        raise ValueError("different driver and lap cohorts")
    support = data.set_index(keys)[METRICS+BINS].notna().groupby(level=keys).sum()
    if not support.isin([0, len(modes)]).all().all():
        raise ValueError("unequal speed or clock coverage")


def lap_changes(data):
    """One paired vote per lap after averaging repeated line draws, with continuous-coverage sensitivity."""
    keys = ["split", *LAP_KEY, "draw"]
    control = data[data["mode"] == "map"].set_index(keys).sort_index()
    summaries = []
    for mode in MECHANISMS[1:]:
        arm = data[data["mode"] == mode].set_index(keys).sort_index()
        for metric in ("t1_s", "lap_s", "bin_mae_kph"):
            diff = arm[metric].abs()-control[metric].abs()
            if metric == "bin_mae_kph":
                complete = diff.where(control[BINS].notna().all(axis=1))
            else:
                complete = diff
            for split in ("driver", "stint"):
                x = diff.loc[split].groupby(level=LAP_KEY).mean().dropna()
                full = complete.loc[split].groupby(level=LAP_KEY)
                y = full.mean()[full.count() == len(DRAWS)]
                summaries.append(dict(split=split, mode=mode, metric=metric, laps=len(x), improved=(x < 0.).sum(),
                                      worse=(x > 0.).sum(), median=x.median(), complete_laps=len(y),
                                      complete_change=y.mean()))
    return pd.DataFrame(summaries)


def score(out):
    data = pd.concat([pd.read_parquet(out/f"{d}-results.parquet") for d in DRAWS], ignore_index=True)
    actions = pd.concat([pd.read_csv(out/f"{d}-actions.csv").assign(draw=d) for d in DRAWS], ignore_index=True)
    check_pairs(data)
    lap_changes(data).to_csv(out/"by_lap.csv", index=False)
    action_scores(actions).to_csv(out/"actions.csv", index=False)
    group = ["split", "draw", "mode"]
    raw = data.set_index(group)[METRICS+BINS]
    mae = raw.abs().groupby(level=group).mean()
    bias = raw.groupby(level=group).mean()
    counts = raw.groupby(level=group).count()
    draws = pd.concat([mae[METRICS].add_suffix("_mae"), bias[METRICS].add_suffix("_bias")], axis=1)
    draws.to_csv(out/"draws.csv")
    series = []
    for (split, mode), sub in mae.groupby(level=["split", "mode"]):
        n = counts.loc[sub.index, BINS]
        series.append(pd.DataFrame(dict(split=split, mode=mode, bin=np.arange(1, 101), min_n=n.min().to_numpy(),
                                        max_n=n.max().to_numpy(), mae_kph=sub[BINS].mean().to_numpy(),
                                        bias_kph=bias.loc[sub.index, BINS].mean().to_numpy())))
    pd.concat(series, ignore_index=True).to_csv(out/"bins.csv", index=False)
    comparisons = []
    for split, rows in data.groupby("split"):
        for category, arms, reference in (("physical", MECHANISMS, "map"), ("pulse", TIMING, "median")):
            panel = rows.loc[rows["mode"].isin(arms)].copy()
            panel["mode"] = panel["mode"].replace({reference: "map"})
            stats = paired(panel, METRICS)
            stats["mode"] = stats["mode"].replace({"map": reference})
            comparisons.append(stats.assign(split=split, comparison=category))
    summary = pd.concat(comparisons, ignore_index=True)
    summary.to_csv(out/"paired.csv", index=False)
    energy = data.groupby(["split", "mode"]).agg(
        spent_mj=("spent_mj", "mean"), t1_recovered_mj=("regen_mj", "mean"), t1_friction_mj=("friction_mj", "mean"),
        imbalance_mj=("imbalance_mj", "max"), swing_mj=("swing_mj", "max"), max_spill_j=("spill_j", "max"),
        adjustments=("spill_j", lambda x: x.gt(0.).sum()))
    energy.to_csv(out/"energy.csv")
    print(summary[summary.comparison == "physical"].pivot(
        index=["split", "mode"], columns="metric", values="mae").round(5).to_string())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("control", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--reuse", action="store_true", help="reuse the same backtest's panel and solved map grids")
    parser.add_argument("--score-only", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    if not args.score_only:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(run, [(args.source/d, args.control, args.out, args.reuse) for d in DRAWS]))
    score(args.out)


if __name__ == "__main__":
    main()
