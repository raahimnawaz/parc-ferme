"""Step 4 counterfactuals on the revised path, section by section, with the sim's braking and full-throttle time
and energy flows next to the drivers' brake-on and full-throttle time: brake utilisation over the range brake work
supports, the wings closing over 0.2 s and over the FIA maximum of 0.4 s, and the race replay's factors one at a
time. Usage: factors2.py OUT.csv BACKTEST [BACKTEST ...]"""
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import pandas as pd

from parc_ferme.bench.energy_split import LAP
from parc_ferme.sim.barcelona import RACE_FACTORS, fuel, load_setup
from parc_ferme.sim.barcelona_sections import segment_sums
from parc_ferme.sim.lapsim import simulate

VARIANTS = {"fixed": {}, **{f"util_{u:.2f}": {"use": u} for u in (.80, .85, .90, .95, 1.)},
            "wings_0.2": {"wings": .2}, "wings_0.4": {"wings": .4},
            **{f"only_{f}": {"factors": frozenset({f})} for f in sorted(RACE_FACTORS)},
            "energy": {"factors": frozenset({"rear_recovery", "limit_deploy"})}, "race": {"factors": RACE_FACTORS}}


def phases(lap, length, gates):
    tr = lap.trace

    def total(x):
        return segment_sums(tr, length, x, gates.start, gates.end)

    return pd.DataFrame({"section": gates.section.to_numpy(), "time_s": total(tr.t_step),
                         "brake_s": total(tr.t_step * (tr.brake == 100)),
                         "full_throttle_s": total(tr.t_step * (tr.throttle >= 95)),
                         "deploy_mj": total(tr.deploy_kw * tr.t_step / 1e3),
                         "regen_mj": total(tr.regen_kw * tr.t_step / 1e3)})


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
            lap = simulate(ln, car, zones, braking_model=brakes, step_m=steps, loads=loads,
                           wing_close_s=o.get("wings", 0.))
            key = dict(driver_number=r.driver_number, lap_number=r.lap_number, policy=name)
            rows.append(phases(lap, line.length, gates).assign(**key))
            lap_rows.append(key | {"sim_s": lap.lap_time, "deploy_mj": lap.deploy_mj, "harvest_mj": lap.harvest_mj,
                                   "utilisation": brakes.utilisation})
    return folder.name, pd.DataFrame(lap_rows), pd.concat(rows, ignore_index=True)


def table(secs, observed, keys):
    obs = observed[[*LAP, "section", "observed_s", "brake_on_pct", "full_throttle_pct"]]
    t = secs.merge(keys, on=LAP).merge(obs, on=[*LAP, "section"], validate="many_to_one")
    t = t.dropna(subset=["observed_s"])
    t = t.assign(error_s=t.time_s - t.observed_s, obs_brake_s=t.brake_on_pct / 100 * t.observed_s,
                 obs_full_throttle_s=t.full_throttle_pct / 100 * t.observed_s)
    return (t.groupby(["policy", "section"], sort=False)
            .agg(timed=("error_s", "size"), error_s=("error_s", "mean"), time_s=("time_s", "mean"),
                 brake_s=("brake_s", "mean"), full_throttle_s=("full_throttle_s", "mean"),
                 deploy_mj=("deploy_mj", "mean"), regen_mj=("regen_mj", "mean"),
                 obs_brake_s=("obs_brake_s", "mean"), obs_full_throttle_s=("obs_full_throttle_s", "mean"))
            .reset_index())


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
              float((race.sim_s - race.race).abs().max()), "| fitted utilisation",
              sorted(laps[laps.policy.eq("fixed")].utilisation.round(3).unique()), flush=True)
        for split in ("driver", "stint"):
            keys = stored.loc[stored.split.eq(split), LAP]
            t = table(secs, observed, keys)
            scored = laps.merge(keys, on=LAP).merge(stored[[*LAP, "lap_time"]], on=LAP)
            whole = (scored.assign(error_s=scored.sim_s - scored.lap_time).groupby("policy", sort=False)
                     .agg(timed=("error_s", "size"), error_s=("error_s", "mean"), deploy_mj=("deploy_mj", "mean"),
                          regen_mj=("harvest_mj", "mean")).reset_index().assign(section="Whole lap"))
            tabs.append(pd.concat([t, whole], ignore_index=True).assign(draw=name, split=split,
                                                                        utilisation=float(base.utilisation.iloc[0])))
    pd.concat(tabs, ignore_index=True).to_csv(out, index=False)
