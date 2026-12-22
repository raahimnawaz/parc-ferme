"""Blind recovery of drag when a synthetic Barcelona car can use several deployment policies."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from ..sim.barcelona import load_setup
from ..sim.barcelona_energy import CAPS, DRAGS, REFERENCE_FUEL
from ..sim.energy_attribution import exit_speeds
from ..sim.optimal_energy import EnergyLap

CUTOFF = 350.
FINE = np.round(np.arange(.2, 1.26, .05), 3)
FAMILIES = ("optimum", "speed rule", "cut")
TRUTHS = ((.425, 3.), (.575, 5.), (.725, 7.))
ACTIVE_DRAGS = (.825, .875, .925)


def permission(mid, apex, cutoff=CUTOFF):
    """Only inhibit positive deployment between the indicated line station and the T1 apex."""
    if not 0 < cutoff < apex:
        raise ValueError("cut must lie on the T1 approach")
    return (mid < cutoff) | (mid >= apex)


def solve_bank(job):
    """Build charge-neutral policies without any observed speeds from the evaluation windows."""
    setup_path, family, cap, drags, cutoff = job
    cal, line, zones = load_setup(setup_path)
    solver = EnergyLap(cal, line, zones, REFERENCE_FUEL, cal.reference_age)
    end = cal.path.corner_m[0]
    if isinstance(cutoff, tuple):
        cutoff, end = cutoff
    allowed = permission(solver.mid, end, cutoff) if family == "cut" else None
    rows = []
    for drag in drags:
        stats, trace = solver.solve(drag, cap, threshold=family == "speed rule", deploy_allowed=allowed)
        if abs(stats["deploy_mj"]-stats["recover_mj"]) > 1.e-5:
            raise ValueError("solver did not close battery balance")
        if allowed is not None and trace.electric_kw[~allowed].max() > .001:
            raise ValueError("electric power escaped the cutoff")
        rows.append(trace.assign(family=family, drag=drag, cap=cap, cutoff=cutoff))
    print(f"{family} {cap} MJ, {len(drags)} policies", flush=True)
    return pd.concat(rows, ignore_index=True)


def build_bank(setup_path, archive, out, workers):
    """Preserve all 32 coarse policies and six original truth traces for a paired comparison."""
    keep = archive[archive.study.isin(["grid", "audit optimum", "audit speed rule"])].copy()
    keep["family"] = keep.study.str.replace("audit ", "").replace({"grid": "optimum"})
    keep["drag"], keep["cap"], keep["cutoff"] = keep.cda_m2, keep.harvest_cap_mj, 0.
    jobs = []
    for family, cap in product(FAMILIES, CAPS):
        grid = np.setdiff1d(FINE, DRAGS) if family == "optimum" else FINE
        jobs.append((setup_path, family, cap, grid, CUTOFF if family == "cut" else 0.))
    for drag, cap in TRUTHS:
        jobs.append((setup_path, "cut", cap, [drag], CUTOFF))
        # Extra crossed budgets and unseen cut positions test matching beyond a known cutoff.
        for cutoff in (290., 410.):
            jobs.append((setup_path, "cut", cap, [d for d, _ in TRUTHS if d != drag], cutoff))
    for family in ("optimum", "cut"):
        jobs.append((setup_path, family, 7.5, ACTIVE_DRAGS, CUTOFF if family == "cut" else 0.))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        result = pd.concat([keep, *pool.map(solve_bank, jobs)], ignore_index=True)
    result.to_parquet(out/"bank.parquet", index=False)
    return result


def build_predictions(windows, setup, bank):
    """Predict every candidate policy's powered-window exits, including ICE sensitivity."""
    labels, base, slope = [], [], []
    for (family, drag, cap), trace in bank[bank.drag.isin(FINE)].groupby(["family", "drag", "cap"]):
        labels.append((family, drag, cap))
        base.append(exit_speeds(windows, trace, setup, drag))
        up, down = (exit_speeds(windows, trace, setup, drag, ice_offset_kw=kw) for kw in (35., -35.))
        slope.append((up-down)/70.)
    if labels != sorted(product(FAMILIES, FINE, CAPS)):
        raise ValueError("incomplete candidate bank")
    return pd.DataFrame(labels, columns=["family", "drag", "cap"]), np.stack(base, axis=1), np.stack(slope, axis=1)


def infer(pred, slope, labels, laps, observed):
    """Fit blind with equal lap weight. A single deployment family and drag describe one synthetic car."""
    if len(pred) != len(laps) or not np.isfinite(observed).all():
        raise ValueError("incomplete synthetic windows")
    delta = observed[:, None]-pred
    _, group, n = np.unique(laps, return_inverse=True, return_counts=True)
    weight = 1./n[group]
    mae = np.zeros((len(n), len(labels)))
    np.add.at(mae, group, abs(delta)*weight[:, None])
    # Match the published audit: minimise over budget per lap before averaging.
    policy_cost = mae.reshape(len(n), -1, len(CAPS)).min(axis=2).mean(axis=0)
    choices = labels.iloc[::len(CAPS)]
    optimal = choices.family.eq("optimum").to_numpy()
    coarse = choices.drag.isin(DRAGS).to_numpy()
    results = []
    for method, allowed in (("original", coarse & optimal), ("dense", optimal),
                            ("families", coarse), ("joint", np.ones(len(choices), bool))):
        j = int(np.argmin(np.where(allowed, policy_cost, np.inf)))
        start = j*len(CAPS)
        k = start+mae[:, start:start+len(CAPS)].mean(axis=0).argmin()
        results.append((method, k, 0.))
    # A separate sensitivity fit holds the energy cap constant and estimates ICE continuously.
    w = weight[:, None]
    offset = np.clip((w*slope*delta).sum(axis=0)/(w*slope**2).sum(axis=0), -35., 35.)
    for method, power in (("fixed cap", np.zeros_like(offset)), ("fit ICE", offset)):
        loss = (w*(delta-power*slope)**2).sum(axis=0)
        k = loss.argmin()
        results.append((method, k, power[k]))
    return results


