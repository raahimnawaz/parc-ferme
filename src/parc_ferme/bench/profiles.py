"""Does each driver's profile fit that driver's own laps, at a circuit it has never seen?

A push lap is read at every corner that grip limits, on every straight and at the line (`read`). `models.profile` turns
the laps of all the other circuits into a profile of each car, and that says how far each driver should be from the
middle of the field here. The versions compared are

    field    everybody drives the middle car
    usual    no car model: a driver's usual gap at the other circuits, one number each for corners, straights and laps
    car      the team's car, without the driver's own part
    profile  the driver's profile: the version under test
    early    the same, from the circuits before this one only: a real forecast
    weekend  the profile, with what the weekend's sessions before this one add to it
    copy     no car model: the driver's own gaps in those sessions, point by point

docs/car-profiles.md has the rules, written before any driver's qualifying speeds were read.

    python -m parc_ferme.bench.profiles read OUT LIMIT TYPE [workers]   reads every push lap of one TYPE of session
    python -m parc_ferme.bench.profiles learn OUT                       how far apart cars are, from practice alone
    python -m parc_ferme.bench.profiles recover OUT [workers]           does it find the profiles of made-up seasons?
    python -m parc_ferme.bench.profiles test OUT TYPE [workers]         the test, and the rules
    python -m parc_ferme.bench.profiles drive OUT LIMIT                 every driver's own car on their own best lap
    python -m parc_ferme.bench.profiles cars OUT TYPE                   every profile at the end of the season

TYPE is practice or qualifying, and LIMIT is where `bench.limit_car` saved its lines. On practice the last session of
each weekend is tested, to try everything out before qualifying is read.
"""

import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import repeat
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.signal import find_peaks

from ..core.car import Car
from ..models import grip, profile
from ..models.profile import KINDS, PARTS, Profile, Spreads
from ..practice import push_laps
from ..session import Session
from ..sim.lapsim import simulate
from ..telemetry import placed_samples
from .circuits import needed
from .limit_car import GUESSED_ROADS, QUALIFIED, SPRINT_QUALIFYING, car_before, opened, practised
from .season import PRACTICE, load

VERSIONS = ["real", "field", "usual", "car", "profile", "early", "weekend", "copy"]
DRY = ("SOFT", "MEDIUM", "HARD")
STEPS = np.diag([0.02, 0.04, 0.03])  # how far each part of a profile moves the car to see what it does
STRAIGHT_KPH, RISE_KPH, DIP_KPH = 200.0, 40.0, 25.0  # a straight gets this fast, from corners this much slower
SLOW = 1.07  # the sport's own limit for a qualifying lap, here against the middle driver's best
FAR = 5.0  # a speed is a glitch of the feed when it differs from the driver's others by this many typical gaps
EARLIEST = 3  # circuits before the `early` version says anything
USUAL = 4.0  # the half-life [circuits] that makes the usual gap as close as it gets on practice
ROW = ["round", "circuit", "session", "type", "tested", "part", "team", "driver"]  # one car in one part of a session
POINT = ["kind", "point"]
IMAGINED = 40  # made-up seasons
RANGE = 1.2816  # standard deviations on each side of an 80% range


def straights(at, kph) -> dict[int, tuple[float, float]]:
    """The straights of a lap, from its speed [km/h] at these lap fractions: the slow points before and after each."""
    n, lap = len(kph), np.tile(kph, 3)
    tops, slow = find_peaks(lap, prominence=RISE_KPH, height=STRAIGHT_KPH)[0], find_peaks(-lap, prominence=DIP_KPH)[0]
    return {k: (float(at[slow[slow < top].max() % n]), float(at[slow[slow > top].min() % n]))
            for k, top in enumerate(tops[(tops >= n) & (tops < 2 * n)], 1)}


def between(f, begin, end):
    """Which lap fractions `f` are after `begin` and before `end`."""
    return ((np.asarray(f) - begin) % 1.0) < ((end - begin) % 1.0)


