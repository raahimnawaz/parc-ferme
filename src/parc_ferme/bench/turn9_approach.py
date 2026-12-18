"""Barcelona FP2. Separate the T8 exit power plan from predicted T9 wheel effort."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from ..sim.stint_state import CarState
from .barcelona_section_trials import allocate
from .sensors import t9_edges
from .turn9_controls import key, prepare_job
from .turn9_stint import KNOWN, STINT, audit_transition, solve, trace_path
from .turn9_tyres import forecast_inputs

DEST = STINT/"approach"
START_M = 2625.  # About 38 m beyond the T8 marker.
POWER = ("approach", "move")
GUIDED = ("pedal", "both", "traffic", "replay")
RETAINED = ("keep_approach", "keep_pedal", "keep_both", "keep_traffic")
MODES = POWER+GUIDED+RETAINED


def approach_work(model, car, train, observations):
    """Earlier laps only. Missing shaft work is a test allocation, not a measured motor deficit."""
    if not train.split.eq("train").all():
        raise ValueError("approach calibration requires training laps")
    grouped = observations[observations.split == "train"].groupby(LAP_KEY)
    end = t9_edges(model)[20]
    work = []
    for lap in train.itertuples():
        obs = grouped.get_group((lap.driver_number, lap.lap_number))
        start_kph = np.interp(START_M, obs.ref_m, obs.kph)
        tr = pd.read_parquet(trace_path(lap, "train"))
        squared = np.interp([START_M, end], tr.ref_m, tr.speed_ms**2)
        gain = (lap.observed_20_kph**2-start_kph**2)/3.6**2
        work.append(.0005*car.mass*(gain-np.diff(squared).item())/car.driveline_eff)
    if len(work) < 2 or not np.isfinite(work).all() or np.median(work) <= 0:
        raise ValueError("unsupported approach allocation")
    return float(np.median(work))


def solve_driver(job):
    model, car, grid, records, histories, mode, work, targets = job
    end = t9_edges(model)[20]
    variant = mode.removeprefix("keep_")
    if mode in RETAINED:
        corrections = {key(r): r.predicted for r in pd.read_csv(STINT/"actions.csv").itertuples()}
    previous = None
    for lap in records.itertuples():
        start = CarState.start(lap, previous, initial_kg=35., initial_mj=car.rules["power_unit"]["energy_store_mj"]/2)
        seed = pd.read_parquet(trace_path(lap, "state"))
        s = seed.ref_m.to_numpy()
        pace, budget = histories[key(lap)]
        local = grid.copy()
        if variant != "pedal":
            # Add only on intervals with centres before bin 21, using the control's own crossing times.
            mask = np.r_[((s[1:]+s[:-1])/2 >= START_M) & ((s[1:]+s[:-1])/2 < end), False]
            budget = allocate(budget, seed.dt_s.to_numpy(), mask, work, move=variant == "move")
            local["deploy_ms"] = 120.
        if variant in GUIDED:
            force, weight = targets[key(lap)]
            local["target_kn"], local["effort_weight"] = force, weight
        correction = None
        if mode in RETAINED:
            # Hold the matching unconstrained simulation's gate 20. Its gate 40 receives
            # the same historical energy correction as the saved forecast in all four arms.
            if variant != "pedal":
                seed = pd.read_parquet(DEST/f"{key(lap)}-approach.parquet")
            correction = corrections[key(lap)]
        tr = solve(lap, model, car, local, start, (pace, budget), seed, correction)
        previous = audit_transition(lap, tr, previous, car)
        if variant in GUIDED:
            tr["target_kn"], tr["effort_weight"] = force, weight
        tr.to_parquet(DEST/f"{key(lap)}-{mode}.parquet", index=False)
        print("Solved", mode, key(lap), flush=True)


def run(model, car, laps, observations, workers, modes, resume=False):
    DEST.mkdir(parents=True, exist_ok=True)
    grid, idx = prepare_job(model, car)
    train, test = laps[laps.split == "train"], laps[laps.split == "test"]
    histories = forecast_inputs(model, grid, idx, laps)
    work = approach_work(model, car, train, observations)
    print("T8 work scenario (kJ)", work, flush=True)
    targets = {}
    if any(mode.removeprefix("keep_") in GUIDED for mode in modes):
        from .turn9_actions import control_plans
        targets = control_plans(model, car, grid, laps, histories, DEST)
    jobs = []
    for _, group in test[KNOWN].groupby("driver_number"):
        group = group.sort_values("lap_number")
        subset = {key(lap): histories[key(lap)] for lap in group.itertuples()}
        for mode in modes:
            if resume and all((DEST/f"{k}-{mode}.parquet").is_file() for k in subset):
                continue
            variant = mode.removeprefix("keep_")
            plans = {k: targets[variant][k] for k in subset} if variant in GUIDED else {}
            jobs.append((model, car, grid, group, subset, mode, work, plans))
    failed = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(solve_driver, job): job for job in sorted(jobs, key=lambda j: -len(j[3]))}
        for future in as_completed(pending):
            job = pending[future]
            try:
                future.result()
            except (RuntimeError, ValueError, AssertionError) as exc:
                failed.append((job[5], job[3].driver.iloc[0]))
                print("Failed", failed[-1], str(exc)[-400:], flush=True)
    if failed:
        raise RuntimeError(f"failed histories: {failed}")


def main():
    from .driver_lines import fit_car
    from .turn9_approach_scores import plot, score

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--resume", action="store_true", help="reuse complete histories with unchanged settings")
    parser.add_argument("--score-only", action="store_true")
    parser.add_argument("--plot", action="store_true")
    args = parser.parse_args()
    model, car = fit_car(0)
    laps = pd.read_csv(STINT/"inputs.csv", parse_dates=["date_start"])
    observations = pd.read_parquet(STINT/"sections/observed.parquet")
    if not args.score_only:
        run(model, car, laps, observations, args.workers, POWER+GUIDED, resume=args.resume)
        run(model, car, laps, observations, args.workers, RETAINED, resume=args.resume)
    files = score(model, car, laps, observations)
    print(files["scores"].query("group == 'all'")[["mode", "mae_20_kph", "mae_77_kph", "lap_mae_s"]])
    if args.plot:
        plot(files)


if __name__ == "__main__":
    main()
