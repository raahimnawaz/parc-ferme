"""S3 grip and downforce, team against team, from corner minimum speeds.

At the slowest point of a grip-limited corner, m v^2 kappa = mu (m g + q ClA v^2) with q = rho / 2. The feed has no
position across the track, so the radius each car drives is unknown, but every car drives nearly the same one. Taking
a team's corner speed relative to the field cancels it:

    (1 - w) * 2 ln(v_team / v_field) = dmu/mu + w * dClA/ClA,   w = q ClA v^2 / (m g + q ClA v^2)

where w is the share of the corner's grip that comes from downforce. Regressing that left side on w across slow and
fast corners gives each team's mechanical grip (the intercept) and downforce (the slope) relative to the field. The
field's absolute mu and ClA only set the weights w, so their uncertainty barely moves the team differences.

Straight-line speed is not used: in 2026 how fast a car accelerates depends on how much electrical energy it
deploys there, which the feed doesn't show, so drag needs the energy model (S4).
"""

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from ..core.car import Car, G, race_car
from ..core.track import Track
from ..sim.lapsim import simulate

WINDOW = 0.012
FLAT_OUT_THROTTLE = 95.0
FUEL_AVG_KG = 35.0  # assumed: about half a race fuel load, the average over a race; S5 replaces it
OUTLIER_MADS = 4.0
DIRTY_AIR_GAP_S = 1.0
# The estimator's own error with every confounder switched off: linearising the corner equation and taking minima
# from ~4 Hz samples. The identifiability bench measures it on clean synthetic laps (rms over 12 races, points);
# leave-one-corner-out can't see it, because it doesn't vary from corner to corner. Added in quadrature.
MODEL_ERROR_PCT = {"mech": 0.20, "downforce": 0.65, "slow_corner": 0.15, "fast_corner": 0.20}
# Where the field-car fit looks first: wide enough for any fit seen so far, log-spaced.
GRID_MU = np.exp(np.linspace(np.log(1.0), np.log(3.5), 11))
GRID_CLA = np.exp(np.linspace(np.log(0.25), np.log(12.0), 11))


def lap_window(f: np.ndarray, centre: float, half_width: float = WINDOW) -> np.ndarray:
    return np.abs(((np.asarray(f) - centre + 0.5) % 1.0) - 0.5) < half_width


def corner_minima(samples: pd.DataFrame, corner_fraction: dict[int, float]) -> pd.DataFrame:
    """Lowest speed [m/s] of every lap through every corner, and the lowest throttle [%] around it: one row per
    driver, lap and corner. A lap with a `lost` sample in a corner's window has no row there: its slowest point may be
    one the feed never showed."""
    keys = [c for c in ("driver_number", "lap_number", "driver", "team", "compound", "tyre_age") if c in samples]
    if "lost" not in samples:
        samples = samples.assign(lost=False)
    out = []
    for n, fc in corner_fraction.items():
        g = samples[lap_window(samples.f.to_numpy(), fc)].groupby(keys, dropna=False)
        m = g.agg(v=("v", "min"), throttle=("throttle", "min"), lost=("lost", "any"))
        out.append(m[~m.lost].drop(columns="lost").reset_index().assign(corner=n))
    return pd.concat(out, ignore_index=True)


def apex_offsets(samples: pd.DataFrame, corner_fraction: dict[int, float], length: float) -> dict[int, float]:
    """Distance [m] from each corner marker to the slowest point of the field's median speed, searched in 10 m bins
    over two window widths either side. A corner whose slowest point sits on the search edge has no apex of its
    own (it lies on another corner's approach or exit) and is left out, and so is a corner whose slowest point is
    a nearer corner's apex. `lost` samples don't count."""
    if "lost" in samples:
        samples = samples[~samples.lost]
    f, v = samples.f.to_numpy(), samples.v.to_numpy()
    out = {}
    for n, fc in corner_fraction.items():
        rel = ((f - fc + 0.5) % 1.0 - 0.5) * length
        near = np.abs(rel) < 2 * WINDOW * length
        profile = pd.Series(v[near]).groupby(np.round(rel[near] / 10.0)).median()
        i = int(np.argmin(profile.to_numpy()))
        if 0 < i < len(profile) - 1:
            out[n] = 10.0 * float(profile.index[i])
    kept: dict[int, float] = {}
    for n, offset in sorted(out.items(), key=lambda item: abs(item[1])):
        at = corner_fraction[n] + offset / length
        if all(abs((at - p + 0.5) % 1.0 - 0.5) >= WINDOW for p in kept.values()):
            kept[n] = at
    return {n: out[n] for n in sorted(kept)}


