"""Each team's straight-mode drag against the other teams with its engine, from every circuit.

`bench.straight_drag` reads the field's drag at the moments a car's battery is off or giving all the FIA allows. This
reads each car's there. A car is compared only with cars in the same battery state at the same place on the straight, in
the same ten minutes, and the tow is measured and taken out. Teams that share an engine then differ by drag alone, as
far as their engines give the same power. For teams on different engines, drag and engine power can't be told apart.

The rule was written before any team was read outside Barcelona. Teams that share an engine are told apart if

    1  over the season they differ by more than teammates do (F test, p < 0.01), and by 0.010 m² or more, rms,
    2  their differences at the other circuits predict a left-out circuit's, better than they do once the teams are
       shuffled within their engine at each circuit (p < 0.01), and
    3  readings with the battery off and readings at the limit agree on who has less drag (p < 0.05). A battery habit
       that looks like drag in one state wouldn't show in the other.

`level` and `power_share` were added after the rule had been applied. They ask how much of a gap could be the engine's
speed or power instead.

`--rehearse N` tries the rule on N simulated seasons of each kind in KINDS, whose drags are known.

    python -m parc_ferme.bench.team_drag OUT [--workers N] [--rehearse N]
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import permutations, product
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd
from scipy import stats

from ..core.car import G, rules
from ..core.ers import LIMIT_KW, deploy_fraction_array
from ..session import Session
from ..sim.drivetrain import DRAG, Drivetrain
from ..sim.lapsim import RearAxle
from .straight_drag import DRAGS, MIN_CARS, MIN_HELD, motion, powers, samples, season, steady

ENGINES = {team: maker for maker, teams in rules()["power_unit_families"].items() for team in teams}
CLOSEST_S = 1.5  # nearest a car may follow another. Closer ones may be on Overtake's limit
TOW_S = np.array([CLOSEST_S, 2.0, 2.5, 3.0, 4.0, 5.0, 7.0, 10.0])  # the tow is one number between each two of these
NEAR_M2 = 0.04  # how close to the field's drag a reading backs it
WIDE_M2 = 0.10  # a reading this far off counts for nothing
PLACE_M, BLOCK_S, ROUNDS = 100.0, 600.0, 12
OWN_N = 45.0  # samples after which a car's reading in one session is limited by that session, not by its noise
SPEED_M2 = 0.003  # teams' speed channels agree with their positions to about 0.1%, which moves drag by this
P_TEAMS, P_STATES = 0.01, 0.05
LEAST_M2 = 0.010  # a battery 5 kW off the state it's taken for fakes about 0.008
REVS = (10000, 10500, 11000, 11500, 12000, 12500)  # rpm where `level` reads the engine's power
LEVEL = 2  # which of them it's read against
FAST_MS, KW_PER_M2 = 315 / 3.6, 385.0  # a usual speed for a reading, and the power 1 m² takes there


class Evidence(NamedTuple):
    """What one session says about its cars' drag: `info` @ drag = `pull`. Cars it can't compare share no `info`."""

    circuit: object
    session: object
    team: np.ndarray
    car: np.ndarray
    info: np.ndarray
    pull: np.ndarray


def readings(p, overtake, **power):
    """The drag area each steady sample gives, with its battery taken for off or at the limit, whichever puts it nearer
    the drag most of the field's samples agree on. `power` changes the engine or the losses, as `powers` has them."""
    p = steady(powers(p[p.gap > CLOSEST_S], overtake, **power))
    off = np.where(p.off, -p.none / p.per_m2, np.nan)
    limit = np.where(p.full, (p.limit - p.none) / p.per_m2, np.nan)
    field = DRAGS[(np.abs(np.r_[off, limit][:, None] - DRAGS) < NEAR_M2).sum(0).argmax()]
    full = np.isnan(off) | (np.abs(limit - field) < np.abs(off - field))
    p = p.assign(state=np.where(full, "limit", "off"), drag=np.where(full, limit, off))
    return p[np.abs(p.drag - field) < 3 * WIDE_M2]


