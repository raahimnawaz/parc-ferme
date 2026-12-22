"""Audit the T1 clock and infer net retarding work on the same laps as the timing replay."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator

from ..core.car import G
from ..laps import LAP_KEY
from ..sim.barcelona import fuel, load_setup
from .t1_actions import ACTIONS, BINS, forecasts, panel
from .t1_deployment import AGE, FUEL
from .t1_factors import DRAWS
from .t1_response import inputs, neutral

WINDOWS = [(0, 10), (10, 20), (20, 30), (30, 40), (10, 40), (40, 70), (70, 100), (0, 100)]


def pedal_cases(predicted, measured):
    """Leave pressure intensity at its training forecast even in the switch replay."""
    yield "map", 0, predicted
    yield "forecast", 7, predicted
    for mode, ix in (("duration", [2]), ("start", [0, 1]), ("observed", [0, 1, 2])):
        action = predicted.copy()
        action[ix] = measured[ix]
        yield mode, 7, action


def work(speed, mass, aero, resistance, ds, lo, hi):
    """Interpolate bin centres to the edges. Positive work means net energy removed [kJ]."""
    edges = np.interp([lo, hi], np.arange(len(speed))+.5, speed)
    kinetic = .0005*mass*(edges[0]**2-edges[1]**2)
    passive = ((aero*speed**2+resistance)[lo:hi]@ds[lo:hi])/1000.
    return kinetic, kinetic-passive


def diagnosis(pred, actual, ds, raw, clock, elapsed, mass, aero, resistance):
    """Separate inverse speed, spatial scale and time alignment. Both speeds are in m/s."""
    obs_time = ds/actual
    model_time = ds/pred
    out = dict(speed_mae=3.6*np.mean(abs(pred-actual)), t1_ms=1000*(clock-elapsed),
               quadrature_ms=1000*(clock-model_time.sum()), residual_ms=1000*(obs_time.sum()-elapsed),
               raw_residual_ms=1000*((raw/actual).sum()-elapsed))
    for lo, hi in WINDOWS:
        sl = slice(lo, hi)
        name = f"b{lo+1}_{hi}"
        out[name+"_ms"] = 1000*(model_time-obs_time)[sl].sum()
        out[name+"_kph"] = 3.6*(pred-actual)[sl].mean()
        out[name+"_mae"] = 3.6*abs(pred-actual)[sl].mean()
        if lo and hi < 100:
            for label, v in (("actual", actual), ("model", pred)):
                ke, net = work(v, mass, aero, resistance, ds, lo, hi)
                out[name+"_"+label+"_ke"] = ke
                out[name+"_"+label+"_work"] = net
    if abs(out["b1_100_ms"]+out["quadrature_ms"]+out["residual_ms"]-out["t1_ms"]) > 1.e-6:
        raise ValueError("time decomposition did not close")
    return out


def cases(folder, root, refresh=False):
    name = folder.name
    cal, line, zones = load_setup(folder/"setup.npz")
    file = root/"t1_inverse"/f"{name}-panel.parquet"
    if refresh:
        data = panel(cal, line, folder)
        data.to_parquet(file, index=False)
    else:
        data = pd.read_parquet(file)
    pred, _, shape = forecasts(data)
    apex = cal.path.corner_m[0]
    edges = np.linspace(apex-150., np.mean(cal.path.corner_m[:2]), 101)
    known = pd.read_parquet(root/"t1_controls"/f"{name}-results.parquet").set_index([*LAP_KEY, "mode"])
    policy = RegularGridInterpolator((FUEL, AGE), np.load(root/"t1_controls"/f"{name}-grid.npy"))
    weather = pd.read_csv(folder/"race_conditions.csv").set_index(LAP_KEY)
    held = data[data.split != "train"].dropna(subset=[*ACTIONS[:3], "t1", *BINS])
    for row in held.itertuples():
        key = row.driver_number, row.lap_number
        kg = fuel(row.lap_number)
        path, car, brakes, steps, loads = cal.setup(
            line, row.team, row.tyre_age, kg, revision="race", conditions=weather.loc[key])
        setup = inputs(path, car, zones, brakes, steps, loads, policy((kg, row.tyre_age)))
        target = data.loc[row.Index, BINS].to_numpy(float)/3.6
        measured = data.loc[row.Index, ACTIONS[:3]].to_numpy(float)
        forecast = pred.loc[row.Index].to_numpy()
        ref = known.loc[(*key, "map")]
        yield row, path, car, setup, edges, apex, target, forecast, measured, shape, ref, known.loc[(*key, "all")]


def run(job):
    folder, root = job
    records = []
    for row, _, _, setup, edges, apex, target, pred, observed, shape, ref, prev in cases(folder, root, True):
        s, _, grade, lengths, _, args = setup[:6]
        ticks = .5*(edges[:-1]+edges[1:])
        ds = np.diff(np.interp(edges, s, np.r_[0., np.cumsum(lengths[:-1])]))
        mass = np.interp(apex, s, args[4])
        resist = np.interp(ticks, s, args[6]+args[4]*G*grade)
        # Diagnostic only. Measured distance contains the gate times and cannot be used for validation.
        aligned = (ds/target).sum()*row.t1_driven_m/ds.sum()
        for mode, mask, action in pedal_cases(pred, observed):
            trace, audit = neutral(setup, apex, action, shape, mask, ref.scale)
            v, dt = trace[:2]
            times = np.interp(edges[[0, -1]], s, np.r_[0., np.cumsum(dt[:-1])])
            duration = times[1]-times[0]
            lap_ms = 1000*(dt.sum()-row.lap_time)
            if mode in ("forecast", "map"):
                check = ref if mode == "map" else prev
                if abs(lap_ms-1000*check.lap_s) > .001 or abs(duration-row.t1-check.t1_s) > 1.e-6:
                    raise ValueError("baseline clock drift")
            values = diagnosis(np.interp(ticks, s, v), target, ds, np.diff(edges), duration, row.t1,
                               mass, args[10]*np.interp(ticks, s, args[1]), resist)
            records.append(dict(draw=folder.name, driver_number=row.driver_number, lap_number=row.lap_number,
                                split=row.split, mode=mode, lap_ms=lap_ms, imbalance=audit[1],
                                duration_s=row.duration_s, bracket_s=row.duration_hi-row.duration_lo,
                                duration_error=pred[2]-row.duration_s, fitted_m=ds.sum(),
                                measured_m=row.t1_driven_m, aligned_ms=1000*(aligned-row.t1), **values))
    print(folder.name, len(records)//5, flush=True)
    pd.DataFrame(records).to_parquet(root/"t1_inverse"/f"{folder.name}.parquet", index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    out = args.root/"t1_inverse"
    out.mkdir(exist_ok=True)
    with ProcessPoolExecutor(args.workers) as pool:
        list(pool.map(run, [(args.source/d, args.root) for d in DRAWS]))
    rows = pd.concat([pd.read_parquet(out/f"{d}.parquet") for d in DRAWS])
    cols = ["t1_ms", "lap_ms", "duration_error", "residual_ms", "raw_residual_ms", "quadrature_ms", "aligned_ms"]
    rows = pd.concat([rows, rows[cols].abs().add_suffix("_abs")], axis=1)
    group = rows.groupby(["split", "mode", "draw"])
    scores = group.mean(numeric_only=True).assign(laps=group.size())
    scores.drop(columns=LAP_KEY).groupby(level=["split", "mode"]).mean().to_csv(out/"clock.csv")


if __name__ == "__main__":
    main()