def grip_limited(minima: pd.DataFrame) -> pd.DataFrame:
    """Only the corners drivers lift for. Where the median lap stays above FLAT_OUT_THROTTLE, the minimum speed
    is set by power and drag, not grip."""
    lifted = minima.groupby("corner").throttle.median() < FLAT_OUT_THROTTLE
    return minima[minima.corner.map(lifted)]


def aero_share(v, mu: float, cla: float, mass: float, rho: float) -> np.ndarray:
    """Share of cornering grip that comes from downforce at speed v [m/s]."""
    aero = 0.5 * rho * cla * np.asarray(v, float) ** 2
    return aero / (mass * G + aero)


def sim_corner_minima(line: Track, car: Car, zones: np.ndarray, corner_fraction: dict[int, float],
                      *, two_track=None, driven=None) -> pd.Series:
    """The lap sim's lowest speed [m/s] through each corner, on the car's energy-neutral lap, or on one with the
    `driven` options of `simulate` (`CircuitModel.driven`)."""
    lap = simulate(line, car, zones, two_track=two_track, **(driven or {}))
    f = lap.trace.distance.to_numpy() / line.length
    v = lap.trace.v_kph.to_numpy() / 3.6
    return pd.Series({n: float(v[lap_window(f, fc)].min()) for n, fc in corner_fraction.items()})


@dataclass
class FieldFit:
    car: Car
    corners: pd.DataFrame
    se: tuple[float, float]  # standard errors of ln mu and ln ClA

    @property
    def rms_kph(self) -> float:
        return float(np.sqrt(np.mean(self.corners.diff_kph ** 2)))


def fit_car(line: Track, zones: np.ndarray, car: Car, corner_fraction: dict[int, float],
            v_target: pd.Series, *, two_track=None, driven=None) -> FieldFit:
    """mu and ClA that make the lap sim's corner minimum speeds on `line` match `v_target` [m/s] in the
    least-squares sense, each candidate driving its own lap (`sim_corner_minima`). `car` gives every other parameter;
    its mu and ClA aren't used. The misfit runs along a long, flat valley where more mu trades for less ClA, sometimes
    with more than one basin, so a local search stops at a point that depends on where it began (on Barcelona's
    fixed line, up to 4e-4 apart from six starts, or in the other basin). So the fit scans a fixed grid of cars and
    refines the best one, and its answer depends only on the line and the targets. The line's radii can't be checked
    against the feed, so the per-corner misfit is returned with the car."""
    corners = {n: corner_fraction[n] for n in v_target.index}

    def misfit(p):
        c = replace(car, mu=float(np.exp(p[0])), cla_corner=float(np.exp(p[1])))
        v = sim_corner_minima(line, c, zones, corners, two_track=two_track, driven=driven)
        return float(np.sum((v - v_target) ** 2))

    start = min(((m, c) for m in np.log(GRID_MU) for c in np.log(GRID_CLA)), key=misfit)
    res = minimize(misfit, start, method="Nelder-Mead", options={"xatol": 1e-8, "fatol": np.inf, "maxiter": 2000})
    fitted = replace(car, mu=float(np.exp(res.x[0])), cla_corner=float(np.exp(res.x[1])))
    return corner_fit(line, zones, fitted, corners, v_target, two_track=two_track, driven=driven)


