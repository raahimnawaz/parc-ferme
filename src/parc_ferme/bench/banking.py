"""Does Barcelona's surveyed banking bring the point-mass car closer to corner speeds it wasn't fitted on?

Each draw of the line search fits the field car on the training laps twice, on the flat track and on the banked one,
and scores both on drivers and final stints kept out of the fit. Every car is refitted on the line it is scored on.

    own     each model on the line searched for it: the model as it would ship
    shared  both on the flat model's line, so only the physics differs
    even    the shared line with the same average banking in every corner, so only the pattern between corners is lost

The rule, set before the first run: banking passes if on its own line it lowers the mean RMS over the draws in both
holdouts, is better in at least 6 of 8 draws in each, and is no worse on the shared line in either.

    python -m parc_ferme.bench.banking OUT [workers]
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from ..core.banking import with_banking
from ..models import grip
from ..models.state import MAX_GAP_S
from ..session import Session
from ..sim.barcelona import RACE
from ..sim.barcelona_backtest import split_laps
from ..telemetry import placed_samples

SEEDS = (None, 1, 2, 3, 4, 5, 6, 7)
CIRCUIT = 15
WINS = 6


def even(line):
    """`line` with the same slope into every turn: the mean over its corners, weighted by curvature."""
    turn = np.sign(line.kappa)
    return replace(line, bank=np.average(line.bank * turn, weights=np.abs(line.kappa)) * turn)


def draw(seed):
    session = Session(RACE)
    laps = split_laps(session)
    train, test = laps[laps.split.eq("train")], laps[~laps.split.eq("train")]
    flat, banked = (grip.analyse(session, train, seed=seed, banking=b) for b in (False, True))
    target = flat.field.corners.set_index("corner").real_kph / 3.6
    shared = replace(flat.model.line, bank=with_banking(flat.model.line, CIRCUIT).bank)
    cases = {"flat": (flat, flat.model.line), "own": (banked, banked.model.line), "shared": (flat, shared),
             "even": (flat, even(shared))}
    samples = placed_samples(session.car_data, session.location, test, flat.model.reference,
                             max_location_gap_s=MAX_GAP_S)
    seen = grip.corner_minima(samples, flat.reference_windows).merge(
        test[["driver_number", "lap_number", "split"]], on=["driver_number", "lap_number"], validate="many_to_one")
    observed = 3.6 * seen.groupby(["split", "corner"]).v.median()
    observed = pd.concat([observed, pd.concat({"train": 3.6 * target}, names=["split"])]).rename("observed_kph")
    rows = []
    for model, (fit, line) in cases.items():
        car = grip.fit_car(line, fit.model.zones, fit.field.car, fit.line_windows, target).car
        speed = 3.6 * grip.sim_corner_minima(line, car, fit.model.zones, fit.line_windows).reindex(target.index)
        rows.append(observed.reset_index().assign(
            seed=-1 if seed is None else seed, model=model, mu=car.mu, cla=car.cla_corner,
            predicted_kph=lambda r, speed=speed: r.corner.map(speed)))
    return pd.concat(rows, ignore_index=True)


def scores(rows):
    rows = rows.assign(sq=(rows.predicted_kph - rows.observed_kph) ** 2)
    return np.sqrt(rows.groupby(["split", "seed", "model"]).sq.mean()).unstack()


def verdict(table):
    held = table.drop(index="train", level=0)
    gain = held.rsub(held.flat, axis=0)
    mean, wins = gain.groupby(level=0).mean(), gain.gt(0).groupby(level=0).sum()
    return bool((mean.own > 0).all() and (wins.own >= WINS).all() and (mean.shared >= 0).all())


if __name__ == "__main__":
    out, workers = Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 4
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(workers) as pool:
        rows = pd.concat(pool.map(draw, SEEDS), ignore_index=True)
    rows.to_csv(out / "banking.csv", index=False)
    table = scores(rows)
    print(table.round(2).to_string(), "\n", table.groupby(level=0).agg(["mean", "std"]).round(3).to_string())
    print("passes" if verdict(table) else "misses", "the rule")
