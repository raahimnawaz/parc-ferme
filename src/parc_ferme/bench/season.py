"""Does one car for every circuit, fitted to practice, reach the corner speeds of races it hasn't seen?

The car has one tyre grip for every circuit and a downforce for each (`models.season`), read from practice long runs
(`practice`) and driven with the battery power, pedal and losses measured there (`models.driving`). docs/season-car.md
has the rules, written before any race was scored. The versions are

    wing     one grip, and this circuit's downforce from its practice: the car under test
    one      one grip and one downforce, from every circuit but this one
    track    `wing`, and a small grip adjustment for each circuit, also from practice
    level    `wing`, and one number for how much grip races have over practice, from the other races
    own      both numbers fitted to the race itself
    carried  the grip and downforce of Barcelona's car, on the season car's lines
    copy     no car: practice's own corner speeds

`wing` and `one` drive lines searched for them in each race. The other cars drive `wing`'s.

    python -m parc_ferme.bench.season fit OUT [workers]             reads practice only, and freezes the cars
    python -m parc_ferme.bench.season recover OUT [workers]         does the fit find the answers of made-up seasons?
    python -m parc_ferme.bench.season race OUT [workers]            drives the frozen cars in the races
    python -m parc_ferme.bench.season score OUT CIRCUITS [workers]  the rules, beside what `bench.circuits` saved

`fit` and `race` take an hour each on nine cores. Started again in the same OUT they keep what is finished, so give them
a new one after changing the code.
"""

import pickle
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.interpolate import RectBivariateSpline
from scipy.optimize import minimize_scalar

from .. import warmup
from ..core.car import Car
from ..core.road import PARTS
from ..core.track import Registration
from ..models import grip, season
from ..models.driving import measure
from ..models.state import MAX_GAP_S
from ..practice import weekend
from ..session import Session
from ..sim.barcelona import RACE
from ..sim.drivetrain import DRAG
from ..sim.lapsim import simulate
from ..sim.model import circuit_model
from ..telemetry import placed_samples
from .circuits import PASS_KPH, SESSIONS, air, needed
from .circuits import misses as barcelona_misses
from .road import SEEDS
from .slices import pooled

# Without Spielberg, whose battery use stays unread for S9 (`models.driving`). Hungary's second practice is scored in
# place of its race, so it isn't here. Barcelona's test days aren't practice. Shanghai's one practice session has
# telemetry on 25 of its 99 long-run laps, so its sprint, run the day before the race, stands in.
PRACTICE = {"Melbourne": (11227, 11228, 11229), "Shanghai": (11240,), "Suzuka": (11246, 11247, 11248),
            "Miami": (11270,), "Montreal": (11281,), "Monaco": (11292, 11293, 11294),
            "Barcelona": (11300, 11301, 11302), "Silverstone": (11316,), "Spa": (11327, 11328, 11329),
            "Hungaroring": (11335, 11337), "Zandvoort": (11343,), "Monza": (11354, 11355, 11356),
            "Madring": (11362, 11363, 11364), "Baku": (11370, 11371, 11372), "Sepang": (11727, 11728, 11729),
            "Singapore": (11378,), "Austin": (11389, 11390, 11391), "Mexico City": (11397, 11398, 11399),
            "Interlagos": (11405, 11406, 11407), "Las Vegas": (11413, 11414, 11415), "Lusail": (11421, 11422, 11423),
            "Yas Marina": (11429, 11430, 11431)}
