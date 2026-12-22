"""Matched MPCC brake release and throttle pickup tests at Barcelona T1 and T7–T8."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator

from ..laps import LAP_KEY
from ..models.state import MAX_GAP_S
from ..session import Session
from ..sim.barcelona import fuel, load_setup
from ..telemetry import placed_samples
from .pedal_state import switches, train
from .s9_profiles import supported
from .t1_actions import ACTIONS, BINS, PROFILE, forecasts, sample_actions
from .t1_deployment import AGE, FUEL
from .t1_dynamic import planner, replace_window
from .t1_response import inputs, neutral

MODES = ("mpcc", "release", "throttle", "both")
WINDOW = {1: (340., 90.), 7: (220., 210.)}
mesh = lru_cache(maxsize=8)(planner)


def prepare(folder, root, out, reuse):
    """Build gate observations, state fits and pre-brake forecasts for each corner."""
    name = folder.name
    cal, line, _ = load_setup(folder/"setup.npz")
    rows = pd.read_parquet(root/"t1_inverse"/f"{name}-panel.parquet")
    file = out/"samples.parquet"
    if not reuse or not file.exists():
        session = Session(11307)
        points = placed_samples(session.car_data, session.location, rows, line, max_location_gap_s=MAX_GAP_S)
        points["d"] = line.lap_distance(points.s.to_numpy())
        points.to_parquet(file, index=False)
    points = pd.read_parquet(file)
    raw = pd.read_csv(folder/"section_predictions.csv")
    geometry = pd.read_csv(folder/"section_geometry.csv")
    path, _ = cal.path.apply(line)
    s = path.lap_distance(path.s)
    order = np.argsort(s)
    cars = {}
    for row in rows[rows.split == "train"].itertuples():
        car = cal.car(row.team, row.tyre_age, fuel(row.lap_number), age_weight=cal.path.age_weight)
        cars[row.driver_number, row.lap_number] = car.mass/1000, car.cla_corner*car.rho/2000, car.mu
    result = {}
    for turn in WINDOW:
        apex = cal.path.corner_m[turn-1]
        ends = (apex-150., np.mean(cal.path.corner_m[:2])) if turn == 1 else tuple(geometry.iloc[5][["start", "end"]])
        ticks = np.linspace(*ends, 201)[1::2]
        labels = []
        samples = points[points.t.between(1., 16.) if turn == 1 else points.d.between(apex-400., apex+250.)]
        for key, block in samples.groupby(LAP_KEY):
            pts = block[["d", "t", "v", "throttle", "brake"]].to_numpy(float)
            events = switches(pts, apex)
            if turn == 7:
                events.update(sample_actions(pts, apex, ticks, min_lead=15.))
                speeds = supported(pts[:, [0, 1, 2, 4, 3]], ticks)[:, 0]
                events.update(zip(BINS, speeds, strict=True))
            labels.append(dict(zip(LAP_KEY, key, strict=True)) | events)
        local = rows if turn == 1 else rows.drop(columns=[*ACTIONS, *PROFILE, *BINS, "bracket_m"])
        panel = local.merge(pd.DataFrame(labels), on=LAP_KEY, how="left", validate="one_to_one")
        if turn == 7:
            measured = raw[raw.section == geometry.section.iloc[5]].set_index(LAP_KEY).observed_s
            panel["t1"] = panel.set_index(LAP_KEY).index.map(measured)
        pred, _, shape = forecasts(panel)
        coeff = train(panel, samples, apex, s[order], abs(path.kappa[order]), cars)
        medians = panel.loc[panel.split == "train", ["off", "gas"]].median().to_numpy()
        print(turn, "fit", panel[panel.split == "train"][["off", "gas"]].count().to_dict(),
              "median", medians.round(2), "shape", shape.round(2), "\n", coeff.round(2), flush=True)
        np.savez(out/f"model-{turn}.npz", coeff=coeff, shape=shape, median=medians)
        panel[["pred_"+col for col in ACTIONS]] = pred[ACTIONS]
        result[turn] = (panel.set_index(LAP_KEY), apex, np.asarray(ends), ticks, coeff, shape, medians)
    return result


def jobs(folder, root, panels):
    """Supply only trained parameters, observations for scoring and the matched QSS lap."""
    name = folder.name
    cal, line, zones = load_setup(folder/"setup.npz")
    policy = RegularGridInterpolator((FUEL, AGE), np.load(root/"t1_controls"/f"{name}-grid.npy"))
    weather = pd.read_csv(folder/"race_conditions.csv").set_index(LAP_KEY)
    control = pd.read_parquet(root/"s9_factors"/f"{name}.parquet").set_index([*LAP_KEY, "mode"])
    laps = pd.read_csv(folder/"lap_predictions.csv")
    for row in laps.itertuples():
        key = row.driver_number, row.lap_number
        kg = fuel(row.lap_number)
        path, car, brakes, steps, loads = cal.setup(
            line, row.team, row.tyre_age, kg, revision="race", conditions=weather.loc[key])
        setup = inputs(path, car, zones, brakes, steps, loads, policy((kg, row.tyre_age)))
        info = dict(driver_number=key[0], lap_number=key[1], split=row.split)
        scale, lap = control.loc[(*key, "map"), ["scale", "lap_s"]]
        sections = []
        for turn, (panel, apex, ends, ticks, coeff, shape, medians) in panels.items():
            record = panel.loc[key]
            action = record[["pred_"+col for col in ACTIONS]].to_numpy(float)
            obs = record[["off", "gas", "off_width", "gas_width", "t1", *BINS]].to_numpy(float)
            section = "t1_s" if turn == 1 else "T7–T8"
            check = control.loc[(*key, "map"), section]
            original = control.loc[(*key, "speed"), [section, "lap_s"]].to_numpy(float)
            sections.append((turn, apex, ends, ticks, coeff, shape, medians, action, obs, check, original))
        yield info, path, car, setup, scale, lap, row.lap_time, sections


def scores(clock, speed, actual, lap, delta):
    """Keep unsupported domains missing and separate the entry third from the exit third."""
    diff = speed-actual[5:]
    stats = dict(lap_ms=1000*(lap+delta), delta_ms=1000*delta, corner_ms=1000*(clock-actual[4]))
    for label, sl in (("speed", slice(None)), ("entry", slice(0, 33)), ("exit", slice(67, 100))):
        stats[label+"_kph"] = abs(diff[sl]).mean()
        stats[label+"_bias"] = diff[sl].mean()
    return stats


def solve_lap(job, timing_only=False):
    info, path, car, setup, scale, lap, elapsed, sections = job
    trace = neutral(setup, 0., np.zeros(4), np.ones(1), 0, scale)[0]
    if abs(trace[1].sum()-elapsed-lap) > 1.e-6:
        raise ValueError("S9 baseline drift")
    s = setup[0]
    records = []
    for turn, apex, ends, ticks, coeff, shape, medians, action, obs, check, original in sections:
        approach, horizon = WINDOW[turn]
        n = int((np.searchsorted(s, apex+horizon)-np.searchsorted(s, apex-approach))//5)
        solve = mesh(n, flexible=turn == 7, feedback=True, timing_only=timing_only)
        clock = np.diff(np.interp(ends, s, np.r_[0., np.cumsum(trace[1, :-1])]))[0]
        if not np.isclose(clock-obs[4], check, rtol=0., atol=1.e-6, equal_nan=True):
            raise ValueError("section clock drift")
        base = scores(clock, np.interp(ticks, s, trace[0]*3.6), obs, lap, 0.)
        records.append(dict(**info, turn=turn, mode="map", **base))
        records.append(dict(**info, turn=turn, mode="rule", corner_ms=1000*original[0], lap_ms=1000*original[1]))
        for active, mode in enumerate(MODES):
            if timing_only and active < 2:
                continue
            diag = {}
            try:
                road, state, dt, delta, swing, imbalance = replace_window(
                    solve, path, car, setup, trace, scale, apex, action, shape, "line" if turn == 7 else "mpcc",
                    approach=approach, horizon=horizon, diagnostics=diag, feedback=(coeff, active))
            except RuntimeError as exc:
                if "return_status" not in str(exc):
                    raise
                records.append(dict(**info, turn=turn, mode=mode, failure=str(exc).split("return_status")[-1]))
                continue
            if road[0] > ends[0] or road[-1] < ends[1] or not np.isfinite(state).all() or np.any(dt <= 0.):
                raise ValueError("invalid window")
            clock = np.diff(np.interp(ends, road, np.r_[0., np.cumsum(dt)]))[0]
            stats = scores(clock, np.interp(ticks, road, state[0]*3.6), obs, lap, delta)
            for i, label in enumerate(("off", "gas")):
                error = diag["pred_"+label]-obs[i]
                stats[label+"_error"] = error
                stats[label+"_outside"] = np.maximum(abs(error)-obs[i+2]/2., 0.)
                stats[label+"_median"] = medians[i]-obs[i]
            records.append(dict(**info, turn=turn, mode=mode, **stats, **diag, swing=swing, imbalance=imbalance,
                                beta=abs(state[3]).max()))
    return records


def timing_lap(job):
    """Replay the throttle arms with no pedal-to-wheel power mapping."""
    return solve_lap(job, timing_only=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--reuse", action="store_true")
    parser.add_argument("--pilot", type=int, default=0)
    parser.add_argument("--timing-only", action="store_true")
    args = parser.parse_args()
    folder = args.source/"backtest"
    out = args.root/"transitions"
    out.mkdir(exist_ok=True)
    panels = prepare(folder, args.root, out, args.reuse)
    items = list(jobs(folder, args.root, panels))
    if args.pilot:
        items = [items[i] for i in np.linspace(0, len(items)-1, args.pilot, dtype=int)]
    runs = []
    with ProcessPoolExecutor(args.workers) as pool:
        for i, block in enumerate(pool.map(timing_lap if args.timing_only else solve_lap, items)):
            runs.extend(block)
            if i % 20 == 0:
                print(i, "failed", sum("failure" in r for r in runs), flush=True)
    data = pd.DataFrame(runs)
    file = "timing.parquet" if args.timing_only else "runs.parquet"
    data.to_parquet(out/("pilot.parquet" if args.pilot else file), index=False)
    print(data.groupby(["turn", "mode"])[["corner_ms", "lap_ms", "speed_kph"]].count())


if __name__ == "__main__":
    main()
