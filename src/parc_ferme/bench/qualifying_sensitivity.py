"""Matched perturbations for one entry, retaining the same practice data and weather forecast."""

import pickle
from dataclasses import replace

import numpy as np
import pandas as pd

from ..sim.platform_motion import Platform
from .qualifying import DEST, simulate


def scenarios(name, driver, out=DEST):
    folder = out / name
    ctx = pickle.loads((folder / "inputs.pkl").read_bytes())
    seed = pickle.loads((folder / f"{driver}.pkl").read_bytes())
    base = pd.read_parquet(folder / f"{driver}.parquet")
    entry = ctx[-1][driver]["entry"]
    credit = float(base.recovery_credit.iloc[0])
    changes = [
        ("reference", {}, {}),
        ("wing +3%", dict(wing=0.03), {}),
        ("grip -1%", dict(grip=0.99 * entry.grip), {}),
        ("5 kg more fuel", dict(fuel_kg=entry.fuel_kg + 5), {}),
        ("used tyres", dict(tyre_age=entry.tyre_age + 5), {}),
        ("cool start", dict(surface_c=78.0, core_c=76.0, front_disc_mj=0.2, rear_disc_mj=0.1), {}),
        ("one second behind", {}, dict(gap_s=1.0)),
        ("no wheel inertia", {}, dict(platform=Platform(wheel_inertia=0.0))),
        ("fixed aero map", {}, dict(platform=Platform(aero_gain=0.0))),
        ("still air", {}, {}),
    ]
    rows = []
    for label, setup, options in changes:
        local = ctx
        if label == "still air":
            local = (*ctx[:5], dict(ctx[5], wind_ms=0.0), ctx[-1])
        tr = base
        if label != "reference":
            tr, _ = simulate(local, driver, override=replace(entry, **setup), seed=seed, credit=credit, **options)
        rows.append(
            dict(
                track=name,
                driver=driver,
                scenario=label,
                seconds=tr.dt_s.sum(),
                change_ms=1000 * (tr.dt_s.sum() - base.dt_s.sum()),
                speed_change_kph=np.mean(abs(tr.speed_ms - base.speed_ms)) * 3.6,
                front_peak_c=tr.front_surface_c.max(),
                rear_peak_c=tr.rear_surface_c.max(),
                burn=tr.fuel_kg.iloc[0] - tr.fuel_kg.iloc[-1],
                end_charge=tr.charge_mj.iloc[-1],
            )
        )
        pd.DataFrame(rows).to_csv(out / f"scenarios-{name}-{driver}.csv", index=False)
        print(driver, label, round(rows[-1]["change_ms"], 1), flush=True)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    scenarios("Spielberg", "VER")