def sim_readings(saved, car: Car, points: pd.DataFrame) -> np.ndarray:
    """The lap model's readings for `car` at a circuit `bench.limit_car` saved: its lowest speed [m/s] at every corner
    of `points`, its top speed on every straight and its lap time [s]."""
    model = saved["model"]
    lap = simulate(model.line, car, model.zones, **model.driven(car))
    f, v = lap.trace.distance.to_numpy() / model.line.length, lap.trace.v_kph.to_numpy() / 3.6
    read = {"corner": lambda p: v[grip.lap_window(f, saved["windows"][p.point])].min(),
            "straight": lambda p: v[between(f, p.begin, p.end)].max(), "lap": lambda p: lap.lap_time}
    return np.array([read[p.kind](p) for p in points.itertuples()])


def effects(saved) -> pd.DataFrame:
    """What each part of a profile does to the logarithm of every reading at a circuit, from the lap model: a row for
    each corner, straight and lap time."""
    model, car = saved["model"], saved["kinds"]["push"]["car"]
    trace = simulate(model.line, car, model.zones, **model.driven(car)).trace
    ends = straights(trace.distance.to_numpy() / model.line.length, trace.v_kph.to_numpy())
    points = pd.DataFrame([("corner", n, np.nan, np.nan) for n in saved["windows"]] +
                          [("straight", n, *where) for n, where in ends.items()] + [("lap", 0, np.nan, np.nan)],
                          columns=[*POINT, "begin", "end"])
    for name, step in zip(PARTS, STEPS, strict=True):
        more, less = (np.log(sim_readings(saved, Profile(way * step, None).of(car), points)) for way in (1, -1))
        points[name] = (more - less) / (2 * step.sum())
    return points


def sessions(type_) -> pd.DataFrame:
    """The sessions of this type (practice or qualifying, sprint qualifying included) that have push laps, and which
    of them are tested: a circuit's qualifying, or its last practice if that is what is asked for."""
    rows = [(name, key, "practice") for name, keys in PRACTICE.items() if name != "Shanghai" for key in keys]
    rows += [(name, key, "qualifying") for held in (QUALIFIED, SPRINT_QUALIFYING) for name, key in held.items() if key]
    found = pd.DataFrame(rows, columns=["circuit", "session", "type"])
    found = found[found.type.eq(type_)]
    return found.assign(tested=found.session.eq(found.groupby("circuit").session.transform("max")))


def read(circuit, key, type_, tested, limit: Path) -> pd.DataFrame:
    """Every push lap of a session: a row for each of its readings, speeds in m/s and lap times in s. The parts of a
    session are qualifying's three, or in practice the tyres."""
    saved, session = load(practised(limit, circuit)), Session(key)
    laps = push_laps(session)
    laps = laps[laps.green & laps.compound.isin(DRY)]
    samples = placed_samples(session.car_data, session.location, laps, saved["model"].reference)
    samples = samples[samples.v > 0]
    ids, f = ["driver", "lap_number"], samples.f.to_numpy()
    found = [grip.corner_minima(samples, saved["at"]).rename(columns={"corner": "point", "v": "value"}).assign(
        kind="corner")]
    for p in effects(saved).query("kind == 'straight'").itertuples():
        here = samples[between(f, p.begin, p.end)].groupby(ids).agg(value=("v", "max"), lost=("lost", "any"))
        found.append(here[~here.lost].reset_index().assign(kind="straight", point=p.point))
    found.append(laps.assign(kind="lap", point=0, value=laps.lap_time))
    columns = [*ids, *POINT, "value"]
    which = laps[[*ids, "team"]].assign(part=laps.part if type_ == "qualifying" else laps.compound.map(DRY.index))
    return pd.concat([x[columns] for x in found], ignore_index=True).merge(which, on=ids).assign(
        circuit=circuit, session=key, type=type_, tested=tested, date=str(session.meta["date_start"]))


