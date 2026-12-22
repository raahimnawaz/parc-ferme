"""S9 worked backwards: where the battery went, from measured speed, the FIA's power limits and published losses.

No deployment policy is fitted. At full throttle a car's speed, acceleration and slope give the force on it, and the
published losses turn that into power at the gearbox. What the engine doesn't supply is the battery. Telemetry can't
tell engine power from drag, so each engine power in the reported range takes the drag area that puts the race cars
on the FIA's falling power curve from T14's wing line to 150 m into the next lap, where they are taken to run on it.
Path distances start 40 m past the FIA's control line.

The laps are then compared with the energy optimum that spends as much battery on the same car: where each spends it,
and the lap time it costs to hold the optimum to the measured battery, by stretch and at every step. The measurement
reads only training race laps and seen drivers' qualifying laps. The timing system's own speed trap checks the pit
straight's reading, and the plans are scored on the race laps the measurement didn't read.

run    the measurement
check  the same code on simulated laps sampled like the real ones, whose car and battery plan are known
"""

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import replace
from itertools import product
from pathlib import Path

import casadi as ca
import numpy as np
import pandas as pd

from ..core.car import G, rules
from ..core.ers import LIMIT_KW, deploy_fraction_array
from ..laps import LAP_KEY
from ..models.drag_bound import DETECTION_GAP_S
from ..session import Session
from ..sim import ggv
from ..sim.barcelona import fuel, load_setup
from ..sim.barcelona_backtest import split_laps
from ..sim.barcelona_energy import QUALI_FUEL_KG, REFERENCE_FUEL, clean_laps
from ..sim.energy_attribution import exit_speeds
from ..sim.energy_session import WING_LINES_M, Losses, inside
from ..sim.optimal_energy import EnergyLap
from .s9_sessions import FULL_THROTTLE, QUALI_TYRE_AGE, QUALIFYING, RACE, path_samples, session_windows

STEP_M = 40.
NOMINAL_KW = 400.                 # the car's own engine power
ENGINES_KW = (380., 400., 430.)   # the FIA's 2026 estimate, and the span of the press reports around it
ANCHOR_M = (60., 150.)            # from this far past T14's wing line, flaps fully open, to this far into the lap
# Where the median driver is at full throttle, in path metres.
STRETCHES = {"pit straight, first 400 m": (0., 400.), "pit straight, last 200 m": (400., 600.),
             "T3 exit": (1240., 1500.), "T5 exit": (2200., 2380.), "T7 exit": (2600., 2760.),
             "T9 straight": (2960., 3240.), "T12 to T13": (3880., 4180.), "T14 to the line": (4400., 4600.)}
LATE = "pit straight, last 200 m"
EXIT_M = 120.                     # so soon after a corner, a loss the model lacks would read as less battery
MAKERS = {team: maker for maker, teams in rules()["power_unit_families"].items() for team in teams}
RECHARGE_MJ = {"race": (5., 6., 7., 8.5), "qualifying": (3., 4., 5., 6.)}   # solved to find the matching energy
SPLIT_MJ = .001                   # how closely a held lap follows the split, per stretch
STEP_KW = 30.                     # and per step: about 90% of steps are read this closely on simulated laps
AT_LIMIT = .97                    # a stretch measured at or over the legal energy may spend this share of it or more
DRAWS, COST_DRAWS, SEED = 1000, 16, 20261221
# Cars the check hides. All are read as a 400 kW engine with the published losses.
CARS = {"as assumed": (400., .98, Losses()), "380 kW engine": (380., .92, Losses()),
        "430 kW engine": (430., 1.06, Losses()), "rolling loss 0.02": (400., .98, Losses(rolling=.02)),
        "gearbox 0.98": (400., .98, Losses(gearbox=.98))}
LAP_SHIFT_M, SAMPLE_NOISE_M = 5., 2.   # assumed position error of the feed, per lap and per sample
TRAP_M = 555.                     # the speed trap, where the feed best matches its readings; 552 on the FIA's map


