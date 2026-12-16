"""Item 7, a bench only: one shared line per corner, fitted jointly with grip per team from the cars' speed traces.

Nothing here feeds S3, the backtest or the page. On a synthetic race whose line and team grip are known, it asks
whether a fit to the speed traces can tell a corner taken on a wider line from cars with more grip, and how wide its
intervals are against the true values.

What the physics allows. At a corner's grip limit 1/v^2 = kappa/(mu g) - q ClA/(m g): every corner tighter by a
factor k and every car's grip higher by k give the same corner speeds. Braking breaks that tie only through the
braking utilisation u, the share of what the friction circle leaves for braking that the car uses: (mu k, kappa k,
u / k) leaves every braking speed unchanged too, exactly (`envelope` is invariant under it). So the line's shape, each
corner against the others, and each team's grip against the field can be separated from speed traces; the line's
overall scale and the field's absolute grip only as well as u is known.

The fit has one log-radius factor per corner, shared by every car, on top of the reference line (as `grip.race` sets
the cars' line off the sim's with `corner_sd`), and each team's log mu and log ClA. It uses two kinds of data from
clean-air laps. The feed's braking samples below 250 km/h, without the first and last of each braking run, where the
brake channel switches: there the lap sim's speed is its backward braking pass from the corners ahead, which
`envelope` computes without the forward pass, so power, deployment and traction don't enter. And each lap's lowest
speed through each corner drivers lift for, as S3 takes it, against the envelope's lowest speed in the same window;
the sim's own minimum sits slightly lower where the car coasts on drag past its grip limit, a bias the clean world
measures. Exits are left out. Fuel is known lap by lap. Standard errors are one-step jackknives, over drivers for the
line and over corners for grip, as S3's are; where u is uncertain, its spread is added to the line's scale and the
field's grip, the two things it moves.
"""

import json
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd
from numba import njit
from scipy.linalg import null_space
from scipy.optimize import least_squares

from ..core.car import Car, G
from ..models import grip
from ..sim.lapsim import VMAX, BrakingModel, deploy_threshold, simulate
from ..telemetry import placed_samples
from . import coverage as cv
from . import grip as gb
from .circuit import bench_circuit
from .fake import render

LINE_SD = gb.LINE_ERROR.corner_sd
V_MAX_FIT = 250.0 / 3.6  # above this Barcelona's drivers' deceleration flattens at about 3.5 g (step 4)
U_RANGE = (0.85, 0.95)  # brake work at Barcelona can't split 0.85 from 0.90 (step 4); S7 uses 0.90
FIT_U = 0.90
MIN_ROWS = 20  # a corner's line is fitted only with at least this many rows on it
STEP = 1e-6  # finite-difference step in the log parameters
QUANTITIES = ("line", "shape", "scale", "mu_rel", "mu_field", "cla_rel", "cla_field")


@dataclass(frozen=True)
class World:
    conf: gb.Confounders
    u_range: tuple[float, float]  # the race's braking utilisation, drawn uniformly; equal ends when known
    u_fit: float  # the utilisation the fit assumes

    @property
    def u_rms(self) -> float:
        """Root-mean-square of log(u / u_fit) over the race's range: what u's uncertainty adds to the line's scale and
        the field's grip."""
        u = np.linspace(*self.u_range, 2001)
        return float(np.sqrt(np.mean(np.log(u / self.u_fit) ** 2)))


WORLDS = {
    "clean": World(replace(gb.CLEAN, corner_sd=LINE_SD), (FIT_U, FIT_U), FIT_U),
    "confounded": World(gb.LINE_ERROR, (FIT_U, FIT_U), FIT_U),
    "u_unknown": World(gb.LINE_ERROR, U_RANGE, FIT_U),
}
VARIANTS = {"braking+minima": (True, True), "braking": (True, False), "minima": (False, True)}


