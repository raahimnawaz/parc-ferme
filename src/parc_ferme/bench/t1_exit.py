"""Stress the late T1 time loss against local traffic, horizon, pedal release and ERS flexibility."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from ..models.pace import CLEAR_AIR_S
from ..models.state import MAX_GAP_S, max_travel_m
from ..models.track_traffic import corner_gaps
from ..session import Session
from ..sim.barcelona import load_setup
from ..telemetry import placed_samples
from .t1_dynamic import planner, replace_window
from .t1_inverse import cases
from .t1_response import neutral

# (horizon past apex, wider corridor, movable energy budget, last force target)
ARMS = {"reference": (90, False, False, "pulse"), "battery": (90, False, True, "pulse"),
        "pedal_off": (90, False, False, "switch"), "free_71": (90, False, False, "free"),
        "wide": (90, True, False, "pulse"), "long": (260, True, False, "pulse"),
        "combined": (260, True, True, "switch")}
RELEASE = {"reference": ARMS["reference"], "pedal_off": ARMS["pedal_off"],
           "free_71": ARMS["free_71"], "forecast_free": ARMS["free_71"],
           "free_battery": (90, False, True, "free")}
mesh = lru_cache(maxsize=6)(planner)


def closing(crossings, distance):
    """Mean relative road speed in km/h, requiring the same observed leader at both gates."""
    before, after = [crossings[crossings.corner == i].set_index(LAP_KEY) for i in (0, 1)]
    pair = before.add_suffix("_in").join(after.add_suffix("_out"), how="inner")
    dt = pair.ts_out-pair.ts_in
    ahead = dt-pair.corner_gap_out+pair.corner_gap_in
    valid = (pair.leader_out == pair.leader_in) & dt.between(1., 6.) & ahead.between(1., 6.)
    return (3.6*distance*(1/dt-1/ahead)).where(valid).rename("closing_kph")


def traffic(source, root, out):
    folder = source/"backtest"
    cal, line, _ = load_setup(folder/"setup.npz")
    apex = cal.path.corner_m[0]
    session = Session(11307)
    laps = pd.read_parquet(root/"t1_inverse/backtest-panel.parquet").query("split != 'train'")
    gates = {0: (apex-150.)/line.length, 1: apex/line.length}
    cross = corner_gaps(session.location, laps, line, gates, include_leader=True)
    vicinity = closing(cross, 150.)
    samples = placed_samples(session.car_data, session.location, laps, line, max_location_gap_s=MAX_GAP_S)
    samples["d"] = line.lap_distance(samples.s.to_numpy())-apex
    events = []
    for key, block in samples[samples.t.between(1., 16.)].groupby(LAP_KEY):
        d, t, brake, throttle = block[["d", "t", "brake", "throttle"]].to_numpy(float).T
        ds, dt = np.diff(d), np.diff(t)
        use = (ds > 0.) & (dt > 0.) & (dt <= MAX_GAP_S) & (ds <= max_travel_m(dt))
        onset = np.flatnonzero((brake[:-2] == 0) & (brake[1:-1] == 100) & (brake[2:] == 100)
                               & use[:-1] & use[1:] & (d[1:-1] > -285.) & (d[1:-1] < -60.))+1
        if not len(onset):
            continue
        off = np.flatnonzero((np.arange(len(t)) > onset[0]) & (brake == 0))
        if not len(off) or not use[off[0]-1]:
            continue
        i = off[0]
        region = (d >= -18.) & (d <= 40.) & (throttle >= 0.)
        gas = float((throttle[region] >= 10.).any()) if region.any() else np.nan
        events.append(dict(driver_number=key[0], lap_number=key[1], off=.5*(d[i-1]+d[i]), gas=gas))
    obs = pd.DataFrame(events).set_index(LAP_KEY).join(vicinity)
    conditions = pd.read_csv(folder/"race_conditions.csv").set_index(LAP_KEY)
    obs["gap"] = conditions.gap_t1
    obs["traffic"] = np.where(obs.gap < CLEAR_AIR_S, "traffic", "clear")
    obs["closing"] = np.select([obs.closing_kph.isna(), obs.closing_kph > 0.],
                               ["unknown", "closing"], default="opening")
    runs = pd.read_parquet(root/"t1_hybrid/backtest-5-0.parquet").query('mode == "switches"')
    qss = pd.read_parquet(root/"t1_inverse/backtest.parquet").query('mode == "forecast"').set_index(LAP_KEY)
    compared = runs.set_index(LAP_KEY).join(obs)
    if compared.off.isna().any() or compared.gap.isna().any():
        raise ValueError("missing pedal or traffic support")
    compared["mae_ms"] = compared.t1_ms.abs()
    compared["mae_change_ms"] = compared.mae_ms-qss.t1_ms.abs()
    compared["late_bias_ms"] = compared.shift_71_100_ms+qss.b71_100_ms
    metrics = ["gap", "closing_kph", "gas", "shift_71_100_ms", "mae_ms", "mae_change_ms", "late_bias_ms"]
    grouped = []
    for check in ("all", "closing"):
        df = compared if check == "closing" else compared.assign(closing="all")
        g = df.groupby(["split", "traffic", "closing"])
        grouped.append(g[metrics].mean().assign(laps=g.size()))
    pd.concat(grouped).to_csv(out/"traffic.csv")
    return compared.reset_index().sort_values(LAP_KEY)


def replay(job):
    key, split, off, case, arms = job
    path, car, setup, edges, apex, target, pred, measured, shape, ref = case
    action = np.r_[measured, pred[-1]]
    trace = neutral(setup, apex, pred, shape, 0, ref.scale)[0]
    s = setup[0]
    ticks = .5*(edges[1:]+edges[:-1])
    gate = edges[[0, 70, 100]]
    inv = np.interp(gate, s, np.r_[0., np.cumsum(trace[1, :-1])])
    elapsed = inv[-1]-inv[0]-ref.t1_s
    results = []
    for name, (end, wide, flex, release) in arms.items():
        n = (np.searchsorted(s, apex+end)-np.searchsorted(s, apex-340.))//5
        stop = {"pulse": None, "free": gate[1]-apex, "switch": off}[release]
        record = dict(driver_number=key[0], lap_number=key[1], mode=name, split=split, off=off)
        try:
            road, state, dt, delta, swing, imbalance = replace_window(
                mesh(int(n), flexible=flex), path, car, setup, trace, ref.scale, apex,
                pred if name == "forecast_free" else action, shape,
                "line" if wide else "switches", horizon=end, free_after=stop, diagnostics=record)
        except RuntimeError as exc:
            if "return_status" not in str(exc):
                raise
            results.append(dict(**record, failure=str(exc).split("return_status")[-1]))
            continue
        clock = np.interp(gate, road, np.r_[0., np.cumsum(dt)])
        v = np.interp(ticks, road, state[0])
        error = 3.6*(v-target)
        results.append(dict(**record, failure="", swing=swing, imbalance=imbalance, lap_ms=1000*(ref.lap_s+delta),
                            t1_ms=1000*(clock[-1]-clock[0]-elapsed), late_ms=1000*(clock[-1]-clock[1]),
                            late_mae=abs(error[70:]).mean(), late_bias=error[70:].mean(), exit_kph=error[-1],
                            entry_kph=error[70], actual_gain=3.6*(target[-1]-target[70]),
                            model_gain=3.6*(v[-1]-v[70]), actual_pickup=3.6*(target[-1]-target[70:].min()),
                            model_pickup=3.6*(v[-1]-v[70:].min())))
    return results


def compare(kept, root):
    """Pair each arm with QSS and MPCC on the same laps. Resample drivers as complete blocks."""
    mpcc = pd.read_parquet(root/"t1_hybrid/backtest-5-0.parquet").query('mode == "mpcc"')
    qss = pd.read_parquet(root/"t1_inverse/backtest.parquet").query('mode == "forecast"')
    records = []
    rng = np.random.default_rng(71100)
    for split, block in kept.groupby("split"):
        drivers = block.driver_number.unique()
        counts = rng.multinomial(len(drivers), np.ones(len(drivers))/len(drivers), size=5000)
        for mode, subset in block.groupby("mode"):
            alt = subset.set_index(LAP_KEY)
            for control in (qss, mpcc, block[block["mode"] == "reference"]):
                ref = control.set_index(LAP_KEY).loc[alt.index]
                for metric in ("t1_ms", "lap_ms"):
                    diff = alt[metric].abs()-ref[metric].abs()
                    by_driver = diff.groupby(level=0).agg(["sum", "size"]).loc[drivers]
                    draws = (counts@by_driver["sum"].to_numpy())/(counts@by_driver["size"].to_numpy())
                    lo, hi = np.quantile(draws, [.025, .975])
                    records.append(dict(split=split, mode=mode, baseline=ref["mode"].iloc[0], metric=metric,
                                        mean_ms=diff.mean(), low_ms=lo, high_ms=hi, laps=len(diff),
                                        improved=(diff < 0.).sum()))
    return pd.DataFrame(records)


def score(out, matched, arms):
    data = pd.read_parquet(out/"runs.parquet")
    valid = data[data.failure == ""]
    if data.duplicated([*LAP_KEY, "mode"]).any() or set(data["mode"]) != set(arms):
        raise ValueError("invalid sensitivity panel")
    reference = valid[valid["mode"] == "reference"].set_index(LAP_KEY)
    original = matched.set_index(LAP_KEY).loc[reference.index]
    np.testing.assert_allclose(reference[["t1_ms", "lap_ms"]], original[["t1_ms", "lap_ms"]], atol=.001)
    ok = valid.groupby(LAP_KEY).size()
    kept = valid.set_index(LAP_KEY).loc[ok[ok == len(arms)].index].reset_index()
    kept["t1_abs"] = kept.t1_ms.abs()
    kept["lap_abs"] = kept.lap_ms.abs()
    kept["off_error"] = kept.request_end-kept.off
    kept["late_change"] = kept.late_ms-kept.set_index(LAP_KEY).index.map(reference.late_ms)
    group = kept.groupby(["split", "mode"])
    scores = group.mean(numeric_only=True).drop(columns=LAP_KEY).assign(laps=group.size())
    scores.to_csv(out/"exit.csv")
    compare(kept, out.parent).to_csv(out/"paired.csv", index=False)
    print(scores[["laps", "late_change", "late_mae", "t1_abs", "lap_abs", "late_kj", "off_error"]].round(2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--count", type=int, default=96)
    parser.add_argument("--score-only", action="store_true")
    parser.add_argument("--release", action="store_true", help="run the release test across all supported laps")
    args = parser.parse_args()
    arms = RELEASE if args.release else ARMS
    out = args.root/("t1_release" if args.release else "t1_exit")
    out.mkdir(exist_ok=True)
    if not args.score_only:
        matched = traffic(args.source, args.root, out)
        matched.to_parquet(out/"matched.parquet", index=False)
        choice = (matched if args.release else matched.sample(n=args.count, random_state=71100)).set_index(LAP_KEY)
        jobs = []
        for row, *case in cases(args.source/"backtest", args.root):
            key = row.driver_number, row.lap_number
            if key in choice.index:
                jobs.append((key, row.split, choice.loc[key, "off"], case[:-1], arms))
        if len(jobs) != len(choice):
            raise ValueError("missing sampled lap")
        with ProcessPoolExecutor(args.workers) as pool:
            results = []
            for i, block in enumerate(pool.map(replay, jobs)):
                results.extend(block)
                if i % 10 == 0:
                    print(i, "failed", sum(bool(r["failure"]) for r in results), flush=True)
        pd.DataFrame(results).to_parquet(out/"runs.parquet", index=False)
    score(out, pd.read_parquet(out/"matched.parquet"), arms)


if __name__ == "__main__":
    main()