RACES = {name: SESSIONS[name][0] if name in SESSIONS else RACE for name in PRACTICE}
# A road whose width is a guess can't shape the car or count for a rule. When the car was fitted, three circuits had one
# guess all the way round, an assumption or a press figure: they get the grip and typical downforce of the others, and
# are only reported. Their widths have been read from satellite photos since, Las Vegas's only at T1 to T3
# (docs/circuits.md), and the car hasn't been fitted again.
# The width database has two of Yas Marina's corners the way they were before they were rebuilt, so those are left out.
GUESSED_ROADS = ("Baku", "Las Vegas", "Singapore")
GUESSED_CORNERS = {"Yas Marina": (5, 9)}
COUNTED = [name for name in RACES if name not in ("Barcelona", *GUESSED_ROADS)]
ROAD = PARTS[:1]  # where the white lines are; no dips or slopes
NOMINAL = Car(fuel_kg=grip.FUEL_AVG_KG, **DRAG)
ROUNDS = 2  # a line for a nominal car, the fit, a line for that car, and another fit
SLOW_KPH, AFTER_M = 120.0, (50.0, 70.0)  # rule 4: leaving corners slower than this, this far past the apex
FAST_KPH, BEFORE_M = 160.0, (-150.0, -15.0)  # rule 7: the way into corners faster than this
SAME = 0.10  # rule 5: how close the race's downforce has to be to practice's
IMAGINED = 200  # rule 6: made-up seasons


def load(path):
    return pickle.loads(path.read_bytes())


def longest_first(circuits):
    """In the order that keeps every worker busy to the end."""
    return sorted(circuits, key=lambda n: -Session(RACES[n]).circuit.length_m)


def measured_rows(rows):
    """These rows, one for each `circuit` and `corner`, without the corners whose road is a guess."""
    guessed = [(name, corner) for name, corners in GUESSED_CORNERS.items() for corner in corners]
    return rows[~pd.MultiIndex.from_frame(rows[["circuit", "corner"]]).isin(guessed)]


def measured_corners(circuit, speeds):
    """A circuit's `grip.CornerSpeeds` without the corners whose road is a guess."""
    limited = measured_rows(speeds.limited.assign(circuit=circuit)).drop(columns="circuit")
    return replace(speeds, limited=limited, apex={n: x for n, x in speeds.apex.items() if n in set(limited.corner)})


def fitted(saved, seed):
    """One draw's misfits at the circuits the car is fitted to, from the `saved` practice of each."""
    return {name: season.misfit(s["tables"][seed], s["target"]) for name, s in saved.items()
            if name not in GUESSED_ROADS}


def rehearse(circuit, cars, saved: Path):
    """A circuit's practice. For each draw it searches a line for that draw's car and saves every car's corner speeds
    on it, with the driving measured there and practice's own lowest speed [km/h] at every corner."""
    warnings.filterwarnings("ignore", "All-NaN slice")
    if saved.exists() and load(saved)["cars"] == cars:
        return
    session, laps = weekend(PRACTICE[circuit])
    driving, rho = measure(session, laps[laps.green], ROAD), air(session)
    every = grip.corner_speeds(session, laps, circuit_model(session, None, laps, surveyed=ROAD))
    speeds, tables = measured_corners(circuit, every), {}
    for seed, car in cars.items():
        car = replace(car, rho=rho)
        model = circuit_model(session, car, laps, guard=every.apex, seed=seed or None, surveyed=ROAD, driving=driving,
                              settled=True, evened=True)
        tables[seed] = season.corner_table(model.line, model.zones, car, speeds.on(model), model.driven(car))
    lowest = 3.6 * speeds.every.groupby("corner").v.median()
    saved.write_bytes(pickle.dumps({"cars": cars, "driving": driving, "lowest": lowest, "target": 3.6 * speeds.target,
                                    "tables": tables, "laps": int(laps.green.sum())}))


def practised(out: Path, circuit, k=ROUNDS - 1):
    return out / f"{circuit}-practice-{k}.pkl"


def fit_without(seen, circuit):
    """One grip and one downforce for every circuit but this one."""
    return season.fit({name: m for name, m in seen.items() if name != circuit}, own=())


