"""Resolve T9 replay errors in 100 bins and backtrack from the exit using specific kinetic energy."""

import numpy as np
import pandas as pd
from scipy.integrate import cumulative_trapezoid

from ..core.track import Registration
from ..laps import LAP_KEY
from ..models.state import MAX_GAP_S
from ..session import Session
from ..sim.barcelona_sections import crossing_times
from ..sim.driver_line import projected_distance
from ..telemetry import moving_fixes
from .barcelona_fp2 import FP2
from .driver_lines import fit_car
from .sensors import FOLDER, midpoint, t9_edges


def prediction(trace, reference, stations):
    """Clock and speed at public timing planes, interpolating kinetic energy over each step."""
    s = projected_distance(reference, trace.x_m.to_numpy(), trace.y_m.to_numpy())
    v = trace.speed_ms.to_numpy()
    t = np.r_[0., trace.dt_s.to_numpy()[:-1].cumsum()]
    arc = cumulative_trapezoid(v, t, initial=0.)
    if stations.min() < s[0] or stations.max() > s[-1]:
        raise ValueError("T9 must be inside a single unwrapped lap")
    i = s.searchsorted(stations, side="right")-1
    speed = np.sqrt(np.interp(stations, s, v*v))
    ratio = (stations-s[i])/(s[i+1]-s[i]) * (v[i]+v[i+1])/(v[i]+speed)
    return t[i]+ratio*(t[i+1]-t[i]), speed, (s, t, v, arc)


def reverse_positions(t, v, at, path, start, end):
    """Test inverse estimates without supplying any interior position to the estimator.

    The first three use an exit anchor. The last two also constrain the entry.
    The energy match searches a single stretch of the backwards distance integral,
    preserving monotonicity and the exit anchor across the whole section.
    """
    station, clock, speed, arc = path
    exit_clock = np.interp(end, station, clock)
    clock_only = np.interp(exit_clock+t-t[-1], clock, station)
    length = cumulative_trapezoid(v, t, initial=0.)
    remaining = length[-1]-length
    entry_arc, exit_arc = np.interp([start, end], station, arc)
    scales = np.linspace(.95, 1.05, 101)
    candidates = exit_arc-scales[:, None]*remaining
    # Use specific kinetic energy (J/kg). Time differences give net power per kg.
    obs = .5*(v**2-v[-1]**2)
    template = .5*np.interp(candidates, arc, speed**2)
    template -= template[:, -1:]
    dt = np.diff(t)
    rate = np.diff(obs)/dt
    difference = template-obs
    energy_loss = np.mean(difference**2, axis=1)/max(np.mean(obs**2), 1.)
    power_loss = np.mean((np.diff(difference)/dt)**2, axis=1)/max(np.mean(rate**2), 1.)
    best = np.argmin(energy_loss+power_loss)
    estimates = {
        "clock": clock_only,
        "integral": np.interp(exit_arc-remaining, arc, station),
        "energy_match": np.interp(candidates[best], arc, station),
        "two_gate_linear": np.interp(t, t[[0, -1]], [start, end]),
        "two_gate_integral": np.interp(exit_arc-remaining*(exit_arc-entry_arc)/length[-1], arc, station),
    }
    return {name: np.interp(at, t, estimate) for name, estimate in estimates.items()}, scales[best]


def drawdown(s, t, v, mass):
    """Largest drop in kinetic energy between a peak and a later trough, on the native samples."""
    energy = .0005*mass*v**2
    j = np.argmax(np.maximum.accumulate(energy)-energy)
    i = np.argmax(energy[:j+1])
    dt = t[j]-t[i]
    return dict(peak_m=s[i], trough_m=s[j], peak_kph=v[i]*3.6, trough_kph=v[j]*3.6,
                loss_kj=energy[i]-energy[j], duration_s=dt, mean_kw=(energy[i]-energy[j])/dt if dt else 0.)