def corner_fit(line: Track, zones: np.ndarray, car: Car, corner_fraction: dict[int, float],
               v_target: pd.Series, step: float = 0.01, *, two_track=None, driven=None) -> FieldFit:
    """`car` with its per-corner misfit on `line` against `v_target` [m/s], and standard errors of its ln mu and
    ln ClA that treat each corner's miss as an independent error of the size observed (n - 2 degrees of freedom),
    through the misfit's slopes (central differences of `step`)."""
    corners = {n: corner_fraction[n] for n in v_target.index}

    def speeds(c):
        v = sim_corner_minima(line, c, zones, corners, two_track=two_track, driven=driven)
        return v.reindex(v_target.index).to_numpy()

    v_sim = speeds(car)
    table = pd.DataFrame({"corner": v_target.index, "real_kph": 3.6 * v_target.to_numpy(), "sim_kph": 3.6 * v_sim})
    table["diff_kph"] = table.sim_kph - table.real_kph
    se = (np.nan, np.nan)
    if len(v_sim) > 2:
        slopes = np.column_stack([(speeds(replace(car, **{f: getattr(car, f) * np.exp(step)}))
                                   - speeds(replace(car, **{f: getattr(car, f) * np.exp(-step)}))) / (2 * step)
                                  for f in ("mu", "cla_corner")])
        r = v_sim - v_target.to_numpy()
        cov = float(r @ r) / (len(r) - 2) * np.linalg.inv(slopes.T @ slopes)
        se = (float(np.sqrt(cov[0, 0])), float(np.sqrt(cov[1, 1])))
    return FieldFit(car, table, se)


def fit_field_car(fixed, search, start: Car, v_target: pd.Series, windows=None) -> tuple[object, FieldFit]:
    """The field car and the circuit model whose line it drives. The line depends on the car and the car fit on the
    line, and alternating the two does not settle: on the Barcelona race's laps seven rounds moved ClA between 2.46
    and 3.63 m², and each refitted car missed by 8.3 to 11.6 km/h on its own searched line. So fit on `fixed`, a
    line no car shapes, search for that car, fit again on the searched line, and search once more, so the returned
    line is the one searched for the returned car; the misfit is reported on that line. `windows(model)` gives the
    lap fraction of each corner's window on the model's line (default: its `corner_fraction`). `start` gives every
    parameter but mu and ClA, which the fits find on their own, so the result doesn't depend on a starting guess.
    Every fit drives a model's line the way it was searched (`driven`).
    """
    windows = windows or (lambda m: m.corner_fraction)
    car = fit_car(fixed.line, fixed.zones, start, windows(fixed), v_target, driven=fixed.driven(start)).car
    model = search(car)
    car = fit_car(model.line, model.zones, car, windows(model), v_target, driven=model.driven(car)).car
    model = search(car)
    return model, corner_fit(model.line, model.zones, car, windows(model), v_target, driven=model.driven(car))


def known_car(shape, searched, car: Car, v_target: pd.Series, windows) -> tuple[object, FieldFit]:
    """The same as `fit_field_car` for a `car` and a line `searched` for it that are known from other laps: neither is
    fitted here, and the misfit says how far they are from these laps."""
    from ..sim.model import borrowed

    model = borrowed(shape, searched)
    return model, corner_fit(model.line, model.zones, car, windows(model), v_target, driven=model.driven(car))


def _design(minima: pd.DataFrame, w: pd.Series) -> tuple[np.ndarray, np.ndarray, list[str], np.ndarray]:
    ref = minima.groupby("corner").v.median()
    wc = minima.corner.map(w).to_numpy()
    y = (1 - wc) * 2 * np.log(minima.v.to_numpy() / minima.corner.map(ref).to_numpy())
    teams = sorted(minima.team.unique())
    ti = minima.team.map({t: i for i, t in enumerate(teams)}).to_numpy()
    k = len(teams)
    cols = [np.eye(k)[ti], np.eye(k)[ti] * wc[:, None]]
    if "compound" in minima and minima.compound.nunique() > 1:
        comps = sorted(minima.compound.unique())[1:]
        cols.append(np.column_stack([minima.compound.to_numpy() == c for c in comps]).astype(float))
    if "behind" in minima and minima.behind.nunique() > 1:
        cols.append((minima.behind.to_numpy(float) * wc)[:, None])  # downforce lost in dirty air, shared
    for col in ("lap_number", "tyre_age"):
        if col in minima and minima[col].nunique() > 1:
            x = minima[col].to_numpy(float)
            cols.append((x - x.mean())[:, None])
    return np.hstack(cols), y, teams, ti


