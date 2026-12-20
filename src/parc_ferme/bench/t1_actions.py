"""Barcelona race T1 action labels, supported speed bins and training-only driver forecasts."""

from types import SimpleNamespace

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from ..models.state import MAX_GAP_S, max_travel_m
from ..session import Session
from ..sim.barcelona import fuel
from ..sim.barcelona_backtest import split_laps
from ..sim.barcelona_sections import section_observations
from ..sim.race_conditions import exposure
from ..telemetry import placed_samples

ACTIONS = ["release_m", "onset_m", "duration_s", "decel_ms2"]
BINS = [f"bin_{i:03d}" for i in range(1, 101)]
PROFILE = [f"phase_{i}" for i in range(10)]


def centres(apex, end):
    """One hundred equal distance bins, starting at the existing T1 braking gate."""
    return np.linspace(apex-150., end, 101)[:-1]+(end-apex+150.)/200.


def sample_actions(points, apex, grid, *, min_lead=60.):
    """Keep switch brackets and gaps. Infer mean deceleration over the first sustained brake pulse."""
    d, t, v, throttle, brake = points.T
    dt, ds = np.diff(t), np.diff(d)
    valid = ((dt > 0.) & (dt <= MAX_GAP_S) & (ds > 0.) & (ds <= max_travel_m(dt))
             & (v[:-1] > 0.) & (v[1:] > 0.))
    result = {}
    # A missing position in the middle must not bridge a speed interpolation.
    inside = (d[:-1, None] <= grid) & (grid < d[1:, None]) & valid[:, None]
    supported = inside.sum(axis=0) == 1
    if supported.any():
        ix = inside[:, supported].argmax(axis=0)
        result.update(zip(np.asarray(BINS)[supported], 3.6*(v[ix]+(grid[supported]-d[ix])*
                                                           (v[ix+1]-v[ix])/ds[ix]), strict=True))
    hits = np.flatnonzero((brake[:-2] == 0) & (brake[1:-1] == 100) & (brake[2:] == 100)
                          & valid[:-1] & valid[1:] & (d[1:-1] > apex-285.) & (d[1:-1] < apex-min_lead))+1
    if not len(hits):
        return result
    i = hits[0]
    result["onset_m"] = .5*(d[i-1]+d[i])-apex
    result["bracket_m"] = ds[i-1]
    lifts = np.flatnonzero((throttle[:i] >= 95.) & (throttle[1:i+1] < 95.) & (throttle[1:i+1] >= 0.)
                           & valid[:i] & (d[:i] >= apex-400.))
    if len(lifts):
        k = lifts[-1]
        if (np.diff(t[k:i+1]) <= MAX_GAP_S).all():
            result["release_m"] = .5*(d[k]+d[k+1])-apex
    off = np.flatnonzero((np.arange(len(brake)) > i) & (brake == 0))
    if not len(off):
        return result
    j = off[0]
    if (not np.isin(brake[i:j], [100]).all() or not valid[j-1] or d[j] > apex+85.
            or not ((dt[i-1:j] > 0.) & (dt[i-1:j] <= MAX_GAP_S)).all()):
        return result
    start, stop = .5*(t[i-1]+t[i]), .5*(t[j-1]+t[j])
    speed = np.interp(np.linspace(start, stop, 11), t, v)
    duration = stop-start
    result.update(duration_s=duration, duration_lo=t[j-1]-t[i], duration_hi=t[j]-t[i-1])
    loss = speed[0]-speed[-1]
    if loss > 0. and np.isfinite(speed).all():
        result.update(decel_ms2=loss/duration)
        result.update(zip(PROFILE, -10.*np.diff(speed)/loss, strict=True))
    return result


def panel(cal, line, folder):
    """Place telemetry on the draw's reference. Timing support is independent of brake label support."""
    session = Session(11307)
    laps = split_laps(session)
    weather = pd.read_csv(folder/"race_conditions.csv")
    prior = weather[[*LAP_KEY, "gap_t14"]].copy()
    prior["lap_number"] += 1
    laps = laps.merge(prior, on=LAP_KEY, how="left", validate="one_to_one")
    apex, second = cal.path.corner_m[:2]
    end = (apex+second)/2.
    grid = centres(apex, end)
    samples = placed_samples(session.car_data, session.location, laps, line, max_location_gap_s=MAX_GAP_S)
    samples["d"] = line.lap_distance(samples.s.to_numpy())
    rows = []
    for key, block in samples[samples.t.between(1., 16.)].groupby(LAP_KEY):
        points = block[["d", "t", "v", "throttle", "brake"]].to_numpy(float)
        rows.append(dict(zip(LAP_KEY, key, strict=True)) | sample_actions(points, apex, grid))
    fields = [*LAP_KEY, *ACTIONS, "bracket_m", "duration_lo", "duration_hi", *BINS, *PROFILE]
    labels = pd.DataFrame(rows).reindex(columns=fields)
    gates = pd.DataFrame(dict(section=["approach", "t1", "rest"], end=[apex-150., end, line.length]))
    obs = section_observations(session, SimpleNamespace(line=line), laps.query("split != 'train'"), gates)
    clocks = obs.pivot(index=LAP_KEY, columns="section", values="observed_s")
    clocks["t1_driven_m"] = obs.loc[obs.section == "t1"].set_index(LAP_KEY).driven_m
    return laps.merge(labels, on=LAP_KEY, how="left", validate="one_to_one").join(clocks, on=LAP_KEY)


def forecasts(rows):
    """Ridge fit per supported target. New drivers use the fitted field and any known team effects."""
    train = rows.split.eq("train")
    gap = rows.gap_t14
    features = pd.DataFrame(dict(kg=rows.lap_number.map(fuel), age=rows.tyre_age,
                                 traffic=exposure(gap).fillna(0.), missing=gap.isna().astype(float)))
    fit = features.loc[train]
    x = (features-fit.mean())/fit.std().replace(0., 1.)
    flags = pd.get_dummies(rows[["compound", "driver", "team"]], dtype=float)
    x = pd.concat([x, flags], axis=1).to_numpy(float)
    pred, median = {}, {}
    for name in ACTIONS:
        keep = train & rows[name].notna()
        y = rows.loc[keep, name].to_numpy()
        if len(y) < 30:
            raise ValueError("too few supported T1 training samples")
        median[name] = np.median(y)
        y = np.clip(y, *np.quantile(y, [.025, .975]))
        a = x[keep]
        offset = a.mean(axis=0)
        a = a-offset
        beta = np.linalg.solve(a.T@a+12.*np.eye(a.shape[1]), a.T@(y-y.mean()))
        pred[name] = np.clip((x-offset)@beta+y.mean(), y.min(), y.max())
    shape = rows.loc[train, PROFILE].median().clip(lower=0.).to_numpy()
    if not np.isfinite(shape).all() or shape.sum() <= 0.:
        raise ValueError("no training brake shape")
    return pd.DataFrame(pred, index=rows.index), pd.Series(median), shape/shape.mean()
