"""Compare speed-constrained replay shapes on synthetic cars with known braking grip and front heat.

Run after bench.replay_acceleration. The prior is a separate field car with a different fuel load.
Both target and prior use the circuit's line. Offsets stress timing errors without refitting the weight.
"""
import argparse
import json
from collections import defaultdict
from dataclasses import replace

import numpy as np

from .. import checks
from ..debrief import channels, systems
from ..debrief.build import to_json
from ..models import grip, pace
from ..paths import REPORTS
from ..session import Session
from ..sim.lapsim import RaceLoads, simulate
from . import heat_recovery as recovery
from . import systems as bench
from .replay_acceleration import constrained_motion, fit_weight, onset_shift, samples


def compare(model, field, track, teams, weight, seeds=range(12001, 12011), *, onset_weight=None):
    """Use the same sparse feed, true braking intervals and dropout mask in every arm."""
    def drive(car):
        return simulate(model.line, car, model.zones, loads=RaceLoads(np.full(len(model.line.s), car.mass)))

    prior = drive(replace(field.car, fuel_kg=40.))
    results = defaultdict(lambda: defaultdict(list))
    rngs = [np.random.default_rng(s) for s in seeds]
    for spec in teams.values():
        car = replace(field.car, mu=spec.mu[1], cla_corner=spec.aero.cla_corner[1],
                      fuel_kg=channels.SIM_FUEL_KG, rho=spec.rho)
        lap = drive(car)
        usage, longitudinal, _, heat = bench._truth(lap, model.line, car, track)
        tr = lap.trace
        deposited = (tr.front_brake_kw*tr.t_step).sum()
        position = tr.driven_distance_m.to_numpy()*track.length_m/tr.path_step_m.sum()
        zones = bench._zones(np.interp(track.x, position, tr.brake, period=track.length_m))
        for rng in rngs:
            cd, _ = bench.render(lap, bench.GEARING, recovery.START, 1, np.arange(.17, .38, .01), rng, dropout=.035)
            grid, s5 = recovery._sample(cd, lap.lap_time, track)
            clock = (cd.date-recovery.START).dt.total_seconds().to_numpy()
            dt = np.diff(np.r_[grid["t"], lap.lap_time])
            supported = (longitudinal <= -2) & np.isfinite(s5)
            variants = {"current": (grid, s5)}
            speed = cd.speed.to_numpy(float)
            dist, tt = channels.distance_clock(clock, speed, lap.lap_time)
            fraction = np.interp(clock, tt, dist)/dist[-1]
            pedal = cd.brake.to_numpy()
            i = np.clip(np.searchsorted(clock, grid["t"], side="right")-1, 0, len(clock)-2)
            rising = (pedal[i] < 50) & (pedal[i+1] >= 50)
            for shift in (0, -10, 10):
                offset = shift/track.length_m
                args = clock, speed, grid["t"], lap.lap_time, prior
                v, slope, dv, da = constrained_motion(*args, offset=offset)
                if not shift:
                    np.testing.assert_allclose(v, grid["v"], atol=1e-7)
                    variants["linear"] = (grid, slope)
                    variants["constrained"] = (dict(grid, v=v+dv), slope+da)
                suffix = f"_{shift:+d}m" if shift else ""
                variants["weighted"+suffix] = (dict(grid, v=v+weight*dv), slope+weight*da)
                if not shift and onset_weight is not None:
                    local = np.where(rising, onset_weight, weight)
                    variants["weight_only"] = (dict(grid, v=v+local*dv), slope+local*da)
                for method in (("loss",) if shift else ("midpoint", "loss")):
                    alignment = onset_shift(clock, speed, pedal, fraction, prior, offset=offset, method=method)
                    _, _, dv, da = constrained_motion(*args, offset=offset, alignment=alignment)
                    variants[method+suffix] = (dict(grid, v=v+weight*dv), slope+weight*da)
                    if method == "loss":
                        base, ax = variants["weighted"+suffix]
                        for label, w in (("switch", weight), ("refit", onset_weight)):
                            if w is not None:
                                aligned = dict(grid, v=np.where(rising, v+w*dv, base["v"]))
                                variants[label+suffix] = (aligned, np.where(rising, slope+w*da, ax))
            for name, (lap_grid, ax) in variants.items():
                acc = np.where(np.isfinite(s5), ax, np.nan)
                if not np.array_equal(np.isfinite(acc), np.isfinite(s5)):
                    raise ValueError("Unequal observation support")
                motion = systems.motion(lap_grid, acc, car.mass, track, spec)
                centre = (motion["grip_lo"]+motion["grip_hi"])/2
                row = results[name]
                row["grip_pp"].extend(100*(centre[supported]-usage[supported]))
                trace, power = recovery._heat(lap_grid, acc, car.mass, track, spec, "both")
                row["deposit_pct"].append(100*(RaceLoads.front_share*(power @ dt)/deposited-1))
                row["mean_pct"].append(100*(trace.mean()/heat.mean()-1))
                row["peak_pct"].extend(100*(trace[z].max()/heat[z].max()-1) for z in zones)
    return {"teams": len(teams), "feeds": len(teams)*len(rngs), "weight": weight, "onset_weight": onset_weight,
            "errors": {name: recovery._scores(rows) for name, rows in results.items()}}


