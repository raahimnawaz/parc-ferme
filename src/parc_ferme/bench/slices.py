"""Where in each corner the model's speed goes wrong: 300 m around every scored apex, cut into 100 slices of 3 m.

One lap has a speed sample only every 10-15 m, so a slice pools the held-out laps and is dropped below MIN_SAMPLES.
It reads the draws `bench.road` saved.

    python -m parc_ferme.bench.slices ROAD_OUT CASE [CASE ...]
"""

import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from ..models.state import MAX_GAP_S
from ..session import Session
from ..sim.barcelona import RACE
from ..sim.barcelona_backtest import split_laps
from ..telemetry import placed_samples
from .road import SEEDS, from_apex, model_lap

SLICES, SLICE_M, MIN_SAMPLES = 100, 3.0, 20
PHASES = {"approach": (-150, -60), "entry": (-60, -15), "apex": (-15, 15), "exit": (15, 60), "away": (60, 150)}


def cut(distance):
    """Slice number 0-99 of each distance [m] from the apex, -1 outside them or where the position is unknown."""
    k = np.floor(np.nan_to_num(np.asarray(distance, float), nan=np.inf).clip(-1e6, 1e6) / SLICE_M).astype(int)
    k += SLICES // 2
    return np.where((k >= 0) & (k < SLICES), k, -1)


def pooled(samples, apexes, reference, speed):
    """Every slice around every apex (corner to lap fraction): the median real speed of `samples`, and each modelled
    speed [km/h] of `speed`, which has one at every point of the reference. Samples the feed `lost` don't count."""
    if "lost" in samples:
        samples = samples[~samples.lost]
    f = reference.lap_distance(reference.s) / reference.length
    rows = []
    for corner, apex in apexes.items():
        seen = samples.assign(slice=cut(from_apex(samples.f, apex, reference.length))).query("slice >= 0")
        real = seen.groupby("slice").agg(n=("v", "size"), real_kph=("v", lambda v: 3.6 * v.median()),
                                         throttle=("throttle", "median"))
        here = pd.DataFrame(speed).groupby(cut(from_apex(f, apex, reference.length))).mean()
        here = here.reindex(range(SLICES)).interpolate(limit_direction="both")
        rows.append(real[real.n >= MIN_SAMPLES].join(here).reset_index().assign(corner=corner))
    table = pd.concat(rows, ignore_index=True)
    table["from_apex_m"] = (table.slice - SLICES // 2 + 0.5) * SLICE_M
    for c in speed:  # negative: the model gains time
        table[f"{c}_ms"] = 3600 * SLICE_M * (1 / table[c] - 1 / table.real_kph)
    return table


def breakdown(out: Path, cases):
    draws = {c: [pickle.loads((out / f"{c}-{q}.pkl").read_bytes()) for q in SEEDS] for c in cases}
    first = draws[cases[0]][0][0]
    reference = first.model.reference
    session = Session(RACE)
    laps = split_laps(session)
    samples = placed_samples(session.car_data, session.location, laps[~laps.split.eq("train")], reference,
                             max_location_gap_s=MAX_GAP_S)
    speed = {c: np.mean([model_lap(fit, field.car, reference)[1] for fit, field in draws[c]], axis=0) for c in cases}
    return pooled(samples, first.reference_windows, reference, speed)


def part(table):
    """The part of the corner (`PHASES`) each slice is in."""
    return pd.cut(table.from_apex_m, [-150, *(b for _, b in PHASES.values())], labels=list(PHASES))


def by_phase(table, cases):
    return table.groupby(["corner", part(table)], observed=False)[[f"{c}_ms" for c in cases]].sum().unstack()


if __name__ == "__main__":
    out, cases = Path(sys.argv[1]), sys.argv[2:]
    table = breakdown(out, cases)
    table.to_csv(out / "slices.csv", index=False)
    print(f"{len(table)} slices, {table.n.min()}-{table.n.max()} samples each")
    print(by_phase(table, cases).round(0).to_string())
