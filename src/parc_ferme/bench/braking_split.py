"""Where the revised path's error in Barcelona's heavy-braking sections comes from. Replays the scored held-out laps
from a backtest's saved setup on the revised path, as the backtest runs it, then again with one thing changed: the
brake utilisation across the range brake work supports, the wings closing out of straight mode over 0.2 s and over
the FIA maximum of 0.4 s instead of at once (also holding the revised lap's energy), and each of the race replay's
factors on its own. Each section gets the sim's time, braking time, full-throttle time and energy flows, next to the
drivers' time and their brake-on and full-throttle time. The sim's time is also cut at the corner apexes inside each
heavy-braking section, which puts each change on the run into a corner. The drivers' times can't be cut there: a
gate at an apex is too sensitive to where the line and the driven path part. Nothing is fitted to lap time.

    python -m parc_ferme.bench.braking_split OUT BACKTEST [BACKTEST ...]     one backtest folder per line-search draw
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import pandas as pd

from ..models.brakes import MAX_WING_TRANSITION_S
from ..sim.barcelona import RACE_FACTORS, fuel, load_setup
from ..sim.barcelona_sections import segment_sums
from ..sim.lapsim import simulate
from . import energy_split

LAP = energy_split.LAP
HEAVY_BRAKING = ("T1–T3", "T4", "T5–T6", "T7–T8", "T10–T12")
UTILISATION = (.80, .85, .90, .95, 1.)
VARIANTS = {"revised": {}, **{f"utilisation {u:.2f}": {"utilisation": u} for u in UTILISATION},
            **{f"wings {s:.1f} s": {"wing_close_s": s} for s in (.2, MAX_WING_TRANSITION_S)},
            f"wings {MAX_WING_TRANSITION_S:.1f} s, same energy": {"wing_close_s": MAX_WING_TRANSITION_S,
                                                                  "same_energy": True},
            **{f"only {f}": {"factors": frozenset({f})} for f in sorted(RACE_FACTORS)},
            "race": {"factors": RACE_FACTORS}}


def replay(cal, line, zones, lap, conditions, *, utilisation=None, wing_close_s=0., factors=None, budget_mj=None):
    """One lap on the revised path as the backtest runs it, with the brake utilisation or the wings' closing time
    changed, or as the race replay runs it with only `factors`; spending what it harvests or `budget_mj`."""
    if factors is None:
        line, car, brakes, steps, loads = cal.setup(line, lap.team, lap.tyre_age, fuel(lap.lap_number))
    else:
        line, car, brakes, steps, loads = cal.setup(line, lap.team, lap.tyre_age, fuel(lap.lap_number),
                                                    revision="race", conditions=conditions, factors=factors)
    if utilisation is not None:
        brakes = replace(brakes, utilisation=utilisation)
    return simulate(line, car, zones, braking_model=brakes, step_m=steps, loads=loads, wing_close_s=wing_close_s,
                    budget_mj=budget_mj)


def sections(lap, length, gates):
    """energy_split's section totals, with the time the sim brakes [s], at more than 0.1 g of braking force."""
    tr = lap.trace
    return energy_split.sections(lap, length, gates).assign(
        brake_s=segment_sums(tr, length, tr.t_step * (tr.brake == 100), gates.start, gates.end))


def apex_parts(gates, corners):
    """The heavy-braking sections cut at the corner apexes inside them: the run into each apex, and out of the
    last."""
    rows = []
    for g in gates[gates.section.isin(HEAVY_BRAKING)].itertuples():
        inside = corners[(corners.line_m > g.start) & (corners.line_m < g.end)]
        cuts = [g.start, *inside.line_m, g.end]
        names = [f"into T{c}" for c in inside.corner] + [f"out of T{inside.corner.iloc[-1]}"]
        rows += [dict(section=n, heavy=g.section, start=a, end=b) for n, a, b in
                 zip(names, cuts[:-1], cuts[1:], strict=True)]
    return pd.DataFrame(rows)


