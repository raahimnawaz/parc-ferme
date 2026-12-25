"""Does Barcelona's surveyed road, or driving it the way the field does, bring the point-mass car closer to the corner
speeds of laps it wasn't fitted on?

Each draw of the line search fits the field car on the training laps, refits it on the line it ends on, and scores it on
drivers and final stints kept out of the fit. Neither the survey nor the driving is tuned to speeds or lap times.

    now       the road laid around the timing feed's line, level and without dips
    road      the white lines where the survey has them
    dips      and the crests and dips
    banking   and the cross-slope: the whole surveyed road
    driving   the road of `now`, with the field's battery power, pedal and losses (`models.driving`)
    whole     the whole surveyed road with that driving

The rule: a case passes if its mean RMS over the draws is lower than `now` in both holdouts and it is better in at least
6 of 8 draws in each. It is scored at each corner's slowest point. The speed 100 m past the apex is reported beside it.

    python -m parc_ferme.bench.road OUT [workers] [CASE ...]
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
from ..core.track import Registration
from ..models import grip
from ..models.driving import measure
from ..models.state import MAX_GAP_S
from ..session import Session
from ..sim.barcelona import RACE
from ..sim.barcelona_backtest import split_laps
from ..sim.lapsim import simulate
from ..telemetry import placed_samples

SEEDS = (0, 1, 2, 3, 4, 5, 6, 7)  # 0 is the search's fixed order
CASES = {"now": (), "road": PARTS[:1], "dips": PARTS[:2], "banking": PARTS, "driving": (), "whole": PARTS}
DRIVEN = ("driving", "whole")
WINS = 6
AFTER_M, NEAR_M = 100.0, 8.0  # exit speeds are compared this far past the apex, with samples this close


def from_apex(f, apex, length):
    """Distance [m] past an apex of lap fractions `f`, half a lap either way."""
    return ((np.asarray(f) - apex + 0.5) % 1.0 - 0.5) * length


def model_lap(fit, car, reference):
    """The car's lap of the line it was fitted on, and its speed [km/h] where the line passes each reference point."""
    model = fit.model
    lap = simulate(model.line, car, model.zones, **model.driven(car))
    trace = lap.trace.sort_values("s")
    s, _ = Registration.identity().project(model.line, reference.x, reference.y, lap=True)
    return lap, np.interp(s, trace.s, trace.v_kph, period=model.line.length)


def exit_speeds(speed, samples, windows, reference):
    """Speed [km/h] AFTER_M past each apex: the model's, given at the reference's points, and the median of every split
    of the samples."""
    f = reference.lap_distance(reference.s) / reference.length
    order, rows = np.argsort(f), []
    for corner, apex in windows.items():
        here = samples[np.abs(from_apex(samples.f, apex, reference.length) - AFTER_M) < NEAR_M]
        kph = np.interp((apex + AFTER_M / reference.length) % 1, f[order], speed[order], period=1)
        rows += [(split, corner, real, kph) for split, real in (3.6 * here.groupby("split").v.median()).items()]
    return pd.DataFrame(rows, columns=["split", "corner", "exit_observed_kph", "exit_kph"])


def draw(case, seed, out: Path | None = None):
    warnings.filterwarnings("ignore", "All-NaN slice")
    session = Session(RACE)
    laps = split_laps(session)
    train, test = laps[laps.split.eq("train")], laps[~laps.split.eq("train")]
    driving = measure(session, train, CASES[case]) if case in DRIVEN else None
    fit = grip.analyse(session, train, seed=seed or None, surveyed=CASES[case], driving=driving)
    target = fit.field.corners.set_index("corner").real_kph / 3.6
    line, zones, reference = fit.model.line, fit.model.zones, fit.model.reference
    field = grip.fit_car(line, zones, fit.field.car, fit.line_windows, target, driven=fit.model.driven(fit.field.car))
    if out is not None:
        (out / f"{case}-{seed}.pkl").write_bytes(pickle.dumps((fit, field)))
    samples = placed_samples(session.car_data, session.location, test, reference, max_location_gap_s=MAX_GAP_S).merge(
        test[["driver_number", "lap_number", "split"]], on=["driver_number", "lap_number"], validate="many_to_one")
    seen = grip.corner_minima(samples, fit.reference_windows).merge(
        test[["driver_number", "lap_number", "split"]], on=["driver_number", "lap_number"], validate="many_to_one")
    observed = 3.6 * seen.groupby(["split", "corner"]).v.median()
    observed = pd.concat([observed, pd.concat({"train": 3.6 * target}, names=["split"])]).rename("observed_kph")
    lap, speed = model_lap(fit, field.car, reference)
    return observed.reset_index().merge(
        exit_speeds(speed, samples, fit.reference_windows, reference), "left", ["split", "corner"]).assign(
        case=case, seed=seed, mu=field.car.mu, cla=field.car.cla_corner, line_m=line.length, lap_s=lap.lap_time,
        spent_mj=lap.deploy_mj, recovered_mj=lap.harvest_mj,
        predicted_kph=lambda r: r.corner.map(field.corners.set_index("corner").sim_kph))


def scores(rows, model="predicted_kph", real="observed_kph"):
    rows = rows.assign(sq=(rows[model] - rows[real]) ** 2).dropna(subset=["sq"])
    table = np.sqrt(rows.groupby(["split", "seed", "case"]).sq.mean()).unstack()
    return table[[c for c in CASES if c in table]]


def verdict(table):
    held = table.drop(index="train", level=0)
    gain = held.rsub(held.now, axis=0)
    mean, wins = gain.groupby(level=0).mean(), gain.gt(0).groupby(level=0).sum()
    return (mean.gt(0) & wins.ge(WINS)).all()


if __name__ == "__main__":
    out, workers = Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 4
    cases = sys.argv[3:] or list(CASES)
    out.mkdir(parents=True, exist_ok=True)
    jobs = list(product(cases, SEEDS))
    with ProcessPoolExecutor(workers) as pool:
        rows = pd.concat(pool.map(draw, *zip(*jobs, strict=True), [out] * len(jobs)), ignore_index=True)
    saved = out / "road.csv"
    if len(cases) < len(CASES) and saved.exists():  # keep the cases that weren't run again
        rows = pd.concat([pd.read_csv(saved).query("case not in @cases"), rows], ignore_index=True)
    rows.to_csv(saved, index=False)
    table = scores(rows)
    print(table.groupby(level=0).agg(["mean", "std"]).round(2).to_string())
    if "now" in table:
        print("draws better than now\n", table.lt(table.now, axis=0).groupby(level=0).sum().to_string())
    error = rows.assign(e=rows.predicted_kph - rows.observed_kph)[rows.split.eq("driver")]
    print(error.groupby(["corner", "case"]).e.mean().unstack()[list(table)].round(1).to_string())
    after = scores(rows, "exit_kph", "exit_observed_kph").groupby(level=0).mean()
    print(f"{AFTER_M:.0f} m past the apex\n", after.round(2).to_string())
    lap = rows.groupby("case")[["mu", "cla", "line_m", "lap_s", "spent_mj", "recovered_mj"]].mean()
    print(lap.loc[list(table)].round(2).to_string())
    if "now" in table:
        print("passes the rule:", verdict(table).to_dict())
