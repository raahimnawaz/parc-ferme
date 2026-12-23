"""What makes the model too fast out of corners: each cause switched on alone and together.

The battery's power around the lap and the driver's pedal are measured on the training laps (`models.driving`), and the
speeds are scored on drivers and final stints kept out. The grip is refitted to corner minimum speeds with every case,
on the lines `bench.road` saved for the surveyed road, which were searched with none of these effects.

    battery   the MGU-K spends what the training laps show at each place, instead of 350 kW wherever the car is slow,
              and recovers up to 350 kW of electrical power, as FIA C5.2.7 allows, not 350 kW at the wheels
    pedal     the driver feeds the power in (`sim.pedal`)
    losses    gears, spinning parts and tyre losses (`sim.drivetrain`)
    axle      the rear axle's own traction limit

The measured battery power is replayed without asking whether the model recovers enough to pay for it: `spent_mj` and
`recovered_mj` say how far apart they are.

    python -m parc_ferme.bench.exits ROAD_OUT
"""

import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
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
from ..sim.drivetrain import DRAG
from ..sim.lapsim import RearAxle, simulate
from ..telemetry import placed_samples
from .road import AFTER_M, SEEDS, exit_speeds

CASES = {"now": (), "axle": ("axle",), "losses": ("losses",), "battery": ("battery",), "pedal": ("pedal",),
         "losses+battery": ("losses", "battery"), "losses+battery+axle": ("losses", "battery", "axle"),
         "losses+battery+pedal": ("losses", "battery", "pedal"), "all": ("losses", "battery", "pedal", "axle")}
SWITCHES = {"losses": ("train",), "pedal": ("pedal",), "battery": ("v_star", "braking_model", "loads")}


def options(parts, driving, line, reference, car):
    """What `simulate` needs to run a case on `line`."""
    whole = {} if driving is None else driving.on(line, reference, car)
    out = {name: whole[name] for part in parts for name in SWITCHES.get(part, ())}
    return out | ({"axle": RearAxle()} if "axle" in parts else {})


def draw(out: Path, seed: int):
    fit, field = pickle.loads((out / f"banking-{seed}.pkl").read_bytes())
    model, session = fit.model, Session(RACE)
    reference, line = model.reference, model.line
    laps = split_laps(session)
    held = laps[~laps.split.eq("train")]
    samples = placed_samples(session.car_data, session.location, held, reference, max_location_gap_s=MAX_GAP_S).merge(
        held[["driver_number", "lap_number", "split"]], on=["driver_number", "lap_number"], validate="many_to_one")
    driving = measure(session, laps[laps.split.eq("train")], PARTS)
    target = fit.field.corners.set_index("corner").real_kph / 3.6
    at, _ = Registration.identity().project(line, reference.x, reference.y)
    rows = []
    for case, parts in CASES.items():
        car = replace(field.car, **DRAG) if "losses" in parts else field.car
        driven = options(parts, driving, line, reference, car)
        best = grip.fit_car(line, model.zones, car, fit.line_windows, target, driven=driven)
        lap = simulate(line, best.car, model.zones, **driven)
        trace = lap.trace.sort_values("s")
        speed = np.interp(at, trace.s, trace.v_kph, period=line.length)
        found = exit_speeds(speed, samples, fit.reference_windows, reference)
        rows.append(found.assign(seed=seed, case=case, lap_s=lap.lap_time, spent_mj=lap.deploy_mj,
                                 recovered_mj=lap.harvest_mj,
                                 slowest_kph=found.corner.map(best.corners.set_index("corner").sim_kph)))
    return pd.concat(rows, ignore_index=True)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    with ProcessPoolExecutor() as pool:
        rows = pd.concat(pool.map(draw, [out] * len(SEEDS), SEEDS), ignore_index=True)
    rows.to_csv(out / "exits.csv", index=False)
    rows["miss"] = rows.exit_kph - rows.exit_observed_kph
    table = np.sqrt((rows.miss ** 2).groupby([rows.split, rows.seed, rows.case]).mean()).unstack()[list(CASES)]
    print(f"miss {AFTER_M:.0f} m past the apex [km/h rms]\n", table.groupby(level=0).mean().round(2).T.to_string())
    print("draws better than now\n", table.lt(table.now, axis=0).groupby(level=0).sum().T.to_string())
    unseen = rows[rows.split.eq("driver")].groupby(["corner", "case"]).miss.mean().unstack()[list(CASES)]
    print(unseen.round(1).to_string())
    print(rows.groupby("case")[["lap_s", "spent_mj", "recovered_mj"]].mean().loc[list(CASES)].round(2).to_string())
