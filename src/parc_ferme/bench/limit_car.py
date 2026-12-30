"""The season car at its limit: fitted to the laps drivers push on, not to the ones they save their tyres on.

`bench.season` fits practice's long runs, so its grip is what drivers use there. Here one tyre grip for every circuit
and a downforce for each are fitted to the middle driver's best qualifying lap, and the long runs then say what share
of that grip the field uses at race pace. Three more things differ from that car:

    the roads are where they have been moved to since (docs/circuits.md)
    the line is searched with all of it moving at once (`sim.whole_line`), so there are no draws to average
    each circuit has its own drag, read before its race, and the battery's power is worked out with it

No race is read. docs/car-profiles.md has the rules, written before it ran.

    python -m parc_ferme.bench.limit_car OUT [workers]
"""

import pickle
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product, repeat
from pathlib import Path

import numpy as np
import pandas as pd

from ..core.car import Car
from ..models import grip, season
from ..models.driving import measure
from ..practice import push_laps, weekend
from ..session import Session
from ..sim.model import circuit_model
from ..telemetry import placed_samples
from .circuits import QUALIFYING, QUALIFYING_FUEL_KG, SESSIONS, air, needed
from .season import NOMINAL, PRACTICE, ROAD, load, longest_first, measured_corners

QUALIFIED = {name: SESSIONS[name][1] if name in SESSIONS else QUALIFYING for name in PRACTICE}  # None if it was wet
SPRINT_QUALIFYING = {"Shanghai": 11236, "Miami": 11271, "Montreal": 11282, "Silverstone": 11317, "Zandvoort": 11344,
                     "Singapore": 11379}
GUESSED_ROADS = ("Las Vegas",)  # Baku's and Singapore's widths have been measured since `bench.season` ran
START = replace(NOMINAL, fuel_kg=QUALIFYING_FUEL_KG, mu=1.95, cla_corner=3.4)  # the car the first lines are for
ROUNDS = 2  # a line for that car, the fit, a line for the fitted car, and another fit
NEW, OLD = "whole", ("pattern-0", "pattern-1", "pattern-2")  # line searches, the old one with three draws
READINGS = Path(__file__).parents[3] / "docs" / "straight-mode-drag.csv"  # from `bench.straight_drag`
NAMES = {"Spa-Francorchamps": "Spa", "Yas Marina Circuit": "Yas Marina", "Kuala Lumpur": "Sepang",
         "Catalunya": "Barcelona", "Monte Carlo": "Monaco"}


def drag_areas(readings: pd.DataFrame) -> pd.Series:
    """Each circuit's straight-mode drag area [m^2] from the sessions before its race, in clear air, and the middle of
    them all under "typical". Sessions at one circuit disagree by more than their own ranges allow, and every reading
    is trusted that much less. The looser a circuit's reading is, against how far circuits really differ, the more it
    is pulled towards the middle."""
    known = readings[readings.case.eq("clear air") & readings.session.ne("Race")]
    square, by = ((known.high - known.low) / 3.92) ** 2, known.circuit.replace(NAMES)
    repeated = by.duplicated(keep=False)
    spare = repeated.sum() - by[repeated].nunique()
    off = known.drag_m2 - known.drag_m2.groupby(by).transform("mean")
    between = max((off[repeated] ** 2).sum() / spare - square[repeated].mean(), 0.0) if spare else 0.0
    weight = 1 / (square + between)
    sure = weight.groupby(by).sum()
    area = (weight * known.drag_m2).groupby(by).sum() / sure
    scatter = (sure * (area - (sure * area).sum() / sure.sum()) ** 2).sum() - (len(area) - 1)
    spread = max(scatter / (sure.sum() - (sure ** 2).sum() / sure.sum()), 0.0)
    vote = 1 / (spread + 1 / sure)
    middle = (vote * area).sum() / vote.sum()
    return pd.concat([middle + (area - middle) * spread * vote, pd.Series({"typical": middle})])


def dragged(car: Car, circuit, areas: pd.Series) -> Car:
    """`car` with a circuit's drag, or the typical one where none was read. Closed wings keep their gap to open ones."""
    area = float(areas.get(circuit, areas["typical"]))
    return replace(car, cda_straight=area, cda_corner=car.cda_corner + area - car.cda_straight)


def fastest(laps: pd.DataFrame) -> pd.DataFrame:
    """The lap table with only each driver's fastest green lap green."""
    return laps.assign(green=laps.index.isin(laps[laps.green].groupby("driver_number").lap_time.idxmin()))


def before(circuit) -> tuple:
    """The sessions with push laps before a circuit's qualifying: its practice, and sprint qualifying at a sprint.
    What stands in for Shanghai's practice in `PRACTICE` is its sprint, so there it is sprint qualifying alone."""
    practice = () if circuit == "Shanghai" else PRACTICE[circuit]
    return (*practice, *(key for name, key in SPRINT_QUALIFYING.items() if name == circuit))