def line_kappa(c, line) -> np.ndarray:
    """The reference line's curvature with each corner's radius scaled by exp(line[corner]), as `grip.race` applies
    `corner_sd` (on `Circuit.corner_mask`)."""
    return c.track.kappa * np.exp(-(np.asarray(line, float) @ c.corner_mask().astype(float)))


@njit(cache=True)
def _envelopes(k, grade, ds, mass, mu, cla, cda, rolling, half_rho, u):
    n = k.shape[0]
    out = np.empty((mass.shape[0], n))
    for g in range(mass.shape[0]):
        m = mass[g]
        v = out[g]
        for i in range(n):
            denom = m * k[i] - mu[g] * half_rho * cla[g]
            v[i] = VMAX if denom <= 0 else min(np.sqrt(mu[g] * m * G / denom), VMAX)
        for _ in range(2):
            for i in range(n - 1, -1, -1):
                j = i + 1 if i < n - 1 else 0
                vv = v[j]
                f_grip = mu[g] * (m * G + half_rho * cla[g] * vv * vv)
                f_lat = m * vv * vv * k[j]
                f_long = u * np.sqrt(max(f_grip * f_grip - f_lat * f_lat, 0.0))
                f = f_long + half_rho * cda * vv * vv + rolling[g] + m * G * grade[j]
                v[i] = min(v[i], np.sqrt(vv * vv + 2.0 * f / m * ds[i]))
    return out


def envelope(track, kappa, car: Car, u: float) -> np.ndarray:
    """Speed [m/s] at each point of `track`, on curvature `kappa`, from which `car` can still brake for everything
    ahead at utilisation u, capped by its grip limit where it is: the lap sim's backward pass on its own."""
    return _envelopes(np.abs(kappa), track.grade(), np.full(len(track.s), track.ds), np.array([car.mass]),
                      np.array([car.mu]), np.array([car.cla_corner]), car.cda_corner,
                      np.array([car.crr * car.mass * G]), 0.5 * car.rho, u)[0]


def braking_rows(samples: pd.DataFrame) -> np.ndarray:
    """Rows inside a braking run, without its first and last, below V_MAX_FIT. `samples` is sorted by time within
    each driver's lap."""
    on = samples.brake.to_numpy() == 100
    lap = samples.driver_number.to_numpy() * 1000 + samples.lap_number.to_numpy()
    new = np.r_[True, lap[1:] != lap[:-1]]
    first = on & (new | ~np.r_[False, on[:-1]])
    last = on & (np.r_[new[1:], True] | ~np.r_[on[1:], False])
    return on & ~first & ~last & (samples.v.to_numpy() < V_MAX_FIT)


def windows(c) -> list[np.ndarray]:
    """Grid points of each corner's minimum window, as `grip.corner_minima` takes the drivers' minima."""
    f = c.track.s / c.track.length
    return [np.flatnonzero(grip.lap_window(f, fc)) for fc in c.apex.values()]


@dataclass
class Obs:
    """What the fit sees: braking samples (`minimum` False, at `s`) and corner minima (at `corner`), each on a car
    `group` = team * len(fuel_kg) + fuel index, and the reference circuit it is fitted on."""

    circuit: object
    s: np.ndarray
    v: np.ndarray
    minimum: np.ndarray
    corner: np.ndarray
    group: np.ndarray
    driver: np.ndarray
    fuel_kg: np.ndarray
    teams: int
    rho: float = gb.RHO  # air density the fit assumes [kg/m^3]


