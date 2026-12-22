"""Paired ablations of extra measurements for Barcelona trajectory reconstruction."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np
import pandas as pd

from ..core.car import G
from ..sim.barcelona_hybrid import STATE_COLUMNS
from ..sim.barcelona_sections import section_gates
from ..sim.trajectory import calibrated_radius, rolling_estimate
from .driver_lines import OUT, fit_car, grid_for
from .reconstruction import synthetic_observations

FOLDER = OUT / "seed-0-12m"
PAIRED = 24
FOLLOW_UP = 24
CHECKS = ("base", "weak-all", "weak-fix-all-start")


def t9_edges(model):
    ref = model.reference
    public = replace(model, line=ref, corner_s={k: f*ref.length for k, f in model.corner_fraction.items()})
    gate = section_gates(public).query("section == 'T9'").iloc[0]
    return np.linspace(gate.start, gate.end, 101)


def save_trial(job):
    out, number, model, car, grid, base = job
    frame, idx, _, x, u, dt = synthetic_observations(job)
    if number < PAIRED:
        old = pd.read_parquet(out.parent/"mhe"/f"synthetic-{number}.parquet")
        np.testing.assert_allclose(x[1, idx], old.truth_m, rtol=0, atol=1e-6)
        np.testing.assert_allclose(frame.distance, old.distance)
        np.testing.assert_allclose(frame.prior_m, old.prior_m)
    frame.to_parquet(out/f"grid-{number}.parquet", index=False)
    np.savez_compressed(out/f"trial-{number}.npz", state=x[:, idx], side=u[3, idx[:-1]],
                        base=base[:, idx], dt=dt[idx[:-1]])
    return number


def prepare_trials(model, car, workers=4, count=PAIRED, start=0):
    out = FOLDER/"sensors"
    out.mkdir(exist_ok=True)
    grid, d, _ = grid_for(model, car, 12.)
    grid["ref_m"] = d % model.reference.length
    base = pd.read_parquet(FOLDER/"mpcc.parquet")[STATE_COLUMNS].to_numpy().T
    jobs = [(out, n, model, car, grid, base) for n in range(start, start+count)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for number in pool.map(save_trial, jobs):
            print("Synthetic path", number, flush=True)


STEER = "obs_steer_rad"
YAW = "obs_yaw_rad_s"
AY = "obs_ay_ms2"
FIX = "obs_offset_m"
MOTION = (STEER, YAW, AY)
VARIANTS = {
    "steer": (STEER,), "yaw": (YAW,), "ay": (AY,), "all": MOTION,
    "steer-yaw": (STEER, YAW), "steer-ay": (STEER, AY), "yaw-ay": (YAW, AY),
    "weak": (), "weak-all": MOTION, "fix": (FIX,), "fix-all": (*MOTION, FIX),
    "weak-fix-all": (*MOTION, FIX),
    "all-start": MOTION, "weak-all-start": MOTION,
    "weak-fix-start": (FIX,), "weak-fix-all-start": (*MOTION, FIX),
}


def midpoint(x):
    return (x[1:]+x[:-1])/2


def lateral_acceleration(frame, car, state, side):
    """Signed body y acceleration at the CG in m/s² from the simulated force balance."""
    cda, _ = car.aero(frame.straight_mode.to_numpy()[:-1])
    road = .0005*car.rho*cda*midpoint(state[0])**2
    road += car.mass*G/1000*(car.crr+midpoint(frame.grade.to_numpy()))
    return (side-road*np.sin(midpoint(state[3])))/(car.mass/1000)


def fix_indices(distance):
    targets = np.arange(100., distance[-1], 100.)
    return np.argmin(abs(distance[:-1, None]-targets), axis=0)


def observations(frame, car, trial, number):
    """Generate all channels once per random seed, regardless of the requested subset."""
    state = trial["state"]
    s = frame.distance.to_numpy()
    t = np.r_[0., np.cumsum(trial["dt"])]
    tm = midpoint(t)
    rng = np.random.default_rng(92000+number)
    ticks = np.arange(tm[0], tm[-1], .05)
    stations = np.interp(ticks, t, s)+rng.normal(0., 1., len(ticks))
    order = np.argsort(stations)
    measured = {}
    for name, values, sigma in (
        (STEER, midpoint(state[5]), np.deg2rad(.1)),
        (YAW, midpoint(state[4]), np.deg2rad(.5)),
        (AY, lateral_acceleration(frame, car, state, trial["side"]), .2),
    ):
        samples = np.interp(ticks, tm, values)+rng.normal(0., sigma, len(ticks))
        recovered = np.interp(midpoint(s), stations[order], samples[order], left=np.nan, right=np.nan)
        measured[name] = np.r_[recovered, np.nan]
    fixes = fix_indices(s)
    measured[FIX] = np.full(len(s), np.nan)
    measured[FIX][fixes] = state[1, fixes]+rng.normal(0., .2, len(fixes))
    measured[FIX][0] = state[1, 0]+rng.normal(0., .2)
    return measured


def estimate(job):
    variant, number, line, car = job
    out = FOLDER/"sensors"
    grid = pd.read_parquet(out/f"grid-{number}.parquet")
    with np.load(out/f"trial-{number}.npz") as trial:
        measured = observations(grid, car, trial, number)
        for name in (() if variant == "base" else VARIANTS[variant]):
            grid[name] = measured[name]
        if variant.endswith("-start"):
            grid.loc[0, FIX] = measured[FIX][0]
        elif FIX in grid:
            grid.loc[0, FIX] = np.nan
        if variant.startswith("weak"):
            grid["prior_sd_m"] *= 3
        tr = rolling_estimate(grid, car, line, trial["base"])
        err = np.average(abs(tr.offset_m.to_numpy()[:-1]-trial["state"][1, :-1]),
                         weights=np.diff(grid.distance))
    tr.to_parquet(out/f"{variant}-{number}.parquet", index=False)
    return variant, number, round(err, 5)


def run(model, car, variants=VARIANTS, workers=4, count=PAIRED, start=0):
    jobs = [(v, i, model.line, car) for v in variants for i in range(start, start+count)]
    failures = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(estimate, job) for job in jobs]
        for job, task in zip(jobs, futures, strict=True):
            try:
                print(*task.result(), flush=True)
            except (ValueError, RuntimeError) as exc:
                print("Failed", *job[:2], exc, flush=True)
                failures.append(job[:2])
    if failures:
        raise RuntimeError(f"Missing paired trials: {failures}")


def evaluate(model, variants=VARIANTS, count=PAIRED):
    out = FOLDER/"sensors"
    split = count//2
    edges = t9_edges(model)
    centres = midpoint(edges)
    trials = [pd.read_parquet(FOLDER/"mhe"/f"synthetic-{i}.parquet") for i in range(count)]
    s = trials[0].distance.to_numpy()
    ds = np.diff(s)
    ref = trials[0].ref_m.to_numpy()[:-1]
    if not (np.diff(ref) > 0).all():
        raise ValueError("expected increasing reference distance")
    between = np.ones(len(ds), dtype=bool)
    between[fix_indices(s)] = False
    between[0] = False
    truth = np.stack([tr.truth_m for tr in trials])
    details, summary = [], []
    bins = pd.DataFrame(dict(bin=np.arange(1, len(edges)), start_m=edges[:-1], end_m=edges[1:]))
    baseline = None
    for variant in ("prior", "base", *variants):
        if variant in ("prior", "base"):
            predictions = [tr.prior_m if variant == "prior" else tr.offset_m for tr in trials]
        else:
            predictions = [pd.read_parquet(out/f"{variant}-{i}.parquet", columns=["offset_m"]).offset_m
                           for i in range(count)]
        err = np.stack(predictions)-truth
        radius = calibrated_radius(err[:split], np.ones_like(err[:split]))
        absolute = abs(err[:, :-1])
        mae = np.average(absolute, axis=1, weights=ds)
        away = np.average(absolute[:, between], axis=1, weights=ds[between])
        peak = np.max(abs(err), axis=1)
        t9 = np.stack([abs(np.interp(centres, ref, e[:-1])) for e in err])
        bins[variant+"_mae_m"] = t9[split:].mean(axis=0)
        for i in range(count):
            details.append(dict(trial=i, variant=variant, split="calibration" if i < split else "test",
                                mae_m=mae[i], between_fixes_m=away[i], half_width_m=radius, max_m=peak[i],
                                covered=peak[i] <= radius, t9_mae_m=t9[i].mean()))
        if variant == "base":
            baseline = mae[split:]
        row = dict(variant=variant, mae_m=mae[split:].mean(), t9_mae_m=t9[split:].mean(),
                   between_fixes_m=away[split:].mean(), max_m=peak[split:].mean(),
                   half_width_m=radius, covered=int((peak[split:] <= radius).sum()))
        if baseline is not None:
            improvement = baseline-mae[split:]
            row.update(gain_mm=1000*improvement.mean(), wins=int((improvement > 0).sum()),
                       gain_pct=100*improvement.mean()/baseline.mean())
        summary.append(row)
    result = pd.DataFrame(summary)
    result.to_csv(out/"scores.csv", index=False)
    pd.DataFrame(details).to_csv(out/"per-lap.csv", index=False)
    bins.to_csv(out/"t9-lateral.csv", index=False)
    print(result.round(4).to_string(index=False))
    return result


def separation_rates(truth, predicted, distance, threshold_m):
    """Can a pair of estimates resolve a true separation and identify which car is left?"""
    a, b = np.triu_indices(len(truth), 1)
    actual = (truth[a]-truth[b])[:, :-1]
    estimate = (predicted[a]-predicted[b])[:, :-1]
    separated = np.abs(actual) >= threshold_m
    flagged = np.abs(estimate) >= threshold_m
    correct = separated & flagged & (actual*estimate > 0.)
    ds = np.diff(distance)

    def fraction(numerator, denominator):
        support = np.sum(denominator*ds)
        return np.sum((numerator & denominator)*ds)/support if support else np.nan

    return dict(pairs=len(a), threshold_m=threshold_m, recall=fraction(correct, separated),
                precision=fraction(correct, flagged), false_positive_rate=fraction(flagged, ~separated),
                order_accuracy=fraction(actual*estimate > 0., separated))


def confirm(scores):
    """Evaluate fixed weights and the original 12-lap radii on entirely new hidden paths."""
    out = FOLDER/"sensors"
    radii = scores.set_index("variant").half_width_m
    rows = []
    paths = {name: [] for name in CHECKS}
    truths = []
    for number in range(PAIRED, PAIRED+FOLLOW_UP):
        with np.load(out/f"trial-{number}.npz") as trial:
            truth = trial["state"][1]
            truths.append(truth)
        grid = pd.read_parquet(out/f"grid-{number}.parquet")
        s = grid.distance.to_numpy()
        if number == PAIRED:
            stations = s
        np.testing.assert_allclose(s, stations)
        ds = np.diff(s)
        between = np.ones(len(ds), dtype=bool)
        between[np.r_[0, fix_indices(s)]] = False
        for name in CHECKS:
            tr = pd.read_parquet(out/f"{name}-{number}.parquet")
            np.testing.assert_allclose(tr.distance, s)
            paths[name].append(tr.offset_m.to_numpy())
            err = abs(tr.offset_m.to_numpy()-truth)
            rows.append(dict(trial=number, variant=name, mae_m=np.average(err[:-1], weights=ds),
                             between_fixes_m=np.average(err[:-1][between], weights=ds[between]),
                             max_m=err.max(), half_width_m=radii[name], covered=err.max() <= radii[name]))
    pairs = [dict(variant=name, **separation_rates(np.stack(truths), np.stack(paths[name]), stations, threshold))
             for name in CHECKS for threshold in (.25, .5, 1.)]
    pd.DataFrame(pairs).to_csv(out/"separation.csv", index=False)
    df = pd.DataFrame(rows)
    df.to_csv(out/"confirmation.csv", index=False)
    result = df.groupby("variant").agg(mae_m=("mae_m", "mean"), between_m=("between_fixes_m", "mean"),
                                       radius_m=("half_width_m", "first"), covered=("covered", "sum"),
                                       count=("trial", "size"))
    print(result.round(4))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--score-only", action="store_true")
    args = parser.parse_args()
    model, car = fit_car(0)
    if not args.score_only:
        prepare_trials(model, car, args.workers)
        run(model, car, workers=args.workers)
    scores = evaluate(model)
    if not args.score_only:
        prepare_trials(model, car, args.workers, FOLLOW_UP, PAIRED)
        run(model, car, CHECKS, args.workers, FOLLOW_UP, PAIRED)
    confirm(scores)


if __name__ == "__main__":
    main()