def run(folder):
    """Every variant of every lap the backtest scores against the release: a lap table, a section table and the
    heavy-braking sections cut at the apexes."""
    folder = Path(folder)
    cal, line, zones = load_setup(folder / "setup.npz")
    gates = pd.read_csv(folder / "section_geometry.csv")
    parts = apex_parts(gates, pd.read_csv(folder / "corner_geometry.csv"))
    conditions = pd.read_csv(folder / "race_conditions.csv").set_index(LAP)
    laps = pd.read_csv(folder / "lap_predictions.csv").dropna(subset=["published_physics"])
    lap_rows, section_rows, part_rows = [], [], []
    for r in laps.itertuples():
        weather = conditions.loc[(r.driver_number, r.lap_number)]
        budget = None
        for name, options in VARIANTS.items():
            options = dict(options)
            same = options.pop("same_energy", False)
            lap = replay(cal, line, zones, r, weather, budget_mj=budget if same else None, **options)
            budget = lap.deploy_mj if name == "revised" else budget
            key = dict(driver_number=r.driver_number, lap_number=r.lap_number, variant=name)
            lap_rows.append(key | {"sim_s": lap.lap_time, "deploy_mj": lap.deploy_mj, "harvest_mj": lap.harvest_mj})
            section_rows.append(sections(lap, line.length, gates).assign(**key))
            part_rows.append(sections(lap, line.length, parts).assign(heavy=parts.heavy.to_numpy(), **key))
    return (pd.DataFrame(lap_rows).assign(utilisation=cal.brake_utilisation),
            pd.concat(section_rows, ignore_index=True), pd.concat(part_rows, ignore_index=True))


def section_table(sections, observed):
    """Mean of each section over its own timed laps: the error, the sim's braking and full-throttle time and energy
    flows, and the drivers' brake-on and full-throttle time where their pedal traces cover the section."""
    drivers = observed[[*LAP, "section", "observed_s", "brake_on_pct", "full_throttle_pct"]]
    t = sections.merge(drivers, on=[*LAP, "section"], validate="many_to_one").dropna(subset=["observed_s"])
    t = t.assign(error_s=t.time_s - t.observed_s, drivers_brake_s=t.brake_on_pct / 100 * t.observed_s,
                 drivers_full_throttle_s=t.full_throttle_pct / 100 * t.observed_s)
    return (t.groupby(["variant", "section"], sort=False)
            .agg(timed=("error_s", "size"), error_s=("error_s", "mean"), brake_s=("brake_s", "mean"),
                 drivers_brake_s=("drivers_brake_s", "mean"), full_throttle_s=("full_throttle_s", "mean"),
                 drivers_full_throttle_s=("drivers_full_throttle_s", "mean"), deploy_mj=("deploy_mj", "mean"),
                 regen_mj=("regen_mj", "mean"))
            .reset_index())


def score(folder, laps, sections, parts):
    """Each variant against the drivers, by held-out split, with the check that the revised and race variants
    replay the backtest, and the sim's mean time on each apex part over the split's laps."""
    folder = Path(folder)
    stored = pd.read_csv(folder / "lap_predictions.csv")[[*LAP, "split", "lap_time", "fixed", "race"]]
    observed = pd.read_csv(folder / "section_predictions.csv")
    scored = laps.merge(stored, on=LAP, validate="many_to_one")
    check = {}
    for name, column in (("revised", "fixed"), ("race", "race")):
        replayed = scored[scored.variant.eq(name)]
        check[name] = float((replayed.sim_s - replayed[column]).abs().max())
    tables, cuts = [], []
    for split in ("driver", "stint"):
        keys = stored.loc[stored.split.eq(split), LAP]
        mine = scored.merge(keys, on=LAP)
        whole = (mine.assign(error_s=mine.sim_s - mine.lap_time).groupby("variant", sort=False)
                 .agg(timed=("error_s", "size"), error_s=("error_s", "mean"), deploy_mj=("deploy_mj", "mean"),
                      regen_mj=("harvest_mj", "mean"))
                 .reset_index().assign(section="Whole lap"))
        table = section_table(sections.merge(keys, on=LAP), observed)
        tables.append(pd.concat([table, whole], ignore_index=True).assign(split=split))
        cuts.append(parts.merge(keys, on=LAP).groupby(["variant", "heavy", "section"], sort=False)
                    .agg(laps=("time_s", "size"), time_s=("time_s", "mean"), brake_s=("brake_s", "mean"))
                    .reset_index().assign(split=split))
    utilisation = float(laps.utilisation.iloc[0])
    return (check, pd.concat(tables, ignore_index=True).assign(utilisation=utilisation),
            pd.concat(cuts, ignore_index=True).assign(utilisation=utilisation))


