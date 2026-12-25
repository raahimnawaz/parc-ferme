"""Does Barcelona's car reach the corner speeds of circuits it has never seen?

Each draw of the line search fits the field car to Barcelona's training laps, as `bench.road` does, and freezes it. It
then drives every other 2026 circuit, in that race's air, on a line searched for it there. Four cars are scored on that
line against the field's median lowest speed at each corner:

    frozen  Barcelona's car as it is
    flat    Barcelona's best car without downforce: one sideways g for every corner
    grip    the frozen car with its tyre grip scaled to this circuit, one number fitted here
    own     tyre grip and downforce both fitted here, so what's left is the road, the line and the model, not the car

on up to three roads:

    now     laid around the timing feed's line
    road    the white lines: from photos, or a published width on the centre of the FIA's map (docs/circuits.md)
    whole   and the dips and cross-slope, at the circuits that have been surveyed

and on two of them with nobody saving tyres, the car fitted to each driver's best lap in Barcelona's qualifying and
scored on their best laps elsewhere:

    quali       on `now`'s road
    quali_road  on `road`'s

A miss is the RMS over a circuit's corners, averaged over the draws. The rules were written before the first run:

    1  A circuit passes if the frozen car misses by no more than it does on Barcelona's own final stints (PASS_KPH).
    2  The car's downforce earns its place if `frozen` misses by less than `flat` at more circuits than luck explains:
       so many that a coin would do it less than 1 time in 20 (`needed`), 16 of 22.
    3  A road is better than `now` if the frozen car misses by less on it at that many of the circuits that have it.

Two more were added while the first run was going, before any result was read. The grip a circuit needs should rise with
softer tyres (`tyres`). And `quali` is the fairer test if the frozen car misses by less there than in the race at that
many of the circuits with a dry qualifying: the field held back 12.7% of its corner speed in Barcelona's race, more than
anywhere else. `quali_road` was added after the race had been read and before any qualifying lap was: `now`'s road lets
the car cut chicanes. It is held to the same rule against the race on `road`.

Then the saved draws answer whether any one car would do (`shared`): tyre grip and downforce fitted to every circuit but
the one they are scored on, held to the same pass mark, and to rule 2's count against Barcelona's car. That was written
after the race on today's road had been read, and part of the race on the measured ones.

`slice_corners` shows where in each corner the race car goes wrong on `road`, as `bench.slices` does at Barcelona, and
`downforce_asked` how much downforce each corner's real speed asks of it.

One more case was added after all of that had been read. Tracing why the car crawled through Shanghai's hairpins showed
that the search starts from a line that hugs the inside of them:

    settled     `road`, with the start solved to the end (`track.smoothest_offsets`), in Barcelona and everywhere else

Rule 3 holds it against `road`. Two more checks were written before it ran. Shanghai's corners under 120 km/h, 15 km/h
too slow on average on `road`, should come within the 9 km/h that every other circuit's average is. And by the search's
own measure it did better if the same car laps faster at rule 3's share of the circuits. It didn't, so `both_starts`
also drives the two sets of lines the way each race was measured to be driven. Written before that ran: if the default
driving's strong exits are why, the finished start is ahead there at that share.

    python -m parc_ferme.bench.circuits OUT [workers] [CIRCUIT ...]
"""

import pickle
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from importlib.resources import files
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
from scipy.optimize import least_squares, minimize_scalar
from scipy.stats import binom, spearmanr, t

from .. import warmup
from ..core.car import Car, air_density
from ..core.road import MEASURED, PARTS, survey
from ..models import grip
from ..models.driving import measure
from ..models.state import MAX_GAP_S
from ..session import Session
from ..sim.barcelona import RACE
from ..sim.barcelona_backtest import split_laps
from ..sim.drivetrain import DRAG
from ..sim.lapsim import simulate
from ..sim.model import circuit_model
from ..telemetry import placed_samples
from .road import SEEDS, model_lap
from .slices import PHASES, part, pooled

# Every race but Barcelona's, and its qualifying. Hungary's race feed repeats speeds and freezes positions: its second
# practice stands in. Interlagos had a wet qualifying.
SESSIONS = {"Melbourne": (11234, 11230), "Shanghai": (11245, 11241), "Suzuka": (11253, 11249), "Miami": (11280, 11276),
            "Montreal": (11291, 11287), "Monaco": (11299, 11295), "Spielberg": (11315, 11311),
            "Silverstone": (11326, 11322), "Spa": (11334, 11330), "Hungaroring": (11336, 11338),
            "Zandvoort": (11353, 11349), "Monza": (11361, 11357), "Madring": (11369, 11365), "Baku": (11377, 11373),
            "Sepang": (11731, 11730), "Singapore": (11388, 11384), "Austin": (11396, 11392),
            "Mexico City": (11404, 11400), "Interlagos": (11412, None), "Las Vegas": (11420, 11416),
            "Lusail": (11428, 11424), "Yas Marina": (11436, 11432)}
