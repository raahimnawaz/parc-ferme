"""Does driving on Barcelona's surveyed road bring the point-mass car closer to corner speeds it wasn't fitted on?

Each draw of the line search fits the field car on the training laps with each set of surveyed parts, refits it on the
line it ends on, and scores it on drivers and final stints kept out of the fit. The survey is never tuned to laps.

    now       the road laid around the timing feed's line, level and without dips
    road      the white lines where the survey has them
    dips      and the crests and dips
    banking   and the cross-slope: the whole surveyed road

The rule: a case passes if its mean RMS over the draws is lower than `now` in both holdouts and it is better in at least
6 of 8 draws in each.

    python -m parc_ferme.bench.road OUT [workers]
"""

import pickle
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from ..core.road import PARTS
from ..models import grip
from ..models.state import MAX_GAP_S
from ..session import Session
from ..sim.barcelona import RACE
from ..sim.barcelona_backtest import split_laps
from ..telemetry import placed_samples

SEEDS = (0, 1, 2, 3, 4, 5, 6, 7)  # 0 is the search's fixed order
CASES = {"now": (), "road": PARTS[:1], "dips": PARTS[:2], "banking": PARTS}
WINS = 6


def draw(case, seed, out: Path | None = None):
    warnings.filterwarnings("ignore", "All-NaN slice")
    session = Session(RACE)
    laps = split_laps(session)
    train, test = laps[laps.split.eq("train")], laps[~laps.split.eq("train")]
    fit = grip.analyse(session, train, seed=seed or None, surveyed=CASES[case])
    target = fit.field.corners.set_index("corner").real_kph / 3.6
    line, zones = fit.model.line, fit.model.zones
    field = grip.fit_car(line, zones, fit.field.car, fit.line_windows, target)
    if out is not None:
        (out / f"{case}-{seed}.pkl").write_bytes(pickle.dumps((fit, field)))
    samples = placed_samples(session.car_data, session.location, test, fit.model.reference,
                             max_location_gap_s=MAX_GAP_S)
    seen = grip.corner_minima(samples, fit.reference_windows).merge(
        test[["driver_number", "lap_number", "split"]], on=["driver_number", "lap_number"], validate="many_to_one")
    observed = 3.6 * seen.groupby(["split", "corner"]).v.median()
    observed = pd.concat([observed, pd.concat({"train": 3.6 * target}, names=["split"])]).rename("observed_kph")
    return observed.reset_index().assign(
        case=case, seed=seed, mu=field.car.mu, cla=field.car.cla_corner, line_m=line.length,
        predicted_kph=lambda r: r.corner.map(field.corners.set_index("corner").sim_kph))


def scores(rows):
    rows = rows.assign(sq=(rows.predicted_kph - rows.observed_kph) ** 2)
    return np.sqrt(rows.groupby(["split", "seed", "case"]).sq.mean()).unstack()[list(CASES)]


def verdict(table):
    held = table.drop(index="train", level=0)
    gain = held.rsub(held.now, axis=0)
    mean, wins = gain.groupby(level=0).mean(), gain.gt(0).groupby(level=0).sum()
    return (mean.gt(0) & wins.ge(WINS)).all()


if __name__ == "__main__":
    out, workers = Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 4
    out.mkdir(parents=True, exist_ok=True)
    jobs = list(product(CASES, SEEDS))
    with ProcessPoolExecutor(workers) as pool:
        rows = pd.concat(pool.map(draw, *zip(*jobs, strict=True), [out] * len(jobs)), ignore_index=True)
    rows.to_csv(out / "road.csv", index=False)
    table = scores(rows)
    print(table.groupby(level=0).agg(["mean", "std"]).round(2).to_string())
    print("draws better than now\n", table.lt(table.now, axis=0).groupby(level=0).sum().to_string())
    error = rows.assign(e=rows.predicted_kph - rows.observed_kph)[rows.split.eq("driver")]
    print(error.groupby(["corner", "case"]).e.mean().unstack()[list(CASES)].round(1).to_string())
    print(rows.groupby("case")[["mu", "cla", "line_m"]].mean().round(2).to_string())
    print("passes the rule:", verdict(table).to_dict())