def readings(laps: pd.DataFrame, effect: dict) -> pd.DataFrame:
    """One reading for each car, point and part of a session, from `read`'s laps: the average speed over the laps, and
    the best lap time. `effect` has the `effects` at every circuit. A lap over SLOW is no push lap. A glitch (FAR) is a
    speed on its own: a car that is slow on every straight keeps them all."""
    run, laps = ["session", "part"], laps.assign(log=np.log(laps.value))
    laps["time"] = laps.log.where(laps.kind.eq("lap")).groupby(
        [laps.session, laps.driver, laps.lap_number]).transform("min")
    laps["best"] = laps.groupby([*run, "driver"]).time.transform("min")
    middle = laps.drop_duplicates([*run, "driver"]).groupby(run).best.median().rename("middle")
    laps = laps.join(middle, on=run)
    laps = laps[laps.time - laps.middle < np.log(SLOW)]
    off = laps.log - laps.groupby([*run, *POINT]).log.transform("median")
    typical = 1.4826 * off.abs().groupby([laps.session, laps.kind]).transform("median").clip(lower=1e-3)
    alone = (off - off.groupby([laps.session, laps.part, laps.driver, laps.kind]).transform("median")).abs()
    laps = laps[laps.kind.eq("lap") | (alone <= FAR * typical)]
    each = laps.groupby([*(c for c in ROW if c in laps), *POINT]).log
    found = each.mean().where(each.mean().index.get_level_values("kind") != "lap", each.min()).reset_index()
    known = pd.concat([e[[*POINT, *PARTS]].assign(circuit=name) for name, e in effect.items()])
    return found.merge(known, on=["circuit", *POINT])


def elsewhere(seen, target) -> pd.DataFrame:
    """The other circuits' sessions of the tested type, without the ones on a guessed road."""
    kind = seen.type[seen.tested].iloc[0]
    return seen[seen["round"].ne(target) & seen.type.eq(kind) & ~seen.circuit.isin(GUESSED_ROADS)]


def versions(seen: pd.DataFrame, target, spreads: Spreads) -> pd.DataFrame:
    """What every one of VERSIONS says of each driver's gaps at the circuit number `target`, a row for each driver and
    point, beside the `real` ones from its tested session. All are logarithms against the average of the drivers there.

    `others_closer` is the share of the other drivers' profiles that fit this driver's gaps better than their own, `sd`
    how far off `profile` should be, and `level` turns the logarithms into km/h and seconds."""
    here = seen["round"].eq(target)
    away, before, here = elsewhere(seen, target), seen[here & ~seen.tested], seen[here & seen.tested]
    who, driver = [*dict.fromkeys(zip(here.team, here.driver, strict=True))], ["team", "driver"]
    rows = here.assign(real=profile.gaps(here, spreads)).groupby(["team", "driver", *POINT]).agg(
        real=("real", "mean"), log=("log", "mean"), parts=("part", "nunique"),
        **{p: (p, "first") for p in PARTS}).reset_index()
    S, names = rows[PARTS].to_numpy(), [*zip(rows.team, rows.driver, strict=True)]

    def said(found, names=names):
        return (S * np.array([found[name].mean for name in names])).sum(axis=1)

    own, earlier = profile.profiles(away, spreads, at=target, entries=who), away[away["round"] < target]
    rows["field"], rows["car"], rows["profile"] = 0.0, said(own, rows.team), said(own)
    rows["early"] = (said(profile.profiles(earlier, spreads, at=target, entries=who))
                     if earlier["round"].nunique() >= EARLIEST else np.nan)
    rows["weekend"] = (said(profile.profiles(pd.concat([away, before]), spreads, at=target, entries=who, weekend=True))
                       if len(before) else np.nan)
    once = away.assign(gap=profile.gaps(away, spreads)).groupby([*driver, "kind", "round", "session"]).gap.mean()
    weight = pd.Series(0.5 ** (np.abs(once.index.get_level_values("round") - target) / USUAL), once.index)
    usual = (once * weight).groupby([*driver, "kind"]).sum() / weight.groupby([*driver, "kind"]).sum()
    rows["usual"] = usual.reindex(pd.MultiIndex.from_frame(rows[[*driver, "kind"]])).fillna(0).to_numpy()
    rows["copy"] = np.nan
    if len(before):
        seen_there = before.assign(gap=profile.gaps(before, spreads)).groupby(["driver", *POINT]).gap.mean()
        rows["copy"] = seen_there.reindex(pd.MultiIndex.from_frame(rows[["driver", *POINT]])).fillna(0).to_numpy()
    rows[VERSIONS] -= rows.groupby(POINT)[VERSIONS].transform("mean")

    noise = rows.kind.map(spreads.noise).to_numpy(float)
    loose = np.diag(np.square(spreads.weekend) + np.square(spreads.session[here.type.iloc[0]]))
    cov = np.array([own[name].cov + loose for name in names])
    every = S @ np.array([own[name].mean for name in who]).T  # what each driver's profile says of each reading
    off = (every - every.mean(axis=1, keepdims=True) - rows.real.to_numpy()[:, None]) / noise[:, None]
    fit = pd.DataFrame(off ** 2, columns=[name for _, name in who]).groupby(rows.driver.to_numpy()).mean()
    closer = {name: (fit.loc[name].drop(name) < fit.loc[name, name]).mean() for name in fit}
    level = np.exp(rows.groupby(POINT).log.transform("mean")) * np.where(rows.kind.eq("lap"), 1.0, 3.6)
    return rows.assign(round=target, circuit=here.circuit.iloc[0], level=level, others_closer=rows.driver.map(closer),
                       sd=np.sqrt(np.einsum("ij,ijk,ik->i", S, cov, S) + noise ** 2 / rows.parts))


