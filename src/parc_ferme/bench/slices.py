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

from ..core.track import Registration
from ..models.state import MAX_GAP_S
from ..session import Session
from ..sim.barcelona import RACE
from ..sim.barcelona_backtest import split_laps
from ..sim.lapsim import simulate
from ..telemetry import placed_samples
from .road import SEEDS

SLICES, SLICE_M, MIN_SAMPLES = 100, 3.0, 20
PHASES = {"approach": (-150, -60), "entry": (-60, -15), "apex": (-15, 15), "exit": (15, 60), "away": (60, 150)}


def cut(distance):
    """Slice number 0-99 of each distance [m] from the apex, -1 outside them or where the position is unknown."""
    k = np.floor(np.nan_to_num(np.asarray(distance, float), nan=np.inf).clip(-1e6, 1e6) / SLICE_M).astype(int)
    k += SLICES // 2
    return np.where((k >= 0) & (k < SLICES), k, -1)


def from_apex(f, apex, length):
    return ((np.asarray(f) - apex + 0.5) % 1.0 - 0.5) * length


def model_speed(fit, field, reference):
    """The case's lap speed [km/h] at each reference point, read where the line passes it."""
    line = fit.model.line
    trace = simulate(line, field.car, fit.model.zones).trace.sort_values("s")
    s, _ = Registration.identity().project(line, reference.x, reference.y)
    return np.interp(s, trace.s, trace.v_kph, period=line.length)


def breakdown(out: Path, cases):
    draws = {c: [pickle.loads((out / f"{c}-{q}.pkl").read_bytes()) for q in SEEDS] for c in cases}
    first = draws[cases[0]][0][0]
    reference = first.model.reference
    session = Session(RACE)
    laps = split_laps(session)
    samples = placed_samples(session.car_data, session.location, laps[~laps.split.eq("train")], reference,
                             max_location_gap_s=MAX_GAP_S)
    speed = {c: np.mean([model_speed(*d, reference) for d in draws[c]], axis=0) for c in cases}
    f = reference.lap_distance(reference.s) / reference.length
    rows = []
    for corner, apex in first.reference_windows.items():
        seen = samples.assign(slice=cut(from_apex(samples.f, apex, reference.length))).query("slice >= 0")
        real = seen.groupby("slice").agg(n=("v", "size"), real_kph=("v", lambda v: 3.6 * v.median()),
                                         throttle=("throttle", "median"))
        here = pd.DataFrame(speed).groupby(cut(from_apex(f, apex, reference.length))).mean()
        here = here.reindex(range(SLICES)).interpolate(limit_direction="both")
        rows.append(real[real.n >= MIN_SAMPLES].join(here).reset_index().assign(corner=corner))
    table = pd.concat(rows, ignore_index=True)
    table["from_apex_m"] = (table.slice - SLICES // 2 + 0.5) * SLICE_M
    for c in cases:  # negative: the model gains time
        table[f"{c}_ms"] = 3600 * SLICE_M * (1 / table[c] - 1 / table.real_kph)
    return table


def by_phase(table, cases):
    phase = pd.cut(table.from_apex_m, [-150, *(b for _, b in PHASES.values())], labels=list(PHASES))
    return table.groupby(["corner", phase], observed=False)[[f"{c}_ms" for c in cases]].sum().unstack()


if __name__ == "__main__":
    out, cases = Path(sys.argv[1]), sys.argv[2:]
    table = breakdown(out, cases)
    table.to_csv(out / "slices.csv", index=False)
    print(f"{len(table)} slices, {table.n.min()}-{table.n.max()} samples each")
    print(by_phase(table, cases).round(0).to_string())