QUALIFYING = 11303       # Barcelona's
QUALIFYING_FUEL_KG = 8.0  # as bench.straight_drag assumes
CASES = {"now": (), "road": PARTS[:1], "whole": PARTS, "quali": (), "quali_road": PARTS[:1], "settled": PARTS[:1]}
AGAINST = {"road": "now", "whole": "now", "quali": "now", "quali_road": "road", "settled": "road"}  # compared with
CARS = ("frozen", "flat", "grip", "own")
PASS_KPH = 8.14  # docs/barcelona-road.md, `now` on the final stints
NO_WING = 1e-6   # downforce area [m^2] of the car without any
LADDER = (NO_WING, *np.arange(0.5, 8.01, 0.25))  # downforce areas [m^2] tried by `downforce_asked`


def parts_at(case, circuit_key):
    """The surveyed parts of the road a case drives on here; None if it would be the same road as the case before."""
    if case != "whole":
        return CASES[case]
    have = survey(circuit_key)
    parts = tuple(p for p in PARTS if MEASURED[p] in have)
    return parts if len(parts) > 1 else None


def best_grip(model, car, windows, target):
    """`car` with the tyre grip that fits the corner speeds best on the model's line, and nothing else changed."""
    def misfit(log_mu):
        v = grip.sim_corner_minima(model.line, replace(car, mu=float(np.exp(log_mu))), model.zones, windows)
        return float(np.sum((v.reindex(target.index) - target) ** 2))

    found = minimize_scalar(misfit, bounds=tuple(np.log([0.5, 8.0])), method="bounded", options={"xatol": 1e-4})
    return replace(car, mu=float(np.exp(found.x)))


def best_laps(key):
    """A qualifying session, and its lap table with each driver's best lap as the only green one."""
    session = Session(key)
    laps = warmup.laps(session)
    best = laps[laps.green].groupby("driver_number").lap_time.idxmin()
    return session, laps.assign(green=laps.index.isin(best))


def air(session):
    wx = session.weather
    return air_density(wx.pressure.median(), wx.air_temperature.median(), wx.humidity.median())


def home(case, seed):
    """Barcelona's field car on one draw, refitted on the line it ends on, and its best car without downforce."""
    warnings.filterwarnings("ignore", "All-NaN slice")
    session = Session(RACE)
    laps = split_laps(session)
    laps, surveyed, fuel = laps[laps.split.eq("train")], CASES[case], grip.FUEL_AVG_KG
    scored = session, laps
    if case.startswith("quali"):
        scored, fuel = best_laps(QUALIFYING), QUALIFYING_FUEL_KG
    shape = circuit_model(session, None, laps, surveyed=surveyed)
    speeds = grip.corner_speeds(*scored, shape)
    target = speeds.target

    def search(car):
        return circuit_model(session, car, laps, guard=speeds.apex, seed=seed or None, surveyed=surveyed,
                             settled=case == "settled")

    model, field = grip.fit_field_car(shape, search, Car(fuel_kg=fuel, rho=air(scored[0])), target, speeds.on)
    car = grip.fit_car(model.line, model.zones, field.car, speeds.on(model), target).car
    flat = best_grip(model, replace(car, cla_corner=NO_WING, cla_straight=NO_WING), speeds.on(model), target)
    return case, seed, car, flat