def training_laps(name):
    """A session and the laps of it this bench may read."""
    race = Session(RACE)
    split = split_laps(race)
    if name == "race":
        train = split.loc[split.split == "train", ["driver", "lap_number"]]
        return race, clean_laps(race, detection_s=DETECTION_GAP_S).merge(train)
    session = Session(QUALIFYING)
    laps = clean_laps(session)
    return session, laps[~laps.driver.isin(split.driver[split.split == "driver"])]


def lap_steps(samples, lap_session, setup):
    """Each lap in STEP_M steps of path: speed, time, pedal, and the forces that don't depend on its drag area (N).
    Steps a lap's samples don't reach on both sides are left out."""
    calibration, line, _ = setup
    path, length = calibration.path, lap_session.length_m
    edges = np.arange(0., length, STEP_M)
    start, stop, centre = edges[:-1], edges[1:], (edges[1:] + edges[:-1])/2
    s = line.lap_distance(line.s)
    order = np.argsort(s)
    place = np.interp(s[order], np.r_[0., path.section_ends_m], np.r_[0., np.cumsum(path.section_lengths_m)])
    curvature = np.abs(np.interp(centre, place, path.apply(line)[0].kappa[order], period=length))
    curvature[lap_session.straight(centre)] = 0.
    grade = np.diff(np.interp(edges, place, line.z[order], period=length))/STEP_M
    wings_open = np.mean([lap_session.wings_open(x) for x in np.linspace(start, stop, 21)], axis=0)   # share of a step
    rows = []
    for (_, number), lap in samples.sort_values("path_m").groupby(LAP_KEY):
        car = calibration.car("", calibration.reference_age, QUALI_FUEL_KG if lap_session.qualifying else fuel(number))
        a, b = (np.interp(x, lap.path_m, lap.v) for x in (start, stop))
        v = (a + b)/2
        pedal = np.min([np.interp(x, lap.path_m, lap.throttle) for x in (start, centre, stop)], axis=0)
        air = .5*car.rho*v**2
        rows.append(pd.DataFrame(dict(
            driver=lap.driver.iloc[0], team=lap.team.iloc[0], lap=number, x=centre, v=v, dt_s=STEP_M/v,
            full=pedal >= FULL_THROTTLE, air=air, shut_m2=lap_session.wing_gap_m2*(1 - wings_open),
            push_n=car.mass*(lap_session.losses.inertia*(b**2 - a**2)/(2*STEP_M) + G*grade),
            weight_n=car.mass*G, side_n=car.mass*curvature*v**2,
            down_n=air*(car.cla_corner + wings_open*(car.cla_straight - car.cla_corner)),
        ))[(start >= lap.path_m.iloc[0]) & (stop <= lap.path_m.iloc[-1])])
    return pd.concat(rows, ignore_index=True)


def shaft_kw(steps, drag_m2, losses):
    """Power into the gearbox that each step needed with this straight-mode drag area."""
    weight, down, side = (steps[c].to_numpy() for c in ("weight_n", "down_n", "side_n"))
    push = (steps.push_n + steps.air*(drag_m2 + steps.shut_m2)).to_numpy()
    drive = np.maximum(push, 0.)
    for _ in range(12):   # the driven wheels' slip loss depends on the drive force itself
        drive = np.maximum(push + losses.force(weight, down, side, drive, ggv.TwoTrack()), 0.)
    return drive*steps.v.to_numpy()/losses.gearbox/1000


def limit_kw(lap_session, v, x):
    """The FIA's limit on battery power at each speed (m/s) and place (C5.2.8, Doc 31)."""
    limit = LIMIT_KW*deploy_fraction_array(v, lap_session.qualifying)
    sectors = lap_session.on_path(lap_session.gates_m).reshape(-1, 2)
    return np.where(inside(x, sectors), np.minimum(limit, 250.), limit)