def misses(said: pd.DataFrame, by) -> pd.DataFrame:
    """RMS distance of every version from the real gaps, for each kind of reading and each value of `by`: km/h at
    corners and on straights, seconds a lap."""
    off = said[VERSIONS[1:]].sub(said.real, axis=0).mul(said.level, axis=0)
    return np.sqrt((off ** 2).groupby([said.kind, said[by]]).mean())


def rules(said: pd.DataFrame) -> pd.DataFrame:
    """The rules of docs/car-profiles.md, one line each. Circuits on a guessed road aren't counted, and neither are
    drivers who ran at fewer than half of the others."""
    said = said[~said.circuit.isin(GUESSED_ROADS)]
    entered = said.groupby("driver").circuit.nunique()
    regulars = said[said.driver.isin(entered.index[entered >= entered.max() / 2])]
    corner, lap = (misses(said, "circuit").loc[kind] for kind in ("corner", "lap"))
    driver, practised_ = misses(regulars, "driver").loc["corner"], lap[["weekend", "copy"]].dropna()
    counted = {"1a corners closer than the middle car, circuits": corner.profile < corner.field,
               "1b corners closer than the middle car, drivers": driver.profile < driver.field,
               "2a fits better than most others' profiles, drivers": regulars.drop_duplicates(
                   ["circuit", "driver"]).groupby("driver").others_closer.mean() < 0.5,
               "2b corners closer than the team's car, drivers": driver.profile < driver.car,
               "3a corners closer than the usual gap, circuits": corner.profile < corner.usual,
               "3b laps closer than the usual gap, circuits": lap.profile < lap.usual,
               "4 laps with practice closer than copying it, circuits": practised_.weekend < practised_["copy"]}
    lines = [(rule, int(hit.sum()), len(hit), needed(len(hit)), hit.sum() >= needed(len(hit)))
             for rule, hit in counted.items()]
    held = (said.real - said.profile).abs() < RANGE * said.sd
    for letter, kind in zip("abc", KINDS, strict=True):
        share = held[said.kind.eq(kind)].mean()
        lines.append((f"5{letter} 80% ranges hold the real {kind}s [%]", round(100 * share), 100, "70 to 90",
                      0.7 <= share <= 0.9))
    return pd.DataFrame(lines, columns=["rule", "count", "of", "needed", "holds"])


