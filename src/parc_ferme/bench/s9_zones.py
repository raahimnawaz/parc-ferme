"""Challenge local battery cut identification on the S9 synthetic cars and powered windows."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from ..sim.barcelona import load_setup
from .s9_circuit import GROUPS, limits
from .s9_recovery import CUTOFF, audit, solve_bank


def run(job):
    setup_path, energy, root, group = job
    setup = load_setup(setup_path)
    lo, hi = list(limits(setup[0].path.corner_m, setup[1].length))[group]
    bank = pd.read_parquet(root/"s9_factors/bank.parquet")
    out = root/"s9_circuit"/f"synthetic_{group}.parquet"
    if group:
        width = hi-lo
        # Preserve the original relative perturbation for unannounced cut positions.
        cuts = bank[bank.family == "cut"]
        jobs = [(setup_path, "cut", cap, sorted(df.drag.unique()),
                 (lo+(cut-CUTOFF)*width/(setup[0].path.corner_m[0]-CUTOFF), hi))
                for (cap, cut), df in cuts.groupby(["cap", "cutoff"])]
        bank = pd.concat([bank[bank.family != "cut"], *map(solve_bank, jobs)], ignore_index=True)
    windows = pd.read_parquet(energy/"powered_windows.parquet").query("driver == 'HAM'")
    tests = []
    for zone in (0, *GROUPS[group]):
        local = windows[windows.zone == zone] if zone else windows
        if local.lap.nunique() <= 18:
            continue
        trials = audit(local, setup, bank, region=(lo, hi))
        if len(trials) != 3240 or trials.unseen_kph.isna().any():
            raise ValueError("synthetic trials missing")
        trials.loc[(trials.family == "cut") & (trials.cutoff != lo), "family"] = "unseen cut"
        tests.append(trials.assign(group=group, zone=zone, windows=len(local), laps=local.lap.nunique()))
    pd.concat(tests).to_parquet(out, index=False)
    print("done", group, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("setup", type=Path)
    parser.add_argument("energy", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    out = args.root/"s9_circuit"
    out.mkdir(exist_ok=True)
    with ProcessPoolExecutor(args.workers) as pool:
        list(pool.map(run, [(args.setup, args.energy, args.root, g) for g in range(len(GROUPS))
                            if not (out/f"synthetic_{g}.parquet").exists()]))
    rows = pd.concat([pd.read_parquet(out/f"synthetic_{g}.parquet") for g in range(len(GROUPS))])
    rows["absolute"] = rows.error_m2.abs()
    rows.groupby(["group", "zone", "windows", "laps", "family", "hidden", "method"]).agg(
        trials=("correct", "size"), hits=("correct", "sum"), median_drag_error=("absolute", "median"),
        unseen_kph=("unseen_kph", "mean")).to_csv(out/"synthetic.csv")


if __name__ == "__main__":
    main()