def _fit(x: np.ndarray, y: np.ndarray, k: int) -> np.ndarray:
    """Least squares, refit once without rows more than OUTLIER_MADS robust deviations out (a lap with a lock-up
    or a track-limits run). Team effects are returned relative to the mean team."""
    coef, *_ = np.linalg.lstsq(x, y, rcond=None)
    r = y - x @ coef
    keep = np.abs(r - np.median(r)) <= OUTLIER_MADS * 1.4826 * np.median(np.abs(r - np.median(r)))
    if not keep.any():
        raise ValueError("no corner speeds left to compare the teams on")
    coef, *_ = np.linalg.lstsq(x[keep], y[keep], rcond=None)
    a, b = coef[:k], coef[k:2 * k]
    return np.c_[a - a.mean(), b - b.mean()]


def relative_grip(minima: pd.DataFrame, w: pd.Series) -> pd.DataFrame:
    """Per team, mechanical grip and downforce relative to the mean team [%]. Compound, tyre age and lap number
    (fuel burn, track evolution) enter as shared terms, and so does dirty air where `minima` has a `behind` column
    (the lap was within DIRTY_AIR_GAP_S of the car ahead): it takes downforce, so its effect scales with w. Without
    it, teams that spend more laps in traffic read as having less downforce (identifiability bench). Also reports
    the grip the two imply at the field's slowest and fastest corner, which sit inside the data range.

    Standard errors are leave-one-corner-out jackknife, plus MODEL_ERROR_PCT in quadrature. A bootstrap over laps
    would only see lap-to-lap noise; the jackknife also sees how much a team's result rests on one corner, where its
    drivers may take a different line. Readings of 0 km/h, of a stopped car or a fault in the feed, are left out."""
    minima = minima[minima.v > 0]
    x, y, teams, _ = _design(minima, w)
    k = len(teams)
    est = _fit(x, y, k)
    corners = sorted(minima.corner.unique())
    jack = []
    for c in corners:
        keep = (minima.corner != c).to_numpy()
        jack.append(_fit(*_design(minima[keep], w)[:2], k))
    jack = np.array(jack)
    n = len(corners)

    def se(values):
        return np.sqrt((n - 1) / n * np.sum((values - values.mean(0)) ** 2, axis=0))

    w_lo, w_hi = float(w.reindex(corners).min()), float(w.reindex(corners).max())
    out = pd.DataFrame({"team": teams, "mech_pct": 100 * est[:, 0],
                        "mech_se": np.hypot(100 * se(jack[:, :, 0]), MODEL_ERROR_PCT["mech"]),
                        "downforce_pct": 100 * est[:, 1],
                        "downforce_se": np.hypot(100 * se(jack[:, :, 1]), MODEL_ERROR_PCT["downforce"])})
    for name, wv in (("slow_corner", w_lo), ("fast_corner", w_hi)):
        out[f"{name}_pct"] = 100 * (est[:, 0] + wv * est[:, 1])
        out[f"{name}_se"] = np.hypot(100 * se(jack[:, :, 0] + wv * jack[:, :, 1]), MODEL_ERROR_PCT[name])
    laps = minima.groupby(["driver_number", "lap_number"]).ngroups
    out.attrs |= {"w_slow": w_lo, "w_fast": w_hi, "laps": int(laps), "corners": n}
    return out.sort_values("fast_corner_pct", ascending=False).reset_index(drop=True)


def team_grip(minima: pd.DataFrame, v_ref: pd.Series, field: FieldFit, rho: float) -> tuple[pd.Series, pd.DataFrame]:
    """Each corner's downforce share at the field car and `relative_grip` at those shares, with the field car's ClA
    uncertainty carried into every team's standard errors: half the change across one standard error either way,
    added in quadrature. The shares depend on ClA, which a corner misfit leaves loose (the identifiability bench's
    line-error world checks this). At some circuits the corners can't tell it at all, so it is carried no further than
    the cars the fit looks at (GRID_CLA). The term is also kept as `*_field_se`: two fits at the same shares carry the
    same error, so a comparison between them leaves it out."""
    def at(off=0.0):  # in ln ClA
        with np.errstate(over="ignore"):
            cla = np.clip(field.car.cla_corner * np.exp(off), GRID_CLA[0], GRID_CLA[-1])
        w = pd.Series(aero_share(v_ref, field.car.mu, cla, field.car.mass, rho), index=v_ref.index)
        return w, relative_grip(minima, w)

    w, rel = at()
    d = {q: np.zeros(len(rel)) for q in ("mech", "downforce", "slow_corner", "fast_corner")}
    if np.isfinite(field.se[1]):
        hi, lo = (at(sign * field.se[1])[1].set_index("team").reindex(rel.team) for sign in (1, -1))
        d = {q: 0.5 * (hi[f"{q}_pct"] - lo[f"{q}_pct"]).to_numpy() for q in ("mech", "downforce")}
        d |= {f"{k}_corner": d["mech"] + rel.attrs[f"w_{k}"] * d["downforce"] for k in ("slow", "fast")}
        d = {q: np.abs(dq) for q, dq in d.items()}
    for q, dq in d.items():
        rel[f"{q}_se"] = np.hypot(rel[f"{q}_se"].to_numpy(), dq)
        rel[f"{q}_field_se"] = dq
    return w, rel