def design(t, engines, also):
    """Which tow band, car, state and place, ten minutes and, with `engines`, state and engine each reading belongs to,
    one column each, with those of `also` after the tow's. Then how many columns every session shares, and the cars in
    the order of theirs."""
    maker = t.team.map(ENGINES)
    car = t.team + " " + t.driver_number.astype(str)
    groups = [t.state + (t.s // PLACE_M).astype(str), (t.clock // BLOCK_S).astype(str)]
    groups += [t.state + maker] if engines else [t.state]
    shared = np.searchsorted(TOW_S, t.gap, side="right")[:, None] == np.arange(1, len(TOW_S))
    if also:
        shared = np.hstack([shared, also(t)])
    cars = pd.get_dummies(car)
    X = np.hstack([shared, cars, *(pd.get_dummies(g) for g in groups)]).astype(float)
    return X, shared.shape[1], cars.columns.to_numpy(str)


def without(M, v, gone):
    """The least-squares equations M x = v once the unknowns in the slice `gone` are solved for."""
    rest = np.setdiff1d(np.arange(len(v)), np.arange(len(v))[gone])
    G = M[rest][:, gone] @ np.linalg.pinv(M[gone, gone], rcond=1e-9, hermitian=True)
    return M[np.ix_(rest, rest)] - G @ M[gone][:, rest], v[rest] - G @ v[gone]


def fit(t, engines=True, also=None):
    """What each session says about its cars, and the tow in each band [m²] and the numbers of `also`, all from

        reading = car + (battery state, place) + ten minutes + tow, and with `engines` (battery state, engine)

    plus what the columns `also` gives for each reading. The tow and `also` are the season's, the rest each session's
    own. A reading counts less the further off it is, by Tukey's biweight."""
    at = [(r, *design(r, engines, also), r.drag.to_numpy()) for _, r in t.groupby("session")]
    n, off = at[0][2], [y - np.median(y) for *_, y in at]
    for _ in range(ROUNDS):
        weights = [np.clip(1 - (e / WIDE_M2) ** 2, 0, None) ** 2 for e in off]
        eqs = [(X.T @ (w[:, None] * X), X.T @ (w * y)) for (_, X, *_, y), w in zip(at, weights, strict=True)]
        M, v = (sum(part) for part in zip(*(without(*eq, slice(n, None)) for eq in eqs), strict=True))
        shared = np.linalg.pinv(M, rcond=1e-9, hermitian=True) @ v
        off = []
        for (_, X, *_, y), (M, v) in zip(at, eqs, strict=True):
            own = np.linalg.pinv(M[n:, n:], rcond=1e-9, hermitian=True) @ (v[n:] - M[n:, :n] @ shared)
            off.append(y - X @ np.r_[shared, own])
    found = []
    for (r, _, _, cars, _), (M, v) in zip(at, eqs, strict=True):
        info, pull = without(M[n:, n:], v[n:] - M[n:, :n] @ shared, slice(len(cars), None))
        team = dict(zip(r.team + " " + r.driver_number.astype(str), r.team, strict=True))
        team = np.array([team[c] for c in cars])
        found.append(Evidence(r.circuit.iloc[0], r.session.iloc[0], team, cars, info, pull))
    return found, np.insert(shared, len(TOW_S) - 1, 0.0)


def slower(t):
    """How much more a gap in engine power shows in each reading than it would at FAST_MS, for each team."""
    return (t.team.to_numpy()[:, None] == sorted(ENGINES)) * ((FAST_MS / t.v.to_numpy()) ** 3 - 1)[:, None]


def revs(t):
    """What 1 kW more from the engine at each of REVS does to each reading, with power running straight from one to the
    next. Then the reading's speed, because a headwind makes a car both slower and draggier."""
    share = np.array([np.interp(t.rpm, REVS, one) for one in np.eye(len(REVS))]).T
    return np.c_[-share / t.per_m2.to_numpy()[:, None], slower(t).sum(1)][:, np.arange(len(REVS) + 1) != LEVEL]


def level(t):
    """The readings as if the engine gave the same power at any speed, and what it gives at each of REVS beyond its
    power at 11,000 rpm [kW]. Teams that share an engine don't share a top gear, so one may turn it past its best."""
    kw = fit(t, also=revs)[1][len(TOW_S):-1]
    return t.assign(drag=t.drag - revs(t)[:, :-1] @ kw), np.insert(kw, LEVEL, 0.0)


def power_share(t):
    """How far the gaps between teams that share an engine behave like engine power, and its standard error. A gap in
    power shrinks with the cube of speed and one in drag doesn't, so this is 1 if they are power and 0 if drag."""
    evidence, slope = fit(t, also=slower)
    gap, slope = season_drag(evidence, "team", draws=2).drag, pd.Series(slope[len(TOW_S):], sorted(ENGINES))
    slope = np.concatenate([slope[gap.index[g]] - slope[gap.index[g]].mean() for g in makers(gap.index)])
    gap = np.concatenate([gap.iloc[g] for g in makers(gap.index)])
    share, free = gap @ slope / (gap @ gap), len(gap) - len(makers(sorted(ENGINES))) - 1
    return share, np.sqrt(((slope - share * gap) ** 2).sum() / free / (gap @ gap))


def pieces(evidence, by):
    """The names, and for each circuit the least-squares equations of their season drags and the sum of squares there is
    to explain. Every circuit counts once, however many of its sessions were read. A car's drag in a session is its
    season's and some error of that session's own, so more samples help less and less."""
    names = sorted(set(np.concatenate([getattr(e, by) for e in evidence])))
    circuits = sorted({e.circuit for e in evidence}, key=str)
    A, b = np.zeros((len(circuits), len(names), len(names))), np.zeros((len(circuits), len(names)))
    c = np.zeros(len(circuits))
    for e in evidence:
        h, share = circuits.index(e.circuit), 1 / sum(o.circuit == e.circuit for o in evidence)
        X = (getattr(e, by)[:, None] == names).astype(float)
        kept = np.eye(len(X)) - np.linalg.solve(e.info + OWN_N * np.eye(len(X)), e.info)
        J, r = e.info @ kept, kept.T @ e.pull
        A[h] += share * X.T @ J @ X
        b[h] += share * X.T @ r
        c[h] += share * (np.linalg.pinv(e.info, rcond=1e-9, hermitian=True) @ e.pull) @ r
    return names, A, b, c


def solve(A, b):
    """Season drags from the sums of `pieces`, each set of comparable names around zero."""
    return (np.linalg.pinv(A, rcond=1e-9, hermitian=True) @ b[..., None])[..., 0]


def teammates(evidence):
    """The season's difference between the two cars each team ran most [m²]."""
    names, A, b, _ = pieces(evidence, "car")
    cars = pd.DataFrame({"drag": solve(A.sum(0), b.sum(0)), "n": A.sum(0).diagonal()}, names)
    team = cars.index.str.rsplit(" ", n=1).str[0]
    pairs = (r.nlargest(2, "n").drag for _, r in cars.groupby(team))
    return pd.Series({t: p.iloc[0] - p.iloc[1] for t, p in zip(sorted(set(team)), pairs, strict=True) if len(p) == 2})


def season_drag(evidence, by, states=None, draws=2000, seed=0):
    """Season drags against the mean of the teams compared [m²], with 95% ranges. A range counts how much the answer
    changes with the circuits read, that a team's two cars can both be off by as much as teammates differ, how well
    speed is known, and what the two battery `states` read apart disagree by."""
    names, A, b, _ = pieces(evidence, by)
    count = np.random.default_rng(seed).multinomial(len(A), np.full(len(A), 1 / len(A)), draws).astype(float)
    error = solve(np.tensordot(count, A, 1), count @ b).var(0)
    error += (teammates(evidence) ** 2).mean() / 2 / (2 if by == "team" else 1) + SPEED_M2 ** 2
    if states:
        off, limit = (season_drag(e, by, draws=2).drag for e in states)
        error += ((off - limit).dropna() ** 2).mean() / 4
    half = stats.t.ppf(0.975, len(A) - 1) * np.sqrt(error)
    drag = solve(A.sum(0), b.sum(0))
    return pd.DataFrame({"drag": drag, "low": drag - half, "high": drag + half,
                         "circuits": (A.diagonal(axis1=1, axis2=2) > 1).sum(0)}, names)


def makers(names):
    """The positions of the teams that share each engine, for engines with more than one."""
    engine = np.array([ENGINES[t] for t in names])
    return [np.flatnonzero(engine == m) for m in sorted(set(engine)) if (engine == m).sum() > 1]


def left_out(A, b, c):
    """The share of a circuit's differences that the season's other circuits predict, over all of them."""
    drag = solve(A.sum(-3, keepdims=True) - A, b.sum(-2, keepdims=True) - b)
    missed = c - 2 * (drag * b).sum(-1) + np.einsum("...i,...ij,...j", drag, A, drag)
    return 1 - missed.sum(-1) / c.sum()


def spread_test(evidence, shuffles=2000, seed=0):
    """Whether teams that share an engine differ by more than teammates, and whether they do so again at circuits left
    out."""
    names, A, b, c = pieces(evidence, "team")
    drag, pairs, groups = solve(A.sum(0), b.sum(0)), teammates(evidence), makers(names)
    free = sum(len(g) - 1 for g in groups)
    spread, noise = 2 * sum((drag[g] ** 2).sum() for g in groups) / free, (pairs ** 2).mean() / 2
    rng, order = np.random.default_rng(seed), np.tile(np.arange(len(names)), (shuffles, len(A), 1))
    for g in groups:
        order[..., g] = g[rng.random((shuffles, len(A), len(g))).argsort(-1)]
    h, skill = np.arange(len(A))[:, None], left_out(A, b, c)
    shuffled = left_out(A[h[..., None], order[..., None], order[..., None, :]], b[h, order], c)
    return {"team_sd": np.sqrt(spread / 2), "teammate_sd": np.sqrt(noise), "f": spread / noise,
            "p_teammates": stats.f.sf(spread / noise, free, len(pairs)), "skill": skill,
            "p_shuffled": (1 + (shuffled >= skill).sum()) / (1 + shuffles)}


def verdict(evidence, off, limit):
    """The three parts of the rule: `spread_test`, and how well two readings of one battery state each agree."""
    found = spread_test(evidence)
    a, b = (season_drag(e, "team", draws=2).drag for e in (off, limit))
    names = sorted(set(a.index) & set(b.index))
    a, b, groups = a[names].to_numpy(), b[names].to_numpy(), makers(names)
    a, b = (np.concatenate([x[g] - x[g].mean() for g in groups]) for x in (a, b))
    cut = np.cumsum([0, *map(len, groups)])
    orders = [np.concatenate(o) for o in product(*(permutations(range(*ends))
                                                   for ends in zip(cut, cut[1:], strict=False)))]
    agree = np.array([a @ b[np.asarray(o, int)] for o in orders]) / np.sqrt((a @ a) * (b @ b))
    found |= {"states_r": agree[0], "p_states": (agree >= agree[0] - 1e-12).mean()}
    return found | {"passes": bool(found["p_teammates"] < P_TEAMS and found["team_sd"] >= LEAST_M2
                                   and found["p_shuffled"] < P_TEAMS and found["p_states"] < P_STATES)}


def judge(t):
    """The rule on a season's readings, and each team's drag against the others with its engine."""
    evidence, tow = fit(t)
    states = [fit(t[t.state == s])[0] for s in ("off", "limit")]
    return verdict(evidence, *states), season_drag(evidence, "team", states), evidence, tow


class Habit(NamedTuple):
    """How a simulated team uses its battery down the straight, and how often it follows another car."""

    fade_m: float  # where it starts to cut the battery
    own: float  # share of passes that end on some power of their own, not off
    own_kw: float  # that power, on average
    short_kw: float  # how far below the FIA's limit it runs
    trickle_kw: float  # what's left on when it's off
    near: float  # share of passes close behind another car


def simulated(rng, drag, habit, laps=55, rho=1.15, engine_kw=400.0, fade_kw=0.0, overtake=False, day="2026-06-14",
              step_s=0.02):
    """A race's samples, as `straight_drag.samples` gives them, of two cars a team down one straight. `drag` is a number
    or a pair for each team. The engine loses `fade_kw` for every 1,000 rpm above 10,500. The bench isn't told of that,
    the slope, the wind, a team's extra mass or the tow."""
    teams = sorted(drag)
    lap, car = (x.ravel() for x in np.mgrid[:laps, :2 * len(teams)])
    team, n = car // 2, len(car)
    fade, own, own_kw, short, trickle, near = np.array([habit[t] for t in teams], float)[team].T
    trains = [Drivetrain.team(t, day) for t in teams]
    train = trains[0]  # for what every team's has in common
    turn, up = (np.array([getattr(q, k) for q in trains])[team] for k in ("rad_per_m", "upshift_ms"))
    power = np.array([engine_kw[t] if isinstance(engine_kw, dict) else engine_kw for t in teams])[team]
    gap = np.where(rng.random(n) < near, CLOSEST_S + rng.exponential(1.5, n), rng.uniform(7, 40, n))
    area = np.ravel([np.broadcast_to(drag[t], 2) for t in teams])[car] * (1 - 0.10 * np.exp((CLOSEST_S - gap) / 3))
    wind = rng.normal(0, 2) + np.cumsum(rng.normal(0, 0.3, laps))[lap] + rng.normal(0, 0.5, n)
    fuel = 5 + np.round(65 * (1 - lap / laps) / 5) * 5
    mass = 768 + fuel + rng.normal(0, 4, len(teams))[team]
    fade, rate = fade + rng.normal(0, 150, n), rng.uniform(80, 200, n)
    rest = np.where(rng.random(n) < own, rng.normal(own_kw, 40), trickle)
    v, x, a, since, track, rear = rng.uniform(60, 74, n), np.zeros(n), np.zeros(n), np.zeros(n), [], RearAxle()
    moving, cars = mass + train.front_kg, np.arange(n)
    for _ in range(int(18 / step_s)):
        track.append((x, v))
        limit = LIMIT_KW * deploy_fraction_array(v, overtake) - short
        since = since + step_s * (x > fade)
        battery = np.where(since > 0, np.maximum(limit - rate * since, np.minimum(rest, limit)), limit)
        turns = turn[cars, (v[:, None] >= up).sum(1)]
        rpm = turns * v * 30 / np.pi
        engine = power * np.minimum(1, (0.27 * rpm + 165) / 3000) - fade_kw * np.maximum(rpm / 1000 - 10.5, 0)
        load = mass * G + rho * v * v
        resist = area * rho / 2 * (v + wind) ** 2 + train.rolling * load + 0.002 * np.sin(x / 80) * mass * G
        slip = (moving * a + resist) ** 2 / (train.slip * (rear.weight * mass * G + rear.aero * rho * v * v))
        push = 1e3 * train.gearbox * (engine + train.motor * battery) / v
        a = (push - slip - resist) / (moving + train.rear_kg + train.engine_kgm2 * turns ** 2)
        v, x = v + step_s * a, x + step_s * v
    x, v = np.moveaxis(track, 1, 0)
    clock = np.cumsum(rng.choice([0.20, 0.24, 0.28, 0.32], (n, 60)), 1)
    i, part = np.divmod(clock / step_s, 1)
    i = np.minimum(i.astype(int), len(x) - 2)
    x, v = (q[i, cars[:, None]] * (1 - part) + q[i + 1, cars[:, None]] * part for q in (x, v))
    rpm = turn[cars[:, None], (v[..., None] >= up[:, None]).sum(-1)] * v * 30 / np.pi
    p = pd.DataFrame({"driver_number": car + 1, "team": np.array(teams)[team], "run": cars, "lap_number": lap + 1,
                      "fuel_kg": fuel, "gap": gap}).loc[np.repeat(cars, clock.shape[1])].reset_index(drop=True)
    p = p.assign(clock=(90.0 * lap[:, None] + clock).ravel(), s=(x + rng.normal(0, 3, x.shape) - 600).ravel(),
                 speed=np.rint(3.6 * (v + rng.normal(0, 0.12, v.shape))).ravel(), throttle=100, brake=0, grade=0.0,
                 rho=rho, day=day, rpm=rpm.ravel())
    return motion(p[p.s < 600].reset_index(drop=True))[lambda r: r.v * 3.6 > 260]


KINDS = {  # sd [m²] of the gaps between teams, whether they're engine power, and sd [kW] of habits that look like drag
    "equal teams": (0.0, False, 0.0),
    "equal teams, habits near the two states": (0.0, False, 5.0),
    "teams 0.01 m² apart": (0.01, False, 0.0),
    "teams 0.02 m² apart": (0.02, False, 0.0),
    "teams 0.02 m² apart, with such habits": (0.02, False, 5.0),
    "engines worth 0.02 m² apart": (0.02, True, 0.0)}
WING, SETUP, DRIVER = 0.01, 0.007, 0.003  # sd [m²] of a team's wing at a circuit, a car's there, and a car's all season
READ = ((197, 289), (245, 535), (310, 781), (584, 1665), (558, 1808), (571, 2728), (780, 3395), (388, 3953),
        (768, 3957), (497, 4549), (726, 5031), (484, 5037), (320, 5889), (637, 7090), (458, 7131), (774, 7153),
        (595, 9478), (686, 11398), (83, 206), (74, 128))  # the passes and readings 2026's 20 circuits really give


def rehearse(job, circuits=20):
    """The rule on one simulated season, and how close it comes to the drags the teams were given."""
    kind, seed = job
    spread, in_power, habit_kw = KINDS[kind]
    rng, teams = np.random.default_rng([seed, *kind.encode()]), sorted(ENGINES)
    given = pd.Series(rng.normal(0, spread, len(teams)), teams)
    maker = {m: rng.normal(400, 8) for m in sorted(set(ENGINES.values()))}
    area, engine = given * (not in_power), {t: maker[ENGINES[t]] - KW_PER_M2 * given[t] * in_power for t in teams}
    usual = {t: Habit(rng.uniform(150, 900), rng.uniform(0, 0.4), rng.normal(20, 60), abs(rng.normal(0, habit_kw)),
                      rng.normal(0, habit_kw), rng.uniform(0.1, 0.7)) for t in teams}
    driver, races = {t: rng.normal(0, DRIVER, 2) for t in teams}, []
    for k, (passes, n) in enumerate(READ[:circuits]):
        longer = rng.normal(0, 500)  # some circuits' straights are mostly run at the limit, others with the battery off
        habit = {t: h._replace(fade_m=h.fade_m + longer + rng.normal(0, 200)) for t, h in usual.items()}
        drag = {t: DRAG["cda_straight"] + area[t] + driver[t] + rng.normal(0, WING) + rng.normal(0, SETUP, 2)
                for t in teams}
        p = simulated(rng, drag, habit, laps=50, rho=rng.uniform(0.93, 1.2), engine_kw=engine)
        p = p[p.run.isin(rng.permutation(p.run.unique())[:passes])]
        t = readings(p, overtake=False).assign(session=k, circuit=k)
        races.append(t.loc[np.sort(rng.permutation(t.index)[:n])])
    t = pd.concat(races, ignore_index=True)
    found, table, *_ = judge(t)
    rivals = [t for g in makers(teams) for t in np.array(teams)[g]]
    table, true = table.loc[rivals], (given - given.groupby(given.index.map(ENGINES)).transform("mean"))[rivals]
    return found | {"kind": kind, "power_share": power_share(t)[0], "miss": np.sqrt(((table.drag - true) ** 2).mean()),
                    "held": ((table.low <= true) & (true <= table.high)).mean(),
                    "half": (table.high - table.low).mean() / 2}


POWERS = {"as read": {}, "380 kW engines": {"engine_kw": 380.0}, "430 kW engines": {"engine_kw": 430.0},
          "rolling loss 2%": {"rolling": 0.02}}  # what else the power sums could have assumed
SUBSETS = {"over 5 s behind": "gap > 5", "races and sprints": "race", "qualifying": "not race",
           "battery off": "state == 'off'", "at the limit": "state == 'limit'",
           "without Barcelona": "circuit != 'Catalunya'"}  # the readings by themselves. Barcelona was read first


def read(path):
    """One session's readings under each of POWERS, or none where the feed has too little steady running."""
    session = Session(int(path.name))
    p, name, out = samples(session), session.meta["session_name"], {}
    for case, power in POWERS.items():
        t = readings(p, name.endswith("Qualifying"), **power)
        if len(t) >= MIN_HELD and t.driver_number.nunique() >= MIN_CARS:
            out[case] = t.assign(session=session.key, circuit=session.meta["circuit_short_name"],
                                 race=not name.endswith("Qualifying"),
                                 driver_number=t.driver_number.map(session.acronyms))
    return out


def report(sessions, out):
    """Judge the season, then write each team's drag, the tow, each circuit's answer and what other choices give."""
    whole = {case: pd.concat([r[case] for r in sessions if case in r], ignore_index=True)
             for case in POWERS if any(case in r for r in sessions)}
    t = whole["as read"]
    whole |= {case: part for case, rows in SUBSETS.items() if len(part := t.query(rows))}
    whole["engine speed taken out"], kw = level(t)
    found, table, evidence, tow = judge(t)
    found["power_share"] = power_share(whole["engine speed taken out"])
    table = table.assign(engine=table.index.map(ENGINES), teammates=teammates(evidence))
    alone = table.index[table.circuits == 0]  # nobody shares their engine
    table.loc[alone, ["drag", "low", "high"]] = np.nan
    states = [fit(t[t.state == s], engines=False)[0] for s in ("off", "limit")]
    field = season_drag(fit(t, engines=False)[0], "team", states)
    names, A, b, _ = pieces(evidence, "team")
    seen = A.diagonal(axis1=1, axis2=2) > 1
    bands = [f"{a:g}-{b:g} s" for a, b in zip(TOW_S, TOW_S[1:], strict=False)] + [f"over {TOW_S[-1]:g} s"]
    tables = {
        "teams": table.join(field.add_suffix("_field")),
        "cases": pd.DataFrame({case: season_drag(fit(q)[0], "team", draws=2).drag for case, q in whole.items()}
                              ).drop(index=alone),
        "circuits": pd.DataFrame(solve(A, b), sorted({e.circuit for e in evidence}, key=str), names).where(seen),
        "tow": pd.DataFrame({"drag_m2": tow}, bands), "revs": pd.DataFrame({"kw": kw}, REVS)}
    for name, rows in tables.items():
        rows.round(4).to_csv(out / f"team_drag_{name}.csv")
        print(rows.round(3).to_string() + "\n")
    (out / "team_drag.json").write_text(json.dumps(found, indent=1, default=float))
    print(json.dumps(found, indent=1, default=float))
    print(f"{len(t)} readings from {t.session.nunique()} sessions at {t.circuit.nunique()} circuits")
    return found, tables


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--rehearse", type=int, default=0)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(args.workers) as pool:
        if args.rehearse:
            table = pd.DataFrame(pool.map(rehearse, product(KINDS, range(args.rehearse))))
            table.to_csv(args.out / "team_drag_rehearsal.csv", index=False)
            print(table.groupby("kind", sort=False).mean().round(3).to_string())
            return
        report([r for r in pool.map(read, season()) if r], args.out)


if __name__ == "__main__":
    main()
