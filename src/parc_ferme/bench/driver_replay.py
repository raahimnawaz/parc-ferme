"""Barcelona FP2 driver-input replay. Requires the saved stint and T9 traffic runs."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ..core.track import Registration
from ..session import Session
from ..sim.driver_replay import calibration, replay_inputs, wheel_estimates
from ..sim.replay_energy import dynamic_grid
from ..telemetry import moving_fixes
from .barcelona_fp2 import FP2, pedal_intervals, supported_steps
from .driver_lines import MAX_GAP_S, fit_car
from .turn9_controls import key, prepare_job
from .turn9_stint import KNOWN, STINT, CarState, audit_transition, solve, trace_path
from .turn9_tyres import forecast_inputs

DEST = STINT / "driver-input"
SIGNALS = ["date", "throttle", "brake", "n_gear"]


def register(ref, grid, start, location, samples):
    """Use position only for placing the commands. Return the interpolation clock for training labels."""
    tp = (location.date - start).dt.total_seconds().to_numpy()
    if len(tp) < 2 or np.any(np.diff(tp) <= 0):
        raise ValueError("missing or unordered position samples")
    s, _ = Registration.identity().project(ref, location.x, location.y, feed=True)
    d = np.unwrap(ref.lap_distance(s), period=ref.length)
    d -= ref.length * np.round(np.interp(0.0, tp, d) / ref.length)
    nodes = np.unwrap(grid.ref_m.to_numpy(), period=ref.length)
    nodes -= ref.length * np.round(nodes[0] / ref.length)
    if np.any(np.diff(nodes) <= 0):
        raise ValueError("replay needs an ordered lap")
    t = (samples.date - start).dt.total_seconds().to_numpy()
    if len(t) < 2 or np.any(np.diff(t) <= 0):
        raise ValueError("missing or unordered input samples")
    flag = samples.brake.to_numpy(float)
    mask = pedal_intervals(d, tp, t, flag, nodes, ref.length)
    # A single supported forward crossing only. Reject ambiguous or missing brackets.
    ticks = np.full(len(nodes), np.nan)
    steps = supported_steps(tp, d)
    for i, station in enumerate(nodes):
        hits = np.flatnonzero((d[:-1] <= station) & (d[1:] > station))
        if len(hits) == 1 and steps[hits[0]]:
            k = hits[0]
            ticks[i] = tp[k] + (tp[k + 1] - tp[k]) * (station - d[k]) / (d[k + 1] - d[k])
    right = np.clip(t.searchsorted(ticks), 1, len(t) - 1)
    left = right - 1
    # 104 occurs as an invalid feed code, including simultaneous 104 on both pedals.
    # Leave the affected brackets unsupported instead of treating them as braking.
    valid = np.isin(flag, [0, 100]) & samples.throttle.between(0, 100).to_numpy()
    invalid = (
        (ticks < t[0])
        | (ticks > t[-1])
        | ~np.isfinite(ticks)
        | (t[right] - t[left] > MAX_GAP_S)
        | ~valid[left]
        | ~valid[right]
    )
    ticks[invalid] = np.nan
    mask[invalid[1:] | invalid[:-1]] = np.nan
    gear = samples.n_gear.to_numpy(float)[np.where(ticks - t[left] < t[right] - ticks, left, right)]
    gear[invalid | ~np.isin(gear, np.arange(1, 9))] = np.nan
    ctrl = pd.DataFrame(
        dict(
            throttle=np.interp(ticks, t, samples.throttle / 100),
            brake=np.interp(ticks, t, flag / 100),
            gear=gear,
            stable_brake=np.r_[mask, np.nan],
        )
    )
    return ctrl, ticks


def inputs(session, model, grid, laps):
    """Prepare chronological labels and register the held-out controls without speed or RPM."""
    train = laps[laps.split == "train"]
    test = laps[laps.split == "test"]
    if len(train) != 28 or len(test) != 55 or len(laps) != 83:
        raise ValueError("expected 28 earlier and 55 later Barcelona FP2 laps")
    if (train.date_start + pd.to_timedelta(train.lap_time, unit="s")).max() >= test.date_start.min():
        raise ValueError("calibration overlaps replay")
    locations = dict(tuple(moving_fixes(session.location).sort_values("date").groupby("driver_number")))
    data = dict(tuple(session.car_data.sort_values("date").groupby("driver_number")))
    training, commands = [], {}
    for lap in laps.itertuples():
        start = lap.date_start
        # Duration is used only to split the public feed into laps.
        end = start + pd.to_timedelta(lap.lap_time, unit="s")
        loc, cd = locations[lap.driver_number], data[lap.driver_number]
        loc = loc[loc.date.between(start - pd.Timedelta(seconds=1), end + pd.Timedelta(seconds=1))]
        cd = cd[(cd.date >= start) & (cd.date < end)]
        control, ticks = register(model.reference, grid, start, loc, cd[SIGNALS])
        if lap.split == "train":
            t = (cd.date - start).dt.total_seconds().to_numpy()
            speed = np.interp(ticks, t, cd.speed / 3.6)
            seed = pd.read_parquet(trace_path(lap, "train"))
            np.testing.assert_allclose(seed.distance, grid.distance)
            training.append(calibration(control, speed, seed))
        else:
            commands[key(lap)] = control
    return training, commands


def replay_driver(job, *, dynamic_energy=False):
    model, car, grid, training, records, commands, histories, folder, resume = job
    previous = last = None
    for record in records:
        lap = SimpleNamespace(**record)
        k = key(lap)
        path = folder / f"{k}.parquet"
        if resume and path.exists():
            last = pd.read_parquet(path)
            if ("motor_fraction" in last) != dynamic_energy:
                raise ValueError("cannot mix fixed and dynamic battery histories")
            previous = audit_transition(lap, last, previous, car)
            continue
        start = CarState.start(
            lap, previous, initial_kg=35.0, initial_mj=car.rules["power_unit"]["energy_store_mj"] / 2
        )
        pace, budget = histories[k]
        local, target = replay_inputs(grid, commands[k], training, pace)
        if dynamic_energy:
            baseline = pd.read_parquet(DEST / f"{k}.parquet")
            np.testing.assert_allclose(baseline.target_kn, local.target_kn, atol=1.e-6)
            np.testing.assert_allclose(baseline.replay_brake, local.replay_brake)
            local = dynamic_grid(local, target, car, baseline, start.charge_mj)
            budget = local.electric_budget_kj.to_numpy()
            seed = baseline if last is None else last
        else:
            seed = pd.read_parquet(trace_path(lap, "state"))
        # No clock penalty and no T9-specific energy gates. Solve one continuous lap.
        lap.previous_s = np.nan
        try:
            tr = solve(lap, model, car, local, start, (target, budget), seed, None)
        except ValueError as err:
            if not dynamic_energy or "deployment precedes available charge" not in str(err):
                raise
            # A changed path may recover less than the first pass. Re-solve using only opening charge.
            local = dynamic_grid(local, target, car, baseline, start.charge_mj, credit=0.)
            tr = solve(lap, model, car, local, start, (target, local.electric_budget_kj.to_numpy()), baseline, None)
        previous = audit_transition(lap, tr, previous, car)
        tr = wheel_estimates(tr, local, commands[k])
        last = tr
        tr.to_parquet(folder / f"{k}.parquet", index=False)
        print(lap.driver, lap.lap_number, round(tr.dt_s.sum(), 4), flush=True)


def run_replay(model, car, laps, workers, folder, drivers=None, resume=False, *, dynamic_energy=False):
    if dynamic_energy and folder.resolve() == DEST.resolve():
        raise ValueError("keep dynamic output separate from the fixed replay")
    session = Session(FP2)
    grid, idx = prepare_job(model, car)
    training, commands = inputs(session, model, grid, laps)
    test = laps[laps.split == "test"]
    if drivers:
        test = test[test.driver.isin(drivers)]
        if set(test.driver) != set(drivers):
            raise ValueError("unknown driver")
    histories = forecast_inputs(model, grid, idx, test)
    folder.mkdir(exist_ok=True, parents=True)
    print("Training", len(training), "replaying", len(test), flush=True)
    jobs = []
    for _, rows in test.groupby("driver_number"):
        rows = rows.sort_values("lap_number")
        keys = [key(r) for r in rows.itertuples()]
        jobs.append(
            (
                model,
                car,
                grid,
                training,
                rows[KNOWN].to_dict("records"),
                {k: commands[k] for k in keys},
                {k: histories[k] for k in keys},
                folder,
                resume,
            )
        )
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(replay_driver, j, dynamic_energy=dynamic_energy)
                   for j in sorted(jobs, key=lambda j: -len(j[4]))]
        errors = []
        for f in as_completed(futures):
            try:
                f.result()
            except Exception as exc:
                print("Failed", exc, flush=True)
                errors.append(exc)
        if errors:
            raise errors[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--drivers", nargs="+")
    parser.add_argument("--score-only", action="store_true")
    parser.add_argument("--dynamic-energy", action="store_true", help="Plan from saved fixed driver-input laps")
    parser.add_argument("--resume", action="store_true", help="Reuse only completed traces with identical settings")
    args = parser.parse_args()
    if args.score_only and args.drivers:
        parser.error("--score-only requires all drivers")
    if args.workers < 1:
        parser.error("worker count must be positive")
    model, car = fit_car(0)
    laps = pd.read_csv(STINT / "inputs.csv")
    laps.date_start = pd.to_datetime(laps.date_start, utc=True, format="mixed")
    folder = DEST / "dynamic" if args.dynamic_energy else DEST
    if not args.score_only:
        run_replay(model, car, laps, args.workers, folder, args.drivers, args.resume,
                   dynamic_energy=args.dynamic_energy)
    if not args.drivers:
        from .driver_replay_scores import score
        from .replay_positions import locations
        from .replay_stints import report

        test = laps[laps.split == "test"]
        score(model, test, folder)
        locations(model, test, folder)
        report(folder)


if __name__ == "__main__":
    main()