def fit(out: Path, workers):
    """Fits the cars to practice, draw by draw (`ROUNDS`), and saves every version of them."""
    order, cars = longest_first(PRACTICE), {name: dict.fromkeys(SEEDS, NOMINAL) for name in PRACTICE}
    with ProcessPoolExecutor(workers) as pool:
        for k in range(ROUNDS):
            list(pool.map(rehearse, order, [cars[n] for n in order], [practised(out, n, k) for n in order]))
            saved = {name: load(practised(out, name, k)) for name in PRACTICE}
            seen = [fitted(saved, seed) for seed in SEEDS]
            wing = dict(zip(SEEDS, pool.map(season.fit, seen), strict=True))
            cars = {name: {seed: wing[seed].at(name, NOMINAL) for seed in SEEDS} for name in PRACTICE}
        track = dict(zip(SEEDS, pool.map(partial(season.fit, own=("grip", "downforce")), seen), strict=True))
        pairs = list(product(PRACTICE, SEEDS))
        others = pool.map(fit_without, [seen[seed] for _, seed in pairs], [name for name, _ in pairs])
        one = {pair: car.at(pair[0], NOMINAL) for pair, car in zip(pairs, others, strict=True)}
    versions = {"wing": cars, "track": {n: {s: track[s].at(n, NOMINAL) for s in SEEDS} for n in PRACTICE},
                "one": {n: {s: one[n, s] for s in SEEDS} for n in PRACTICE}}
    (out / "cars.pkl").write_bytes(pickle.dumps({"versions": versions, "wing": wing, "track": track}))
    return wing, track


def race(circuit, version, out: Path):
    """One version of the car in one race: every draw's car, on a line searched for it in the race's air, driven the
    way the field drove practice. `wing`'s lines are saved with how far every other car is from the race on them."""
    warnings.filterwarnings("ignore", "All-NaN slice")
    done = out / f"{circuit}-{version}.csv"
    if done.exists():
        return pd.read_csv(done)
    session = Session(RACES[circuit])
    laps, before = warmup.laps(session), load(practised(out, circuit))
    every = grip.corner_speeds(session, laps, circuit_model(session, None, laps, surveyed=ROAD))
    speeds = measured_corners(circuit, every)
    target, rows = 3.6 * speeds.target, []
    for seed, car in load(out / "cars.pkl")["versions"][version][circuit].items():
        car = replace(car, rho=air(session))
        model = circuit_model(session, car, laps, guard=every.apex, seed=seed or None, surveyed=ROAD,
                              driving=before["driving"], settled=True, evened=True)
        windows, driven = speeds.on(model), model.driven(car)
        if version == "wing":
            seen = season.misfit(season.corner_table(model.line, model.zones, car, windows, driven), target)
            (out / f"{circuit}-race-{seed}.pkl").write_bytes(pickle.dumps((model, windows, car, seen)))
        kph = 3.6 * grip.sim_corner_minima(model.line, car, model.zones, windows, driven=driven)
        rows.append(pd.DataFrame({"corner": target.index, "observed_kph": target.to_numpy(), "kph": kph.to_numpy(),
                                  "copy_kph": before["lowest"].reindex(target.index).to_numpy()}).assign(
            circuit=circuit, version=version, seed=seed, mu=car.mu, cla=car.cla_corner,
            lap_s=simulate(model.line, car, model.zones, **driven).lap_time,
            observed_lap_s=laps.lap_time[laps.green].median()))
    table = pd.concat(rows, ignore_index=True)
    table.to_csv(done, index=False)
    return table


def miss(seen: season.Misfit, mu, area) -> float:
    """RMS miss [km/h] of a car on a saved race line."""
    square = RectBivariateSpline(season.LN_GRIP, season.LN_WING, seen.squares)(np.log(mu), np.log(area)).item()
    return float(np.sqrt(max(square, 0.0) / seen.corners))