class _Model:
    def __init__(self, obs: Obs, u: float):
        c, tr = obs.circuit, obs.circuit.track
        n = len(tr.s)
        self.C, self.T, self.nf = len(c.apex), obs.teams, len(obs.fuel_kg)
        self.kappa = np.asarray(tr.kappa, float)
        self.mask = c.corner_mask().astype(float)
        self.grade = np.asarray(tr.grade(), float)
        self.ds = np.full(n, tr.ds)
        base = Car(rho=obs.rho)
        mass = np.array([replace(base, fuel_kg=float(f)).mass for f in obs.fuel_kg])
        self.mass = np.tile(mass, self.T)
        self.rolling = base.crr * self.mass * G
        self.team_of = np.repeat(np.arange(self.T), self.nf)
        self.cda, self.half_rho, self.u = base.cda_corner, 0.5 * base.rho, u
        self.rows = len(obs.v)
        self.minimum, self.group, self.corner = obs.minimum, obs.group, obs.corner
        pos = np.where(obs.minimum, 0.0, obs.s) / tr.ds
        i0 = np.floor(pos).astype(int)
        self.w, self.i0, self.i1 = pos - i0, i0 % n, (i0 + 1) % n
        self.windows = windows(c)
        self.team_rows = [np.flatnonzero(self.team_of[obs.group] == t) for t in range(self.T)]

    def envelopes(self, theta, u=None, team=None):
        k = np.abs(self.kappa * np.exp(-(theta[:self.C] @ self.mask)))
        gs = np.arange(len(self.mass)) if team is None else np.arange(team * self.nf, (team + 1) * self.nf)
        t = self.team_of[gs]
        return _envelopes(k, self.grade, self.ds, self.mass[gs], np.exp(theta[self.C + t]),
                          np.exp(theta[self.C + self.T + t]), self.cda, self.rolling[gs], self.half_rho,
                          self.u if u is None else u)

    def speeds(self, env, rows=None, first_group=0):
        rows = np.arange(self.rows) if rows is None else rows
        g = self.group[rows] - first_group
        out = np.empty(len(rows))
        m = self.minimum[rows]
        b = rows[~m]
        out[~m] = env[g[~m], self.i0[b]] * (1 - self.w[b]) + env[g[~m], self.i1[b]] * self.w[b]
        if m.any():
            low = np.column_stack([env[:, w].min(axis=1) for w in self.windows])
            out[m] = low[g[m], self.corner[rows[m]]]
        return out

    def jacobian(self, theta, free_u=False):
        base = self.speeds(self.envelopes(theta))
        jac = np.zeros((self.rows, len(theta) + free_u))
        for k in range(self.C):
            tp = theta.copy()
            tp[k] += STEP
            jac[:, k] = (self.speeds(self.envelopes(tp)) - base) / STEP
        for t, rows in enumerate(self.team_rows):
            for k in (self.C + t, self.C + self.T + t):
                tp = theta.copy()
                tp[k] += STEP
                jac[rows, k] = (self.speeds(self.envelopes(tp, team=t), rows, t * self.nf) - base[rows]) / STEP
        if free_u:
            jac[:, -1] = (self.speeds(self.envelopes(theta, u=self.u * np.exp(STEP))) - base) / STEP
        return jac


def jacobian(theta, obs: Obs, u: float, free_u: bool = False) -> np.ndarray:
    """Derivatives of the model speeds [m/s] in the line, log mu and log ClA (and log u with `free_u`)."""
    return _Model(obs, u).jacobian(np.asarray(theta, float), free_u)


@dataclass
class LineFit:
    theta: np.ndarray  # line per corner, then log mu and log ClA per team
    fitted: np.ndarray  # corners whose line was fitted (the rest held at the reference)
    basis: np.ndarray  # maps the fit's own coordinates to theta
    jac: np.ndarray  # model speeds' derivatives in the fit's own coordinates at the fit
    resid: np.ndarray  # observed minus model [m/s]
    free_scale: bool
    nfev: int
    C: int
    T: int

    @property
    def line(self):
        return self.theta[:self.C]

    @property
    def log_mu(self):
        return self.theta[self.C:self.C + self.T]

    @property
    def log_cla(self):
        return self.theta[self.C + self.T:]


