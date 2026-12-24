"""Straight-mode drag from what the battery is doing: switched off, or giving all the FIA allows.

A speed trace can't tell drag from battery power, except where the battery's power is known. Late on a long straight
many cars run on the engine alone, and out of a corner they use the whole of C5.2.8's limit. `shares` takes the places
where a car at full throttle holds its battery steady, and finds for each drag area how many of them sit on one of those
two states. The right drag puts the most there, and a wrong one hardly any.

Engine power has to be given. It is 400 kW as in the rest of the project, and each kW moves the answer by 0.0026 m². The
losses are `sim.drivetrain`'s. Each circuit counts once, on its fastest straight.

    python -m parc_ferme.bench.straight_drag OUT [--workers N]
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from ..core.car import Car, air_density
from ..core.ers import LIMIT_KW, deploy_fraction_array
from ..models.driving import battery_kw
from ..paths import DATA
from ..session import Session
from ..sim.barcelona import RACE
from ..sim.barcelona_backtest import split_laps
from ..sim.drivetrain import Drivetrain

QUALIFYING = 11303          # Barcelona's
SPIELBERG = 19              # circuit key: its battery use stays unread until S9's next test, written first, has run
SESSIONS = {"Race": 70.0, "Sprint": 25.0, "Qualifying": 8.0, "Sprint Qualifying": 8.0}  # fuel [kg] at the start,
FINISH_KG = 5.0             # and at the end of a race or sprint, all assumed
FULL, CLEAR_S = 99.0, 3.0   # pedal [%], and seconds since another car was at the same place
SLOWEST_KPH = 285.0         # the wings are taken to be open above this
WIDE_M, HALF_M = 25.0, 1100.0
HOLD_S, HOLD_KW = 1.0, 25.0  # the battery counts as held if its power moves less than this between 1 s before and after
NEAR_KW = 15.0              # how close to a state counts as on it
DRAGS = np.round(np.arange(0.40, 1.601, 0.01), 2)
MIN_HELD, MIN_CARS = 100, 8
SHOWN = (0.50, 0.65, 0.80, 0.90, 0.98, 1.06, 1.20)
CASES = {"clear air": {}, "any traffic": {"clear_s": 0.0}, "380 kW engine": {"engine_kw": 380.0},
         "430 kW engine": {"engine_kw": 430.0}, "rolling loss 0.02": {"rolling": 0.02},
         "gearbox 0.98": {"gearbox": 0.98}}


def straight(p):
    """A point on the circuit's fastest straight and the unit vector along it: the line through one fast sample, along
    that car's heading, that the most other fast samples lie on."""
    g = p.groupby("driver_number")
    step = np.c_[g.x.shift(-1) - g.x.shift(1), g.y.shift(-1) - g.y.shift(1)]
    long = np.hypot(*step.T)
    fast = (p.throttle >= FULL) & (p.brake == 0) & (long > 1)
    fast &= p.speed >= p.speed[fast].quantile(0.97)
    xy, way = p.loc[fast, ["x", "y"]].to_numpy(), step[fast] / long[fast, None]

    def on(c, u):
        along, off = (xy - c) @ u, (xy - c) @ [-u[1], u[0]]
        return (np.abs(off) < 15) & (np.abs(along) < 900) & (way @ u > 0.998)

    pick = np.random.default_rng(0).choice(len(xy), min(len(xy), 300), replace=False)
    best = max(pick, key=lambda i: on(xy[i], way[i]).sum())
    c, u = xy[best], way[best]
    for _ in range(5):
        near = on(c, u)
        c, u = np.median(xy[near], axis=0), way[near].mean(0) / np.hypot(*way[near].mean(0))
    return c, u


def follow_gap(p):
    """Seconds since any other car was at each sample's place on the straight."""
    runs = [(d, i, s, t) for (d, _), i, s, t in
            ((k, r.index, r.s.to_numpy(), r.clock.to_numpy()) for k, r in p.groupby(["driver_number", "run"]))]
    start, gap = np.array([t[0] for *_, t in runs]), pd.Series(np.inf, p.index)
    for driver, index, s, t in runs:
        best = np.full(len(s), np.inf)
        for j in np.flatnonzero((start < t[-1]) & (start > t[0] - 60)):
            other, _, so, to = runs[j]
            if other != driver:
                since = t - np.interp(s, so, to, left=np.nan, right=np.nan)
                best = np.fmin(best, np.where(since > 0, since, np.inf))
        gap[index] = best
    return gap


def motion(p):
    """Speed [m/s] and acceleration at the middle of five full-throttle samples, for the samples that have them."""
    g, v = p.groupby("run"), p.speed / 3.6
    flat = (p.throttle >= FULL) & (p.brake == 0)
    inside = np.logical_and.reduce([flat.groupby(p.run).shift(k, fill_value=False) for k in range(-2, 3)])
    span = g.clock.shift(-2) - g.clock.shift(2)
    mean = sum(v.groupby(p.run).shift(k) for k in range(-2, 3)) / 5
    a = (v.groupby(p.run).shift(-2) - v.groupby(p.run).shift(2)) / span
    return p.assign(v=mean, a=a)[inside & span.between(0.6, 1.6)]


