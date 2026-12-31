"""A profile for each car: how far its tyre grip, downforce and drag are from the middle of the field.

On a push lap a car shows its grip in its lowest speed at every corner, its drag in its top speed on every straight, and
all of it in the lap time. Each reading moves with the car by an amount the lap model gives, `S`:

    ln(reading) = level + S . (d ln grip, d ln downforce, d drag [m^2]) + N(0, noise^2)

The level is what the middle of the field does there at that moment, so the road, the air and the tyres drop out. What
is left is a car's own `gaps`. A car's difference from the middle adds up from four parts, all normal:

    the team's car     drifts: after `half_life` circuits, half of it is another car's
    the driver's own   stays
    the weekend's      set-up
    the session's      fuel, engine settings and the driver's day

`learn` finds how large each is from the readings alone, and `profiles` weighs every session by them. A profile is an
effective car. Its drag also holds the engine's power and the battery's use, and its grip holds the driver.
"""

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from ..core.car import Car

PARTS = ["grip", "downforce", "drag"]
KINDS = ("corner", "straight", "lap")
ROW = ["team", "driver", "round", "session", "type"]  # one car in one session
FLOOR, CEILING = np.log(1e-9), 0.0  # the variances `learn` looks between
LONGEST = np.log(1e3)  # and the longest half-life [circuits], as good as no drift


@dataclass(frozen=True)
class Spreads:
    """How far apart cars are, as standard deviations of [ln(grip), ln(downforce), drag in m^2] for each part of a
    profile, `session` by type of session; the `noise` of one reading by kind; and the `half_life` [circuits] of a
    team's car."""

    team: tuple
    driver: tuple
    weekend: tuple
    session: dict
    noise: dict
    half_life: float


START = Spreads(team=(0.015, 0.05, 0.05), driver=(0.01, 0.02, 0.01), weekend=(0.008, 0.02, 0.02),
                session={"practice": (0.01, 0.02, 0.02), "qualifying": (0.006, 0.02, 0.02)},
                noise={"corner": 0.02, "straight": 0.015, "lap": 0.003}, half_life=10.0)


@dataclass(frozen=True)
class Profile:
    """One car against the middle of the field: the `mean` of [ln(grip), ln(downforce), drag in m^2] and its `cov`."""

    mean: np.ndarray
    cov: np.ndarray

    def of(self, car: Car) -> Car:
        """This car, where `car` is the middle one."""
        grip, downforce, drag = map(float, self.mean)
        return replace(car, mu=car.mu * np.exp(grip), cla_corner=car.cla_corner * np.exp(downforce),
                       cda_corner=car.cda_corner + drag, cda_straight=car.cda_straight + drag)

    def gaps(self, readings) -> pd.Series:
        """What this profile makes of `readings`: the logarithm of each over the middle car's."""
        return readings[PARTS] @ self.mean


def gaps(readings: pd.DataFrame, spreads: Spreads) -> pd.Series:
    """Every reading's distance from the middle of the field, as a logarithm. `readings` has a row per car and `point`
    (a corner, straight or lap) for each `part` of a `session`, with the reading's `log`, its `kind` and what each of
    PARTS does to it. Each part has a level of its own at every point, found together with the cars that ran in several
    parts, so a last part that only the quicker cars reach doesn't hide their lead."""
    out = pd.Series(0.0, readings.index)
    for _, here in readings.groupby("session"):
        kind = here.type.iloc[0]
        loose = np.diag(1 / sum(np.square(p) for p in (spreads.team, spreads.driver, spreads.weekend,
                                                       spreads.session[kind])))
        level = here.groupby(["part", "kind", "point"]).ngroup().to_numpy()
        effect, sure = here[PARTS].to_numpy(), 1 / np.square(here.kind.map(spreads.noise).to_numpy(float))
        log = here.log.to_numpy()
        left, right = np.zeros((level.max() + 1,) * 2), np.zeros(level.max() + 1)
        for rows in here.groupby("driver").indices.values():
            S, w, at = effect[rows], sure[rows], level[rows]
            shared = (S.T * w) @ S + loose
            V = np.diag(w) - (w[:, None] * S) @ np.linalg.solve(shared, S.T * w)
            np.add.at(left, (at[:, None], at), V)
            np.add.at(right, at, V @ log[rows])
        out[here.index] = log - np.linalg.solve(left, right)[level]
    return out