def analyse_lap(lap, loc, cd, trace, ref, mass, edges):
    bound = [lap.date_start-pd.Timedelta(seconds=1), lap.date_start+pd.Timedelta(seconds=lap.lap_time+1)]
    a, b = loc.date.searchsorted(bound)
    tp = (loc.date.iloc[a:b]-lap.date_start).dt.total_seconds().to_numpy()
    pos = np.unwrap(loc.station.to_numpy()[a:b], period=ref.length)
    pos -= ref.length*np.round(np.interp(0., tp, pos)/ref.length)
    a, b = cd.date.searchsorted(bound)
    tc = (cd.date.iloc[a:b]-lap.date_start).dt.total_seconds().to_numpy()
    speed = cd.speed.to_numpy()[a:b]/3.6
    centres = midpoint(edges)
    stations = np.sort(np.r_[edges, centres])
    times = crossing_times(tp, pos, np.r_[0., stations, ref.length], lap.lap_time)[1:-1]
    lo, hi = times[[0, -1]]
    gaps = np.diff(tc)[(tc[:-1] < hi) & (tc[1:] > lo)]
    if not (np.isfinite(times).all() and (np.diff(times) > 0).all() and
            tc[0] <= lo < hi <= tc[-1] and (gaps > 0).all() and (gaps <= MAX_GAP_S).all()):
        raise ValueError("unsupported telemetry interval")
    np.testing.assert_allclose(hi-lo, lap.observed_s, rtol=0, atol=1e-6)
    obs = np.interp(times, tc, speed)
    pred_t, pred, path = prediction(trace, ref, stations)
    raw_t = tc[(tc > lo) & (tc < hi)]
    t = np.r_[lo, raw_t, hi]
    v = np.interp(t, tc, speed)
    where = np.interp(t, tp, pos)
    where[[0, -1]] = edges[[0, -1]]
    n = len(edges)-1
    real_s = where[1:-1]
    if not (np.isfinite(v).all() and (v > 0).all() and (np.diff(where) > 0).all()):
        raise ValueError("invalid speed or non-forward registration")
    raw_clock, raw_pred, _ = prediction(trace, ref, where)
    matched = drawdown(where, raw_clock, raw_pred, mass)
    raw_err = abs(raw_pred[1:-1]-v[1:-1])*3.6
    dt, model_dt = np.diff(times[::2]), np.diff(pred_t[::2])
    loss = -.0005*mass*np.diff(obs[::2]**2)
    model_loss = -.0005*mass*np.diff(pred[::2]**2)
    error = (pred[1::2]-obs[1::2])*3.6
    bins = pd.DataFrame(dict(bin=np.arange(1, n+1), start_m=edges[:-1], end_m=edges[1:],
                             observed_kph=obs[1::2]*3.6, predicted_kph=pred[1::2]*3.6,
                             bias_kph=error, mae_kph=abs(error), dt_ms=1000*(model_dt-dt),
                             observed_loss_kj=loss, predicted_loss_kj=model_loss,
                             loss_mae_kj=abs(loss-model_loss), power_bias_kw=model_loss/model_dt-loss/dt,
                             power_mae_kw=abs(model_loss/model_dt-loss/dt),
                             raw_n=np.histogram(real_s, edges)[0],
                             raw_abs_kph=np.histogram(real_s, edges, weights=raw_err)[0]))
    # Discard both location samples used to interpolate each anchor.
    idx = np.flatnonzero((tp > lo) & (tp < hi))[1:-1]
    if not len(idx):
        raise ValueError("missing interior fixes")
    estimates, scale = reverse_positions(t, v, tp[idx], path, edges[0], edges[-1])
    fixes = pd.DataFrame(dict(time_s=tp[idx], observed_m=pos[idx], **estimates))
    measure = drawdown(where, t, v, mass)
    ps, pt, pv, _ = path
    inside = (ps > edges[0]) & (ps < edges[-1])
    model = drawdown(np.r_[edges[0], ps[inside], edges[-1]], np.r_[pred_t[0], pt[inside], pred_t[-1]],
                     np.r_[pred[0], pv[inside], pred[-1]], mass)
    stats = dict(raw_n=len(raw_t), stretch=scale, observed_s=hi-lo, predicted_s=pred_t[-1]-pred_t[0],
                 brake_on_pct=lap.brake_on_pct,
                 matched_loss_kj=matched["loss_kj"], matched_mean_kw=matched["mean_kw"],
                 **{"obs_"+k: v for k, v in measure.items()}, **{"model_"+k: v for k, v in model.items()})
    stats.update({k+"_mae_m": np.mean(abs(estimate-pos[idx])) for k, estimate in estimates.items()})
    return bins, fixes, stats