def fit(obs: Obs, u: float, free_scale: bool = True) -> LineFit:
    """Least squares over the line and each team's log mu and log ClA at braking utilisation u. Without
    `free_scale` the line's mean is held at the reference's, the one direction corner minima alone don't see."""
    m = _Model(obs, u)
    C, T = m.C, m.T
    counts = np.bincount(obs.corner, minlength=C)
    fitted = counts >= MIN_ROWS
    lines = np.eye(C)[:, fitted]
    if not free_scale:
        lines = lines @ null_space(np.ones((1, lines.shape[1])))
    basis = np.zeros((C + 2 * T, lines.shape[1] + 2 * T))
    basis[:C, :lines.shape[1]] = lines
    basis[C:, lines.shape[1]:] = np.eye(2 * T)
    x0 = np.r_[np.zeros(lines.shape[1]), np.full(T, np.log(gb.FIELD_MU)), np.full(T, np.log(gb.FIELD_CLA))]

    def fun(x):
        return m.speeds(m.envelopes(basis @ x)) - obs.v

    def jac(x):
        return m.jacobian(basis @ x) @ basis

    res = least_squares(fun, x0, jac=jac, method="lm", xtol=1e-12, ftol=1e-12, gtol=1e-12, max_nfev=200)
    theta = basis @ res.x
    return LineFit(theta, fitted, basis, jac(res.x), -fun(res.x), free_scale, res.nfev, C, T)


def jackknife(f: LineFit, labels: np.ndarray, hold=None) -> np.ndarray:
    """Delete-one-group changes in theta, one Gauss-Newton step from the full fit each: one row per group. `hold`
    maps a group to a theta direction it alone determines, held fixed when the group is out."""
    jac, r = f.jac, f.resid
    a, b = jac.T @ jac, jac.T @ r
    out = []
    for g in np.unique(labels):
        rows = labels == g
        ag = a - jac[rows].T @ jac[rows]
        bg = b - jac[rows].T @ r[rows]
        keep = np.eye(len(b))
        if hold is not None and (h := hold(g)) is not None:
            hx = f.basis.T @ h
            if np.linalg.norm(hx) > 0:
                keep = null_space(hx[None, :])
        dx = keep @ np.linalg.solve(keep.T @ ag @ keep, keep.T @ bg)
        out.append(f.basis @ dx)
    return np.array(out)


def jack_se(deltas: np.ndarray, q: np.ndarray) -> np.ndarray:
    d = deltas @ q.T
    n = len(d)
    return np.sqrt((n - 1) / n * ((d - d.mean(axis=0)) ** 2).sum(axis=0))


def readouts(C: int, T: int, fitted=None) -> dict[str, np.ndarray]:
    """Each reported quantity as rows of a matrix on theta. The line's shape and scale average over the `fitted`
    corners only (all by default), since an unfitted corner sits at the reference."""
    z = np.zeros
    centre = lambda k: np.eye(k) - 1.0 / k  # noqa: E731
    w = np.ones(C) if fitted is None else np.asarray(fitted, float)
    w = w / w.sum()
    return {"line": np.c_[np.eye(C), z((C, 2 * T))],
            "shape": np.c_[np.eye(C) - w, z((C, 2 * T))],
            "scale": np.r_[w, z(2 * T)][None, :],
            "mu_rel": np.c_[z((T, C)), centre(T), z((T, T))],
            "mu_field": np.r_[z(C), np.full(T, 1.0 / T), z(T)][None, :],
            "cla_rel": np.c_[z((T, C + T)), centre(T)],
            "cla_field": np.r_[z(C + T), np.full(T, 1.0 / T)][None, :]}


