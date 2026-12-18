"""Fixed Barcelona FP2 regression panel. Score only after making all 55 forecasts."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from ..paths import ROOT
from ..sim.barcelona_hybrid import interval

DATA = ROOT/"docs/barcelona-paired"
BINS = [f"kph_{i:03}" for i in range(1, 101)]
VALUES = [*BINS, "t9_s", "lap_s"]
ENTRY, EXIT = 2682.442056849879, 2954.2078606822206
REFERENCE_M = 4612.227385


def archive():
    """Return observations and the fixed previous-pedal forecast in driver and lap order."""
    frames = []
    for name in ("observations", "control"):
        frame = pd.read_csv(DATA/f"fp2-t9-{name}.csv").set_index(LAP_KEY).sort_index()
        if not frame.index.is_unique or len(frame) != 55 or frame.index.get_level_values(0).nunique() != 17:
            raise ValueError("wrong T9 cohort")
        frames.append(frame)
    if not frames[0].index.equals(frames[1].index):
        raise ValueError("unmatched T9 controls")
    if not np.isfinite(frames[0].gap_s).all() or not frames[0].phase.isin(["brake", "lift"]).all():
        raise ValueError("invalid T9 scoring groups")
    return tuple(frames)


def from_traces(folder, mode, index):
    """Read stored full laps on the public reference, using kinetic interpolation at bin centres."""
    centres = ENTRY+(np.arange(100)+.5)*(EXIT-ENTRY)/100
    rows = []
    for driver, lap in index:
        tr = pd.read_parquet(folder/f"{driver}-{lap}-{mode}.parquet",
                             columns=["ref_m", "speed_ms", "dt_s", "distance"])
        ref, speed, dt, distance = tr.to_numpy().T
        if (len(ref) < 2 or not np.isclose(ref[-1]-ref[0], REFERENCE_M, atol=.1, rtol=0.)
                or not np.isfinite([ref, speed, distance]).all() or not np.all(np.diff(ref) > 0.)
                or not np.all(np.diff(distance) > 0.) or not ref[0] < ENTRY < EXIT < ref[-1]
                or not np.all(speed > 0.) or not np.isfinite(dt[:-1]).all() or not np.all(dt[:-1] > 0.)):
            raise ValueError(f"invalid lap trace for {driver}/{lap}")
        kph = 3.6*np.sqrt(np.interp(centres, ref, speed**2))
        start, end = np.interp([ENTRY, EXIT], ref, distance)
        corner = interval(tr, start, end, distance[-1]-distance[0])
        rows.append([*kph, corner["time_s"], dt[:-1].sum()])
    return pd.DataFrame(rows, columns=VALUES, index=index)


def errors(observed, forecast):
    """One error per lap for each metric, with equal weight for the 100 bin centres."""
    if (list(forecast.index.names) != LAP_KEY or not forecast.index.is_unique
            or not forecast.index.sort_values().equals(observed.index)):
        raise ValueError("expected each frozen driver and lap exactly once")
    prediction = forecast.loc[observed.index, VALUES]
    for frame in (observed[VALUES], prediction):
        values = frame.to_numpy(dtype=float)
        if (not np.isfinite(values).all() or (values <= 0.).any() or (frame.t9_s >= frame.lap_s).any()):
            raise ValueError("invalid speed or time")
    difference = prediction-observed[VALUES]
    return pd.DataFrame(dict(speed_kph=difference[BINS].abs().mean(axis=1), bin77_kph=difference.kph_077.abs(),
                             t9_ms=1000*difference.t9_s.abs(), lap_ms=1000*difference.lap_s.abs()))


def compare(observed, control, candidate):
    """Compare paired absolute errors with 95% intervals from whole-driver resampling."""
    base, trial = errors(observed, control), errors(observed, candidate)
    rows = []
    groups = {"all": observed.index, "traffic": observed.index[observed.gap_s < 2.],
              "clear": observed.index[observed.gap_s >= 2.],
              **{phase: observed.index[observed.phase == phase] for phase in ("brake", "lift")}}
    for group, index in groups.items():
        change = trial.loc[index]-base.loc[index]
        blocks = change.groupby(level="driver_number")
        sums = blocks.sum().to_numpy()
        counts = blocks.size().to_numpy()
        draws = np.random.default_rng(0).integers(len(counts), size=(10000, len(counts)))
        boot = sums[draws].sum(axis=1)/counts[draws].sum(axis=1)[:, None]
        lo, hi = np.quantile(boot, [.025, .975], axis=0)
        for j, name in enumerate(base.columns):
            rows.append(dict(group=group, metric=name, laps=len(index), drivers=len(counts),
                             control=base.loc[index, name].mean(), candidate=trial.loc[index, name].mean(),
                             change=change[name].mean(), low=lo[j], high=hi[j],
                             improved=int((change[name] < -1.e-7).sum())))
    return pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--predictions", type=Path, help="CSV matching the frozen control schema")
    source.add_argument("--traces", type=Path, help="directory of driver-lap-mode parquet files")
    parser.add_argument("--mode", default="keep_pedal")
    parser.add_argument("--out", type=Path, help="write summary and 100-bin errors to this directory")
    parser.add_argument("--check", action="store_true", help="fail on a wholly positive 95%% paired interval")
    args = parser.parse_args()
    observed, control = archive()
    if args.predictions:
        trial = pd.read_csv(args.predictions).set_index(LAP_KEY)
    elif args.traces:
        trial = from_traces(args.traces, args.mode, observed.index)
    else:
        trial = control.copy()
        print("Archived control self-check. Supply --traces or --predictions to score a new model.")
    scores = compare(observed, control, trial)
    print(scores.round(5).to_string(index=False))
    if args.out:
        args.out.mkdir(exist_ok=True, parents=True)
        scores.to_csv(args.out/"scores.csv", index=False)
        delta = trial.loc[observed.index, BINS]-observed[BINS]
        pd.DataFrame(dict(bin=np.arange(1, 101), bias_kph=delta.mean().to_numpy(),
                          mae_kph=delta.abs().mean().to_numpy())).to_csv(args.out/"bins.csv", index=False)
    if args.check and scores.low.gt(1.e-5).any():
        print(scores[scores.low > 1.e-5][["group", "metric", "change", "low", "high"]].to_string(index=False))
        raise SystemExit("Investigate deterioration in the flagged T9 comparisons before promotion.")


if __name__ == "__main__":
    main()