def path_lengths(samples: pd.DataFrame, anchors_s: np.ndarray, lap_length: float) -> np.ndarray:
    """Median distance actually driven between consecutive anchor points on the reference line [m]: speed
    integrated between the times a car passes each anchor. Anchors belong on straights, where the feed's
    progress along the reference is exact."""
    out = []
    for _, g in samples.groupby(["driver_number", "lap_number"], sort=False):
        g = g.sort_values("t")
        t, v = g.t.to_numpy(), g.v.to_numpy()
        su = np.unwrap(g.s.to_numpy() * 2 * np.pi / lap_length) * lap_length / (2 * np.pi)
        if np.any(np.diff(su) < -5):
            continue
        d = np.r_[0.0, np.cumsum(0.5 * (v[1:] + v[:-1]) * np.diff(t))]
        ta = np.interp(anchors_s, su, t, left=np.nan, right=np.nan)
        out.append(np.diff(np.interp(ta, t, d)))
    return np.nanmedian(np.array(out), axis=0)


def straight_anchors(ref: Track, min_gap_m: float = 250.0, max_kappa: float = 1 / 1500) -> np.ndarray:
    """Indices of reference points on straights, at least `min_gap_m` apart, to measure driven distance between."""
    from ..core.track import periodic_smooth

    k = periodic_smooth(np.abs(ref.kappa), max(5, int(round(50 / ref.ds)) | 1))
    out: list[int] = []
    for i in np.flatnonzero(k < max_kappa):
        if not out or ref.s[i] - ref.s[out[-1]] >= min_gap_m:
            out.append(int(i))
    return np.asarray(out)


def line_lengths(line: Track, ref: Track, anchors: np.ndarray) -> np.ndarray:
    """Length of `line` between consecutive anchor points of `ref`."""
    from ..core.track import Registration

    s, _ = Registration.identity().project(line, ref.x[anchors], ref.y[anchors])
    return np.diff(line.lap_distance(s)) % line.length


def with_dirty_air(minima: pd.DataFrame, laps: pd.DataFrame) -> pd.DataFrame:
    """`minima` with a `behind` column: the lap was within DIRTY_AIR_GAP_S of the car ahead at some point."""
    gap = laps.set_index(["driver_number", "lap_number"]).gap_ahead
    keys = pd.MultiIndex.from_arrays([minima.driver_number, minima.lap_number])
    return minima.assign(behind=(gap.reindex(keys).to_numpy() < DIRTY_AIR_GAP_S))


@dataclass
class CornerSpeeds:
    """The field's lowest speeds through a circuit's corners, in windows on the field's own apexes."""
    samples: pd.DataFrame
    every: pd.DataFrame    # `corner_minima` at every corner
    limited: pd.DataFrame  # and at the corners a car's grip sets: drivers lift for them, and they have an apex
    apex: dict[int, float]  # distance [m] from each of those corners' markers to its apex

    @property
    def target(self) -> pd.Series:
        """The field's median lowest speed [m/s] at each grip-limited corner."""
        return self.limited.groupby("corner").v.median()

    def on(self, model) -> dict[int, float]:
        """Lap fraction of each apex on the line of a `circuit_model`."""
        return {n: ((model.line.lap_distance(model.corner_s[n]) + offset) / model.line.length) % 1.0
                for n, offset in self.apex.items()}