def draw(folder):
    laps, sections, parts = run(folder)
    return Path(folder).name, *score(folder, laps, sections, parts)


# Changes from one variant to another, scaled: utilisation as the mean step of 0.05 across the range brake work
# can't separate.
CHANGES = {"utilisation +0.05": ("utilisation 0.95", "utilisation 0.85", .5),
           "wings 0.4 s": ("wings 0.4 s", "revised", 1.),
           "wings 0.4 s, same energy": ("wings 0.4 s, same energy", "revised", 1.),
           "rear-axle recovery": ("only rear_recovery", "revised", 1.)}


def spread(x):
    return f"{x.mean():+.3f} ({x.min():+.3f} to {x.max():+.3f})"


def main(out, folders):
    with ProcessPoolExecutor(max_workers=min(len(folders), 4)) as pool:
        results = list(pool.map(draw, folders))
    table = pd.concat([t.assign(draw=name) for name, _, t, _ in results], ignore_index=True)
    parts = pd.concat([p.assign(draw=name) for name, _, _, p in results], ignore_index=True)
    Path(out).mkdir(parents=True, exist_ok=True)
    table.to_csv(Path(out) / "sections.csv", index=False)
    parts.to_csv(Path(out) / "corners.csv", index=False)
    print("replay check, largest difference from the backtest's revised and race laps [s]:",
          max(c["revised"] for _, c, _, _ in results), max(c["race"] for _, c, _, _ in results))
    print("fitted brake utilisation by draw:", {name: float(t.utilisation.iloc[0]) for name, _, t, _ in results})
    t = table[table.split.eq("driver")]
    by = t.pivot_table(index=["variant", "draw"], columns="section", values="error_s", sort=False)
    by["heavy braking"] = by[list(HEAVY_BRAKING)].sum(axis=1)
    print("\nunseen drivers, mean signed error [s] over the draws (min to max): heavy-braking sum, its sections, lap")
    for variant in VARIANTS:
        e = by.loc[variant]
        sections = "  ".join(f"{s} {e[s].mean():+.3f}" for s in HEAVY_BRAKING)
        print(f"   {variant:26s} {spread(e['heavy braking'])}  {sections}  lap {e['Whole lap'].mean():+.3f}")
    print("\nunseen drivers, paired change [s] over the draws (min to max): heavy-braking sum, its sections, lap")
    for label, (a, b, scale) in CHANGES.items():
        d = (by.loc[a] - by.loc[b]) * scale
        sections = "  ".join(f"{s} {d[s].mean():+.3f}" for s in HEAVY_BRAKING)
        print(f"   {label:26s} {spread(d['heavy braking'])}  {sections}  lap {spread(d['Whole lap'])}")
    p = parts[parts.split.eq("driver")].pivot_table(index="draw", columns=["variant", "section"], values="time_s",
                                                    sort=False)
    print("\nunseen drivers, change in the sim's time [s] cut at the apexes, mean over the draws")
    for label, (a, b, scale) in CHANGES.items():
        d = (p[a] - p[b]) * scale
        print(f"   {label:26s} " + "  ".join(f"{c} {d[c].mean():+.4f}" for c in d.columns))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