def intervals(f: LineFit, obs: Obs, u_rms: float = 0.0) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Estimate and standard error of each quantity: the line's from a jackknife over drivers, grip's over corners,
    with u's spread added to the line, its scale and the field's grip. Without a free scale those three are NaN."""
    q = readouts(f.C, f.T, f.fitted)
    by_driver = jackknife(f, obs.driver)
    by_corner = jackknife(f, obs.corner, hold=lambda c: np.eye(len(f.theta))[c] if f.fitted[c] else None)
    out = {}
    for name, mat in q.items():
        est = mat @ f.theta
        se = jack_se(by_driver if name in ("line", "shape", "scale") else by_corner, mat)
        if name in ("line", "scale", "mu_field"):
            se = np.sqrt(se ** 2 + u_rms ** 2)
            if not f.free_scale:
                est, se = np.full_like(est, np.nan), np.full_like(se, np.nan)
        if name in ("line", "shape"):
            est, se = np.where(f.fitted, est, np.nan), np.where(f.fitted, se, np.nan)
        out[name] = (est, se)
    return out


@dataclass
class LineRace:
    circuit: object
    samples: pd.DataFrame
    laps: pd.DataFrame  # one row per lap: driver_number, lap_number, team, fuel_kg, behind, log_mu (its true grip)
    line: np.ndarray  # the shared log-radius factor per corner
    log_cla: np.ndarray  # per team
    u: float


def race(seed: int, world: World, teams: int = 11, laps: int = 50) -> LineRace:
    """`grip.race`'s synthetic race, every car braking at the race's utilisation, keeping the placed feed samples
    and each lap's true grip."""
    conf = world.conf
    rng = np.random.default_rng(seed)
    c = bench_circuit()
    tr = c.track
    line = np.random.default_rng([seed, 1]).normal(0, conf.corner_sd, len(c.apex))
    u = float(np.random.default_rng([seed, 2]).uniform(*world.u_range))
    braking = BrakingModel(utilisation=u)
    zones = np.zeros(len(tr.s), bool)
    mask = c.corner_mask().astype(float)
    v_star = deploy_threshold(tr, Car(fuel_kg=grip.FUEL_AVG_KG, mu=gb.FIELD_MU, cla_corner=gb.FIELD_CLA,
                                      rho=gb.RHO), zones)
    mu = gb.FIELD_MU * np.exp(rng.normal(0, gb.TEAM_SPREAD["mu"], teams))
    cla = gb.FIELD_CLA * np.exp(rng.normal(0, gb.TEAM_SPREAD["cla"], teams))
    wear = np.exp(rng.normal(0, conf.team_wear_sd, teams))
    rank = np.argsort(np.argsort(-(np.log(mu) + 0.4 * np.log(cla))))
    traffic_share = np.interp(rank, [0, teams - 1], conf.traffic)
    names = [name for name, *_ in conf.compounds]
    compound = {name: (offset, loss) for name, offset, loss in conf.compounds}
    t0 = pd.Timestamp("2026-06-14 13:00", tz="UTC")
    car_data, locations, rows = [], [], []
    for team in range(teams):
        code = f"T{team + 1:02d}"
        commitment = rng.normal(0, conf.commitment_sd, 2)
        for d in range(2):
            number = 2 * team + d + 1
            own = rng.normal(0, conf.line_sd, len(c.apex))
            stops = np.sort(rng.choice(np.arange(12, laps - 8), len(names) - 1, replace=False))
            order = rng.permutation(names)
            start = t0 + pd.Timedelta(hours=number)
            for n in range(2, laps + 1):
                stint = int(np.searchsorted(stops, n, side="left"))
                age = n - (1 if stint == 0 else int(stops[stint - 1]))
                offset, loss = compound[order[stint]]
                g = offset - loss * wear[team] * age + conf.evolution * (n - 1) / (laps - 1)
                g += rng.normal(0, conf.lap_grip_sd)
                behind = bool(rng.random() < traffic_share[team])
                fuel = max(conf.fuel_start_kg - conf.fuel_per_lap_kg * (n - 1), 1.0)
                log_mu = float(np.log(mu[team]) + commitment[d] + g)
                car = Car(fuel_kg=fuel, mu=float(np.exp(log_mu)),
                          cla_corner=float(cla[team] * (1 - conf.dirty_air * behind)), rho=gb.RHO)
                radius = line + own + rng.normal(0, conf.lap_line_sd, len(own))
                lap = simulate(replace(tr, kappa=tr.kappa * np.exp(-(radius @ mask))), car, zones, v_star,
                               braking_model=braking)
                cd, pos = render(lap, gb.GEARING, start, number, gb.INTERVALS, rng, dropout=conf.dropout)
                car_data.append(cd)
                locations.append(pos)
                rows.append({"driver_number": number, "lap_number": n, "date_start": start,
                             "lap_time": lap.lap_time, "driver": f"{code}{d}", "team": code, "fuel_kg": fuel,
                             "behind": behind, "log_mu": log_mu})
                start += pd.Timedelta(seconds=lap.lap_time)
    lap_table = pd.DataFrame(rows)
    samples = placed_samples(pd.concat(car_data), pd.concat(locations), lap_table, tr)
    return LineRace(c, samples, lap_table, line, np.log(cla), u)