def seconds(dates, origin):
    return (pd.to_datetime(dates, utc=True, format="ISO8601") - origin).dt.total_seconds()


def readable(session, laps):
    """The laps this bench may read: at Barcelona, only the ones the backtests train on."""
    if session.key not in (RACE, QUALIFYING):
        return laps
    split = split_laps(Session(RACE))
    if session.key == RACE:
        return laps.merge(split.loc[split.split == "train", ["driver_number", "lap_number"]])
    return laps[~laps.driver_number.map(session.acronyms).isin(split.driver[split.split == "driver"])]


def samples(session):
    """Every pass down the fastest straight: place, speed, slope, gap to the car ahead, air and fuel."""
    car, loc = (session.table(n).sort_values(["driver_number", "date"]) for n in ("car_data", "location"))
    origin = pd.to_datetime(car.date, utc=True, format="ISO8601").min()
    car, loc = (t.assign(clock=seconds(t.date, origin)) for t in (car, loc[(loc.x != 0) | (loc.y != 0)]))
    placed = []
    for driver, c in car.groupby("driver_number"):
        at = loc[loc.driver_number == driver]
        if len(at) > 10:
            k = np.clip(np.searchsorted(at.clock, c.clock), 1, len(at) - 1)
            hole = at.clock.to_numpy()[k] - at.clock.to_numpy()[k - 1]
            placed.append(c.assign(**{q: np.interp(c.clock, at.clock, at[q]) / 10 for q in "xyz"})[hole < 1.0])
    p = pd.concat(placed, ignore_index=True)
    c, u = straight(p)
    xy = p[["x", "y"]].to_numpy() - c
    g = p.groupby("driver_number")
    p["s"] = xy @ u
    p = p[(np.abs(xy @ [-u[1], u[0]]) < WIDE_M) & (np.abs(p.s) < HALF_M) & (p.speed > 120)
          & (g.x.diff() * u[0] + g.y.diff() * u[1] > 0)].reset_index(drop=True)
    p["run"] = (p.groupby("driver_number").clock.diff().gt(6) | p.driver_number.ne(p.driver_number.shift())).cumsum()
    place = (p.s / 25).round() * 25
    z = p.groupby(place).z.median().rolling(7, center=True, min_periods=1).mean()
    p["grade"], p["gap"] = np.interp(p.s, z.index, np.gradient(z, z.index)), follow_gap(p)
    wx = session.weather
    rho = [air_density(*r) for r in zip(wx.pressure, wx.air_temperature, wx.humidity, strict=True)]
    p["rho"] = np.interp(p.clock, seconds(wx.date, origin), rho)
    laps = session.laps.dropna(subset=["date_start"]).assign(start=lambda r: seconds(r.date_start, origin))
    keep = readable(session, laps)
    p = pd.merge_asof(p.sort_values("clock"), laps[["driver_number", "lap_number", "start"]].sort_values("start"),
                      left_on="clock", right_on="start", by="driver_number")
    p = p.merge(keep[["driver_number", "lap_number"]]).sort_values(["run", "clock"], ignore_index=True)
    first = SESSIONS[session.meta["session_name"]]
    done = (p.lap_number - 1) / max(laps.lap_number.max(), 1) if first > 20 else 0.0
    p["fuel_kg"] = first - (first - FINISH_KG) * done
    p["team"], p["day"] = p.driver_number.map(session.teams), str(session.meta["date_start"])[:10]
    return motion(p)[lambda r: r.v * 3.6 > SLOWEST_KPH - 25]


def powers(p, overtake, engine_kw=400.0, **losses):
    """Battery power each sample needs, as `none + per_m2 * drag` [kW], and the most the FIA allows it."""
    out, rules = np.empty((2, len(p))), Car().rules
    rules = rules | {"power_unit": rules["power_unit"] | {"ice_kw": engine_kw}}
    for (team, day, fuel), at in p.groupby(["team", "day", "fuel_kg"]).indices.items():
        r, train = p.iloc[at], Drivetrain.team(team, day)._replace(**losses)
        for i, drag in enumerate((0.5, 1.5)):
            car = Car(fuel_kg=fuel, rho=r.rho.mean(), cda_straight=drag, rules=rules)
            out[i, at] = battery_kw(r.v.to_numpy(), r.a.to_numpy(), np.zeros(len(r)), r.grade.to_numpy(),
                                    np.zeros(len(r)), np.ones(len(r), bool), car, train)
    per_m2 = out[1] - out[0]
    return p.assign(none=out[0] - 0.5 * per_m2, per_m2=per_m2, limit=LIMIT_KW * deploy_fraction_array(p.v, overtake))