def searched(session, car, laps, guard, driving, search):
    """A `circuit_model` whose line is searched for `car` the NEW way, or with one draw of the OLD one."""
    if search == NEW:
        return circuit_model(session, car, laps, guard=guard, surveyed=ROAD, driving=driving, method=NEW)
    seed = int(search.removeprefix("pattern-"))
    return circuit_model(session, car, laps, guard=guard, seed=seed or None, surveyed=ROAD, driving=driving,
                         settled=True, evened=True)


def rehearse(circuit, search, car: Car, areas: pd.Series, saved: Path):
    """One circuit. Searches a line for `car` with its drag, air and driving on the push laps before qualifying. Saves
    it with the lowest speed [km/h] at every corner on three kinds of lap, beside the lap model's for any car
    (`season.corner_table`) in that kind's air and on its fuel: the middle driver's best in qualifying ("quali") and
    before it ("push"), and the middle long-run lap ("long")."""
    warnings.filterwarnings("ignore", "All-NaN slice")
    if saved.exists() and load(saved)["asked"] == car:
        return
    session, laps = weekend(before(circuit), push_laps)
    long_session, long_laps = weekend(PRACTICE[circuit])
    pushed = replace(dragged(car, circuit, areas), rho=air(session))
    driving = measure(session, laps[laps.green], ROAD, pushed)
    race_driving = measure(long_session, long_laps[long_laps.green], ROAD, replace(pushed, fuel_kg=grip.FUEL_AVG_KG))
    shape = circuit_model(session, None, laps, surveyed=ROAD)
    every = grip.corner_speeds(session, laps, shape)
    speeds = measured_corners(circuit, every)
    model = searched(session, pushed, laps, every.apex, driving, search)
    windows, reference = speeds.on(model), shape.reference
    at = {n: (shape.corner_fraction[n] + offset / reference.length) % 1.0 for n, offset in speeds.apex.items()}
    kinds = {"push": (session, fastest(laps), car.fuel_kg, driving),
             "long": (long_session, long_laps, grip.FUEL_AVG_KG, race_driving)}
    if QUALIFIED[circuit]:
        qualifying = Session(QUALIFIED[circuit])
        kinds["quali"] = qualifying, fastest(push_laps(qualifying)), car.fuel_kg, driving
    found = {}
    for kind, (s, table, fuel, way) in kinds.items():
        lowest = grip.corner_minima(placed_samples(s.car_data, s.location, table[table.green], reference), at)
        lowest = 3.6 * lowest[lowest.v > 0].groupby("corner").v.median().reindex(list(windows))
        here = replace(pushed, fuel_kg=fuel, rho=air(s))
        found[kind] = {"lowest": lowest, "car": here, "laps": int(table.green.sum()),
                       "table": season.corner_table(model.line, model.zones, here, windows,
                                                    way.on(model.line, model.reference, here))}
    saved.write_bytes(pickle.dumps({"asked": car, "model": model, "windows": windows, "at": at, "kinds": found,
                                    "race_driving": race_driving}))


def practised(out: Path, circuit, search=NEW, k=ROUNDS - 1) -> Path:
    return out / f"{circuit}-{search}-{k}.pkl"


def opened(out: Path, search=NEW, k=ROUNDS - 1) -> dict:
    """What `rehearse` saved of every circuit."""
    return {name: load(practised(out, name, search, k)) for name in PRACTICE}


def used(seen, area) -> pd.Series:
    """The grip used at every corner on one kind of lap `rehearse` saved, for a downforce `area` [m^2]."""
    return season.grip_used(seen["lowest"] / 3.6, seen["car"].mass, area, seen["car"].rho)


def share(kinds, kind, area) -> float:
    """The share of its qualifying grip the field uses on this `kind` of lap: the middle corner's."""
    return float((used(kinds[kind], area) / used(kinds["quali"], area)).median())


def middle_share(saved, kind, without=None) -> float:
    """The middle circuit's `share`, from every circuit with a dry qualifying but `without`."""
    return float(np.median([share(s["kinds"], kind, START.cla_corner) for name, s in saved.items()
                            if "quali" in s["kinds"] and name != without]))


def limit_speeds(kinds, area, push_share) -> pd.Series:
    """The middle driver's lowest speeds [km/h] at the limit: qualifying's or, where that was wet, those of the push
    laps before it, raised by what they usually leave (`push_share`)."""
    if "quali" in kinds:
        return kinds["quali"]["lowest"]
    seen = kinds["push"]
    return 3.6 * season.speed_using(used(seen, area) / push_share, seen["car"].mass, area, seen["car"].rho)


def misfits(saved, not_run=None) -> dict:
    """What `season.fit` needs from every circuit `rehearse` saved but those whose road is a guess. Qualifying at the
    circuit `not_run` is treated as if it hadn't been: nothing here reads it."""
    push_share, seen = middle_share(saved, "push", without=not_run), {}
    for name, s in saved.items():
        if name not in GUESSED_ROADS:
            kinds = {k: v for k, v in s["kinds"].items() if (name, k) != (not_run, "quali")}
            table = kinds["quali" if "quali" in kinds else "push"]["table"]
            seen[name] = season.misfit(table, limit_speeds(kinds, START.cla_corner, push_share))
    return seen


