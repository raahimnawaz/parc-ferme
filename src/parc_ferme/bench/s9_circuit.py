"""Run the Barcelona S9 factorial at each approach, repricing deployment over the full lap."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator

from ..laps import LAP_KEY
from ..sim.barcelona import fuel, load_setup
from .t1_deployment import AGE, FUEL
from .t1_factors import DRAWS, MODES, paired, validate, variant
from .t1_response import inputs, neutral

# Section numbers, then the previous and next apex numbers. Zero is the timing line.
GROUPS = [(1, 2), (3, 4), (5,), (6,), (7,), (8, 9), (10,), (11,)]
APPROACHES = [(0, 1), (3, 4), (4, 5), (6, 7), (8, 9), (9, 10), (12, 13), (14, 0)]


def limits(corners, length):
    """Preserve the registered T1 cut. Start other cuts halfway down each approach."""
    for prev, nxt in APPROACHES:
        end = corners[nxt-1] if nxt else length
        yield (350. if not prev else .5*(corners[prev-1]+end)), end


def replay(job):
    folder, root, out = job
    name = folder.name
    cal, line, zones = load_setup(folder/"setup.npz")
    geometry = pd.read_csv(folder/"section_geometry.csv")
    weather = pd.read_csv(folder/"race_conditions.csv").set_index(LAP_KEY)
    grid = np.load(root/"t1_controls"/f"{name}-grid.npy", allow_pickle=False)
    policy = RegularGridInterpolator((FUEL, AGE), grid)
    old = pd.read_parquet(root/"s9_factors"/f"{name}.parquet").set_index([*LAP_KEY, "mode"])
    observed = pd.read_csv(folder/"section_predictions.csv").pivot(
        index=LAP_KEY, columns="section", values="observed_s")[geometry.section]
    mid = (line.lap_distance(line.s)+line.ds/2) % line.length
    masks = [(mid >= lo) & (mid < hi) for lo, hi in limits(cal.path.corner_m, line.length)]
    laps = pd.read_csv(folder/"lap_predictions.csv")
    records = []
    for i, row in enumerate(laps.itertuples()):
        key = row.driver_number, row.lap_number
        kg = fuel(row.lap_number)
        path, car, brakes, steps, loads = cal.setup(
            line, row.team, row.tyre_age, kg, revision="race", conditions=weather.loc[key])
        duty = policy((kg, row.tyre_age))
        timing = observed.loc[key].to_numpy()
        for mode in MODES:
            if "cut" not in mode:
                continue
            for g, mask in enumerate(masks[1:], 1):
                setup = inputs(path, variant(car, mode), zones, brakes, steps, loads, duty*(~mask))
                trace, audit = neutral(setup, 0., np.zeros(4), np.ones(1), 0, None)
                _, dt, drive, _, _ = trace
                s = setup[0]
                clock = np.r_[0., np.cumsum(dt)]
                edges = np.r_[0., geometry.end]
                clock_at = np.interp(edges % line.length, s, clock[:-1], period=line.length)
                clock_at[0] = np.interp(line.length, np.r_[s, s[0]+line.length], clock)-clock[-1]
                clock_at[-1] = clock_at[0]+clock[-1]
                if np.any(drive[mask[np.argsort(path.lap_distance(path.s))]]):
                    raise ValueError("deployment inside cut")
                records.append(dict(draw=name, driver_number=key[0], lap_number=key[1], split=row.split,
                                    group=g, mode=mode, scale=audit[0], imbalance_mj=audit[1], swing_mj=audit[2],
                                    spent_mj=drive@dt/1.e6, spill_kj=audit[3]/1000., lap_s=clock[-1]-row.lap_time,
                                    **dict(zip(geometry.section, np.diff(clock_at)-timing, strict=True))))
        if i % 100 == 0:
            print(name, i, flush=True)
    if len(old) != len(laps)*9:
        raise ValueError("inconsistent original control")
    pd.DataFrame(records).to_parquet(out/f"{name}.parquet", index=False)


def score(source, root, out):
    raw = pd.concat([pd.read_parquet(out/f"{d}.parquet") for d in DRAWS])
    old = pd.concat([pd.read_parquet(root/"s9_factors"/f"{d}.parquet") for d in DRAWS])
    gates = pd.read_csv(source/"backtest/section_geometry.csv")
    shared = old[~old["mode"].str.contains("cut")]
    tables = []
    for i, group in enumerate(GROUPS):
        data = pd.concat([shared, raw[raw.group == i]], ignore_index=True) if i else old
        validate(data, ["lap_s", *gates.section])
        for split, frame in data.groupby("split"):
            for section in group:
                name = gates.section.iloc[section-1]
                result = paired(frame, [name, "lap_s"])
                tables.append(result.assign(section=name, split=split))
    pd.concat(tables).to_csv(out/"circuit.csv", index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--score-only", action="store_true")
    args = parser.parse_args()
    out = args.root/"s9_circuit"
    out.mkdir(exist_ok=True)
    if not args.score_only:
        with ProcessPoolExecutor(args.workers) as pool:
            jobs = [(args.source/d, args.root, out) for d in DRAWS if not (out/f"{d}.parquet").exists()]
            list(pool.map(replay, jobs))
    score(args.source, args.root, out)


if __name__ == "__main__":
    main()
