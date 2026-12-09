"""Continuous Barcelona QSS lap with the searched line confined to the T9 section."""
import argparse
from dataclasses import replace

import numpy as np
import pandas as pd
from scipy.interpolate import BPoly, CubicSpline

from ..core.track import Registration
from ..laps import LAP_KEY
from ..models import grip
from ..paths import REPORTS, ROOT
from ..session import Session
from ..sim.barcelona_backtest import split_laps
from ..sim.barcelona_sections import gate_times, section_gates
from ..sim.ggv import TwoTrack
from ..sim.lapsim import simulate, zone_mask
from .barcelona_fp2 import FP2, RACE, eligible_stints
from .barcelona_t9 import gate_data, stations
from .ggv import refitted_field_car

OUT = REPORTS/str(FP2)/"t9-full-lap"
JOINS = (50., 40., 60.)


def pose(track, s, rate):
    """Position and derivatives for a join matching tangent and signed curvature."""
    xy = CubicSpline(track.s, np.column_stack((track.x, track.y)))
    tangent = xy(s, 1)
    tangent /= np.linalg.norm(tangent)
    normal = np.array([-tangent[1], tangent[0]])
    k = np.interp(s, track.s, track.kappa)
    return [xy(s), tangent*rate, normal*k*rate**2]


def t9_path(ref, searched, entry, exit_m, width, car_width):
    """Use public chainage as a common index, returning actual driven metres per QSS segment."""
    if width <= 0 or 2*width >= exit_m-entry:
        raise ValueError("T9 joins must leave an interior segment of the searched line")
    d, s = stations(ref, searched, entry, exit_m)
    along = CubicSpline(d, s)
    a, b = entry+width, exit_m-width
    first = BPoly.from_derivatives([entry, a], [pose(ref, ref.start_s+entry, 1.),
                                                pose(searched, along(a), along(a, 1))])
    last = BPoly.from_derivatives([b, exit_m], [pose(searched, along(b), along(b, 1)),
                                                pose(ref, ref.start_s+exit_m, 1.)])
    donor_xy = CubicSpline(searched.s, np.column_stack((searched.x, searched.y)))
    station = ref.lap_distance(ref.s)
    path_xy = np.column_stack((ref.x, ref.y))
    kappa = ref.kappa.copy()
    steps = np.full(len(station), ref.ds)
    q, weights = np.polynomial.legendre.leggauss(4)
    min_margin = np.inf
    for lo, hi, curve in [(entry, a, first), (a, b, None), (b, exit_m, last)]:
        inside = (station >= lo) & (station < hi)
        # Include the partial cells at the three pieces' boundaries in the distance integral.
        left = np.maximum(lo, station)
        right = np.minimum(hi, station+ref.ds)
        cells = right > left
        left, right = left[cells], right[cells]
        nodes = station[inside]
        audit = np.linspace(lo, hi, int(np.ceil((hi-lo)/.5))+1)
        if curve is None:
            path_xy[inside] = donor_xy(along(nodes))
            kappa[inside] = np.interp(along(nodes), searched.s, searched.kappa)
            arc = along(right)-along(left)
            audit_xy = donor_xy(along(audit))
        else:
            path_xy[inside] = curve(nodes)
            v, acc = curve(nodes, 1), curve(nodes, 2)
            kappa[inside] = (v[:, 0]*acc[:, 1]-v[:, 1]*acc[:, 0])/np.linalg.norm(v, axis=1)**3
            mid, half = (left+right)/2, (right-left)/2
            speed = np.linalg.norm(curve(mid[:, None]+half[:, None]*q, 1), axis=2)
            arc = half*(speed@weights)
            audit_xy = curve(audit)
        steps[cells] += arc-(right-left)
        at, offset = Registration.identity().project(ref, *audit_xy.T)
        if np.any(np.diff(ref.lap_distance(at)) <= 0):
            raise ValueError("T9 path reversed on the public map")
        room = np.minimum(np.interp(at, ref.s, ref.width_left)-offset,
                          np.interp(at, ref.s, ref.width_right)+offset)
        min_margin = min(min_margin, room.min()-car_width/2)
    if min_margin < 0 or np.any(steps <= 0):
        raise ValueError("T9 path is outside the usable width or has an invalid step")
    return replace(ref, x=path_xy[:, 0], y=path_xy[:, 1], kappa=kappa), steps, min_margin