def visit(circuit, case, cars, out: Path):
    """One circuit on one road: each draw's frozen cars on a line of their own, and the cars fitted to that line."""
    warnings.filterwarnings("ignore", "All-NaN slice")
    race, qualifying = SESSIONS[circuit]
    session = Session(race)
    surveyed, on_best = parts_at(case, session.meta["circuit_key"]), case.startswith("quali")
    if surveyed is None or on_best and qualifying is None:
        return None
    laps = warmup.laps(session)
    scored = best_laps(qualifying) if on_best else (session, laps)
    speeds = grip.corner_speeds(*scored, circuit_model(session, None, laps, surveyed=surveyed))
    rho, lap_s = air(scored[0]), scored[1].lap_time[scored[1].green].median()
    target, rows = speeds.target, []
    for seed, (car, flat) in cars.items():
        car, flat = replace(car, rho=rho), replace(flat, rho=rho)
        model = circuit_model(session, car, laps, guard=speeds.apex, seed=seed or None, surveyed=surveyed,
                              settled=case == "settled")
        windows = speeds.on(model)
        driven = {"frozen": car, "flat": flat, "grip": best_grip(model, car, windows, target),
                  "own": grip.fit_car(model.line, model.zones, car, windows, target).car}
        (out / f"{circuit}-{case}-{seed}.pkl").write_bytes(pickle.dumps((model, windows, target, driven)))
        kph = {f"{name}_kph": 3.6 * grip.sim_corner_minima(model.line, c, model.zones, windows).reindex(target.index)
               for name, c in driven.items()}
        rows.append(pd.DataFrame({"corner": target.index, "observed_kph": 3.6 * target, **kph}).assign(
            circuit=circuit, case=case, seed=seed, mu=car.mu, cla=car.cla_corner, grip_mu=driven["grip"].mu,
            own_mu=driven["own"].mu, own_cla=driven["own"].cla_corner, line_m=model.line.length,
            lap_s=simulate(model.line, car, model.zones).lap_time, observed_lap_s=lap_s))
    return pd.concat(rows, ignore_index=True)


def shared(out: Path, case, seed):
    """One car for every circuit, on the lines one draw found for Barcelona's: the tyre grip and downforce that fit all
    of them best, each circuit weighing the same. `left_out` is a circuit's miss [km/h] with the car fitted to the
    others (`mu`, `cla`), `all` its miss with the car fitted to every one."""
    paths = {n: out / f"{n}-{case}-{seed}.pkl" for n in SESSIONS}
    visits = {n: pickle.loads(path.read_bytes()) for n, path in paths.items() if path.exists()}
    columns = ["circuit", "case", "seed", "mu", "cla", "left_out", "all"]
    if len(visits) < 2:  # no others to fit a car to
        return pd.DataFrame(columns=columns, dtype=float)

    def errors(p, names):
        off = []
        for model, windows, target, driven in (visits[n] for n in names):
            car = replace(driven["frozen"], mu=float(np.exp(p[0])), cla_corner=float(np.exp(p[1])))
            v = grip.sim_corner_minima(model.line, car, model.zones, windows).reindex(target.index)
            off.append(3.6 * (v - target).to_numpy() / np.sqrt(len(target)))
        return np.concatenate(off)

    def fit(names, start):
        return least_squares(errors, start, args=(names,), diff_step=0.01, xtol=1e-4).x

    best, rows = fit(list(visits), np.log([2.0, 3.0])), []
    for n in visits:
        others = fit([k for k in visits if k != n], best)
        rows.append((n, case, seed, *np.exp(others), np.linalg.norm(errors(others, [n])),
                     np.linalg.norm(errors(best, [n]))))
    return pd.DataFrame(rows, columns=columns)


def slice_corners(circuit, case, out: Path):
    """The frozen car's race speed through every scored corner against the field's, in 100 slices (`bench.slices`),
    averaged over the saved draws."""
    session = Session(SESSIONS[circuit][0])
    laps = warmup.laps(session)
    draws = [pickle.loads((out / f"{circuit}-{case}-{seed}.pkl").read_bytes()) for seed in SEEDS]
    model = draws[0][0]
    reference = model.reference
    apex = grip.corner_speeds(session, laps, model).apex
    samples = placed_samples(session.car_data, session.location, laps[laps.green], reference,
                             max_location_gap_s=MAX_GAP_S)
    laps_run = [model_lap(SimpleNamespace(model=m), driven["frozen"], reference) for m, _, _, driven in draws]
    apexes = {n: (model.corner_fraction[n] + offset / reference.length) % 1.0 for n, offset in apex.items()}
    kph = np.mean([speed for _, speed in laps_run], axis=0)
    return pooled(samples, apexes, reference, {"frozen": kph}).assign(circuit=circuit)