class _Team:
    """A team's sessions: what each says about its car, and which of them share a driver or a weekend."""

    def __init__(self, readings, gap):
        self.rows, at = _rows(readings)
        effect, n = readings[PARTS].to_numpy(), len(self.rows)
        self.J, self.b = np.zeros((len(KINDS), n, 3, 3)), np.zeros((len(KINDS), n, 3))
        kind = readings.kind.map(KINDS.index).to_numpy()
        np.add.at(self.J, (kind, at), effect[:, :, None] * effect[:, None, :])
        np.add.at(self.b, (kind, at), effect * gap.to_numpy()[:, None])

    def covariance(self, spreads: Spreads, others=None, weekend=True) -> np.ndarray:
        """Between this team's rows and `others` (by default the same rows), for each part: 3 x rows x others. Others
        have no session of their own, and share a weekend's part only if `weekend`."""
        a, b = self.rows, self.rows if others is None else others
        apart = np.abs(np.subtract.outer(a["round"].to_numpy(float), b["round"].to_numpy(float)))
        own = np.equal.outer(a.driver.to_numpy(object), b.driver.to_numpy(object)).astype(float)
        each = [np.square(spreads.team)[:, None, None] * 0.5 ** (apart / spreads.half_life),
                np.square(spreads.driver)[:, None, None] * own]
        if weekend:
            each.append(np.square(spreads.weekend)[:, None, None] * own * (apart == 0))
        if others is None:
            each.append(np.square([spreads.session[t] for t in a.type]).T[:, :, None] * np.eye(len(a)))
        return sum(each)

    def weighed(self, spreads: Spreads):
        """The precision and the weighted sum of every row's readings."""
        w = 1 / np.square([spreads.noise[k] for k in KINDS])
        return np.tensordot(w, self.J, 1), np.tensordot(w, self.b, 1)


def _rows(readings):
    """One row per car and session, and which one each reading belongs to."""
    groups = readings.groupby(ROW, sort=True)
    return groups.size().reset_index()[ROW], groups.ngroup().to_numpy()


def _system(J, K):
    """I + J K, for rows with precision `J` (rows x 3 x 3) and covariance `K` (3 x rows x rows), part by part."""
    n = len(J)
    return np.eye(3 * n) + np.einsum("iab,bij->aibj", J, K).reshape(3 * n, 3 * n)


def _teams(readings, spreads):
    gap = gaps(readings, spreads)
    return {team: _Team(here, gap[here.index]) for team, here in readings.groupby("team")}, gap


def profiles(readings: pd.DataFrame, spreads: Spreads, at, entries=(), weekend=False) -> dict:
    """The `Profile` of every team, by its name, and of every driver in it, by (team, driver), at the circuit number
    `at` of the season, from all the `readings`. A driver who changed team has one in each car. `entries` adds pairs of
    team and driver without readings: a new driver gets their team's car, a new team the middle one. With `weekend`,
    the readings of this same circuit also count for what is particular to it."""
    teams, _ = _teams(readings, spreads)
    known = {team: list(dict.fromkeys(t.rows.driver)) for team, t in teams.items()}
    for team, driver in entries:
        known.setdefault(team, [])
        known[team] += [driver] * (driver not in known[team])
    found = {}
    for team, drivers in known.items():
        names = [team, *((team, driver) for driver in drivers)]
        prior = np.square(spreads.team)[:, None, None] + (
            np.square(spreads.driver) + weekend * np.square(spreads.weekend))[:, None, None] * np.eye(len(names))
        prior[:, 0, 0] = np.square(spreads.team)
        mean, cov = np.zeros((3, len(names))), np.einsum("pij,pq->piqj", prior, np.eye(3))
        if team in teams:
            here = teams[team]
            J, b = here.weighed(spreads)
            across = here.covariance(spreads, pd.DataFrame({"driver": [None, *drivers], "round": at}), weekend)
            A, n = _system(J, here.covariance(spreads)), len(J)
            mean = np.einsum("pij,pi->pj", across, np.linalg.solve(A, b.T.ravel()).reshape(3, n))
            seen = np.linalg.solve(A, np.einsum("iab,bij->aibj", J, across).reshape(3 * n, -1))
            cov = cov - np.einsum("pij,piqk->pjqk", across, seen.reshape(3, n, 3, len(names)))
        found |= {name: Profile(mean[:, k], cov[:, k, :, k]) for k, name in enumerate(names)}
    return found