def run(seed, fitted=None):
    if fitted is None:
        race = Session(RACE)
        fit = grip.analyse(race, split_laps(race).query("split == 'train'"), seed=seed)
        car = refitted_field_car(fit)
    else:
        fit, car = fitted
    ref = fit.model.reference
    session = Session(FP2)
    keys = pd.read_csv(ROOT/"docs/barcelona-paired/fp2-other-laps.csv").query("seed == 0")[[*LAP_KEY, "driver"]]
    laps = eligible_stints(session)[0].merge(keys, on=LAP_KEY, validate="one_to_one")
    corners = {k: (f*ref.length+ref.start_s) % ref.length for k, f in fit.model.corner_fraction.items()}
    model = replace(fit.model, line=ref, corner_s=corners)
    gates = section_gates(model)
    t9 = gates[gates.section.eq("T9")].iloc[0]
    obs = gate_data(session, model, laps, [t9.start, t9.end, ref.length]).query("section == 1")
    laps = laps.merge(obs[[*LAP_KEY, "observed_s"]], on=LAP_KEY, how="left", validate="one_to_one")
    frozen = pd.read_csv(ROOT/"docs/barcelona-paired/fp2-t9-laps.csv")[[*LAP_KEY, "observed_s"]]
    match = laps.merge(frozen, on=LAP_KEY, validate="one_to_one", suffixes=("", "_prior"))
    if len(laps) != len(keys) or len(match) != len(frozen) or not np.allclose(
            match.observed_s, match.observed_s_prior, atol=1e-6, rtol=0):
        raise ValueError("the frozen FP2 comparison could not be reproduced")
    laps["previous_t9_pair"] = pd.MultiIndex.from_frame(laps[LAP_KEY]).isin(pd.MultiIndex.from_frame(frozen[LAP_KEY]))
    zones = zone_mask(ref, corners, car.rules["active_aero"]["zones"][str(session.meta["circuit_key"])])
    output, traces = [], []
    variants = [("public", 0.), *(("T9 only", width) for width in JOINS), ("public join control", 50.)]
    for name, width in variants:
        line, steps, margin = ref, None, np.nan
        if width:
            donor = ref if name == "public join control" else fit.model.line
            line, steps, margin = t9_path(ref, donor, t9.start, t9.end, width, car.rules["dimensions"]["width_m"])
        lap = simulate(line, car, zones, step_m=steps, two_track=TwoTrack())
        times = gate_times(model, lap.trace, gates)
        if not np.isclose(times.sum(), lap.lap_time, rtol=0, atol=1e-7):
            raise ValueError("section clocks do not close the full-lap clock")
        if abs(lap.deploy_mj-lap.harvest_mj) > .01:
            raise ValueError("T9 replay failed lap battery closure")
        span = lap.trace.distance.between(t9.start, t9.end)
        corner = lap.trace[span]
        minimum = corner.loc[corner.v_kph.idxmin()]
        output.append({"seed": seed, "path": name, "join_m": width, "lap_s": lap.lap_time,
                       "t9_s": times[gates.section.eq("T9")][0], "min_at_m": minimum.distance,
                       "min_kph": minimum.v_kph, "length_m": lap.trace.path_step_m.sum(),
                       "min_clearance_m": margin, "deployed_mj": lap.deploy_mj, "harvested_mj": lap.harvest_mj,
                       "deploy_below_kph": lap.deploy_below_kph})
        if name != "public join control" and width in (0., JOINS[0]):
            _, offset = Registration.identity().project(ref, line.x, line.y)
            ix = np.argsort(ref.lap_distance(ref.s))
            traces.append(lap.trace[["distance", "v_kph", "t_step"]].assign(seed=seed, join_m=width,
                                                                           offset_m=offset[ix]))
    OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(output).to_csv(OUT/f"models-{seed}.csv", index=False)
    pd.concat(traces).to_csv(OUT/f"traces-{seed}.csv", index=False)
    if seed == 0:
        laps[[*LAP_KEY, "driver", "stint_number", "previous_t9_pair", "lap_time", "observed_s"]].to_csv(
            OUT/"observed.csv", index=False)


def score():
    models = pd.concat([pd.read_csv(OUT/f"models-{k}.csv") for k in range(3)], ignore_index=True)
    observed = pd.read_csv(OUT/"observed.csv")
    result = []
    for cohort, data in [("prior T9 sample", observed[observed.previous_t9_pair]),
                         ("both clocks", observed.dropna(subset=["observed_s"])), ("lap clock", observed)]:
        pairs = models.merge(data, how="cross")
        pairs["lap_ae"] = (pairs.lap_s-pairs.lap_time).abs()
        pairs["t9_ae"] = (pairs.t9_s-pairs.observed_s).abs()
        baseline = pairs[pairs.path.eq("public")].groupby(LAP_KEY)[["lap_ae", "t9_ae"]].mean()
        for (name, width), part in pairs.groupby(["path", "join_m"]):
            row = {"cohort": cohort, "path": name, "join_m": width, "lap_count": len(data),
                   "t9_count": data.observed_s.count(), "observed_lap_s": data.lap_time.mean(),
                   "observed_t9_s": data.observed_s.mean(), "lap_s": part.lap_s.mean(), "t9_s": part.t9_s.mean(),
                   "lap_mae_s": part.lap_ae.mean(), "t9_mae_s": part.t9_ae.mean()}
            errors = part.groupby(LAP_KEY)[["lap_ae", "t9_ae"]].mean()
            closer = errors < baseline
            result.append({**row, "lap_closer": closer.lap_ae.sum(), "t9_closer": closer.t9_ae.sum(),
                           "both_closer": closer.all(axis=1).sum()})
    pd.DataFrame(result).to_csv(OUT/"scores.csv", index=False, float_format="%.7f")
    models.to_csv(OUT/"draws.csv", index=False, float_format="%.7f")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--seed", type=int, choices=range(3))
    action.add_argument("--score", action="store_true")
    args = parser.parse_args()
    if args.score:
        score()
    else:
        run(args.seed)