def downforce_asked(circuit, case, out: Path):
    """The downforce area [m^2] at which the frozen car, its tyre grip kept, takes each corner at the field's speed, on
    every line saved for it. Infinite where 8 m^2 is still too slow."""
    found = {}
    for seed in SEEDS:
        saved = out / f"{circuit}-{case}-{seed}.pkl"
        if not saved.exists():
            return None
        model, windows, target, driven = pickle.loads(saved.read_bytes())
        speeds = [grip.sim_corner_minima(model.line, replace(driven["frozen"], cla_corner=area), model.zones, windows)
                  .reindex(target.index) for area in LADDER]
        climb = np.maximum.accumulate(np.array(speeds))
        found[seed] = pd.Series([np.interp(real, v, LADDER, right=np.inf) for real, v in
                                 zip(target, climb.T, strict=True)], target.index)
    return pd.DataFrame(found).rename_axis("corner").median(axis=1).rename("asked_m2").reset_index().assign(
        circuit=circuit, case=case)


def both_starts(circuit, out: Path):
    """Lap time [s] of `road`'s car on the lines found from each start (`road` and `settled`), driven the default way
    and the way that race was measured to be driven (`models.driving`). Spielberg's battery use stays unread, so it has
    only the first."""
    session = Session(SESSIONS[circuit][0])
    laps = warmup.laps(session)
    driving = None if circuit == "Spielberg" else measure(session, laps[laps.green], CASES["road"])
    rows = []
    for seed in SEEDS:
        model, _, _, driven = pickle.loads((out / f"{circuit}-road-{seed}.pkl").read_bytes())
        car, full = driven["frozen"], replace(driven["frozen"], **DRAG)
        settled = pickle.loads((out / f"{circuit}-settled-{seed}.pkl").read_bytes())[0]
        for case, m in {"road": model, "settled": settled}.items():
            measured_s = np.nan if driving is None else simulate(
                m.line, full, m.zones, **driving.on(m.line, m.reference, full)).lap_time
            rows.append({"circuit": circuit, "seed": seed, "case": case,
                         "default_s": simulate(m.line, car, m.zones).lap_time, "measured_s": measured_s})
    return pd.DataFrame(rows)


def keep(new, saved: Path, circuits):
    """`new` rows with the saved ones of the circuits that weren't run again, as `bench.road` keeps its cases."""
    if saved.exists():
        old = pd.read_csv(saved)
        new = pd.concat([old[~old.circuit.isin(circuits)], new], ignore_index=True)
    new.to_csv(saved, index=False)
    return new


def corners(rows, sliced, asked):
    """One line per corner of the race [km/h]: the field's lowest speed, the frozen car's error there on each road, its
    average error in each part of the corner (`slice_corners`), and the downforce the real speeds ask for
    (`downforce_asked`) in the race and in qualifying."""
    g = rows[~rows.case.str.startswith("quali")].groupby(["circuit", "corner", "case"])[["observed_kph", "frozen_kph"]]
    speed = g.mean()
    error = (speed.frozen_kph - speed.observed_kph).unstack("case").reindex(columns=["now", "road", "whole", "settled"])
    parts = (sliced.frozen - sliced.real_kph).groupby([sliced.circuit, sliced.corner, part(sliced).astype(str)]).mean()
    lowest = speed.observed_kph.groupby(level=["circuit", "corner"]).first().rename("lowest_kph")
    areas = asked.set_index(["circuit", "corner", "case"]).asked_m2.unstack("case").reindex(lowest.index)
    areas = areas.reindex(columns=["road", "quali_road"]).set_axis(["race_asks_m2", "quali_asks_m2"], axis=1)
    return pd.concat([lowest, error, parts.unstack()[list(PHASES)], areas], axis=1)


def misses(rows):
    """RMS corner-speed miss [km/h] of every car, averaged over the draws, by road and circuit."""
    squares = rows.assign(**{c: (rows[f"{c}_kph"] - rows.observed_kph) ** 2 for c in CARS})
    draws = np.sqrt(squares.groupby(["case", "circuit", "seed"])[list(CARS)].mean())
    return draws.groupby(level=["case", "circuit"]).mean()


def needed(n):
    """How many of n circuits have to agree before a coin would do it less than 1 time in 20."""
    return int(binom.isf(0.05, n, 0.5)) + 1


def verdicts(table):
    """The rules on a table of `misses`: what was counted, out of how many, and whether it is enough."""
    counts, ran = {}, [c for c in CASES if c in table.index]
    for case in ran:
        here = table.loc[case]
        counts[f"1 {case}: circuits passed"] = int(here.frozen.le(PASS_KPH).sum()), len(here), None
        counts[f"2 {case}: frozen beats flat"] = int(here.frozen.lt(here.flat).sum()), len(here), needed(len(here))
    for case in [c for c in ran if AGAINST.get(c) in ran]:
        here = table.loc[case]
        better = here.frozen.lt(table.loc[AGAINST[case]].frozen[here.index])
        counts[f"3 {case} beats {AGAINST[case]}"] = int(better.sum()), len(here), needed(len(here))
    return pd.DataFrame([(k, n, of, need, None if need is None else n >= need) for k, (n, of, need) in counts.items()],
                        columns=["rule", "count", "of", "needed", "holds"])


