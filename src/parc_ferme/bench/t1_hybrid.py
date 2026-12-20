"""Compare measured and predicted T1 switches with QSS and a local dynamic horizon."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from .t1_dynamic import ARMS, planner, replace_window
from .t1_factors import DRAWS
from .t1_inverse import cases, work
from .t1_response import neutral

compile_mesh = lru_cache(maxsize=4)(planner)


def run(job):
    case, stride, arms, beta_limit = job
    row, path, car, setup, edges, apex, target, pred, measured, shape, ref, _ = case
    s = setup[0]
    n = (np.searchsorted(s, apex+90.)-np.searchsorted(s, apex-340.))//stride
    solve = compile_mesh(int(n), beta_limit)
    trace = neutral(setup, apex, pred, shape, 0, ref.scale)[0]
    baseline = neutral(setup, apex, pred, shape, 7, ref.scale)[0]
    boundaries = [0, 10, 20, 30, 40, 70, 100]
    original = np.interp(edges[boundaries], s, np.r_[0., np.cumsum(baseline[1, :-1])])
    ticks = .5*(edges[:-1]+edges[1:])
    records = []
    for arm in arms:
        action = np.r_[measured, pred[3]] if arm in ("switches", "joint_observed") else pred
        info = dict(driver_number=row.driver_number, lap_number=row.lap_number, split=row.split, mode=arm)
        try:
            road, state, dt, delta, swing, imbalance = replace_window(
                solve, path, car, setup, trace, ref.scale, apex, action, shape, arm, stride)
        except RuntimeError as exc:
            if "return_status" not in str(exc):
                raise
            records.append(dict(**info, failure=str(exc).split("return_status")[-1]))
            continue
        clock = np.interp(edges[boundaries], road, np.r_[0., np.cumsum(dt)])
        shifts = 1000*np.diff(clock-original)
        changes = {f"shift_{i+1}_{j}_ms": value for i, j, value in
                   zip(boundaries[:-1], boundaries[1:], shifts, strict=True)}
        changes["outside_ms"] = 1000*(delta+trace[1].sum()-baseline[1].sum())-shifts.sum()
        speed = np.interp(ticks, road, state[0])
        diff = 3.6*(speed-target)
        if (not np.isfinite(state).all() or np.any(dt <= 0.) or not np.isfinite(diff).all()
                or abs(state[3]).max() > beta_limit+1.e-5):
            raise ValueError("invalid dynamic solution")
        mass = np.interp(apex, s, setup[5][4])
        ke, _ = work(speed, mass, 0., 0., np.diff(edges), 10, 40)
        records.append(dict(**info, **changes, failure="", lap_ms=1000*(ref.lap_s+delta),
                            t1_ms=1000*(clock[-1]-clock[0]-row.t1),
                            b11_40_kph=diff[10:40].mean(), b11_40_mae=abs(diff[10:40]).mean(),
                            speed_mae=abs(diff).mean(),
                            b11_40_model_ke=ke, max_offset=abs(state[1]).max(), max_beta=abs(state[3]).max(),
                            swing=swing, imbalance=imbalance))
    return records


def evaluate(source, root, draw, workers, stride, count, beta_limit=.14):
    name = DRAWS[draw]
    tag = f"{name}-{stride}-{count}"
    if beta_limit != .14:
        tag += f"-beta{beta_limit:g}"
    out = root/"t1_hybrid"
    out.mkdir(exist_ok=True)
    controls = pd.read_parquet(root/"t1_inverse"/f"{name}.parquet")
    arms = ARMS if not count else ("mpcc", "switches", "joint", "joint_observed")
    jobs = []
    for case in cases(source/name, root):
        # itertuples creates a dynamic type which can't be sent to worker processes.
        row = case[0]
        data = dict(driver_number=row.driver_number, lap_number=row.lap_number, split=row.split, t1=row.t1)
        jobs.append(((SimpleNamespace(**data), *case[1:]), stride, arms, beta_limit))
    if count:
        keep = np.random.default_rng(909).choice(len(jobs), size=count, replace=False)
        jobs = [jobs[j] for j in keep]
    results = []
    with ProcessPoolExecutor(workers) as pool:
        for i, records in enumerate(pool.map(run, jobs)):
            results.extend(records)
            if i % 30 == 0:
                print(i, "failures", sum(bool(r["failure"]) for r in results), flush=True)
    trials = pd.DataFrame(results)
    trials.to_parquet(out/f"{tag}.parquet", index=False)
    if trials.duplicated([*LAP_KEY, "mode"]).any() or len(trials) != len(jobs)*len(arms):
        raise ValueError("incomplete MPCC attempts")
    good = trials[trials.failure == ""].groupby(LAP_KEY).size()
    keys = good[good == len(arms)].index
    rows = pd.concat([controls, trials]).set_index(LAP_KEY).loc[keys].reset_index()
    metrics = ["t1_ms", "lap_ms", "speed_mae", "b11_40_mae", "b11_40_kph", "b11_40_model_ke"]
    if not rows.groupby(LAP_KEY).size().eq(len(arms)+5).all() or rows[metrics].isna().any().any():
        raise ValueError("mismatched hybrid cohort")
    rows[["t1_abs", "lap_abs"]] = rows[["t1_ms", "lap_ms"]].abs()
    group = rows.groupby(["split", "mode"])
    stats = group[[*metrics, "t1_abs", "lap_abs"]].mean().assign(laps=group.size())
    shifts = trials.loc[trials.failure == ""].set_index(LAP_KEY).loc[keys].reset_index()
    change = [c for c in shifts if c.startswith("shift_")]
    control = controls[controls["mode"] == "forecast"].set_index(LAP_KEY)
    aligned = control.loc[shifts.set_index(LAP_KEY).index]
    for col in ("t1_ms", "lap_ms"):
        delta = shifts[col].to_numpy()-aligned[col].to_numpy()
        reconstructed = shifts[change].sum(axis=1)+(shifts.outside_ms if col == "lap_ms" else 0.)
        np.testing.assert_allclose(delta, reconstructed, atol=.001)
    shifts["beta_limit"] = shifts.max_beta >= beta_limit-1.e-5
    shifts.groupby(["split", "mode"])[[*change, "outside_ms", "beta_limit", "max_offset"]].mean().to_csv(
        out/f"{tag}-changes.csv")
    stats.to_csv(out/f"{tag}.csv")
    print(stats.round(3).to_string())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--draw", type=int, default=0)
    parser.add_argument("--stride", type=int, default=5)
    parser.add_argument("--count", type=int, default=0)
    parser.add_argument("--beta-limit", type=float, default=.14)
    args = parser.parse_args()
    evaluate(args.source, args.root, args.draw, args.workers, args.stride, args.count, args.beta_limit)


if __name__ == "__main__":
    main()
