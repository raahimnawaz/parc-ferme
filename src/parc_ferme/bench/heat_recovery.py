"""Brake heat diagnostics for Barcelona. Run after building a debrief with Car systems.

Run with python -m parc_ferme.bench.heat_recovery. Writes a JSON report in reports/11307.
This never fills gaps in the published channels.
"""
import json
from collections import Counter, defaultdict
from dataclasses import replace

import numpy as np
import pandas as pd

from .. import checks
from ..debrief import channels, systems
from ..debrief.build import to_json
from ..models import grip, pace, state
from ..paths import REPORTS
from ..session import Session
from ..sim.lapsim import RaceLoads, simulate
from . import systems as bench

ARMS = {"original": (False, False), "edges": (False, True), "interval": (True, False), "both": (True, True)}
START = pd.Timestamp("2026-06-14T13:00:00Z")


def gaps(d, grids):
    """Match missing braking points to S5 flanks and to the actual raw sample gaps inside them."""
    totals, laps = Counter(), []
    for code, driver in d["systems"]["drivers"].items():
        traces = {r["lap"]: r["trace"] for r in d["state_fit"]["drivers"][code]}
        for mode, view in driver["laps"].items():
            n = view["lap"]
            trace, grid = traces[n], grids[code, n]
            ms = np.asarray(trace["ms"])
            supported = np.flatnonzero(np.isfinite(np.asarray(trace["cg"], float)))
            braking = grid["brk"] >= 50
            missing = braking & ~np.isfinite(systems.accel_on_grid(grid["t"], trace))
            totals["braking_points"] += int(braking.sum())
            totals["selected"] += 1
            if not missing.any():
                continue
            totals["missing_points"] += int(missing.sum())
            spans = []
            bridges = {(i, j) for i, j, _ in trace["bridges"]}
            for i, j in zip(supported[:-1], supported[1:], strict=True):
                if j == i+1:
                    continue
                idx = np.flatnonzero(missing & (grid["t"]*1000 > ms[i]) & (grid["t"]*1000 < ms[j]))
                if not len(idx):
                    continue
                spans.append(dict(first_m=idx[0]*d["systems"]["dx"], last_m=idx[-1]*d["systems"]["dx"],
                                  count=len(idx), raw_ms=np.diff(ms[i:j+1]).max(), flank_ms=ms[j]-ms[i],
                                  eligible=(i, j) in bridges))
            totals["gaps"] += len(spans)
            eligible = sum(s["count"] for s in spans if s["eligible"]) == missing.sum()
            totals["eligible_laps"] += int(eligible)
            laps.append(dict(driver=code, mode=mode, lap=n, gaps=spans, eligible=eligible))
    return dict(totals=totals, missing=laps)


def shared_gaps(session, d, coverage):
    """Count drivers without a raw sample over each exact gap, without aligning different lap clocks."""
    cd = session.car_data.sort_values(["driver_number", "date"])
    previous = cd.groupby("driver_number").date.shift()
    windows = cd.loc[(cd.date-previous).dt.total_seconds() > state.MAX_GAP_S, ["driver_number", "date"]].copy()
    windows["start"] = previous.loc[windows.index]
    starts = session.laps.set_index(["driver_number", "lap_number"]).date_start
    events = []
    for row in coverage["missing"]:
        code, lap = row["driver"], row["lap"]
        number = d["cars"][code]["number"]
        selected = windows[windows.driver_number == number]
        times = d["systems"]["drivers"][code]["laps"][row["mode"]]["ch"]["t"]
        for span in row["gaps"]:
            i = round((span["first_m"]+span["last_m"])/(2*d["systems"]["dx"]))
            time = starts.loc[number, lap] + pd.Timedelta(milliseconds=times[i])
            near = selected[(selected.start <= time+pd.Timedelta(seconds=state.MAX_GAP_S))
                            & (selected.date >= time-pd.Timedelta(seconds=state.MAX_GAP_S))]
            near = near[(near.date-near.start).dt.total_seconds().mul(1000).round() == span["raw_ms"]]
            if len(near) != 1:
                raise ValueError(f"Cannot identify a unique raw gap for {code} lap {lap} at {span['first_m']} m")
            gap = near.iloc[0]
            overlap = windows[(windows.start <= gap.start) & (windows.date >= gap.date)]
            events.append(dict(driver=code, lap=lap, start=gap.start.isoformat(), end=gap.date.isoformat(),
                               cars=overlap.driver_number.nunique()))
    return events