def level(seen, cars, left_out) -> float:
    """How much more grip than `cars` the races ask for, one number for every race but `left_out`, each weighing the
    same."""
    others = [(RectBivariateSpline(season.LN_GRIP, season.LN_WING, seen[n].squares / seen[n].corners),
               np.log(cars[n].mu), np.log(cars[n].cla_corner)) for n in seen if n != left_out]
    found = minimize_scalar(lambda x: sum(square(mu + x, area).item() for square, mu, area in others),
                            bounds=(-0.25, 0.25), method="bounded", options={"xatol": 1e-4})
    return float(np.exp(found.x))


def compared(seen, cars, track, barcelona):
    """One draw's cars on `wing`'s lines: how far [km/h] each is from every race, and the grip and downforce [m^2] of
    practice's `cars` beside those of a second fit of the same kind, to the races alone. `seen` has every race's misfit,
    `track` that version's cars, and `barcelona` is the car fitted to its race. Nothing is learned from the races on
    guessed roads, which have no `race_m2`."""
    measured = {n: m for n, m in seen.items() if n not in GUESSED_ROADS}
    raced, counted = season.fit(measured), {n: m for n, m in measured.items() if n != "Barcelona"}
    rows = {}
    for n, here in seen.items():
        car, more = cars[n], level(counted, cars, n)
        rows[n] = {"track": miss(here, track[n].mu, track[n].cla_corner),
                   "level": miss(here, more * car.mu, car.cla_corner),
                   "own": float(np.sqrt(here.squares.min() / here.corners)),
                   "carried": miss(here, barcelona.mu, barcelona.cla_corner), "races_over_practice": more,
                   "grip": car.mu, "practice_m2": car.cla_corner,
                   "race_grip": raced.grip, "race_m2": raced.circuits.downforce.get(n, np.nan)}
    return pd.DataFrame.from_dict(rows, orient="index")


def sliced(circuit, out: Path, before: Path):
    """Real and modelled speeds [km/h] in 100 slices around every corner of a race (`bench.slices`), averaged over the
    draws: `wing`, `wing` with the race's own driving (`raced`), and Barcelona's car driven the default way."""
    session = Session(RACES[circuit])
    laps = warmup.laps(session)
    green = laps[laps.green]
    own_way = measure(session, green, ROAD)
    draws = [load(out / f"{circuit}-race-{seed}.pkl") for seed in SEEDS]
    model = draws[0][0]
    reference = model.reference

    def along(line, zones, car, driven):
        trace = simulate(line, car, zones, **driven).trace.sort_values("s")
        s, _ = Registration.identity().project(line, reference.x, reference.y, lap=True)
        return np.interp(s, trace.s, trace.v_kph, period=line.length)

    kph = {"wing": [along(m.line, m.zones, car, m.driven(car)) for m, _, car, _ in draws],
           "raced": [along(m.line, m.zones, car, own_way.on(m.line, m.reference, car)) for m, _, car, _ in draws]}
    if circuit in SESSIONS:
        saved = [load(before / f"{circuit}-settled-{seed}.pkl") for seed in SEEDS]
        kph["barcelona"] = [along(m.line, m.zones, driven["frozen"], {}) for m, _, _, driven in saved]
    speeds = measured_corners(circuit, grip.corner_speeds(session, laps, model))
    apexes = {n: (model.corner_fraction[n] + offset / reference.length) % 1.0 for n, offset in speeds.apex.items()}
    samples = placed_samples(session.car_data, session.location, green, reference, max_location_gap_s=MAX_GAP_S)
    table = pooled(samples, apexes, reference, {k: np.mean(v, axis=0) for k, v in kph.items()})
    return table.assign(circuit=circuit, lowest_kph=table.corner.map(3.6 * speeds.target))


def errors(here, cars):
    """The `cars`' speed errors [km/h] in these slices, and the corner each is at."""
    return here[list(cars)].sub(here.real_kph, axis=0), [here.circuit, here.corner]


def leaving(slices, cars):
    """RMS speed error [km/h] of each of the `cars` 60 m after a circuit's corners slower than SLOW_KPH."""
    error, corner = errors(slices[(slices.lowest_kph < SLOW_KPH) & slices.from_apex_m.between(*AFTER_M)], cars)
    return np.sqrt((error.groupby(corner).mean() ** 2).groupby("circuit").mean())


