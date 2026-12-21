"""Compare speed-constrained replay shapes on synthetic cars with known braking grip and front heat.

Run after bench.replay_acceleration. The prior is a separate field car with a different fuel load.
Both target and prior use the Barcelona line. Offsets stress timing errors without refitting the weight.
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
from .replay_acceleration import constrained_motion


def compare(model, field, track, teams, weight, seeds=range(12001, 12011)):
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
            for shift in (0, -10, 10):
                v, slope, dv, da = constrained_motion(clock, cd.speed.to_numpy(float), grid["t"],
                                                      lap.lap_time, prior, offset=shift/track.length_m)
                if not shift:
                    np.testing.assert_allclose(v, grid["v"], atol=1e-7)
                    variants["linear"] = (grid, slope)
                    variants["constrained"] = (dict(grid, v=v+dv), slope+da)
                name = f"weighted_{shift:+d}m" if shift else "weighted"
                variants[name] = (dict(grid, v=v+weight*dv), slope+weight*da)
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
    return {"teams": len(teams), "feeds": len(teams)*len(rngs), "weight": weight,
            "errors": {name: recovery._scores(rows) for name, rows in results.items()}}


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
    report = compare(g.model, g.field, track, teams, weight)
    (folder / "brake_blend.json").write_text(to_json(report))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session_key", type=int, nargs="?", default=11307)
    print(to_json(run(parser.parse_args().session_key)))
