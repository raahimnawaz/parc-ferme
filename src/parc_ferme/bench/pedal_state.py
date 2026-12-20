"""State-dependent pedal transitions fitted only on labelled training laps."""

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit

from ..core.car import G
from ..laps import LAP_KEY
from ..models.state import MAX_GAP_S, max_travel_m


def switches(points, apex):
    """First sustained brake application, subsequent off edge and first return above 10% throttle."""
    d, t, v, gas, brake = points.T
    ds, dt = np.diff(d), np.diff(t)
    ok = (ds > 0.) & (dt > 0.) & (dt <= MAX_GAP_S) & (ds <= max_travel_m(dt)) & (v[:-1] > 0.) & (v[1:] > 0.)
    hits = np.flatnonzero((brake[:-2] == 0) & (brake[1:-1] == 100) & (brake[2:] == 100)
                          & ok[:-1] & ok[1:] & (d[1:-1] > apex-285.) & (d[1:-1] < apex-15.))+1
    labels = {}
    if not len(hits):
        return labels
    start = hits[0]
    off = np.flatnonzero((np.arange(len(d)) > start) & (brake == 0.))
    if not len(off):
        return labels
    j = off[0]
    if not ok[j-1] or not (brake[start:j] == 100.).all() or d[j] > apex+85. or not (dt[start-1:j] <= MAX_GAP_S).all():
        return labels
    labels.update(off=.5*(d[j-1]+d[j])-apex, off_width=ds[j-1])
    rising = np.flatnonzero((np.arange(len(ds)) >= start) & (gas[:-1] >= 0.) & (gas[:-1] < 10.)
                            & (gas[1:] >= 10.))
    if len(rising):
        k = rising[0]
        if ok[k] and d[k+1] < apex+125. and (dt[start:k+1] <= MAX_GAP_S).all() and (gas[start:k+1] >= 0.).all():
            labels.update(gas=.5*(d[k]+d[k+1])-apex, gas_width=ds[k])
    return labels


def features(x, speed, k, preview, mass, aero, mu):
    """Identical physical features for measured training samples and MPCC's trial states.

    Distance is signed from the apex, mass in tonnes and aero in kN per (m/s)^2.
    """
    grip = mu*(G+aero*speed**2/mass)
    length = speed**2/grip
    return [1.+0.*speed, x/speed, (length-50.)/25., k*length, preview*length,
            (mu-1.8)*10+0.*speed, (mass-.80)*20+0.*speed]


def fit(features_by_lap, labels, weights):
    """L2-regularised Bernoulli fit, also allowing fractional throttle as a response."""
    x, y, w = np.asarray(features_by_lap), np.asarray(labels), np.asarray(weights)
    valid = np.isfinite(x).all(axis=1) & np.isfinite(y) & (w > 0.)
    x, y, w = x[valid], y[valid], w[valid]
    if len(y) < 100 or not y.min() < .5 < y.max():
        raise ValueError("insufficient training transitions")

    def loss(beta):
        eta = x@beta
        penalty = beta.copy()
        penalty[0] = 0.
        return (w@(np.logaddexp(0., eta)-y*eta)+.5*penalty@penalty,
                x.T@(w*(expit(eta)-y))+penalty)

    result = minimize(loss, np.zeros(x.shape[1]), method="L-BFGS-B", jac=True)
    if not result.success:
        raise ValueError(result.message)
    return result.x


def train(rows, samples, apex, grid, road, calibration):
    """Freeze three curves for brake-off, throttle-on and post-pickup throttle fraction."""
    training = rows.loc[rows.split == "train"].set_index(LAP_KEY)
    targets, inputs, weights = [], [], []
    for key, block in samples.groupby(LAP_KEY):
        if key not in training.index:
            continue
        row = training.loc[key]
        x = block.d.to_numpy()-apex
        speed = block.v.to_numpy()
        gas = block.throttle.to_numpy()
        valid = (x >= -85.) & (x <= 80.) & (speed > 0.) & (gas >= 0.) & (gas <= 100.)
        if not valid.any():
            continue
        x, speed, gas = x[valid], speed[valid], gas[valid]
        k, preview = (np.interp(x+apex+delta, grid, road) for delta in (0., 25.))
        mass, aero, mu = calibration[key]
        inputs.append(np.column_stack(features(x, speed, k, preview, mass, aero, mu)))
        released = (x > row.off).astype(float) if np.isfinite(row.off) else np.full_like(x, np.nan)
        open_gas = (x > row.gas).astype(float) if np.isfinite(row.gas) else np.full_like(x, np.nan)
        targets.append(np.column_stack([released, open_gas, np.where(open_gas == 1., gas/100., np.nan)]))
        weights.append(np.full_like(speed, 10./len(x)))
    x, y, w = np.vstack(inputs), np.vstack(targets), np.concatenate(weights)
    return np.stack([fit(x, target, w) for target in y.T])


def transitions(opt, ca, speed, k, mass, lift, mu, full, net, target, weight, timing_only=False):
    """Evaluate both probabilities inside every optimisation iteration using the candidate car state."""
    n = speed.size2()
    theta, stations = opt.parameter(3, 7), opt.parameter(3, n)
    release, throttle = opt.parameter(), opt.parameter()
    x, preview, tail = ca.vertsplit(stations)
    vector = ca.vertcat(*features(x, speed, ca.fabs(k), preview, mass, lift, mu))
    probs = .5+.5*ca.tanh(.5*ca.mtimes(theta, vector))
    off, gas, level = ca.vertsplit(probs)
    # The learned off transition supersedes the nominal pulse end. The entry and attack stay unchanged.
    desire = target+release*((1.-off)*tail-target)
    strength = weight+release*(1.-off-weight)
    # Isolate transition timing from the assumption that pedal fraction equals wheel-power fraction.
    if timing_only:
        acceleration = ((1.-gas)*ca.fmax(net, 0.)**2+gas*ca.fmin(net, 0.)**2)/36.
    else:
        acceleration = gas*((net-level*full)/6)**2
    cost = strength*((net-desire)/6)**2+throttle*acceleration

    def bind(values):
        model, geometry, active = values
        opt.set_value(theta, model)
        opt.set_value(stations, geometry)
        opt.set_value(release, float(active & 1))
        opt.set_value(throttle, float(bool(active & 2)))

    return cost, bind, probs


def event_position(stations, probability):
    """Return the first upward probability crossing, keeping unsupported transitions missing."""
    hits = np.flatnonzero((probability[:-1] < .5) & (probability[1:] >= .5))
    if not len(hits):
        return np.nan
    j = hits[0]
    return np.interp(.5, probability[j:j+2], stations[j:j+2])