def onset_scores(rows, weight, onset_weight):
    """Compare errors at the same hidden readings, splitting rising edges from brake-on samples."""
    held = rows[rows.split.isin(["driver", "stint"])].copy()
    local = np.where(held.onset, onset_weight, weight)
    held["weight_only"] = held.linear+local*(held.constrained-held.linear)
    held["refit"] = held.linear+local*(np.where(held.onset, held.loss, held.constrained)-held.linear)
    for key, source in (("weighted", "constrained"), ("midpoint", "midpoint"), ("loss", "loss")):
        held[key] = held.linear+weight*(held[source]-held.linear)
    held["switch"] = np.where(held.onset, held.loss, held.weighted)
    result = {}
    for label, data in (("all", held), ("onset", held[held.onset]), ("brake_on", held[held.braking])):
        errors = data[["linear", "weighted", "midpoint", "loss", "switch", "weight_only", "refit"]].abs()
        paired = errors.sub(errors.weighted, axis=0).groupby(data.lap_id).mean()
        result[label] = dict(laps=data.lap_id.nunique(), n=len(data), mae=errors.mean().to_dict(),
                             p95=errors.quantile(.95).to_dict(), laps_improved=(paired < 0).sum().to_dict())
    return result


def run(session_key):
    """Transfer the frozen Barcelona coefficient to a checked circuit without retuning it."""
    folder = REPORTS / str(session_key)
    d = json.loads((folder / "debrief.json").read_text())
    weight = json.loads((REPORTS / "11307" / "replay_acceleration.json").read_text())["fit"]["weight"]
    session = Session(session_key)
    _, laps = checks.run(session)
    laps["gap_ahead"] = pace.gap_ahead(laps, session.intervals)
    g = grip.analyse(session, laps)
    track = systems.course(g.model.line, d["telemetry"]["zones"], d["telemetry"]["L"])
    teams = {r["team"]: systems.team_car(g.field, r, d["conditions"]["air_density"], d["state_fit"]["audit"]["phases"])
             for r in d["grip"]["teams"]}
    if session_key == 11307:
        rows = samples(session, folder/"lap_backtest", align=True)
        training = rows[rows.split == "train"]
        onset_weight = fit_weight(training.assign(braking=training.onset, constrained=training.loss))
    else:
        onset_weight = json.loads((REPORTS/"11307"/"brake_blend.json").read_text())["onset_weight"]
        car = replace(g.field.car, fuel_kg=40.)
        prior = simulate(g.model.line, car, g.model.zones, loads=RaceLoads(np.full(len(g.model.line.s), car.mass)))
        rows = samples(session, None, align=True, prior=prior)
    report = compare(g.model, g.field, track, teams, weight, onset_weight=onset_weight)
    report["hidden"] = onset_scores(rows, weight, onset_weight)
    (folder / "brake_blend.json").write_text(to_json(report))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session_key", type=int, nargs="?", default=11307)
    print(to_json(run(parser.parse_args().session_key)))