def car_before(saved, circuit) -> Car:
    """The middle car as it would be known before a circuit's qualifying: its grip from the other circuits, and its
    downforce from the push laps run there so far."""
    return season.fit(misfits(saved, not_run=circuit)).at(circuit, saved[circuit]["kinds"]["push"]["car"])


def miss(seen, mu, area) -> float:
    """RMS distance [km/h] of a car's lowest corner speeds from those of one kind of lap `rehearse` saved."""
    speeds = [speed(np.log(mu), np.log(area)).item() for speed in season.curves(seen["table"])]
    return float(np.sqrt(np.mean((np.array(speeds) - seen["lowest"]) ** 2)))


def judged(circuit, out: Path, known: dict, areas: pd.Series) -> dict:
    """One circuit's line of the results: its drag and downforce [m^2], the share of the limit the field uses there on
    long runs and push laps, and how far [km/h] these cars are from the middle driver's corner speeds:

        miss         the fitted car, in qualifying
        old_lines    the same on lines searched the OLD way, with the cars fitted on those
        before       `car_before`, which hasn't seen this qualifying
        unseen       a car from the other circuits alone, with their typical downforce
        long         on long runs, `unseen` at the share of its grip the other circuits use
        long_fitted  on long runs, a car fitted to the other circuits' long runs"""
    saved = opened(out)
    kinds, car = saved[circuit]["kinds"], known[NEW]
    others = season.fit({n: m for n, m in misfits(saved).items() if n != circuit})
    runs = season.fit({n: season.misfit(s["kinds"]["long"]["table"], s["kinds"]["long"]["lowest"])
                       for n, s in saved.items() if n not in (circuit, *GUESSED_ROADS)})
    here, part = car.at(circuit, START), middle_share(saved, "long", without=circuit)
    row = {"circuit": circuit, "drag_m2": float(areas.get(circuit, areas["typical"])),
           "corners": len(kinds["push"]["lowest"]), "downforce_m2": here.cla_corner,
           "long": miss(kinds["long"], part * others.grip, others.downforce),
           "long_fitted": miss(kinds["long"], runs.grip, runs.downforce)}
    if circuit in car.circuits.index:
        row |= car.circuits.loc[circuit, ["low", "high"]].to_dict()
    if "quali" in kinds:
        seen, early = kinds["quali"], car_before(saved, circuit)
        old = [(load(practised(out, circuit, way))["kinds"]["quali"], known[way].at(circuit, START)) for way in OLD]
        row |= {"long_share": share(kinds, "long", here.cla_corner),
                "push_share": share(kinds, "push", here.cla_corner),
                "miss": miss(seen, here.mu, here.cla_corner), "before": miss(seen, early.mu, early.cla_corner),
                "unseen": miss(seen, others.grip, others.downforce),
                "old_lines": np.mean([miss(s, c.mu, c.cla_corner) for s, c in old])}
    return row


def fit(out: Path, workers, areas: pd.Series):
    """The car at its limit for each line search, the NEW one's lines searched again for the car it gave, and a line
    of results per circuit."""
    cars = dict.fromkeys(PRACTICE, START)
    with ProcessPoolExecutor(workers) as pool:
        for k in range(ROUNDS):
            ways = (NEW, *OLD) if k == ROUNDS - 1 else (NEW,)
            names, each = zip(*product(longest_first(PRACTICE), ways), strict=True)
            list(pool.map(rehearse, names, each, [cars[n] for n in names], repeat(areas),
                          [practised(out, n, way, k) for n, way in zip(names, each, strict=True)]))
            known = {way: season.fit(misfits(opened(out, way, k))) for way in ways}
            cars = {name: known[NEW].at(name, START) for name in PRACTICE}
        rows = pool.map(judged, PRACTICE, repeat(out), repeat(known), repeat(areas))
        return known[NEW], pd.DataFrame(rows).set_index("circuit")


if __name__ == "__main__":
    out, workers = Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 4
    out.mkdir(parents=True, exist_ok=True)
    areas = drag_areas(pd.read_csv(READINGS))
    car, table = fit(out, workers, areas)
    table.to_csv(out / "limit.csv")
    (out / "car.pkl").write_bytes(pickle.dumps((car, areas)))
    print(f"grip {car.grip:.3f} ({car.grip_range[0]:.3f} to {car.grip_range[1]:.3f}), typical downforce "
          f"{car.downforce:.2f} m2, spread {car.downforce_spread:.3f}, one corner misses by {car.miss:.1f} km/h")
    print(table.round(3).to_string())
    known = table[table.index.isin(car.circuits.index)]
    raced = known.dropna(subset="miss")
    print(f"closer on the old lines: {(raced.old_lines < raced.miss).sum()} of {len(raced)}, "
          f"{needed(len(raced))} needed")
    print(f"closer on long runs if fitted to them: {(known.long_fitted < known.long).sum()} of {len(known)}, "
          f"{needed(len(known))} needed")
