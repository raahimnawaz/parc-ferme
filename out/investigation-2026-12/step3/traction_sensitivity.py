"""Draw-0 sensitivity of the traction-capped race replay to the estimated axle parameters (unseen drivers).

    traction_sensitivity.py BACKTEST_DIR OUT.csv
"""
import sys
import numpy as np
import pandas as pd

from parc_ferme.bench import energy_split as E
from parc_ferme.sim.barcelona import fuel, load_setup
from parc_ferme.sim.lapsim import RearAxle, simulate

O, OUT = sys.argv[1], sys.argv[2]
cal, line, zones = load_setup(f"{O}/setup.npz")
gates = pd.read_csv(f"{O}/section_geometry.csv")
cond = pd.read_csv(f"{O}/race_conditions.csv").set_index(E.LAP)
laps = pd.read_csv(f"{O}/lap_predictions.csv").dropna(subset=["published_physics"])
laps = laps[laps.split.eq("driver")]
observed = pd.read_csv(f"{O}/section_predictions.csv")
VARIANTS = {"off": None, "as_built": {}, "rear_weight_0.52": {"weight": .52}, "rear_weight_0.56": {"weight": .56},
            "rear_aero_0.50": {"aero": .50}, "rear_aero_0.60": {"aero": .60},
            "cg_0.25": {"cg_height_m": .25}, "cg_0.32": {"cg_height_m": .32}}
rows, lap_rows = [], []
for r in laps.itertuples():
    w = cond.loc[(r.driver_number, r.lap_number)]
    ln, car, brakes, steps, loads = cal.setup(line, r.team, r.tyre_age, fuel(r.lap_number), revision="race", conditions=w)
    for name, over in VARIANTS.items():
        axle = None if over is None else RearAxle()._replace(**over)
        lap = simulate(ln, car, zones, braking_model=brakes, step_m=steps, loads=loads, axle=axle)
        rows.append(E.sections(lap, line.length, gates).assign(driver_number=r.driver_number, lap_number=r.lap_number,
                                                               policy=name))
        lap_rows.append(dict(driver_number=r.driver_number, lap_number=r.lap_number, policy=name, sim_s=lap.lap_time,
                             lap_time=r.lap_time))
s = pd.concat(rows, ignore_index=True)
s.to_csv(OUT, index=False)
lp = pd.DataFrame(lap_rows)
out = []
for name in VARIANTS:
    t = E.section_errors(s[s.policy.eq(name)], observed).set_index("section")
    l = lp[lp.policy.eq(name)]
    out.append(dict(variant=name, lap_bias=(l.sim_s - l.lap_time).mean(), sf=t.loc["Start to T1 braking", "error_s"],
                    t13=t.loc["T13–T14", "error_s"], t9=t.loc["T9", "error_s"], t4a=t.loc["Approach to T4", "error_s"],
                    abs_sum=t.error_s.abs().sum()))
print(pd.DataFrame(out).round(3).to_string(index=False))
