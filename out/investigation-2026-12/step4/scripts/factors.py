"""Step 4 counterfactuals on the revised path, section by section: brake utilisation within the range brake work
supports, and the race replay's factors one at a time. Usage: factors.py OUT.csv BACKTEST [BACKTEST ...]"""
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from parc_ferme.bench.energy_split import LAP, section_errors, sections
from parc_ferme.sim.barcelona import RACE_FACTORS, fuel, load_setup
from parc_ferme.sim.lapsim import simulate

VARIANTS = {"fixed": {}, "util_0.85": {"use": .85}, "util_0.95": {"use": .95}, "util_1.00": {"use": 1.},
            "util_0.80": {"use": .80},
            **{f"only_{f}": {"factors": frozenset({f})} for f in sorted(RACE_FACTORS)},
            "energy": {"factors": frozenset({"rear_recovery", "limit_deploy"})}, "race": {"factors": RACE_FACTORS}}


def run(folder):
    folder = Path(folder)
    cal, line, zones = load_setup(folder / "setup.npz")
    gates = pd.read_csv(folder / "section_geometry.csv")
    conditions = pd.read_csv(folder / "race_conditions.csv").set_index(LAP)
    laps = pd.read_csv(folder / "lap_predictions.csv").dropna(subset=["published_physics"])
    rows, lap_rows = [], []
    for r in laps.itertuples():
        w = conditions.loc[(r.driver_number, r.lap_number)]
        for name, o in VARIANTS.items():
            if "factors" in o:
                ln, car, brakes, steps, loads = cal.setup(line, r.team, r.tyre_age, fuel(r.lap_number), revision="race",
                                                          conditions=w, factors=o["factors"])
            else:
                ln, car, brakes, steps, loads = cal.setup(line, r.team, r.tyre_age, fuel(r.lap_number))
            if "use" in o:
                brakes = replace(brakes, utilisation=o["use"])
            lap = simulate(ln, car, zones, braking_model=brakes, step_m=steps, loads=loads)
            key = dict(driver_number=r.driver_number, lap_number=r.lap_number, policy=name)
            rows.append(sections(lap, line.length, gates).assign(**key))
            lap_rows.append(key | {"sim_s": lap.lap_time})
    return folder.name, pd.DataFrame(lap_rows), pd.concat(rows, ignore_index=True)


if __name__ == "__main__":
    out, folders = sys.argv[1], sys.argv[2:]
    with ProcessPoolExecutor(min(len(folders), 4)) as pool:
        results = list(pool.map(run, folders))
    tabs = []
    for (name, laps, secs), folder in zip(results, folders, strict=True):
        stored = pd.read_csv(Path(folder) / "lap_predictions.csv")
        observed = pd.read_csv(Path(folder) / "section_predictions.csv")
        base = laps[laps.policy.eq("fixed")].merge(stored[[*LAP, "fixed"]], on=LAP)
        race = laps[laps.policy.eq("race")].merge(stored[[*LAP, "race"]], on=LAP)
        print(name, "reproduces stored fixed / race laps:", float((base.sim_s - base.fixed).abs().max()),
              float((race.sim_s - race.race).abs().max()))
        for split in ("driver", "stint"):
            keys = stored.loc[stored.split.eq(split), LAP]
            for policy in VARIANTS:
                part = secs[secs.policy.eq(policy)].merge(keys, on=LAP)
                t = section_errors(part, observed)[["section", "error_s"]].assign(draw=name, split=split,
                                                                                  policy=policy)
                l = laps[laps.policy.eq(policy)].merge(keys, on=LAP).merge(stored[[*LAP, "lap_time"]], on=LAP)
                tabs.append(t)
                tabs.append(pd.DataFrame([dict(section="Whole lap", error_s=float((l.sim_s - l.lap_time).mean()),
                                               draw=name, split=split, policy=policy)]))
    pd.concat(tabs, ignore_index=True).to_csv(out, index=False)