def arriving(slices, cars):
    """RMS speed error [km/h] of each of the `cars` in the slices of BEFORE_M, on the way into a circuit's corners
    faster than FAST_KPH. Each corner weighs the same."""
    error, corner = errors(slices[(slices.lowest_kph > FAST_KPH) & slices.from_apex_m.between(*BEFORE_M)], cars)
    return np.sqrt((error ** 2).groupby(corner).mean().groupby("circuit").mean())


def verdicts(misses, exits, entries, area):
    """The rules on one line per circuit: RMS corner-speed `misses`, `exits` and `entries` [km/h] by car, and the
    downforce `area` [m^2] read from practice and from the race. Rule 6 is `recovered`'s."""
    counts = {"1 wing passes": (misses.wing <= PASS_KPH, False),
              "2 wing beats Barcelona's car": (misses.wing < misses.barcelona, True),
              "3 wing beats one": (misses.wing < misses.one, True),
              "4 closer 60 m after slow corners": (exits.wing < exits.barcelona, True),
              "5 same downforce from the race": ((area.race / area.practice - 1).abs() <= SAME, True),
              "7 closer on the way into fast corners": (entries.wing < entries.barcelona, True)}
    return pd.DataFrame([(rule, int(hit.sum()), len(hit), needed(len(hit)) if held else None,
                          bool(hit.sum() >= needed(len(hit))) if held else None)
                         for rule, (hit, held) in counts.items()], columns=["rule", "count", "of", "needed", "holds"])


def score(out: Path, before: Path, workers):
    """Every version's miss, and the rules. Saves one line per circuit, one per corner and draw, and the slices."""
    cars, rows = load(out / "cars.pkl"), pd.read_csv(out / "races.csv")
    saved = cars["versions"]
    draws = [({n: load(out / f"{n}-race-{seed}.pkl")[-1] for n in RACES}, {n: saved["wing"][n][seed] for n in RACES},
              {n: saved["track"][n][seed] for n in RACES},
              load(before / f"{next(iter(SESSIONS))}-settled-{seed}.pkl")[-1]["frozen"]) for seed in SEEDS]
    with ProcessPoolExecutor(workers) as pool:
        table = pd.concat(pool.map(compared, *zip(*draws, strict=True))).groupby(level=0).mean()
        slices = pd.concat(pool.map(sliced, RACES, [out] * len(RACES), [before] * len(RACES)), ignore_index=True)

    def rms(off, by):
        return np.sqrt((off ** 2).groupby(by).mean())

    for version, runs in rows.groupby("version"):
        table[version] = rms(runs.kph - runs.observed_kph, [runs.circuit, runs.seed]).groupby("circuit").mean()
    once = rows[rows.version.eq("wing") & rows.seed.eq(SEEDS[0])]
    table["copy"] = rms(once.copy_kph - once.observed_kph, once.circuit)
    table["barcelona"] = barcelona_misses(measured_rows(pd.read_csv(before / "circuits.csv"))).loc["settled"].frozen
    ranges = pd.concat([car.circuits[["low", "high"]] for car in cars["wing"].values()]).groupby(level=0).mean()
    table = table.join(ranges.add_prefix("practice_"))
    counted = table.loc[COUNTED]
    away = slices[slices.circuit.ne("Barcelona")]
    exits, entries = leaving(away, ["wing", "raced", "barcelona"]), arriving(away, ["wing", "raced", "barcelona"])
    area = counted[["practice_m2", "race_m2"]].set_axis(["practice", "race"], axis=1)
    rules = verdicts(counted, *(x[x.index.isin(COUNTED)] for x in (exits, entries)), area)
    table.join(exits.add_prefix("exit_")).join(entries.add_prefix("entry_")).to_csv(out / "season.csv")
    slices.to_csv(out / "slices.csv", index=False)
    rules.to_csv(out / "rules.csv", index=False)
    return table, exits, entries, rules