def observations(r: LineRace, braking: bool = True, minima: bool = True) -> Obs:
    """The fit's data from a race's clean-air laps (no car ahead within `grip.DIRTY_AIR_GAP_S`, as S3 drops)."""
    c = r.circuit
    keys = ["driver_number", "lap_number"]
    laps = r.laps[~r.laps.behind]
    smp = r.samples.merge(laps[keys], on=keys).sort_values(keys + ["t"]).reset_index(drop=True)
    corners = list(c.apex)
    apex_s = np.array([c.apex[n] for n in corners]) * c.track.length
    parts = []
    if braking:
        b = smp[braking_rows(smp) & np.isfinite(smp.s.to_numpy())]
        parts.append(pd.DataFrame({"driver_number": b.driver_number, "lap_number": b.lap_number, "s": b.s,
                                   "v": b.v, "minimum": False,
                                   "corner": np.searchsorted(apex_s, b.s.to_numpy()) % len(corners)}))
    if minima:
        m = grip.grip_limited(grip.corner_minima(smp, c.apex))
        parts.append(pd.DataFrame({"driver_number": m.driver_number, "lap_number": m.lap_number, "s": np.nan,
                                   "v": m.v, "minimum": True, "corner": m.corner.map(corners.index)}))
    rows = pd.concat(parts, ignore_index=True).merge(laps[keys + ["team", "fuel_kg"]], on=keys)
    team_codes = sorted(r.laps.team.unique())
    fuel = np.sort(r.laps.fuel_kg.unique())
    team = rows.team.map(team_codes.index).to_numpy()
    drivers = sorted(r.laps.driver_number.unique())
    return Obs(c, rows.s.to_numpy(float), rows.v.to_numpy(float), rows.minimum.to_numpy(bool),
               rows.corner.to_numpy(int), team * len(fuel) + np.searchsorted(fuel, rows.fuel_kg.to_numpy()),
               rows.driver_number.map(drivers.index).to_numpy(), fuel, len(team_codes))


def exact_observations(c, line, log_mu, log_cla, fuel_kg, u: float, minima: bool = True, every: int = 5) -> Obs:
    """Data with nothing between model and truth: the envelope's own speed at every `every`-th point where it brakes
    below V_MAX_FIT, and its corner minima, for each team at each fuel load, each a driver of its own."""
    fuel_kg = np.asarray(fuel_kg, float)
    teams = len(log_mu)
    empty = np.zeros(0)
    skeleton = Obs(c, empty, empty, empty.astype(bool), empty.astype(int), empty.astype(int), empty.astype(int),
                   fuel_kg, teams)
    env = _Model(skeleton, u).envelopes(np.r_[line, log_mu, log_cla])
    apex_s = np.array(list(c.apex.values())) * c.track.length
    s, v, mn, corner, group = [], [], [], [], []
    for g, e in enumerate(env):
        idx = np.flatnonzero((e < np.roll(e, 1)) & (e < V_MAX_FIT))[::every]
        s += list(c.track.s[idx])
        v += list(e[idx])
        mn += [False] * len(idx)
        corner += list(np.searchsorted(apex_s, c.track.s[idx]) % len(apex_s))
        group += [g] * len(idx)
        if minima:
            for k, w in enumerate(windows(c)):
                s.append(np.nan)
                v.append(e[w].min())
                mn.append(True)
                corner.append(k)
                group.append(g)
    group = np.array(group)
    return Obs(c, np.array(s), np.array(v), np.array(mn), np.array(corner), group, group, fuel_kg, teams)