def imagined(effect: list, spreads: Spreads, seed, teams=11, evolution=0.0, quiet=False):
    """A made-up season: the readings of qualifying at circuits with these `effects`, one after the other, and the true
    profile of every (team, driver) at each. Two cars a team. A later part of the session is for the quicker half only,
    on a track with `evolution` more ln(grip). A `quiet` one has no noise in its readings."""
    rng, rounds = np.random.default_rng(seed), len(effect)
    drift = 0.5 ** (np.abs(np.subtract.outer(np.arange(rounds), np.arange(rounds))) / spreads.half_life)
    root, truth = np.linalg.cholesky(drift + 1e-9 * np.eye(rounds)), {}
    for team in range(teams):
        car = root @ rng.normal(size=(rounds, 3)) * spreads.team
        for own in "ab":
            truth[f"T{team}", f"{team}{own}"] = car + rng.normal(size=3) * spreads.driver
    found = []
    for k, points in enumerate(effect):
        S, noise = points[PARTS].to_numpy(), points.kind.map(spreads.noise).to_numpy(float) * (not quiet)
        level = rng.normal(4.0, 0.3, len(points))
        here = {who: q[k] + rng.normal(size=3) * spreads.weekend + rng.normal(size=3) * spreads.session["qualifying"]
                for who, q in truth.items()}
        quick, rows, logs = sorted(here, key=lambda who: S[-1] @ here[who]), [], []
        for part, field in enumerate((quick, quick[:len(quick) // 2])):
            for who in field:
                logs.append(level + S @ (here[who] + [evolution * part, 0, 0]) + noise * rng.normal(size=len(points)))
                rows.append((part, *who))
        found.append(pd.DataFrame(rows, columns=["part", "team", "driver"]).merge(
            points[[*POINT, *PARTS]], how="cross").assign(round=k, circuit=k, session=k, type="qualifying",
                                                          tested=True, log=np.concatenate(logs)))
    return pd.concat(found, ignore_index=True), truth


def recovered(effect, spreads, seed) -> np.ndarray:
    """How often a made-up season's 80% ranges hold the true profiles at its middle circuit, which the fit hasn't seen:
    a share for each part, with the spreads learned from that season too."""
    seen, truth = imagined(effect, spreads, seed)
    k = len(effect) // 2
    away = seen[seen["round"].ne(k)]
    found = profile.profiles(away, profile.learn(away, spreads), at=k)
    known = np.array([q[k] for q in truth.values()])
    mine = [found[who] for who in truth]
    off = np.array([p.mean for p in mine]) - (known - known.mean(axis=0))
    return (np.abs(off) < RANGE * np.sqrt([np.diag(p.cov) for p in mine])).mean(axis=0)


def opened_laps(out: Path, type_) -> pd.DataFrame:
    """The saved laps this test may use: practice's alone, or both. Rounds count the circuits by date."""
    kinds = ["practice"] + ["qualifying"] * (type_ == "qualifying")
    laps = pd.concat([pd.read_parquet(out / f"laps-{k}.parquet") for k in kinds], ignore_index=True)
    order = laps.groupby("circuit").date.min().sort_values().index
    return laps.assign(round=laps.circuit.map({name: k for k, name in enumerate(order)}),
                       tested=laps.tested & laps.type.eq(type_)).drop(columns="date")


def at_circuit(seen, target, frozen: Spreads):
    """One circuit's `versions`, and the spreads they used: those learned from the sessions `elsewhere`, and for any
    other type of session the `frozen` ones that practice gave."""
    learned = profile.learn(elsewhere(seen, target), frozen)
    spreads = replace(learned, session=frozen.session | learned.session)
    return versions(seen, target, spreads), spreads


def compare(out: Path, type_, workers):
    """Every version at every circuit with a tested session of this type, and the spreads used at each."""
    effect = load(out / "effects.pkl")
    seen, frozen = readings(opened_laps(out, type_), effect), load(out / "spreads.pkl")
    rounds = sorted(seen["round"][seen.tested].unique())
    with ProcessPoolExecutor(workers) as pool:
        said, spreads = zip(*pool.map(at_circuit, repeat(seen), rounds, repeat(frozen)), strict=True)
    return pd.concat(said, ignore_index=True), dict(zip(rounds, spreads, strict=True))


def cars(seen: pd.DataFrame, start: Spreads) -> pd.DataFrame:
    """Every team's and driver's profile at the season's last circuit, from all the sessions of the tested type: grip
    and downforce in percent and drag in m^2 against the middle car, with 80% ranges. A team's row has no driver."""
    seen = seen[seen.type.eq(seen.type[seen.tested].iloc[0]) & ~seen.circuit.isin(GUESSED_ROADS)]
    found, rows = profile.profiles(seen, profile.learn(seen, start), at=seen["round"].max()), []
    for team, drivers in seen.groupby("team").driver.unique().items():
        for driver in (None, *drivers):
            own = found[(team, driver) if driver else team]
            low, high = (own.mean + way * RANGE * np.sqrt(np.diag(own.cov)) for way in (-1, 1))
            row = {"team": team, "driver": driver}
            for k, (part, size) in enumerate(zip(PARTS, (100, 100, 1), strict=True)):
                row |= {part: size * own.mean[k], f"{part}_low": size * low[k], f"{part}_high": size * high[k]}
            rows.append(row)
    return pd.DataFrame(rows)


def drive(laps: pd.DataFrame, effect: dict, saved: dict, spreads: dict) -> pd.DataFrame:
    """Every driver's best lap of each tested session beside the lap model's, in the `middle` car and in their `own`:
    speeds in km/h at every corner and on every straight, and the lap time. The middle car is the one known before that
    session (`limit_car.car_before`), and the profile comes from the sessions `elsewhere`."""
    seen, held, rows = readings(laps, effect), laps[laps.tested], []
    best = held[held.kind.eq("lap")].sort_values("value").drop_duplicates(["circuit", "driver"])
    for (k, circuit), here in best.groupby(["round", "circuit"]):
        points, there = effect[circuit], saved[circuit]
        middle = replace(car_before(saved, circuit), rho=there["kinds"]["quali"]["car"].rho)
        own = profile.profiles(elsewhere(seen, k), spreads[k], k, [*zip(here.team, here.driver, strict=True)])
        lap = held[held.circuit.eq(circuit)].merge(here[["driver", "lap_number"]])
        for (team, driver), real in lap.groupby(["team", "driver"]):
            cars = {"middle": middle, "own": own[team, driver].of(middle)}
            rows.append(points[POINT].assign(**{name: sim_readings(there, car, points) for name, car in cars.items()},
                                             circuit=circuit, driver=driver).merge(real[[*POINT, "value"]], on=POINT))
    found = pd.concat(rows, ignore_index=True).rename(columns={"value": "real"})
    found.loc[found.kind.ne("lap"), ["middle", "own", "real"]] *= 3.6
    return found


if __name__ == "__main__":
    stage, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    if stage == "read":
        limit, type_, workers = Path(sys.argv[3]), sys.argv[4], int(sys.argv[5]) if len(sys.argv) > 5 else 4
        (out / "effects.pkl").write_bytes(pickle.dumps({n: effects(s) for n, s in opened(limit).items()}))
        held = sessions(type_)
        with ProcessPoolExecutor(workers) as pool:
            laps = pd.concat(pool.map(read, held.circuit, held.session, held.type, held.tested, repeat(limit)))
        laps.reset_index(drop=True).to_parquet(out / f"laps-{type_}.parquet")
        print(f"{laps.session.nunique()} sessions, {len(laps)} readings, not looked at yet")
    elif stage == "learn":
        seen = readings(opened_laps(out, "practice"), load(out / "effects.pkl"))
        spreads = profile.learn(seen[~seen.circuit.isin(GUESSED_ROADS)])
        spreads = replace(spreads, session=dict.fromkeys(("practice", "qualifying"), spreads.session["practice"]))
        (out / "spreads.pkl").write_bytes(pickle.dumps(spreads))
        print(spreads)
    elif stage == "recover":
        effect = load(out / "effects.pkl")
        spreads = load(out / "spreads.pkl")
        with ProcessPoolExecutor(int(sys.argv[3]) if len(sys.argv) > 3 else 4) as pool:
            held = np.mean(list(pool.map(recovered, repeat(list(effect.values())), repeat(spreads), range(IMAGINED))),
                           axis=0)
        print("80% ranges hold the true", ", ".join(f"{p} {x:.0%}" for p, x in zip(PARTS, held, strict=True)))
    elif stage == "test":
        type_, workers = sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 4
        said, spreads = compare(out, type_, workers)
        said.to_csv(out / f"said-{type_}.csv", index=False)
        (out / f"spreads-{type_}.pkl").write_bytes(pickle.dumps(spreads))
        for by in ("circuit", "driver"):
            print(misses(said, by).round(3).to_string())
        print(rules(said).to_string(index=False))
    elif stage == "cars":
        table = cars(readings(opened_laps(out, sys.argv[3]), load(out / "effects.pkl")), load(out / "spreads.pkl"))
        table.round(4).to_csv(out / f"cars-{sys.argv[3]}.csv", index=False)
        print(table.round(3).to_string(index=False))
    elif stage == "drive":
        laps, saved = opened_laps(out, "qualifying"), opened(Path(sys.argv[3]))
        effect, spreads = load(out / "effects.pkl"), load(out / "spreads-qualifying.pkl")
        found = drive(laps[laps.type.eq("qualifying")], effect, saved, spreads)
        found.to_csv(out / "driven.csv", index=False)
    else:
        raise SystemExit(__doc__)