def _packed(spreads: Spreads, types) -> np.ndarray:
    sizes = [*spreads.team, *spreads.driver, *spreads.weekend, *(x for t in types for x in spreads.session[t]),
             *(spreads.noise[k] for k in KINDS)]
    return np.append(2 * np.log(sizes), np.log(spreads.half_life))


def _unpacked(z, types) -> Spreads:
    size = np.exp(z[:-1] / 2)
    part = [tuple(map(float, size[k:k + 3])) for k in range(0, len(size), 3)]
    return Spreads(*part[:3], dict(zip(types, part[3:-1], strict=True)),
                   dict(zip(KINDS, part[-1], strict=True)), float(np.exp(z[-1])))


def _unlikely(z, types, teams, count, squares):
    """-2 ln(likelihood) of the gaps for packed spreads `z`, and its slope."""
    spreads = _unpacked(z, types)
    noise = np.exp(z[-4:-1])
    total, slope = float(count @ z[-4:-1] + (squares / noise).sum()), np.zeros(len(z))
    slope[-4:-1] = count - squares / noise
    for team in teams:
        (J, b), K, n = team.weighed(spreads), team.covariance(spreads), len(team.rows)
        A = _system(J, K)
        inverse = np.linalg.inv(A)
        x = (inverse @ b.T.ravel()).reshape(3, n)
        said = np.einsum("pij,pj->ip", K, x)  # the most likely car in every session
        total += np.linalg.slogdet(A)[1] - float((b * said).sum())
        full = np.einsum("aibj,jbc->aicj", inverse.reshape(3, n, 3, n), J)
        pull = np.einsum("pipj->pij", full) - x[:, :, None] * x[:, None, :]  # by covariance of each part
        rounds, driver = team.rows["round"].to_numpy(float), team.rows.driver.to_numpy(object)
        apart, own = np.abs(np.subtract.outer(rounds, rounds)), np.equal.outer(driver, driver)
        drift = 0.5 ** (apart / spreads.half_life)
        slope[0:3] += np.square(spreads.team) * (pull * drift).sum((1, 2))
        slope[3:6] += np.square(spreads.driver) * (pull * own).sum((1, 2))
        slope[6:9] += np.square(spreads.weekend) * (pull * (own & (apart == 0))).sum((1, 2))
        each = np.einsum("pii->pi", pull)
        for k, t in enumerate(types):
            slope[9 + 3 * k:12 + 3 * k] += np.square(spreads.session[t]) * each[:, team.rows.type.eq(t)].sum(1)
        slope[-1] += np.log(2) / spreads.half_life * float(
            np.square(spreads.team) @ (pull * drift * apart).sum((1, 2)))
        left = np.einsum("pij,pjqi->ipq", K, inverse.reshape(3, n, 3, n))  # each session's own covariance
        for k in range(len(KINDS)):
            change = (left * team.J[k].transpose(0, 2, 1)).sum() + np.einsum("ip,ipq,iq->", said, team.J[k], said)
            slope[-4 + k] -= (change - 2 * (team.b[k] * said).sum()) / noise[k]
    return total, slope


def learn(readings: pd.DataFrame, start: Spreads = START) -> Spreads:
    """The most likely `Spreads` for these `readings`."""
    types = sorted(readings.type.unique())
    kind = readings.kind.map(KINDS.index)
    for _ in range(2):  # the gaps lean on the spreads a little
        teams, gap = _teams(readings, start)
        count, squares = (x.reindex(range(len(KINDS)), fill_value=0).to_numpy(float)
                          for x in (kind.value_counts(), (gap ** 2).groupby(kind).sum()))
        bounds = [(FLOOR, CEILING)] * (len(_packed(start, types)) - 1) + [(0.0, LONGEST)]
        found = minimize(_unlikely, _packed(start, types).clip(*np.transpose(bounds)), jac=True, method="L-BFGS-B",
                         args=(types, list(teams.values()), count, squares), bounds=bounds)
        start = _unpacked(found.x, types)
    return start