def truth(r: LineRace, fitted=None) -> dict[str, np.ndarray]:
    """True values of each quantity: the line, and each team's grip averaged over its clean-air laps. The line's
    shape and scale over the `fitted` corners, as a fit reads them."""
    teams = sorted(r.laps.team.unique())
    log_mu = r.laps[~r.laps.behind].groupby("team").log_mu.mean().reindex(teams).to_numpy()
    theta = np.r_[r.line, log_mu, r.log_cla]
    return {name: mat @ theta for name, mat in readouts(len(r.line), len(teams), fitted).items()}


def score(r: LineRace, world: World) -> tuple[pd.DataFrame, list[dict]]:
    """Every variant's estimates, standard errors, truths and z = (estimate - truth) / SE on one race."""
    rows, info = [], []
    for variant, (braking, minima) in VARIANTS.items():
        t0 = time.perf_counter()
        obs = observations(r, braking, minima)
        f = fit(obs, world.u_fit, free_scale=braking)
        true = truth(r, f.fitted)
        est = intervals(f, obs, world.u_rms)
        for name, (e, se) in est.items():
            for i, (ei, si, ti) in enumerate(zip(e, se, true[name], strict=True)):
                rows.append({"variant": variant, "quantity": name, "index": i, "est": ei, "se": si, "truth": ti,
                             "z": (ei - ti) / si if np.isfinite(si) and si > 0 else np.nan})
        res = f.resid * 3.6
        entry = {"variant": variant, "u": r.u, "rows": len(obs.v), "braking_rows": int((~obs.minimum).sum()),
                 "minima_rows": int(obs.minimum.sum()), "corners_fitted": int(f.fitted.sum()),
                 "rms_kph": float(np.sqrt(np.mean(res ** 2))),
                 "minima_mean_resid_kph": float(res[obs.minimum].mean()) if obs.minimum.any() else np.nan,
                 "braking_mean_resid_kph": float(res[~obs.minimum].mean()) if (~obs.minimum).any() else np.nan,
                 "nfev": f.nfev, "seconds": time.perf_counter() - t0}
        entry |= {f"rows_corner_{k + 1}": int(n) for k, n in enumerate(np.bincount(obs.corner, minlength=f.C))}
        if variant == "braking+minima":
            sv = np.linalg.svd(_Model(obs, world.u_fit).jacobian(f.theta, free_u=True), compute_uv=False)
            entry |= {"free_u_sv_ratio": float(sv[-1] / sv[0]), "free_u_sv_ratio_next": float(sv[-2] / sv[0])}
        info.append(entry)
    return pd.DataFrame(rows), info


def design_sd(C: int = 13, T: int = 11) -> dict[str, float]:
    """The spread of each quantity's true values by the bench's design, which the resolution gate measures SEs
    against."""
    return {"line": LINE_SD, "shape": LINE_SD * np.sqrt((C - 1) / C), "scale": LINE_SD / np.sqrt(C),
            "mu_rel": gb.TEAM_SPREAD["mu"] * np.sqrt((T - 1) / T),
            "cla_rel": gb.TEAM_SPREAD["cla"] * np.sqrt((T - 1) / T)}


