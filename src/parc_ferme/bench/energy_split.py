"""Is the race replay's error a battery-allocation error? Replays Barcelona's scored held-out laps from a
backtest's saved setup: as the backtest does, with the MGU-K deploying below v* anywhere on the lap; with it allowed
to deploy only inside the straight-mode zones (step 2); and with the drive force limited to the rear axle's grip
(step 3). Each confined or limited replay runs twice: spending what its own lap harvests, and spending the energy
the first replay spent on that lap. All run under the same speed cap, and nothing is fitted to lap time.

    python -m parc_ferme.bench.energy_split OUT BACKTEST [BACKTEST ...]     one backtest folder per line-search draw
"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from ..core.car import rules
from ..sim.barcelona import fuel, load_setup
from ..sim.barcelona_sections import segment_sums
from ..sim.lapsim import RearAxle, simulate

LAP = ["driver_number", "lap_number"]
POLICIES = {"anywhere": {}, "straights": {"straights_only": True, "same_energy": True},
            "straights_own_harvest": {"straights_only": True}, "traction": {"traction": True},
            "traction_same_energy": {"traction": True, "same_energy": True}}


def replay(cal, line, zones, lap, conditions, *, straights_only=False, traction=False, budget_mj=None):
    """One lap's race-conditions replay, as the backtest runs it, with deployment confined to the zones, or with the
    rear axle limiting the drive, spending what the lap harvests or `budget_mj`."""
    line, car, brakes, steps, loads = cal.setup(line, lap.team, lap.tyre_age, fuel(lap.lap_number), revision="race",
                                                conditions=conditions)
    if straights_only:
        loads = replace(loads, deploy_map=np.asarray(zones, float))
    return simulate(line, car, zones, braking_model=brakes, step_m=steps, loads=loads, budget_mj=budget_mj,
                    axle=RearAxle() if traction else None)


def sections(lap, length, gates):
    """Time [s], MGU-K deployment and recovery [MJ] and time at 95% throttle or more [s] in each section."""
    tr = lap.trace

    def total(increments):
        return segment_sums(tr, length, increments, gates.start, gates.end)

    return pd.DataFrame({"section": gates.section.to_numpy(), "time_s": total(tr.t_step),
                         "deploy_mj": total(tr.deploy_kw * tr.t_step / 1e3),
                         "regen_mj": total(tr.regen_kw * tr.t_step / 1e3),
                         "full_throttle_s": total(tr.t_step * (tr.throttle >= 95))})


def line_speed(lap, length):
    tr = lap.trace
    return float(np.interp(0., tr.distance.to_numpy(), tr.v_kph.to_numpy(), period=length))


def run(folder):
    """The replays of every lap the backtest scores against the release: a lap table and a section table."""
    folder = Path(folder)
    cal, line, zones = load_setup(folder / "setup.npz")
    gates = pd.read_csv(folder / "section_geometry.csv")
    conditions = pd.read_csv(folder / "race_conditions.csv").set_index(LAP)
    laps = pd.read_csv(folder / "lap_predictions.csv").dropna(subset=["published_physics"])
    cap = rules()["power_unit"]["harvest_per_lap_mj"]
    lap_rows, section_rows = [], []
    for r in laps.itertuples():
        weather = conditions.loc[(r.driver_number, r.lap_number)]
        budget = None
        for policy, options in POLICIES.items():
            key = dict(driver_number=r.driver_number, lap_number=r.lap_number, policy=policy)
            same = options.get("same_energy", False)
            try:
                lap = replay(cal, line, zones, r, weather, straights_only=options.get("straights_only", False),
                             traction=options.get("traction", False), budget_mj=budget if same else None)
            except ValueError as error:
                if policy == "anywhere" or "battery window" not in str(error):
                    raise
                lap_rows.append(key | {"battery_window_exceeded": True})
                continue
            target = budget if same else min(lap.harvest_mj, cap)
            budget = lap.deploy_mj if policy == "anywhere" else budget
            lap_rows.append(key | {"battery_window_exceeded": False, "lap_time": lap.lap_time,
                                   "deploy_mj": lap.deploy_mj, "target_mj": target, "harvest_mj": lap.harvest_mj,
                                   "v_star_kph": lap.deploy_below_kph, "soc_swing_mj": lap.soc_swing_mj,
                                   "line_kph": line_speed(lap, line.length)})
            section_rows.append(sections(lap, line.length, gates).assign(**key))
    return pd.DataFrame(lap_rows), pd.concat(section_rows, ignore_index=True)


def section_errors(sections, observed):
    """Mean signed error of each section over its own timed laps, with the mean energy flows and full-throttle
    shares on those laps (the drivers' share where their pedal trace covers the section)."""
    drivers = observed[[*LAP, "section", "observed_s", "full_throttle_pct"]].rename(
        columns={"full_throttle_pct": "observed_full_throttle_pct"})
    t = sections.merge(drivers, on=[*LAP, "section"], validate="many_to_one").dropna(subset=["observed_s"])
    t = t.assign(error_s=t.time_s - t.observed_s, full_throttle_pct=100 * t.full_throttle_s / t.time_s)
    return (t.groupby("section", sort=False)
            .agg(timed=("error_s", "size"), error_s=("error_s", "mean"), mae_s=("error_s", lambda e: e.abs().mean()),
                 deploy_mj=("deploy_mj", "mean"), regen_mj=("regen_mj", "mean"),
                 full_throttle_pct=("full_throttle_pct", "mean"),
                 observed_full_throttle_pct=("observed_full_throttle_pct", "mean"))
            .reset_index())


def score(folder, laps, sections):
    """Each replay against the drivers, by held-out split, with the check that the first replays the backtest."""
    folder = Path(folder)
    stored = pd.read_csv(folder / "lap_predictions.csv")[[*LAP, "split", "lap_time", "race"]]
    observed = pd.read_csv(folder / "section_predictions.csv")
    line = observed[observed.section.eq("Start to T1 braking")][[*LAP, "entry_kph"]]
    laps = laps.rename(columns={"lap_time": "sim_s"}).merge(stored, on=LAP, validate="many_to_one")
    laps = laps.merge(line, on=LAP, how="left", validate="many_to_one")
    base = laps[laps.policy.eq("anywhere")]
    sim = sections[sections.policy.eq("anywhere")].merge(observed[[*LAP, "section", "race"]], on=[*LAP, "section"])
    out = {"check": {"lap_s": float((base.sim_s - base.race).abs().max()),
                     "section_s": float((sim.time_s - sim.race).abs().max())}}
    for split in ("driver", "stint"):
        keys = stored.loc[stored.split.eq(split), LAP]
        for policy in POLICIES:
            mine = laps[laps.policy.eq(policy)].merge(keys, on=LAP)
            ok = mine[~mine.battery_window_exceeded]
            error = ok.sim_s - ok.lap_time
            part = sections[sections.policy.eq(policy)].merge(keys, on=LAP)
            table = section_errors(part, observed)
            out[f"{split}/{policy}"] = {
                "laps": len(mine), "battery_window_exceeded": int(mine.battery_window_exceeded.sum()),
                "lap_bias_s": float(error.mean()), "lap_mae_s": float(error.abs().mean()),
                "deploy_mj": float(ok.deploy_mj.mean()), "harvest_mj": float(ok.harvest_mj.mean()),
                "missed_target_mj": float((ok.deploy_mj - ok.target_mj).abs().max()),
                "v_star_kph": float(ok.v_star_kph.median()), "soc_swing_mj": float(ok.soc_swing_mj.max()),
                "line_kph": float(ok.line_kph.mean()), "observed_line_kph": float(ok.entry_kph.mean()),
                "sections": table.set_index("section").to_dict("index")}
    return out


def draw(folder, out):
    laps, sections = run(folder)
    target = Path(out) / Path(folder).name
    target.mkdir(parents=True, exist_ok=True)
    laps.to_csv(target / "laps.csv", index=False)
    sections.to_csv(target / "sections.csv", index=False)
    return Path(folder).name, score(folder, laps, sections)


def main(out, folders):
    with ProcessPoolExecutor(max_workers=len(folders)) as pool:
        results = dict(pool.map(draw, folders, [out] * len(folders)))
    Path(out, "summary.json").write_text(json.dumps(results, indent=1))
    names = list(results)
    print("replay check, largest difference from the backtest's race replay [s]:",
          max(results[n]["check"]["lap_s"] for n in names), max(results[n]["check"]["section_s"] for n in names))
    for split in ("driver", "stint"):
        for policy in POLICIES:
            r = [results[n][f"{split}/{policy}"] for n in names]
            print(f"\n== {split} / {policy}: laps {r[0]['laps']}, battery window exceeded",
                  [x["battery_window_exceeded"] for x in r])
            for k in ("lap_bias_s", "lap_mae_s", "deploy_mj", "harvest_mj", "missed_target_mj", "v_star_kph",
                      "soc_swing_mj", "line_kph", "observed_line_kph"):
                v = np.array([x[k] for x in r])
                print(f"   {k:18s} {v.mean():8.3f}  ({v.min():.3f} to {v.max():.3f})")
            for section in r[0]["sections"]:
                e = np.array([x["sections"][section]["error_s"] for x in r])
                d = np.array([x["sections"][section]["deploy_mj"] for x in r])
                f = np.array([x["sections"][section]["full_throttle_pct"] for x in r])
                o = r[0]["sections"][section]["observed_full_throttle_pct"]
                print(f"   {section:22s} timed {r[0]['sections'][section]['timed']:4d}  error {e.mean():+.3f} "
                      f"({e.min():+.3f} to {e.max():+.3f})  deploy {d.mean():.3f} MJ  full throttle {f.mean():5.1f}% "
                      f"(drivers {o:5.1f}%)")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