def summarise(bins):
    groups = bins.groupby("bin")
    result = groups.mean(numeric_only=True)
    result["laps"] = groups.size()
    result["raw_n"] = groups.raw_n.sum()
    result["raw_mae_kph"] = groups.raw_abs_kph.sum()/result.raw_n
    return result.drop(columns="raw_abs_kph").reset_index()


def run(model, car):
    session = Session(FP2)
    ref, edges = model.reference, t9_edges(model)
    laps = pd.read_csv(FOLDER/"assigned.csv").merge(pd.read_csv(FOLDER/"observations.csv"), on=LAP_KEY,
                                                   validate="one_to_one", how="left")
    laps["date_start"] = pd.to_datetime(laps.date_start, format="mixed")
    out = FOLDER/"t9"
    out.mkdir(exist_ok=True)
    profiles, details, fixes, missing = [], [], [], []
    for number, group in laps.groupby("driver_number"):
        loc = moving_fixes(session.location[session.location.driver_number == number]).sort_values("date")
        cd = session.car_data[session.car_data.driver_number == number].sort_values("date")
        along, _ = Registration.identity().project(ref, loc.x, loc.y, feed=True)
        loc = loc.assign(station=ref.lap_distance(along))
        for lap in group.itertuples():
            keys = dict(driver_number=number, lap_number=lap.lap_number, driver=lap.driver)
            tr = pd.read_parquet(FOLDER/f"{number}-{lap.lap_number}-driver_traffic.parquet")
            try:
                bins, where, stats = analyse_lap(lap, loc, cd, tr, ref, car.mass, edges)
            except ValueError as exc:
                missing.append(dict(**keys, reason=str(exc)))
                continue
            np.testing.assert_allclose(bins.dt_ms.sum(), 1000*(stats["predicted_s"]-stats["observed_s"]), atol=1e-6)
            profiles.append(bins.assign(**keys))
            fixes.append(where.assign(**keys))
            details.append(dict(**keys, **stats))
    pd.DataFrame(missing, columns=[*LAP_KEY, "driver", "reason"]).to_csv(out/"missing.csv", index=False)
    data = pd.concat(profiles, ignore_index=True)
    summary = summarise(data.drop(columns=LAP_KEY))
    summary.to_csv(out/"100-bins.csv", index=False)
    coarse = summary.groupby((summary.bin-1)//10).agg(
        first=("bin", "min"), last=("bin", "max"), start_m=("start_m", "min"), end_m=("end_m", "max"),
        mae_kph=("mae_kph", "mean"), bias_kph=("bias_kph", "mean"), dt_ms=("dt_ms", "sum"),
        power_mae_kw=("power_mae_kw", "mean"), power_bias_kw=("power_bias_kw", "mean"),
        raw_n=("raw_n", "sum"))
    coarse["raw_mae_kph"] = data.groupby((data.bin-1)//10).raw_abs_kph.sum()/coarse.raw_n
    coarse.to_csv(out/"10-regions.csv", index=False)
    data.to_csv(out/"per-lap-bins.csv", index=False)
    pd.concat(fixes, ignore_index=True).to_csv(out/"backwards.csv", index=False)
    detail = pd.DataFrame(details)
    detail.to_csv(out/"per-lap.csv", index=False)
    print(len(detail), "of", len(laps), "laps,", summary.raw_n.sum(), "speed samples")
    print(detail.drop(columns=LAP_KEY).mean(numeric_only=True).round(3).to_string())
    print(summary.nlargest(3, "mae_kph").round(3).to_string(index=False))


if __name__ == "__main__":
    run(*fit_car(0))