def _scores(results):
    """All comparisons use absolute errors with the same reference samples and missingness reported."""
    out = {}
    for name, values in results.items():
        values = np.asarray(values)
        finite = values[np.isfinite(values)]
        row = {"n": len(finite), "missing": len(values)-len(finite)}
        if len(finite):
            row.update(zip(("median", "p95", "max"), np.percentile(abs(finite), [50, 95, 100]), strict=True))
            row["signed_median"] = np.median(finite)
        out[name] = row
    return out


def _heat(grid, ax, mass, track, spec, arm):
    interval, edges = ARMS[arm]
    result = systems.braking(grid, ax, mass, track, spec, interval=interval, edges=edges)
    return (result["heat_lo"]+result["heat_hi"])/2, result["brake_kw"]


def replay_arms(d, track, teams):
    results = defaultdict(list)
    for code, driver in d["systems"]["drivers"].items():
        for mode in systems.MODES:
            r = d["barcelona"]["replays"][code][mode]
            ch = r["ch"]
            grid = dict(t=np.asarray(ch["t"])/1000, v=np.asarray(ch["v"], float),
                        brk=np.asarray(ch["brk"]), lap_time=r["time"])
            _, ax = state.smooth(grid["t"], grid["v"])
            truth = np.asarray(ch["heat"])/100
            for arm in ARMS:
                trace, _ = _heat(grid, ax, 768+r["fuel_kg"], track, teams[driver["team"]], arm)
                results[arm+"_mean_pct"].append(100*(trace.mean()/truth.mean()-1))
                for z in bench._zones(grid["brk"]):
                    results[arm+"_peak_pct"].append(100*(trace[z].max()/truth[z].max()-1))
    return _scores(results)


def _sample(cd, duration, track, *, bridge=False):
    laps = pd.DataFrame([dict(driver_number=1, driver="SIM", lap_number=1, green=True, date_start=START,
                              lap_time=duration, s1=None, s2=None, s3=None, st_speed=None)])
    grid = channels.lap_grid(cd, laps, track.length_m, track.dx)["SIM", 1]
    t = (cd.date-START).dt.total_seconds().to_numpy()
    v = cd.speed.to_numpy(float)
    _, accel = state.smooth(t, v)
    ax = np.interp(grid["t"], t, accel, left=np.nan, right=np.nan)
    if bridge:
        for i, j, control in state.gap_bridges(t, v, accel):
            mask = (grid["t"] > t[i]) & (grid["t"] < t[j])
            u = (grid["t"][mask]-t[i])/(t[j]-t[i])
            ax[mask] = (1-u)**2*accel[i] + 2*u*(1-u)*control + u**2*accel[j]
    return grid, ax


def _mask_test(cd, lap, track, spec, mass, truth, rng, results):
    """Hide a three-sample block around a random brake-on point. Score the original zone even if it vanishes."""
    grid, ax = _sample(cd, lap.lap_time, track)
    candidates = np.flatnonzero(cd.brake.to_numpy() >= 50)
    centre = int(rng.choice(candidates))
    t = (cd.date-START).dt.total_seconds().to_numpy()
    zone = min(bench._zones(grid["brk"]), key=lambda z: abs(grid["t"][z]-t[centre]).min())
    masked = cd.iloc[abs(np.arange(len(cd))-centre) > 1]
    reduced, bridged = _sample(masked, lap.lap_time, track, bridge=True)
    _, strict = _sample(masked, lap.lap_time, track)
    results["gap_affected"].append(int(np.any((reduced["brk"] >= 50) & ~np.isfinite(strict))))
    for label, samples, acc, arm in (("intact", grid, ax, "both"), ("bridged", reduced, bridged, "both"),
                                     ("s5_bridge", reduced, bridged, "original")):
        heat, _ = _heat(samples, acc, mass, track, spec, arm)
        results[label+"_peak_pct"].append(100*(heat[zone].max()/truth[zone].max()-1))
        results[label+"_mean_pct"].append(100*(heat.mean()/truth.mean()-1))