def corner_speeds(s, laps: pd.DataFrame, shape) -> CornerSpeeds:
    """The field's lowest corner speeds on the green ones of `laps`, along the reference of `shape` (`circuit_model`).
    Windows sit on the field's apex, real and simulated alike. Corners without one aren't grip-limited here."""
    from ..telemetry import placed_samples

    samples = placed_samples(s.car_data, s.location, laps[laps.green], shape.reference)
    length = shape.reference.length
    apex = apex_offsets(samples, shape.corner_fraction, length)
    every = corner_minima(samples, {n: (fc + apex.get(n, 0.0) / length) % 1.0
                                    for n, fc in shape.corner_fraction.items()})
    limited = grip_limited(every)
    limited = limited[limited.corner.isin(apex)]
    return CornerSpeeds(samples, every, limited, {n: apex[n] for n in sorted(limited.corner.unique())})


@dataclass
class GripAnalysis:
    rho: float
    field: FieldFit
    relative: pd.DataFrame
    w: pd.Series
    minima: pd.DataFrame
    flat_out: list
    sections: pd.DataFrame
    model: object
    clean_air: pd.DataFrame | None
    corner_kph: pd.Series
    line_windows: dict[int, float]
    reference_windows: dict[int, float]


def analyse(s, laps: pd.DataFrame, clean_gap_s: float = 1.5, seed: int | None = None,
            method: str = "pattern", surveyed=(), driving=None, known=None) -> GripAnalysis:
    """S3 for an ingested session. `laps` is the lap table (warmup.laps); with a gap_ahead column, the team
    comparison is repeated on laps with no car within `clean_gap_s` ahead, as a check on dirty air. `method` picks
    the line search (`circuit_model`); `seed` draws the pattern search's order (`min_time_line`), and each draw stops
    on another line, which the field car and its misfit move with. `surveyed` names the
    parts of the surveyed road the field car is fitted and searched on, and `driving` the measured way it is driven
    (`circuit_model`); the comparison between teams doesn't use either. `known` is a car and the model whose line was
    searched for it, both from other laps: then nothing but the teams' comparison is fitted here."""
    from ..sim.drivetrain import DRAG
    from ..sim.model import circuit_model

    car = race_car(s, FUEL_AVG_KG, **({} if driving is None else DRAG))
    rho = car.rho
    shape = circuit_model(s, None, laps, surveyed=surveyed, driving=driving)
    speeds = corner_speeds(s, laps, shape)
    minima = with_dirty_air(speeds.limited, laps) if "gap_ahead" in laps else speeds.limited
    v_ref = speeds.target

    def search(c):
        return circuit_model(s, c, laps, guard=speeds.apex, seed=seed, method=method, surveyed=surveyed,
                             driving=driving)

    if known is None:
        model, field = fit_field_car(shape, search, car, v_ref, speeds.on)
    else:
        given, searched = known
        model, field = known_car(shape, searched, replace(given, rho=rho, fuel_kg=FUEL_AVG_KG), v_ref, speeds.on)
    w, rel = team_grip(minima, v_ref, field, rho)

    clean = None
    if "gap_ahead" in laps:
        gap = laps.set_index(["driver_number", "lap_number"]).gap_ahead
        keys = pd.MultiIndex.from_arrays([minima.driver_number, minima.lap_number])
        clean = relative_grip(minima[(gap.reindex(keys).to_numpy() >= clean_gap_s)], w)
        clean.attrs["gap_s"] = clean_gap_s

    anchors = straight_anchors(model.reference)
    sections = pd.DataFrame({"from_m": model.reference.s[anchors][:-1], "to_m": model.reference.s[anchors][1:],
                             "driven_m": path_lengths(speeds.samples, model.reference.s[anchors],
                                                      model.reference.length),
                             "line_m": line_lengths(model.line, model.reference, anchors)})
    sections["line_short_m"] = sections.driven_m - sections.line_m
    flat = sorted(int(c) for c in set(speeds.every.corner) - set(grip_limited(speeds.every).corner))
    corner_kph = 3.6 * speeds.every.groupby("corner").v.median()
    ref_windows = {n: (shape.corner_fraction[n] + offset / shape.reference.length) % 1.0
                   for n, offset in speeds.apex.items()}
    return GripAnalysis(rho, field, rel, w, minima, flat, sections, model, clean, corner_kph,
                        speeds.on(model), ref_windows)
