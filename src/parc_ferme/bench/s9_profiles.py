"""Locate Barcelona S9 errors in 100 bins per timing section, with matched telemetry coverage."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator

from ..laps import LAP_KEY
from ..models.state import MAX_GAP_S, max_travel_m
from ..session import Session
from ..sim.barcelona import fuel, load_setup
from ..sim.lapsim import simulate
from ..telemetry import placed_samples
from .s9_circuit import GROUPS, limits
from .t1_deployment import AGE, FUEL
from .t1_factors import DRAWS, MODES, variant
from .t1_response import inputs, response

SCENARIOS = ("speed", *MODES)


def supported(points, ticks):
    """Keep a single valid forward bracket per station and classify pedals only on stable samples."""
    s, t, v, brake, gas = points.T
    ds, dt = np.diff(s), np.diff(t)
    keep = ((dt > 0.) & (dt <= MAX_GAP_S) & (ds > 0.) & (ds <= max_travel_m(dt))
            & (v[:-1] > 0.) & (v[1:] > 0.))
    lo, hi = np.searchsorted(ticks, s, side="left")[:-1], np.searchsorted(ticks, s, side="left")[1:]
    use = np.flatnonzero(keep & (hi > lo))
    result = np.full((len(ticks), 3), np.nan)
    if not len(use):
        return result
    idx = np.repeat(use, hi[use]-lo[use])
    j = np.concatenate([np.arange(lo[i], hi[i]) for i in use])
    single = np.bincount(j)[j] == 1
    i, j = idx[single], j[single]
    result[j, 0] = 3.6*(v[i]+np.diff(v)[i]*(ticks[j]-s[i])/ds[i])
    for col, signal in enumerate((brake, gas), 1):
        flag = signal >= 95.
        stable = (flag[i] == flag[i+1]) & (signal[i] >= 0.) & (signal[i+1] >= 0.)
        result[j[stable], col] = flag[i[stable]]
    return result


def profiles(job):
    folder, root = job
    out = root/"s9_circuit"
    name = folder.name
    cal, line, zones = load_setup(folder/"setup.npz")
    gates = pd.read_csv(folder/"section_geometry.csv")
    grid = np.stack([np.linspace(a, b, 201)[1::2] for a, b in zip(gates.start, gates.end, strict=True)])
    held = pd.read_parquet(root/"t1_controls"/f"{name}-panel.parquet").query("split != 'train'")
    session = Session(11307)
    points = placed_samples(session.car_data, session.location, held, line, max_location_gap_s=MAX_GAP_S)
    points["d"] = line.lap_distance(points.s.to_numpy())
    obs = {key: supported(block[["d", "t", "v", "brake", "throttle"]].to_numpy(), grid.ravel())
           for key, block in points.groupby(LAP_KEY)}
    old = pd.read_parquet(root/"s9_factors"/f"{name}.parquet").assign(group=0)
    new = pd.read_parquet(out/f"{name}.parquet")
    scale = pd.concat([old, new]).set_index([*LAP_KEY, "mode", "group"])[["scale", "lap_s"]].sort_index()
    policy = RegularGridInterpolator((FUEL, AGE), np.load(root/"t1_controls"/f"{name}-grid.npy"))
    weather = pd.read_csv(folder/"race_conditions.csv").set_index(LAP_KEY)
    mid = (line.lap_distance(line.s)+line.ds/2) % line.length
    masks = [(mid < a) | (mid >= b) for a, b in limits(cal.path.corner_m, line.length)]
    records = []
    for split, laps in held.groupby("split"):
        actual = np.stack([obs[key] for key in laps[LAP_KEY].itertuples(index=False, name=None)])
        actual = actual.reshape(len(laps), len(gates), 100, 3)
        pred = np.full((len(laps), len(SCENARIOS), len(gates), 100), np.nan)
        for i, row in enumerate(laps.itertuples()):
            key = row.driver_number, row.lap_number
            kg = fuel(row.lap_number)
            path, car, brakes, steps, loads = cal.setup(
                line, row.team, row.tyre_age, kg, revision="race", conditions=weather.loc[key])
            duty = policy((kg, row.tyre_age))
            clocks = scale.loc[key]
            base = simulate(path, car, zones, braking_model=brakes, step_m=steps, loads=loads)
            if abs(base.lap_time-row.lap_time-clocks.loc[("speed", 0), "lap_s"]) > 1.e-6:
                raise ValueError("speed control clock drift")
            pred[i, 0] = np.interp(grid, base.trace.distance, base.trace.v_kph, period=line.length)
            for j, mode in enumerate(MODES, 1):
                for g, group in enumerate(GROUPS if "cut" in mode else [range(1, 12)]):
                    idx = np.asarray(group)-1
                    setup = inputs(path, variant(car, mode), zones, brakes, steps, loads,
                                   duty*masks[g] if "cut" in mode else duty)
                    factor, error = clocks.loc[(mode, g)].to_numpy()
                    v, dt = response(factor, setup, 0., np.zeros(4), np.ones(1), 0)[:2]
                    if abs(dt.sum()-row.lap_time-error) > 1.e-6:
                        raise ValueError("S9 factorial clock drift")
                    pred[i, j, idx] = np.interp(grid[idx], setup[0], 3.6*v, period=line.length)
        if not np.isfinite(pred).all():
            raise ValueError("missing profile")
        for j, section in enumerate(gates.section):
            keep = np.isfinite(actual[:, j, :, 0]).all(axis=1)
            if not keep.any():
                raise ValueError(f"missing coverage for {section}")
            v, brake, gas = actual[keep, j].transpose(2, 0, 1)
            residual = pred[keep, :, j, :]-v[:, None, :]
            table = pd.DataFrame(dict(draw=name, split=split, section=section, bin=np.arange(1, 101),
                                      laps=len(v), distance_m=grid[j], measured_kph=v.mean(axis=0),
                                      brake_pct=100*np.nanmean(brake, axis=0), full_pct=100*np.nanmean(gas, axis=0)))
            for k, mode in enumerate(SCENARIOS):
                table[mode+"_bias"] = residual[:, k].mean(axis=0)
                table[mode+"_mae"] = abs(residual[:, k]).mean(axis=0)
            records.append(table)
        print(name, split, flush=True)
    pd.concat(records).to_parquet(out/f"{name}-profiles.parquet", index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    out = args.root/"s9_circuit"
    with ProcessPoolExecutor(args.workers) as pool:
        list(pool.map(profiles, [(args.source/d, args.root) for d in DRAWS]))
    data = pd.concat([pd.read_parquet(out/f"{d}-profiles.parquet") for d in DRAWS])
    group = data.groupby(["split", "section", "bin"])
    group.mean(numeric_only=True).assign(min_n=group.laps.min(), max_n=group.laps.max()).to_csv(
        out/"profiles.csv", float_format="%.5f")


if __name__ == "__main__":
    main()