def audit(windows, setup, bank, *, region=(CUTOFF, 650.)):
    """Same noise sequence, lap blocks and off-grid truth as S9, followed by early cutoff cars."""
    labels, pred, slope = build_predictions(windows, setup, bank)
    rng = np.random.default_rng(70411)
    records = []
    truth = bank[~bank.drag.isin(FINE)]
    # Preserve the original order before adding new cases with the third strategy.
    batches = [(f, False) for f in FAMILIES]+[("optimum", True), ("cut", True)]
    for family, extra in batches:
        if extra:
            # Pair identical noise and sampled laps with and without a physically active cut.
            rng = np.random.default_rng(101703)
        subset = truth[(truth.family == family) & (truth.drag.isin(ACTIVE_DRAGS) == extra)]
        for (cutoff, drag, cap), trace in subset.groupby(["cutoff", "drag", "cap"]):
            late = trace.line_m.between(*region)
            late_mj = trace.electric_kw[late].clip(lower=0.)@trace.dt_s[late]/1000.
            for trial in range(20):
                hidden = trial >= 10
                ice = rng.uniform(-35., 35.) if hidden else 0.
                air = rng.uniform(.85, 1.15) if hidden else 1.
                actual = exit_speeds(windows, trace, setup, drag, ice_offset_kw=ice, aero_factor=air)
                choices = rng.choice(windows.lap.unique(), 18, replace=False)
                use = windows.lap.isin(choices).to_numpy()
                laps = windows.lap[use]
                bias = dict(zip(choices, rng.normal(0., .6, len(choices)), strict=True))
                y = np.rint(actual[use]+laps.map(bias).to_numpy()+rng.normal(0., .6, use.sum()))
                fits = infer(pred[use], slope[use], labels, laps.to_numpy(), y)
                for method, j, offset in fits:
                    selected = labels.iloc[j]
                    error = pred[~use, j]+offset*slope[~use, j]-actual[~use]
                    records.append(dict(method=method, family=family, cutoff=cutoff, truth_m2=drag, cap_mj=cap,
                                        trial=trial, hidden=hidden, engine_kw=ice, air=air, fitted_kw=offset,
                                        late_mj=late_mj, power_error_kw=abs(ice-offset),
                                        fitted_family=selected.family, fitted_m2=selected.drag,
                                        correct=selected.family == family, error_m2=selected.drag-drag,
                                        effective_error_m2=selected.drag-drag*air,
                                        unseen_kph=np.mean(abs(error))))
    return pd.DataFrame(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("setup", type=Path)
    parser.add_argument("energy", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--reuse", action="store_true", help="load the previously solved policy bank")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    if args.reuse:
        bank = pd.read_parquet(args.out/"bank.parquet")
    else:
        bank = build_bank(args.setup, pd.read_parquet(args.energy/"scenario_traces.parquet"), args.out, args.workers)
    data = pd.read_parquet(args.energy/"powered_windows.parquet").query("driver == 'HAM'")
    setup = load_setup(args.setup)
    np.testing.assert_allclose(data.track_m, setup[1].length)
    trials = audit(data, setup, bank)
    if len(trials) != 540*6:
        raise ValueError("expected all 540 synthetic cases with six estimators")
    reference = pd.read_csv(args.energy/"recovery_audit.csv")
    first = trials.query("method == 'original' and family != 'cut' and cap_mj != 7.5")
    np.testing.assert_allclose(first.fitted_m2, reference.fitted_m2)
    np.testing.assert_allclose(first.engine_kw, reference.ice_offset_kw)
    trials.to_csv(args.out/"trials.csv", index=False)
    trials.loc[(trials.family == "cut") & (trials.cutoff != CUTOFF), "family"] = "unseen cut"
    extra = trials.truth_m2.isin(ACTIVE_DRAGS)
    trials.loc[extra, "family"] = "extra "+trials.loc[extra, "family"]
    trials["within"] = trials.error_m2.abs().le(.0750001)
    summary = trials.groupby(["family", "hidden", "method"]).agg(
        trials=("trial", "size"), median_m2=("error_m2", lambda x: x.abs().median()),
        mae_m2=("error_m2", lambda x: x.abs().mean()), worst_m2=("error_m2", lambda x: x.abs().max()),
        within_075=("within", "sum"), identified=("correct", "sum"), exit_mae_kph=("unseen_kph", "mean"),
        effective_mae_m2=("effective_error_m2", lambda x: x.abs().mean()),
        ice_mae_kw=("power_error_kw", "mean"), late_mj=("late_mj", "mean"))
    summary.to_csv(args.out/"recovery.csv")
    print(summary.round(4).to_string())


if __name__ == "__main__":
    main()
