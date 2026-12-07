"""S6 effective tyre grip from corner speeds. Fit on completed laps at the forecast origin."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.linalg import cho_factor, cho_solve
from scipy.optimize import minimize

from ..laps import LAP_KEY
from .pace import TRAFFIC_BANDS_S

TRACK_KNOT = 15  # fixed before the experiment, around Barcelona's main first-stop window


def traffic_bands(gap):
    gap = np.asarray(gap)
    lo, hi = TRAFFIC_BANDS_S
    return np.column_stack((gap < lo, (gap >= lo) & (gap < hi))).astype(float)


def lap_grip(laps, minima, shares, burn_per_mass, *, allow_unresolved_air=False):
    """Use complete lifted-corner panels so changes in which corners were sampled cannot look like wear.

    Project each lap's corner-to-corner pattern onto aero share. Driver/corner offsets absorb stable
    racing-line differences. A change shared by all corners (tyre grip or track evolution) drops out
    of the aero contrast. Return one effective mechanical grip observation per lap. In the
    pooled experiment, a missing air estimate leaves speed grip unadjusted for local traffic.
    """
    speeds = minima.pivot(index=LAP_KEY, columns="corner", values="v").reindex(columns=shares.index)
    gaps = minima.pivot(index=LAP_KEY, columns="corner", values="corner_gap").reindex_like(speeds)
    speeds = speeds.where(speeds > 0).where(gaps.notna()).dropna()
    if speeds.empty:
        raise ValueError("no laps with supported speed and gap readings at every lifted corner")
    gaps = gaps.loc[speeds.index].to_numpy()
    table = laps.set_index(LAP_KEY).loc[speeds.index].reset_index()
    w = shares.to_numpy()
    narrow = len(w) < 2 or np.ptp(w) < 0.05
    if narrow and not allow_unresolved_air:
        raise ValueError("insufficient slow/fast corner spread to estimate dirty air")
    y = 2 * (1 - w) * np.log(speeds.to_numpy() / speeds.median().to_numpy())
    y -= np.outer(table.lap_number * burn_per_mass, w)
    bands = traffic_bands(gaps.ravel()).reshape(*gaps.shape, 2)
    aero = bands * w[None, :, None]
    # Demean within driver/corner and then within lap. Both operations are exact for a complete panel.
    joint = np.concatenate((aero, y[:, :, None]), axis=2)
    for rows in table.groupby("driver").indices.values():
        joint[rows] -= joint[rows].mean(axis=0)
    joint -= joint.mean(axis=1, keepdims=True)
    x, target = joint[:, :, :2].reshape(-1, 2), joint[:, :, 2].ravel()
    unresolved = narrow or np.linalg.matrix_rank(x) < 2
    if unresolved and not allow_unresolved_air:
        raise ValueError("traffic bands are not distinguishable in the completed laps")
    dirty = None if unresolved else np.linalg.lstsq(x, target, rcond=None)[0]
    if dirty is not None:
        y -= aero @ dirty
    table["grip"] = y.mean(axis=1)
    table["gap_ahead"] = gaps.min(axis=1)
    table[["air_under", "air_near"]] = np.average(bands, weights=w, axis=1)
    for i, corner in enumerate(shares.index):
        table[f"gap_c{corner}"] = gaps[:, i]
    return table, dirty


@dataclass
class Wear:
    drivers: list
    compounds: list
    sets: list
    stints: list
    beta: np.ndarray
    random: np.ndarray
    sd: np.ndarray
    piecewise: bool

    def predict(self, laps, *, known_stints=False):
        fixed = fixed_design(laps, self.drivers, self.compounds, self.piecewise) @ self.beta
        age = laps.tyre_age.to_numpy(float)
        keys = list(zip(laps.driver, laps.compound, strict=True))
        car_slopes = dict(zip(self.sets, self.random[:len(self.sets)], strict=True))
        pred = fixed + age * np.array([car_slopes.get(k, 0.) for k in keys])
        if known_stints:
            offsets, slopes = np.split(self.random[len(self.sets):], 2)
            keys = list(zip(laps.driver, laps.stint_number, strict=True))
            intercept = dict(zip(self.stints, offsets, strict=True))
            slope = dict(zip(self.stints, slopes, strict=True))
            pred += [intercept.get(k, 0.) + a*slope.get(k, 0.) for k, a in zip(keys, age, strict=True)]
        return pred

    def wear_rates(self):
        start = len(self.drivers) + len(self.compounds) - 1
        return dict(zip(self.compounds, -self.beta[start:start + len(self.compounds)], strict=True))


def fixed_design(laps, drivers, compounds, piecewise):
    car = (laps.driver.to_numpy()[:, None] == np.asarray(drivers))
    compound = (laps.compound.to_numpy()[:, None] == np.asarray(compounds))
    if not car.any(axis=1).all() or not compound.any(axis=1).all():
        raise ValueError("driver or compound has no pre-stop training laps")
    cols = [car, compound[:, 1:], compound * laps.tyre_age.to_numpy()[:, None], laps.lap_number]
    if piecewise:
        cols.append(np.maximum(laps.lap_number - TRACK_KNOT, 0))
    return np.column_stack(cols)


def fit_wear(laps: pd.DataFrame, piecewise=True) -> Wear:
    """Profile REML for independent car/compound slopes, stint offsets and stint slopes.

    The fitted variance components determine the pooling. Solving the mixed-model equations also
    gives the conditional slope of each previously seen car/compound. An unseen stint has mean
    random effect zero, including when the same car ran that compound before.
    """
    drivers, compounds = sorted(laps.driver.unique()), sorted(laps.compound.unique())
    x = fixed_design(laps, drivers, compounds, piecewise)
    y = laps.grip.to_numpy()
    sets = pd.MultiIndex.from_frame(laps[["driver", "compound"]])
    stints = pd.MultiIndex.from_frame(laps[["driver", "stint_number"]])
    set_id, sets = sets.factorize(sort=True)
    stint_id, stints = stints.factorize(sort=True)
    age = laps.tyre_age.to_numpy(float)[:, None]
    membership = np.eye(len(stints))[stint_id]
    design = np.column_stack((x, np.eye(len(sets))[set_id] * age, membership, membership * age))
    p = x.shape[1]
    dof = len(y) - p
    if dof <= 0 or np.linalg.matrix_rank(x) != p:
        raise ValueError("pre-stop laps do not separate tyre age, compound, driver and track evolution")
    gram, rhs = design.T @ design, design.T @ y
    sizes = np.array([len(sets), len(stints), len(stints)])

    def solve(log_ratio, final=False):
        # Random-effect variances relative to lap noise. The fixed effects have zero penalty.
        precision = np.r_[np.zeros(p), np.repeat(np.exp(-log_ratio), sizes)]
        normal = gram.copy()
        normal.flat[::len(normal) + 1] += precision
        factor = cho_factor(normal)
        coef = cho_solve(factor, rhs)
        var = max(float(y @ y - rhs @ coef) / dof, 1e-15)
        if final:
            return Wear(drivers, compounds, list(sets), list(stints), coef[:p], coef[p:],
                        np.sqrt(var * np.r_[1., np.exp(log_ratio)]), piecewise)
        return dof*np.log(var) + 2*np.log(np.diag(factor[0])).sum() + sizes @ log_ratio

    opt = minimize(solve, [-5., -1., -5.], method="L-BFGS-B", bounds=[(-18., 8.)] * 3)
    if not opt.success:
        raise ValueError(f"stint wear fit did not converge: {opt.message}")
    return solve(opt.x, final=True)