def held_back(rows):
    """How much slower [%] the field took each circuit's corners in the race than in qualifying."""
    speed = rows[rows.case.isin(["now", "quali"])].groupby(["case", "circuit", "corner"]).observed_kph.first()
    ratio = np.log(speed.loc["now"] / speed.loc["quali"]).dropna()
    return 100 * (1 - np.exp(ratio.groupby("circuit").mean()))


def summary(rows):
    """One line per circuit and road: the misses, the frozen car's average error, the grip it would take to remove it,
    the car fitted there, and the lap."""
    g = rows.assign(error=rows.frozen_kph - rows.observed_kph, grip_pct=100 * (rows.grip_mu / rows.mu - 1),
                    lap_error_s=rows.lap_s - rows.observed_lap_s).groupby(["case", "circuit"])
    return misses(rows).join(g[["error", "grip_pct", "own_mu", "own_cla", "lap_error_s", "observed_lap_s"]].mean())


def tyres(table, case="now"):
    """The rank correlation between the grip each circuit needs, from `summary`, and the C-number of Pirelli's hard tyre
    there; and the value chance would pass 1 time in 20."""
    needs = table.loc[case].grip_pct
    hard = pd.read_csv(files("parc_ferme.core").joinpath("tyres_2026.csv"), comment="#").set_index("circuit").hard
    limit = t.isf(0.05, len(needs) - 2)
    return spearmanr(needs, hard[needs.index]).statistic, limit / np.hypot(limit, np.sqrt(len(needs) - 2))


if __name__ == "__main__":
    out, workers = Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 4
    circuits = sys.argv[3:] or list(SESSIONS)
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(workers) as pool:
        cars: dict = {case: {} for case in CASES}
        for case, seed, *pair in pool.map(home, *zip(*[(c, s) for c in CASES for s in SEEDS], strict=True)):
            cars[case][seed] = pair
        frozen = pd.DataFrame([(case, car.mu, car.cla_corner, flat.mu) for case, pairs in cars.items()
                               for car, flat in pairs.values()], columns=["case", "mu", "cla", "flat_mu"])
        print(frozen.groupby("case").mean().round(3).to_string())
        jobs = [(n, case, cars[case], out) for case in CASES for n in circuits]
        found = [r for r in pool.map(visit, *zip(*jobs, strict=True)) if r is not None]
        fits = [(out, case, s) for case in CASES if case != "whole" for s in SEEDS]
        one = pd.concat(pool.map(shared, *zip(*fits, strict=True)), ignore_index=True)
        sliced = pd.concat(pool.map(slice_corners, *zip(*[(n, "road", out) for n in circuits], strict=True)))
        asks = [(n, case, out) for case in ("road", "quali_road") for n in circuits]
        asked = pd.concat(pool.map(downforce_asked, *zip(*asks, strict=True)), ignore_index=True)
        starts = pd.concat(pool.map(both_starts, circuits, [out] * len(circuits)), ignore_index=True)
    rows = keep(pd.concat(found, ignore_index=True), out / "circuits.csv", circuits)
    sliced = keep(sliced, out / "slices.csv", circuits)
    asked = keep(asked, out / "asked.csv", circuits)
    starts = keep(starts, out / "starts.csv", circuits)
    one.to_csv(out / "shared.csv", index=False)  # already fitted to every circuit saved in `out`
    corners(rows, sliced, asked).round(1).to_csv(out / "corners.csv")
    table = summary(rows)
    print(table.round(2).to_string())
    print(verdicts(misses(rows)).to_string(index=False))
    lap = starts.groupby(["case", "circuit"])[["default_s", "measured_s"]].mean()
    print("circuits where the finished start is faster", (lap.loc["settled"] < lap.loc["road"]).sum().to_dict(),
          "of", lap.loc["road"].count().to_dict())
    ran = table.index.get_level_values("case").value_counts()
    for case in [c for c in CASES if c != "whole" and ran.get(c, 0) > 2]:
        print(case, "grip rises with softer tyres: {:.2f}, chance passes {:.2f}".format(*tyres(table, case)))
    print(one.groupby(["case", "circuit"])[["mu", "cla", "left_out", "all"]].mean().round(2).to_string())