def anchored_drag(steps, lap_session, engine_kw):
    """Drag area that puts each team, and the field, on the FIA's power curve over the anchor. Race laps only."""
    first = lap_session.on_path(WING_LINES_M[-1]) + ANCHOR_M[0]
    on = steps[steps.full & ((steps.x >= first) | (steps.x < ANCHOR_M[1]))]
    losses = lap_session.losses
    supply = engine_kw + losses.motor*limit_kw(lap_session, on.v, on.x)
    low, high = (shaft_kw(on, d, losses) for d in (.8, 1.2))
    drag = pd.Series(.8 + .4*(supply - low)/(high - low), on.index)
    return pd.concat([drag.groupby(on.team).median(), pd.Series({"field": drag.median()})])


def battery_kw(steps, engine_kw, drag_m2, losses):
    """Battery power (DC, negative when charging) that explains each full-throttle step."""
    extra = shaft_kw(steps, drag_m2, losses) - engine_kw
    return np.where(extra > 0, extra/losses.motor, extra*losses.motor)


def use_by_step(steps, battery, lap_session):
    """Battery energy (MJ) and seconds of each lap at full throttle, by step of path. Only places where the median
    driver is at full throttle count, as in the solved laps."""
    use = steps.assign(mj=battery*steps.dt_s/1000)[steps.full & lap_session.measured(steps.x)[1]]
    return use.pivot_table(index=["team", "driver", "lap"], columns="x", values=["mj", "dt_s"], aggfunc="sum",
                           fill_value=0.)


def step_spans(use):
    """The steps of STRETCHES that any of these laps took at full throttle, named by their part of the lap."""
    x, spans = use.dt_s.columns[use.dt_s.sum() > 0], {}
    for name, stretch in STRETCHES.items():
        own = x[inside(x, [stretch])]
        for place in own:
            part = ("pit straight" if name.startswith("pit straight") else
                    "corner exit" if place < own[0] + EXIT_M else "later")
            spans[f"{part} {place:.0f}"] = (place - STEP_M/2, place + STEP_M/2)
    return spans


def measured_split(use, spans=STRETCHES):
    """Mean battery power of a set of laps in each span of path, and the share of them at full throttle at each step."""
    x, mj, seconds = use.mj.columns, use.mj.sum().to_numpy(), use.dt_s.sum().to_numpy()
    kw = [1000*mj[i].sum()/seconds[i].sum() for i in (inside(x, [span]) for span in spans.values())]
    return np.array(kw), (use.dt_s > 0).mean()