def steady(p):
    """The fast samples where the battery holds still: its power, `off`, or what it leaves of the limit, `full`. Judged
    at 1 m²: speed barely changes over HOLD_S, so any drag picks nearly the same ones."""
    kw = p.none + p.per_m2
    held = []
    for power in (kw, p.limit - kw):
        moved = np.full(len(p), np.inf)
        for at in p.groupby("run").indices.values():
            t, y = p.clock.to_numpy()[at], power.to_numpy()[at]
            ends = (np.interp(t + k * HOLD_S, t, y, left=np.nan, right=np.nan) for k in (1, -1))
            moved[at] = np.abs(np.subtract(*ends))
        held.append(np.nan_to_num(moved, nan=np.inf) < HOLD_KW)
    p = p.assign(off=held[0], full=held[1] & (p.limit > 20))
    return p[(p.v * 3.6 > SLOWEST_KPH) & (held[0] | held[1])]


def shares(p):
    """Whether each steady sample has the battery off, and whether it is at the limit, for each of DRAGS, and the
    samples."""
    p = steady(p)
    kw = p.none.to_numpy()[:, None] + p.per_m2.to_numpy()[:, None] * DRAGS
    off = p.off.to_numpy()[:, None] & (np.abs(kw) < NEAR_KW)
    full = p.full.to_numpy()[:, None] & (np.abs(p.limit.to_numpy()[:, None] - kw) < NEAR_KW)
    return off, full & ~off, p


def best(y, draws=2000, seed=0):
    """The drag where the rows of `y`, one for each car or circuit, add up highest, and its 95% range over resampled
    rows."""
    rng = np.random.default_rng(seed)
    drawn = [DRAGS[y[rng.integers(0, len(y), len(y))].sum(0).argmax()] for _ in range(draws)]
    return DRAGS[y.sum(0).argmax()], *np.quantile(drawn, [0.025, 0.975])


def read(path):
    """One session under each case, or nothing where too little of it is steady running: its drag, and for each of DRAGS
    the share of steady running on each state."""
    session = Session(int(path.name))
    overtake = session.meta["session_name"].endswith("Qualifying")  # the Overtake curve applies there
    p, rows = samples(session), []
    for case, change in CASES.items():
        clear = p[p.gap > change.get("clear_s", CLEAR_S)]
        off, full, held = shares(powers(clear, overtake, **{k: x for k, x in change.items() if k != "clear_s"}))
        cars = held.driver_number.to_numpy()
        if len(held) < MIN_HELD or len(np.unique(cars)) < MIN_CARS:
            continue
        drag, low, high = best(np.array([(off | full)[cars == c].sum(0) for c in np.unique(cars)]))
        rows.append(dict(circuit=session.meta["circuit_short_name"], session=session.meta["session_name"], case=case,
                         held=len(held), cars=len(np.unique(cars)), drag_m2=drag, low=low, high=high,
                         off=off.mean(0), at_limit=full.mean(0)))
    return rows


def by_circuit(table, state=None):
    """Share of steady running on a battery state, or on either, one row per circuit."""
    y = table.off + table.at_limit if state is None else table[state]
    return np.array([np.mean(list(shares), axis=0) for _, shares in y.groupby(table.circuit)])


def season():
    """Folders of the 2026 races, sprints and qualifying sessions this bench reads."""
    for path in sorted((DATA / "sessions").iterdir()):
        if (path / "meta.json").exists():
            meta = json.loads((path / "meta.json").read_text())
            if meta["year"] == 2026 and meta["session_name"] in SESSIONS and meta["circuit_key"] != SPIELBERG:
                yield path


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        table = pd.DataFrame([row for rows in pool.map(read, season()) for row in rows])
    for case in CASES:
        y = by_circuit(table[table.case == case])
        print("{:18s} {:.2f} m² ({:.2f}-{:.2f})".format(case, *best(y)), f"over {len(y)} circuits")
    clear = table[table.case == "clear air"]
    for state in ("off", "at_limit"):
        print("{:18s} {:.2f} m² ({:.2f}-{:.2f})".format(state + " alone", *best(by_circuit(clear, state))))
    for drag in SHOWN:
        i = np.searchsorted(DRAGS, drag)
        table[f"share_{drag:.2f}"] = (table.off + table.at_limit).map(lambda y, i=i: y[i])
        print(f"{drag:.2f} m²: {100 * by_circuit(clear).mean(0)[i]:.0f}% of steady running on a state")
    args.out.mkdir(parents=True, exist_ok=True)
    table = table.drop(columns=["off", "at_limit"]).sort_values(["case", "drag_m2"])
    table.round(3).to_csv(args.out / "straight_drag.csv", index=False)
    print(table[table.case.isin(["clear air", "any traffic"])].round(2).to_string(index=False))


if __name__ == "__main__":
    main()
