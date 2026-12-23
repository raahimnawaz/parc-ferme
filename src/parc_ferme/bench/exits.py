"""What makes the model too fast out of corners: each cause switched on alone and together.

The battery's power around the lap and the driver's pedal are measured on the training laps, and the speeds are scored
on drivers and final stints kept out. The grip is refitted to corner minimum speeds with every case, on the lines
`bench.road` saved, so no case searches its own line.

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
from functools import partial
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from ..core import track as T
from ..core.car import G
from ..core.track import Registration
from ..models import grip, pedal
from ..models.state import MAX_GAP_S
from ..session import Session
from ..sim.barcelona import RACE
from ..sim.barcelona_backtest import split_laps
from ..sim.drivetrain import Drivetrain, engine_w, gear_at, tyre_drag
from ..sim.lapsim import VMAX, BrakingModel, RaceLoads, RearAxle, road_press, simulate
from ..telemetry import placed_samples
from .road import SEEDS
from .slices import from_apex

CASES = {"now": (), "axle": ("axle",), "losses": ("losses",), "battery": ("battery",), "pedal": ("pedal",),
         "losses+battery": ("losses", "battery"), "losses+battery+axle": ("losses", "battery", "axle"),
         "losses+battery+pedal": ("losses", "battery", "pedal"), "all": ("losses", "battery", "pedal", "axle")}
AFTER_M, NEAR_M = 100.0, 8.0  # speeds are compared this far past the apex, with samples this close
BIN_M, MIN_SAMPLES = 50.0, 40
FLAT_OUT, SLOWEST_MS = 99.0, 25.0
GEARS = "McLaren"  # one team's gears stand for the field's


def battery_kw(v, a, k, grade, rise, wings, car, train):
    """MGU-K power [kW] that explains the acceleration `a` of a car at full pedal and speed `v` [m/s], on a path of
    curvature `k`, with the combustion engine at its limit and the wings open where `wings`. Negative means it
    charges."""
    rear, out = RearAxle(), np.empty(len(v))
    cda, cla = car.aero(np.asarray(wings))
    for i, vv in enumerate(v):
        air = 0.5 * car.rho * vv * vv
        load = car.mass * G + air * (cla[i] + road_press(car.mass, rise[i], car.rho))
        resist = air * cda[i] + car.mass * G * grade[i] + tyre_drag(vv, car.mass, abs(k[i]), load, train)
        g = gear_at(vv, train)
        force = (car.mass + train.front_kg) * a[i] + resist
        slip = force / (train.slip * (rear.weight * car.mass * G + rear.aero * air * cla[i]))
        push = force * (1 + slip) + (train.rear_kg + train.engine_kgm2 * train.rad_per_m[g] ** 2) * a[i]
        out[i] = (push * vv / train.gearbox - engine_w(vv, g, car.ice_w, train)) / train.motor / 1e3
    return out


def battery_map(samples, reference, wings, car, train):
    """Lap fractions and the share of the MGU-K's limit the field uses there at full pedal, with the wings open along
    the reference where `wings`. A sample counts only between two others at full pedal, because its acceleration spans
    them. Places without enough samples are filled from their neighbours."""
    flat = samples.throttle >= FLAT_OUT
    laps = flat.groupby([samples.driver_number, samples.lap_number])
    inside = laps.shift(1, fill_value=False) & laps.shift(-1, fill_value=False)
    w = samples[flat & inside & samples.a.notna() & samples.f.notna() & (samples.v > SLOWEST_MS)]
    f = reference.lap_distance(reference.s) / reference.length
    order = np.argsort(f)
    k = T.periodic_smooth(reference.kappa, T._window(reference.ds, 20.0))
    k, grade, rise = (np.interp(w.f, f[order], y[order], period=1) for y in (k, reference.grade(), reference.rise()))
    wide = np.interp(w.f, f[order], wings[order].astype(float), period=1) > 0.5
    kw = pd.Series(battery_kw(w.v.to_numpy(), w.a.to_numpy(), k, grade, rise, wide, car, train))
    n = round(reference.length / BIN_M)
    found = kw.groupby((w.f.to_numpy() * n).astype(int) % n).agg(["median", "size"]).query(f"size >= {MIN_SAMPLES}")
    share = np.interp(np.arange(n), found.index, found["median"] / (car.mguk_w / 1e3), period=n)
    return (np.arange(n) + 0.5) / n, share.clip(0, 1)


def options(parts, line, car, reference, law, power, train):
    """What `simulate` needs to run a case on `line`."""
    out = {}
    if "axle" in parts:
        out["axle"] = RearAxle()
    if "losses" in parts:
        out["train"] = train
    if "pedal" in parts:
        out["pedal"] = law
    if "battery" in parts:
        s, _ = Registration.identity().project(reference, line.x, line.y)
        share = np.interp(reference.lap_distance(s) / reference.length, *power, period=1)
        out |= {"v_star": VMAX, "braking_model": BrakingModel(dc_cap=True), "loads": RaceLoads(
            np.full(len(line.s), car.mass), rear_recovery=False, limit_deploy=False, deploy_map=share)}
    return out


def draw(out: Path, seed: int):
    fit, field = pickle.loads((out / f"banking-{seed}.pkl").read_bytes())
    model, session = fit.model, Session(RACE)
    reference, line = model.reference, model.line
    laps = split_laps(session)
    samples = placed_samples(session.car_data, session.location, laps, reference, max_location_gap_s=MAX_GAP_S).merge(
        laps[["driver_number", "lap_number", "split"]], on=["driver_number", "lap_number"], validate="many_to_one")
    seen, held = samples[samples.split.eq("train")], samples[~samples.split.eq("train")]
    keys = laps.loc[laps.split.eq("train"), ["driver_number", "lap_number"]]
    law = pedal.law(pedal.exits(session.car_data, session.laps.merge(keys)))
    train = Drivetrain.team(GEARS, session.meta["date_start"])
    limits = field.car.rules
    open_store = limits | {"power_unit": limits["power_unit"] | {"energy_store_mj": np.inf}}
    target = fit.field.corners.set_index("corner").real_kph / 3.6
    at, _ = Registration.identity().project(line, reference.x, reference.y)
    wings = np.interp(at, line.s, model.zones.astype(float), period=line.length) > 0.5
    power = battery_map(seen, reference, wings, field.car, train)
    f = reference.lap_distance(reference.s) / reference.length
    order, rows = np.argsort(f), []
    for case, parts in CASES.items():
        run = partial(simulate, **options(parts, line, field.car, reference, law, power, train))
        with patch.object(grip, "simulate", run):
            best = grip.fit_car(line, model.zones, replace(field.car, rules=open_store), fit.line_windows, target)
        lap = run(line, best.car, model.zones)
        trace = lap.trace.sort_values("s")
        v = np.interp(at, trace.s, trace.v_kph, period=line.length)
        slowest = best.corners.set_index("corner").sim_kph
        for corner, apex in fit.reference_windows.items():
            here = held[np.abs(from_apex(held.f, apex, reference.length) - AFTER_M) < NEAR_M]
            real = 3.6 * here.groupby("split").v.median()
            exit_kph = np.interp((apex + AFTER_M / reference.length) % 1, f[order], v[order], period=1)
            rows += [(seed, case, split, corner, kph, exit_kph, slowest[corner], lap.lap_time, lap.deploy_mj,
                      lap.harvest_mj) for split, kph in real.items()]
    return pd.DataFrame(rows, columns=["seed", "case", "split", "corner", "real_kph", "exit_kph", "slowest_kph",
                                       "lap_s", "spent_mj", "recovered_mj"])


if __name__ == "__main__":
    out = Path(sys.argv[1])
    with ProcessPoolExecutor() as pool:
        rows = pd.concat(pool.map(draw, [out] * len(SEEDS), SEEDS), ignore_index=True)
    rows.to_csv(out / "exits.csv", index=False)
    rows["miss"] = rows.exit_kph - rows.real_kph
    table = np.sqrt((rows.miss ** 2).groupby([rows.split, rows.seed, rows.case]).mean()).unstack()[list(CASES)]
    print("miss 100 m past the apex [km/h rms]\n", table.groupby(level=0).mean().round(2).T.to_string())
    print("draws better than now\n", table.lt(table.now, axis=0).groupby(level=0).sum().T.to_string())
    unseen = rows[rows.split.eq("driver")].groupby(["corner", "case"]).miss.mean().unstack()[list(CASES)]
    print(unseen.round(1).to_string())
    print(rows.groupby("case")[["lap_s", "spent_mj", "recovered_mj"]].mean().loc[list(CASES)].round(2).to_string())