def by_step(use, trace):
    """Mean battery power at each step of path: what a set of laps used at full throttle, and a solved lap's."""
    step = STEP_M*((trace.distance_m + trace.ds_m/2)//STEP_M + .5)
    solved = (trace.electric_kw*trace.dt_s).groupby(step).sum()/trace.dt_s.groupby(step).sum()
    return pd.DataFrame(dict(used_kw=1000*use.mj.sum()/use.dt_s.sum(), optimum_kw=solved.reindex(use.mj.columns)))


def trap_gains(laps, samples, optima):
    """Each driver's mean speed gain from LATE's start to the speed trap, km/h: by the timing system's own trap, by the
    car feed, and on the best plan solved for the driver's engine maker. The first two use no power model. Only laps at
    full throttle all the way that have a trap reading count."""
    start, rows = STRETCHES[LATE][0], []
    for key, lap in samples.sort_values("path_m").groupby(LAP_KEY):
        if lap.throttle[lap.path_m.between(start, TRAP_M)].min() >= FULL_THROTTLE:
            rows.append((*key, *3.6*np.interp([start, TRAP_M], lap.path_m, lap.v)))
    own = pd.DataFrame(rows, columns=[*LAP_KEY, "start", "feed"]).merge(laps[laps.st_speed.notna()], on=LAP_KEY)
    own = own.assign(maker=own.team.map(MAKERS), trap_kph=own.st_speed - own.start, feed_kph=own.feed - own.start)
    best = {who.removesuffix(" engine"): np.diff(np.interp([start, TRAP_M], t.distance_m, t.entry_kph))[0]
            for who, t in optima.items()}
    table = own.groupby(["maker", "driver"]).agg(laps=("start", "size"), trap_kph=("trap_kph", "mean"),
                                                 feed_kph=("feed_kph", "mean")).reset_index()
    return table.assign(optimum_kph=table.maker.map(best))


def driver_draws(use, count):
    """measured_split of the laps of `count` resamplings of the drivers."""
    rng, by_driver = np.random.default_rng(SEED), [g for _, g in use.groupby("driver")]
    return [measured_split(pd.concat([by_driver[i] for i in rng.integers(0, len(by_driver), len(by_driver))]))
            for _ in range(count)]


def spread(use):
    """95% range of the power in measured_split over DRAWS resamplings of the drivers. A draw whose laps never reach
    full throttle on a stretch says nothing about it."""
    own = use.groupby("driver").sum()
    on = np.array([inside(own.mj.columns, [span]) for span in STRETCHES.values()], float).T
    mj, seconds = own.mj.to_numpy() @ on, own.dt_s.to_numpy() @ on
    picks = np.random.default_rng(SEED).integers(0, len(own), (DRAWS, len(own)))
    with np.errstate(invalid="ignore"):
        return np.nanquantile(1000*mj[picks].sum(axis=1)/seconds[picks].sum(axis=1), [.025, .975], axis=0)


def plan_errors(rows, plans, setup, lap_session):
    """How well plans predict race windows' exit speeds, km/h, by set of laps. A plan without a lap is left out.
    plans: {(engine kW, name): (drag area, solved lap)}."""
    laps = rows.split.map({"train": "training", "stint": "final stints", "driver": "unseen drivers"})
    out = []
    for (engine, plan), (drag, trace) in plans.items():
        if trace is None:
            continue
        error = np.abs(exit_speeds(rows, trace, setup, drag, ice_offset_kw=engine - NOMINAL_KW, session=lap_session)
                       - rows.exit_kph)
        table = error.groupby(laps, sort=False).agg(windows="size", error_kph="mean").rename_axis("laps").reset_index()
        out.append(table.assign(engine_kw=engine, plan=plan))
    return pd.concat(out, ignore_index=True)


def split_cost(job, spans=STRETCHES, slack_kw=0.):
    """The optimum that spends as much battery over the spans as the measured laps did, and that lap held to their
    split: on every span, on the pit straight alone, and on the corner exits alone if spans has any. Inside a span, and
    off the spans, the held lap is still free to do its best, and may stray slack_kw from each span's split, so its cost
    is a lower bound. Each place counts as often as the laps were at full throttle there, which is how the split was
    measured.
    job: setup path, LapSession, engine kW, drag area, (mean kW by span, share at full throttle by step)."""
    setup_path, lap_session, engine_kw, drag, (split, share) = job
    calibration, line, zones = load_setup(setup_path)
    name = "qualifying" if lap_session.qualifying else "race"
    load, age = ((QUALI_FUEL_KG, QUALI_TYRE_AGE) if lap_session.qualifying
                 else (REFERENCE_FUEL, calibration.reference_age))
    solver = EnergyLap(calibration, line, zones, load, age, session=lap_session, ice_offset_kw=engine_kw - NOMINAL_KW)
    start = {"start_soc_mj": solver.store} if lap_session.qualifying else {}
    centre, opt = (solver.grid[1:] + solver.grid[:-1])/2, solver.opt
    counted = np.interp(centre, share.index, share)*solver.flat_out
    weight = np.array([counted*inside(centre, [span]) for span in spans.values()])
    least, most = opt.parameter(len(weight)), opt.parameter(len(weight))
    opt.subject_to(opt.bounded(least, ca.mtimes(ca.DM(weight), solver.electric*solver.dt), most))

    def solve(cap, low=-100., high=100.):
        opt.set_value(least, low)
        opt.set_value(most, high)
        stats, trace = solver.solve(drag, cap, **start)
        t = trace.dt_s.to_numpy()
        legal = limit_kw(lap_session, trace[["entry_kph", "exit_kph"]].max(axis=1).to_numpy()/3.6, centre)
        return stats["lap_s"], trace, weight @ (trace.electric_kw*t)/1000, weight @ t, weight @ (legal*t)/1000

    # The recharge at which the optimum spends as much over the spans as these laps did.
    menu = RECHARGE_MJ[name]
    surplus = [mj.sum() - split @ seconds/1000 for _, _, mj, seconds, _ in map(solve, menu)]
    cap = float(np.interp(0., surplus, menu))
    optimum_s, best, mj, seconds, legal = solve(cap)
    asked = split*seconds/1000

    def held_to(part=""):
        """What it costs to hold the spans whose names start with `part` to the measured split, and that lap."""
        on = [k.startswith(part) for k in spans]
        if not any(on):
            return np.nan, None
        slack = SPLIT_MJ + slack_kw*seconds/1000
        low, high = np.minimum(asked - slack, AT_LIMIT*legal), asked + slack
        try:
            lap_s, lap = solve(cap, np.where(on, low, -100.), np.where(on, high, 100.))[:2]
        except RuntimeError:
            print(f"{name}, {engine_kw:.0f} kW, {drag:.2f} m²: no lap spends the battery this way", flush=True)
            return np.nan, None
        return lap_s - optimum_s, lap

    cost_s, held = held_to()
    return dict(recharge_mj=cap, matched=min(surplus) < 0. < max(surplus), optimum_s=optimum_s, cost_s=cost_s,
                pit_cost_s=held_to("pit straight")[0], exit_cost_s=held_to("corner exit")[0],
                optimum_kw=1000*mj/seconds, optimum=best, held=held, weight=weight)


def measure(setup_path, sessions, steps, engines, pool, *, detail=False):
    """Drag, battery split, what the split costs and battery by step at each engine power for the field. With detail, at
    NOMINAL_KW also for each engine maker with more than one driver (at its laps' mean drag area), each driver, and
    resamplings of the drivers ("draw"). Drivers and draws get no spread and no steps. The others are also held to
    within STEP_KW at every step: those costs start with "step_", and the solved laps are under "stepped"."""
    drags, groups = {}, []
    for engine in engines:
        drags[engine] = anchored_drag(steps["race"], sessions["race"], engine)
        for name, own in steps.items():
            field = drags[engine]["field"]
            drag = own.team.map(drags[engine]).fillna(field)
            use = use_by_step(own, battery_kw(own, engine, drag, sessions[name].losses), sessions[name])
            groups.append((name, engine, "field", use, field, measured_split(use), spread(use)))
            if detail and engine == NOMINAL_KW:
                for maker, g in use.groupby(use.index.get_level_values("team").map(MAKERS).to_numpy()):
                    if g.index.get_level_values("driver").nunique() > 1:
                        area = g.index.get_level_values("team").map(drags[engine]).fillna(field).to_numpy().mean()
                        groups.append((name, engine, f"{maker} engine", g, area, measured_split(g), spread(g)))
                groups += [(name, engine, driver, g, drags[engine].get(team, field), measured_split(g), None)
                           for (team, driver), g in use.groupby(["team", "driver"])]
                groups += [(name, engine, "draw", use, field, drawn, None)
                           for drawn in driver_draws(use, COST_DRAWS)]
    jobs = [(setup_path, sessions[name], engine, float(area), split) for name, engine, _, _, area, split, _ in groups]
    spans, stepped = [STRETCHES]*len(jobs), [i for i, group in enumerate(groups) if group[-1] is not None]
    for i in stepped:
        spans.append(step_spans(groups[i][3]))
        jobs.append((*jobs[i][:4], measured_split(groups[i][3], spans[-1])))
    slack_kw = [0.]*len(groups) + [STEP_KW]*len(stepped)
    solved = list(pool.map(split_cost, jobs, spans, slack_kw))
    solved, by_steps = solved[:len(groups)], dict(zip(stepped, solved[len(groups):], strict=True))
    solved = [dict(result, stepped=by_steps.get(i)) for i, result in enumerate(solved)]
    rows, costs, profiles = [], [], []
    for (name, engine, who, use, area, (kw, _), bounds), result in zip(groups, solved, strict=True):
        common = dict(session=name, engine_kw=engine, who=who, laps=len(use))
        costs.append(dict(common, drag_m2=area,
                          **{k: result[k] for k in ("recharge_mj", "matched", "optimum_s", "cost_s", "pit_cost_s")},
                          **{f"step_{k}": result["stepped"][k] if result["stepped"] else np.nan
                             for k in ("cost_s", "pit_cost_s", "exit_cost_s")}))
        if who != "draw":
            low, high = (np.nan, np.nan) if bounds is None else bounds
            rows.append(pd.DataFrame(dict(common, stretch=list(STRETCHES), used_kw=kw, low=low, high=high,
                                          optimum_kw=result["optimum_kw"])))
        if bounds is not None:
            profiles.append(by_step(use, result["optimum"]).rename_axis("path_m").reset_index().assign(**common))
    return (pd.DataFrame(drags), pd.concat(rows, ignore_index=True), pd.DataFrame(costs),
            pd.concat(profiles, ignore_index=True), solved)


def driven(samples, trace, rng):
    """What the feed would show had every driver driven this lap: its speed in whole km/h at the real sample times,
    with the real pedals at each place and the feed's assumed position error."""
    clock = np.r_[0., np.cumsum(trace.dt_s)]
    place = np.r_[trace.distance_m, trace.distance_m.iloc[-1] + trace.ds_m.iloc[-1]]
    speed = np.r_[trace.entry_kph, trace.exit_kph.iloc[-1]]
    out = []
    for _, lap in samples.groupby(LAP_KEY):
        lap = lap[(lap.t >= 0) & (lap.t <= clock[-1])]
        known = lap.sort_values("path_m")
        x = np.interp(lap.t, clock, place)
        shift = rng.normal(0., LAP_SHIFT_M) + rng.normal(0., SAMPLE_NOISE_M, len(lap))
        out.append(lap.assign(path_m=x + shift, v=np.rint(np.interp(x, place, speed))/3.6,
                              throttle=np.interp(x, known.path_m, known.throttle)))
    return pd.concat(out, ignore_index=True)


def check(setup, setup_path, sessions, samples, uses, pool):
    """Simulate every hidden car driving its optimum, the split of the measured laps in uses and their battery at every
    step, then measure each as if it were real. A plan no lap of a car can follow is left out. The columns named after
    stretches hold how far each reading is off, kW."""
    jobs = [((setup_path, replace(sessions[name], losses=losses), engine, drag, measured_split(use, spans)), spans)
            for engine, drag, losses in CARS.values() for name, use in uses.items()
            for spans in (STRETCHES, step_spans(use))]
    truths = iter(pool.map(split_cost, *zip(*jobs, strict=True)))
    known = {}   # each plan's lap and what it costs
    for car, name in product(CARS, uses):
        split, stepped = next(truths), next(truths)
        known[car, name] = {"optimum": (split["optimum"], 0.), "measured split": (split["held"], split["cost_s"]),
                            "measured steps": (stepped["held"], stepped["cost_s"])}

    def one(case):
        seed, (car, plan) = case
        rng = np.random.default_rng([SEED, seed])
        laps = {name: known[car, name][plan] for name in uses if known[car, name][plan][0] is not None}
        steps = {name: lap_steps(driven(samples[name], trace, rng), sessions[name], setup)
                 for name, (trace, _) in laps.items()}
        drags, stretches, costs, _, solved = measure(setup_path, sessions, steps, (NOMINAL_KW,), pool)
        rows, late = [], list(STRETCHES).index(LATE)
        for (name, (trace, cost)), result in zip(laps.items(), solved, strict=True):
            weight, t = result["weight"], trace.dt_s.to_numpy()
            true = weight @ (trace.electric_kw*t)/(weight @ t)
            seen = stretches[stretches.session == name]
            error = seen.used_kw.to_numpy() - true
            rows.append(dict(
                car=car, plan=plan, session=name, drag_m2=drags.loc["field", NOMINAL_KW], late_true_kw=true[late],
                late_kw=seen.used_kw.iloc[late], late_optimum_kw=seen.optimum_kw.iloc[late], cost_true_s=cost,
                **costs.loc[costs.session == name, ["cost_s", "pit_cost_s", "step_cost_s", "step_pit_cost_s"]].iloc[0],
                **dict(zip(STRETCHES, error, strict=True))))
        return rows

    cases = list(enumerate([*product(CARS, ("optimum", "measured split")), *product(CARS, ("measured steps",))]))
    with ThreadPoolExecutor(len(cases)) as threads:   # each only waits for its solves in the pool
        return pd.DataFrame([row for rows in threads.map(one, cases) for row in rows])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("setup", type=Path)
    parser.add_argument("out", type=Path, help="step 1's output folder, for its windows and speed profiles")
    parser.add_argument("stage", choices=("run", "check"))
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    setup = load_setup(args.setup)
    windows, _, sessions = session_windows(setup, args.out, True)
    samples = {name: path_samples(*training_laps(name), setup) for name in sessions}
    steps = {name: lap_steps(samples[name], sessions[name], setup) for name in sessions}
    pd.set_option("display.width", 220)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        if args.stage == "run":
            drags, stretches, costs, profiles, solved = measure(
                args.setup, sessions, steps, ENGINES_KW, pool, detail=True)
            race, laps = training_laps("race")
            laps = laps.merge(race.laps[[*LAP_KEY, "st_speed"]], on=LAP_KEY)
            makers = costs.who.str.endswith("engine") & (costs.session == "race")
            trap = trap_gains(laps, samples["race"], {costs.who[i]: solved[i]["optimum"] for i in costs.index[makers]})
            plans = {}
            for i in costs.index[(costs.who == "field") & (costs.session == "race")]:
                for plan, lap in (("optimum", solved[i]["optimum"]), ("measured split", solved[i]["held"]),
                                  ("measured steps", solved[i]["stepped"]["held"])):
                    plans[costs.engine_kw[i], plan] = costs.drag_m2[i], lap
            errors = plan_errors(windows, plans, setup, sessions["race"])
            for name, table in (("drag", drags), ("split", stretches), ("cost", costs), ("steps", profiles),
                                ("trap", trap), ("errors", errors)):
                table.to_csv(args.out/f"backwards_{name}.csv", index=name == "drag")
            print(drags.round(3).to_string())
            print(stretches[stretches.low.notna()].round(0).to_string(index=False))
            print(costs[costs.who != "draw"].round(4).to_string(index=False))
            drawn = costs[costs.who == "draw"].groupby("session")[["cost_s", "pit_cost_s"]]
            print(drawn.agg(["min", "mean", "max"]).round(4).to_string())
            print("race, speed gained from 400 m to the speed trap, km/h")
            print(trap.round(1).to_string(index=False))
            print("race, exit-speed error of each plan on the field's car, km/h")
            print(errors.pivot(index=["engine_kw", "plan"], columns="laps", values="error_kph").round(2).to_string())
        else:
            drag = anchored_drag(steps["race"], sessions["race"], NOMINAL_KW)
            uses = {name: use_by_step(own, battery_kw(own, NOMINAL_KW, own.team.map(drag).fillna(drag["field"]),
                                                      sessions[name].losses), sessions[name])
                    for name, own in steps.items()}
            table = check(setup, args.setup, sessions, samples, uses, pool)
            table.to_csv(args.out/"backwards_check.csv", index=False)
            print(table.drop(columns=list(STRETCHES)).round(3).to_string(index=False))
            for name, rows in table.groupby("session"):
                print(f"{name}: each stretch's reading minus the truth, kW")
                print(rows[list(STRETCHES)].agg(["min", "mean", "max"]).T.round(0).to_string())


if __name__ == "__main__":
    main()