def imagined(tables, truth: season.SeasonCar, seed, by_speed=False):
    """A made-up season on real lines: every circuit's misfit, and the downforce it really has. The cars have `truth`'s
    grip and spread of downforce. Each corner misses by `truth.miss` on average, or by an amount that grows with its
    speed and is that large overall."""
    rng = np.random.default_rng(seed)
    known = pd.Series({n: truth.downforce * np.exp(truth.downforce_spread * rng.normal()) for n in tables})
    exact = {n: np.array([speed(np.log(truth.grip), np.log(known[n])).item() for speed in season.curves(table)])
             for n, table in tables.items()}
    typical = np.sqrt(np.mean(np.concatenate(list(exact.values())) ** 2))
    seen = {}
    for n, kph in exact.items():
        size = truth.miss * (kph / typical if by_speed else 1.0)
        seen[n] = season.misfit(tables[n], kph + size * rng.normal(size=len(kph)))
    return seen, known


def recovered(tables, truth, by_speed, seed):
    """Whether one made-up season's ranges hold the true grip, and how many of its downforces; and what it found."""
    seen, known = imagined(tables, truth, seed, by_speed)
    found = season.fit(seen)
    inside = known.between(found.circuits.low, found.circuits.high)
    return {"errors": "grow with speed" if by_speed else "one size", "grip": found.grip,
            "grip_held": found.grip_range[0] <= truth.grip <= found.grip_range[1], "downforce_held": inside.mean(),
            "downforce_off": np.log(found.circuits.downforce / known).std()}


def recover(out: Path, workers):
    """Rule 6, on seasons made up from the car fitted to practice, over the lines of its first draw."""
    tables = {n: load(practised(out, n))["tables"][SEEDS[0]] for n in PRACTICE if n not in GUESSED_ROADS}
    trial = partial(recovered, tables, load(out / "cars.pkl")["wing"][SEEDS[0]])
    with ProcessPoolExecutor(workers) as pool:
        found = pd.DataFrame(pool.map(trial, *zip(*product((False, True), range(IMAGINED)), strict=True), chunksize=5))
    found.to_csv(out / "recovered.csv", index=False)
    return found


if __name__ == "__main__":
    stage, out = sys.argv[1], Path(sys.argv[2])
    rest = sys.argv[4:] if stage == "score" else sys.argv[3:]
    workers = int(rest[0]) if rest else 4
    out.mkdir(parents=True, exist_ok=True)
    if stage == "fit":
        wing, track = fit(out, workers)
        for name, cars in {"wing": wing, "track": track}.items():
            shared = pd.DataFrame([{"grip": c.grip, "low": c.grip_range[0], "high": c.grip_range[1], "m2": c.downforce,
                                    "grip_spread": c.grip_spread, "m2_spread": c.downforce_spread, "miss": c.miss}
                                   for c in cars.values()], cars)
            print(name, shared.agg(["mean", "std"]).round(3).to_string(), sep="\n")
            print(pd.concat([c.circuits for c in cars.values()]).groupby(level=0).mean().round(2).to_string())
    elif stage == "recover":
        print(recover(out, workers).groupby("errors").mean().round(3).to_string())
    elif stage == "race":
        jobs = [(n, version) for n in longest_first(RACES) for version in ("wing", "one")]
        with ProcessPoolExecutor(workers) as pool:
            rows = pd.concat(pool.map(race, *zip(*jobs, strict=True), [out] * len(jobs)), ignore_index=True)
        rows.to_csv(out / "races.csv", index=False)
        print(f"{len(rows)} corner speeds, not scored yet")
    elif stage == "score":
        for table in score(out, Path(sys.argv[3]), workers):
            print(table.round(2).to_string())
    else:
        raise SystemExit(__doc__)