def summarise(scores: pd.DataFrame) -> pd.DataFrame:
    """Per variant and quantity, pooled over races: z's spread and coverage, the gate's verdicts, and typical sizes.
    Calibrated: cover_95 >= 0.90 and sd_z <= 1.25. Resolved: median SE at most a third of the design spread."""
    sd = design_sd()
    out = []
    for (variant, name), g in scores.groupby(["variant", "quantity"], sort=False):
        g = g[np.isfinite(g.z)]
        if g.empty:
            out.append({"variant": variant, "quantity": name, "n": 0})
            continue
        s = cv.summary(g.z)
        row = {"variant": variant, "quantity": name, **s, "calibrated": cv.calibrated(s),
               "median_se": float(g.se.median()), "rms_error": float(np.sqrt(np.mean((g.est - g.truth) ** 2))),
               "design_sd": sd.get(name, np.nan)}
        row["resolved"] = bool(name in sd and row["median_se"] <= cv.RESOLVED_SE_SHARE * sd[name])
        out.append(row)
    return pd.DataFrame(out)


def per_race_resolution(scores: pd.DataFrame) -> pd.DataFrame:
    """`coverage.resolution` race by race for the shape and each team's grip, with the bench's own verdict."""
    summary = summarise(scores).set_index(["variant", "quantity"])
    out = []
    for (variant, seed, name), g in scores.groupby(["variant", "seed", "quantity"]):
        if name not in ("shape", "mu_rel", "cla_rel") or not np.isfinite(g.se).any():
            continue
        ok = bool(summary.loc[(variant, name), "calibrated"])
        out.append({"variant": variant, "seed": seed, "quantity": name,
                    "verdict": cv.resolution(g.est, g.se, ok)})
    return pd.DataFrame(out)


def main(out, world_name, seeds):
    """Run one world over `seeds`, appending as each race finishes, then summarise what OUT holds."""
    out = Path(out) / world_name
    out.mkdir(parents=True, exist_ok=True)
    world = WORLDS[world_name]
    for seed in seeds:
        if (out / f"scores_{seed}.csv").exists():
            continue
        t0 = time.perf_counter()
        r = race(seed, world)
        made = time.perf_counter() - t0
        scores, info = score(r, world)
        scores.assign(seed=seed).to_csv(out / f"scores_{seed}.csv", index=False)
        pd.DataFrame(info).assign(seed=seed, race_seconds=made).to_csv(out / f"info_{seed}.csv", index=False)
        print(f"{world_name} seed {seed}: race {made:.0f} s, fits {sum(i['seconds'] for i in info):.0f} s",
              flush=True)
    report(out)


def report(folder):
    folder = Path(folder)
    scores = pd.concat([pd.read_csv(p) for p in sorted(folder.glob("scores_*.csv"))], ignore_index=True)
    info = pd.concat([pd.read_csv(p) for p in sorted(folder.glob("info_*.csv"))], ignore_index=True)
    summary = summarise(scores)
    summary.to_csv(folder / "summary.csv", index=False)
    per_race_resolution(scores).to_csv(folder / "resolution.csv", index=False)
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(f"{folder.name}: {scores.seed.nunique()} races")
        print(summary.round(4).to_string(index=False))
        cols = ["rows", "braking_rows", "minima_rows", "corners_fitted", "rms_kph", "minima_mean_resid_kph",
                "braking_mean_resid_kph", "nfev", "seconds"]
        print(info.groupby("variant")[cols].median().round(3).to_string())
        if "free_u_sv_ratio" in info:
            print("with u free, smallest/largest singular value: median",
                  f"{info.free_u_sv_ratio.median():.2e}, next {info.free_u_sv_ratio_next.median():.2e}")
    (folder / "report.json").write_text(json.dumps({"races": int(scores.seed.nunique())}))


if __name__ == "__main__":
    if sys.argv[2] == "report":
        report(sys.argv[1])
    else:
        lo, hi = (int(x) for x in sys.argv[3].split("-"))
        main(sys.argv[1], sys.argv[2], range(lo, hi + 1))