def fresh_samples(model, field, track, teams, seeds=range(11309, 11319)):
    """Repeat the comparison on new feed draws. Also substitute exact acceleration as a diagnostic only."""
    results, mask = defaultdict(list), defaultdict(list)
    rngs = [(np.random.default_rng(s), np.random.default_rng(s+10000)) for s in seeds]
    for spec in teams.values():
        car = replace(field.car, mu=spec.mu[1], cla_corner=spec.aero.cla_corner[1],
                      fuel_kg=channels.SIM_FUEL_KG, rho=spec.rho)
        lap = simulate(model.line, car, model.zones, loads=RaceLoads(np.full(len(model.line.s), car.mass)))
        usage, longitudinal, wheel, truth = bench._truth(lap, model.line, car, track)
        deposited = (lap.trace.front_brake_kw*lap.trace.t_step).sum()
        for rng, drop_rng in rngs:
            cd, _ = bench.render(lap, bench.GEARING, START, 1, np.arange(.17, .38, .01), rng, dropout=.035)
            grid, ax = _sample(cd, lap.lap_time, track)
            dt = np.diff(np.r_[grid["t"], grid["lap_time"]])
            for arm in ARMS:
                heat, power = _heat(grid, ax, car.mass, track, spec, arm)
                results[arm+"_deposit_pct"].append(100*(RaceLoads.front_share*(power @ dt)/deposited-1))
                for z in bench._zones(grid["brk"]):
                    results[arm+"_peak_pct"].append(100*(heat[z].max()/truth[z].max()-1))
                    work = wheel[z] @ dt[z]
                    if work > 0:
                        results[arm+"_wheel_pct"].append(100*((power[z] @ dt[z])/work-1))
            supported = (longitudinal <= -2) & np.isfinite(ax)
            for name, a in (("estimated", ax), ("exact_ax", longitudinal)):
                values = systems.derive(grid, a, car.mass, track, spec)
                centre = (values["grip_lo"]+values["grip_hi"])/2
                results[name+"_braking_pp"].extend(100*(centre[supported]-usage[supported]))
            clean, _ = bench.render(lap, bench.GEARING, START, 1, np.arange(.17, .38, .01), drop_rng)
            _mask_test(clean, lap, track, spec, car.mass, truth, drop_rng, mask)
    affected = np.asarray(mask.pop("gap_affected"), bool)
    valid = affected & np.isfinite(mask["bridged_peak_pct"]) & np.isfinite(mask["intact_peak_pct"])
    paired = {k: np.asarray(v)[valid] for k, v in mask.items()}
    return {"fresh": _scores(results), "mask": {"total": len(affected), "affected": affected.sum(),
                                               "paired": valid.sum(), **_scores(paired)}}


def audit(d, model, field, grids):
    track = systems.course(model.line, d["telemetry"]["zones"], d["telemetry"]["L"])
    phases = d["state_fit"]["audit"]["phases"]
    teams = {r["team"]: systems.team_car(field, r, d["conditions"]["air_density"], phases)
             for r in d["grip"]["teams"]}
    return {"coverage": gaps(d, grids), "replay": replay_arms(d, track, teams),
            **fresh_samples(model, field, track, teams)}


if __name__ == "__main__":
    folder = REPORTS / "11307"
    d = json.loads((folder / "debrief.json").read_text())
    session = Session(11307)
    _, laps = checks.run(session)
    laps["gap_ahead"] = pace.gap_ahead(laps, session.intervals)
    g = grip.analyse(session, laps)
    grids = channels.lap_grid(session.car_data, laps[laps.green], d["telemetry"]["L"],
                              location=session.table("location"))
    results = audit(d, g.model, g.field, grids)
    results["shared"] = shared_gaps(session, d, results["coverage"])
    (folder / "heat_recovery.json").write_text(to_json(results))
