import argparse
import json
import sys

from . import checks, warmup
from .circuit import load_circuit
from .openf1 import fetch_session
from .paths import DATA, REPORTS, SITE
from .session import Session


def ingest(args) -> int:
    meta = fetch_session(args.session_key, refresh=args.refresh)
    c = load_circuit(meta["circuit_key"], meta["year"])
    length = f"{c.length_m:.0f} m" if c.length_m else "no lap length, width or zones on file"
    print(f"{c.name}: {len(c.corners)} corners, {length}")
    return 0


def check(args) -> int:
    s = Session(args.session_key)
    results, t = checks.run(s)
    out = REPORTS / str(s.key)
    out.mkdir(parents=True, exist_ok=True)

    lines = [f"# {s.name} — data checks", ""]
    for c in results:
        mark = "PASS" if c.passed else ("FAIL" if c.gating else "WARN")
        print(f"{mark:4}  {c.name:26} {c.detail}")
        lines.append(f"- **{mark}** `{c.name}`: {c.detail}")
    (out / "checks.md").write_text("\n".join(lines) + "\n")
    (out / "checks.json").write_text(json.dumps([c.as_dict() for c in results], indent=2))

    t.to_csv(out / "laps.csv", index=False)
    if s.meta["session_name"] != "Race" or not t.green.any():  # nothing to compare
        print(f"report: {out}")
        return 1
    warmup.compound_summary(t).to_csv(out / "compounds.csv", index=False)
    warmup.best_long_run(t).to_csv(out / "long_runs.csv", index=False)
    warmup.stop_pace(t).to_csv(out / "stop_pace.csv", index=False)
    a, b = args.overlay
    warmup.overlay(s, t, a, b).to_csv(out / f"overlay_{a}_{b}.csv", index=False)
    print(f"report: {out}")
    return 0 if all(c.passed for c in results if c.gating) else 1


def sim(args) -> int:
    from .core.car import Car
    from .sim.ggv import TwoTrack, envelope_table
    from .sim.lapsim import simulate
    from .sim.model import run
    from .sim.plot import plot, plot_lines

    s = Session(args.session_key)
    geometry = TwoTrack() if args.two_track else None
    car = Car(fuel_kg=args.fuel)
    model, r = run(s, args.driver, car, two_track=geometry)
    out = REPORTS / str(s.key)
    out.mkdir(parents=True, exist_ok=True)
    if geometry:
        out = out / "two_track"
        out.mkdir(exist_ok=True)
    summary = model.stats | r.summary
    if geometry:
        summary["two_track"] = geometry._asdict()
        summary["point_mass_same_line_s"] = simulate(model.line, car, model.zones).lap_time
        envelope_table(car, geometry).to_csv(out / "s2_ggv.csv", index=False)
    (out / "sim_vs_real.json").write_text(json.dumps(summary, indent=2, default=float))
    r.corners.to_csv(out / "sim_corners.csv", index=False)
    r.lap.trace.to_csv(out / "sim_lap.csv", index=False)
    r.fake_car_data.to_parquet(out / "fake_car_data.parquet", index=False)
    r.fake_location.to_parquet(out / "fake_location.parquet", index=False)
    plot(r, model, out / f"sim_vs_{args.driver}.png", f"{s.name}: nominal 2026 car vs {args.driver}")
    plot_lines(model, out / "racing_lines.png", ((650.0, 1350.0), (2750.0, 3650.0)))
    for k in ("min_curvature_line_m", "racing_line_m", "speed_integrated_lap_m", "min_curvature_lap_s", "sim_lap_s",
              "real_lap_s", "real_top_kph", "sim_top_kph", "speed_corr", "corner_min_bias_kph", "harvest_mj"):
        print(f"{k:24} {summary[k]:.3f}")
    print(f"report: {out}")
    return 0


def barca_backtest(args) -> int:
    from .sim.barcelona import BACKTEST_DIR, RACE
    from .sim.barcelona_backtest import run

    run(Session(RACE), BACKTEST_DIR)
    print(f"Report written to {BACKTEST_DIR}")
    return 0


def barca_paired(args) -> int:
    from .bench.paired_barcelona import run
    from .sim.barcelona import BACKTEST_DIR, RACE

    out = BACKTEST_DIR.parent/"paired_draws"/f"seed-{args.seed}"
    run(Session(RACE), out, args.seed)
    print(f"Paired draw {args.seed} written to {out}")
    return 0


def barca_field_draw(args) -> int:
    from .bench import ggv
    from .models import grip
    from .sim.barcelona import BACKTEST_DIR, RACE

    session = Session(RACE)
    fit = grip.analyse(session, warmup.laps(session), seed=args.seed)
    scores = ggv.score(fit, fit.minima.assign(split="full field"))
    key = "page" if args.seed is None else str(args.seed)
    out = BACKTEST_DIR.parent/"paired_draws"/"full_field"
    out.mkdir(parents=True, exist_ok=True)
    path = out/f"{key}.csv"
    scores.assign(draw=key, line_m=fit.model.line.length).to_csv(path, index=False)
    print(f"Full-field paired corner fit written to {path}")
    return 0


def barca_draw_scores(args) -> int:
    from .bench.barcelona_draw_scores import summarise
    from .sim.barcelona import BACKTEST_DIR

    out = summarise(BACKTEST_DIR.parent/"paired_draws", args.seeds)
    print(f"Common-lap comparisons written to {out}")
    return 0


def barca_t1_diagnosis(args) -> int:
    from .bench.t1_diagnosis import run
    from .sim.barcelona import BACKTEST_DIR, RACE

    root = BACKTEST_DIR.parent/"paired_draws"
    run(Session(RACE), root, args.seed)
    print(f"Braking and path diagnostics written to {root/f'seed-{args.seed}'/'diagnosis'}")
    return 0


def barca_t1_braking(args) -> int:
    from .bench.t1_braking import run
    from .sim.barcelona import BACKTEST_DIR, RACE

    source = BACKTEST_DIR.parent/"hybrid_lap"
    if not (source/"hybrid_lap.csv").is_file():
        raise SystemExit("Run parc-ferme barca-hybrid to prepare the frozen controller plan.")
    out = BACKTEST_DIR.parent/"t1_braking"
    stats = run(Session(RACE), source, out)
    print(stats[stats.selection.eq("supported T2 pairs")][
        ["split", "model", "scored", "mae_brake_m", "mae_decel_ms2", "mae_apex_kph"]].to_string(index=False))
    print(f"Per-lap braking comparisons written to {out}")
    return 0


def barca_hybrid(args) -> int:
    from .bench.hybrid import run
    from .sim.barcelona import BACKTEST_DIR, RACE

    out = BACKTEST_DIR.parent/"hybrid_lap"
    scores = run(Session(RACE), out, plot=args.plot)
    print(scores[scores.section.eq("T2 window")].to_string(index=False))
    print(f"Full-lap, section and T2 scores written to {out}")
    return 0


def barca_turn2(args) -> int:
    from .bench.turn2 import run
    from .sim.barcelona import BACKTEST_DIR, RACE

    out = BACKTEST_DIR.parent/"turn2_mpcc"
    print(run(Session(RACE), out, plot=args.plot).to_string(index=False))
    print(f"Turn 2 traces and paired holdouts written to {out}")
    return 0


def barca_energy(args) -> int:
    from .sim.barcelona import BACKTEST_DIR, RACE
    from .sim.barcelona_energy import run

    if not (BACKTEST_DIR/"setup.npz").exists():
        raise SystemExit("Run parc-ferme barca-backtest to build the training line and section timings.")
    out = BACKTEST_DIR.parent/"optimal_energy"
    report = run(Session(RACE), BACKTEST_DIR, out)
    if args.plot:
        from .sim.plot import plot_energy_attribution

        plot_energy_attribution(report["drivers"], out/"straight_attribution.png")
    print(f"Held-out window error {report['validation']['joint']:.2f} km/h across {report['held_windows']} windows.")
    print(f"Per-car straight times and energy traces written to {out}")
    return 0


def barca_lap(args) -> int:
    import pandas as pd

    from .sim.barcelona import BACKTEST_DIR, CONDITIONED, RACE, VARIANTS, fuel, load_setup
    from .sim.barcelona_pace import PaceModel
    from .sim.race_conditions import load_inputs

    out = BACKTEST_DIR
    path = out / "setup.npz"
    if not path.is_file():
        raise SystemExit("Run parc-ferme barca-backtest once to fit the Barcelona setup.")
    session = Session(RACE)
    teams = {name: session.teams[n] for n, name in session.acronyms.items()}
    if args.driver not in teams:
        raise SystemExit(f"Unknown Barcelona driver {args.driver}")
    if args.lap_number < 1 or args.lap_number > session.laps.lap_number.max():
        raise SystemExit("Race lap is outside the Barcelona race distance.")
    cal, line, zones = load_setup(path)
    mass = fuel(args.lap_number) if args.fuel is None else args.fuel
    tyres, braking, revision = VARIANTS["combined" if args.model == "s6-s7" else args.model]
    if revision != "original" and cal.path is None:
        raise SystemExit("Run parc-ferme barca-backtest to fit the Barcelona path correction.")
    row = None
    if revision == "calibrated" and cal.race_drag_m2 is None:
        raise SystemExit("Run parc-ferme barca-backtest to fit the revised race model.")
    if revision in CONDITIONED:
        if not (out / "race_conditions.csv").is_file() or cal.traffic_loss is None:
            raise SystemExit("Run parc-ferme barca-backtest to fit the traffic response and save lap weather.")
        inputs = load_inputs(out)
        number = next(n for n, name in session.acronyms.items() if name == args.driver)
        if (number, args.lap_number) not in inputs.index:
            raise SystemExit("This race replay requires a confirmed green lap with weather and traffic coverage.")
        row = inputs.loc[number, args.lap_number]
    lap = cal.lap(line, zones, teams[args.driver], args.tyre_age, mass, tyres=tyres, braking=braking,
                  revision=revision, conditions=row)
    print(f"{args.driver} race lap {args.lap_number}, tyre age {args.tyre_age}, fuel {mass:.1f} kg: "
          f"{lap.lap_time:.3f} s")
    pace_fit = out / "stint_pace.json"
    if revision == "calibrated" and pace_fit.is_file():
        roster = pd.read_csv(out / "split.csv")
        forecast = roster[roster.driver.eq(args.driver) & roster.lap_number.eq(args.lap_number)].assign(
            tyre_age=args.tyre_age)
        estimate = lap.lap_time + PaceModel.load(pace_fit).seconds(forecast)[0]
        print(f"Expected lap time with stint pace {estimate:.3f} s on {forecast.compound.iloc[0].lower()} tyres.")
    if row is not None:
        print(f"Air {row.air_temperature:.1f} C, {row.pressure:.1f} hPa. "
              f"Recovered {lap.harvest_mj:.3f} MJ, deployed {lap.deploy_mj:.3f} MJ. "
              f"Front-axle friction work {(lap.trace.front_brake_kw*lap.trace.t_step).sum()/1000:.3f} MJ.")
    if args.trace:
        lap.trace.to_csv(args.trace, index=False)
    return 0


def grip(args) -> int:
    import numpy as np

    from .core.car import Car
    from .models import grip as S3
    from .sim.model import run

    s = Session(args.session_key)
    t = warmup.laps(s)
    g = S3.analyse(s, t)
    team = s.teams[int(t[t.driver == args.driver].driver_number.iloc[0])]
    r = g.relative.set_index("team").loc[team]
    fitted = Car(fuel_kg=args.fuel, rho=g.rho, mu=g.field.car.mu * np.exp(r.mech_pct / 100),
                 cla_corner=g.field.car.cla_corner * np.exp(r.downforce_pct / 100))
    _, res = run(s, args.driver, fitted)

    out = REPORTS / str(s.key)
    out.mkdir(parents=True, exist_ok=True)
    g.relative.to_csv(out / "grip_teams.csv", index=False)
    g.field.corners.assign(w=g.field.corners.corner.map(g.w)).to_csv(out / "grip_corners.csv", index=False)
    g.sections.to_csv(out / "path_lengths.csv", index=False)
    res.corners.to_csv(out / f"sim_corners_fitted_{args.driver}.csv", index=False)
    summary = {"air_density": g.rho, "mass_kg": g.field.car.mass, "field_mu": g.field.car.mu,
               "field_cla": g.field.car.cla_corner, "field_corner_rms_kph": g.field.rms_kph,
               "corners_used": sorted(int(c) for c in g.minima.corner.unique()), "corners_flat_out": g.flat_out,
               "laps": g.relative.attrs["laps"], "w_slow": g.relative.attrs["w_slow"],
               "w_fast": g.relative.attrs["w_fast"],
               "fitted_car": {"team": team, "mu": fitted.mu, "cla_corner": fitted.cla_corner},
               "fitted_vs_" + args.driver: res.summary}
    (out / "grip.json").write_text(json.dumps(summary, indent=2, default=float))

    print(f"air density {g.rho:.3f} kg/m3; field mu {g.field.car.mu:.2f}, ClA {g.field.car.cla_corner:.2f} "
          f"(corner misfit {g.field.rms_kph:.1f} km/h rms on the modelled line); {g.relative.attrs['laps']} laps, "
          f"flat out: {g.flat_out}")
    print(g.field.corners.round(1).to_string(index=False))
    print(g.relative.round(2).to_string(index=False))
    print(g.sections.round(1).to_string(index=False))
    print(f"fitted {team} car vs {args.driver}: corner bias {res.summary['corner_min_bias_kph']:+.1f} km/h, "
          f"speed rms {res.summary['speed_rms_kph']:.1f} km/h, lap {res.summary['sim_lap_s']:.2f} s "
          f"vs {res.summary['real_lap_s']:.2f} s")
    print(f"report: {out}")
    return 0


def with_car_data(session_keys) -> list[int]:
    return session_keys or sorted(int(p.parent.name) for p in (DATA / "sessions").glob("*/car_data.parquet"))


def shifts(args) -> int:
    from .models import shifts as model
    from .sim.drivetrain import TEAMS_FILE

    keys = with_car_data(args.session_keys)
    ratios, found = model.season(keys)
    d = found[found.gear.between(3, 7)]
    parts = model.split(d[d.change], model.mean_push(d[~d.change])[0])
    print(f"{len(keys)} sessions, {len(d[d.change]):,} changes up")
    print(model.by_team(found).round(1).to_string())
    print(f"All teams together: engine inertia {parts.engine_kgm2:.3f} kg m^2, drive lost {1000 * parts.lost_s:.1f} ms")
    if args.save:
        TEAMS_FILE.write_text(model.to_toml(model.cars(ratios, found)))
        print(TEAMS_FILE)
    return 0


def pedal(args) -> int:
    from .models import pedal as model

    found = model.season(with_car_data(args.session_keys))
    if found.empty:
        print("no dry race or qualifying session among these")
        return 1
    print("pedal = start + per_ms x slowest speed [m/s] + per_s x seconds since")
    print(model.by_circuit(found).round(4).to_string())
    return 0


def energy(args) -> int:
    from .models.energy import analyse

    try:
        if args.fit:
            return energy_fit(args)
        rows = analyse(Session(args.session_key), args.fuel)
    except ValueError as err:
        print(err)
        return 1
    if rows.empty:
        print("no usable straight-line windows")
        return 1
    path = REPORTS / str(args.session_key) / "energy_windows.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows.to_csv(path, index=False)
    print(f"{len(rows)} windows from {rows.driver.nunique()} cars. Conditional wheel power [kW] = "
          f"base_kw + drag_kw_per_m2 × CdA [m²], assuming still air and {args.fuel:g} kg fuel.")
    print(f"report: {path}")
    return 0


def energy_fit(args) -> int:
    from .debrief.build import code_version
    from .debrief.energy import study

    out = REPORTS / str(args.session_key)
    report = study(Session(args.session_key), args.fuel, code_version(), out)
    err = report["window_scores"]
    print(f"{report['fitted_cars']} fitted cars, {report['scored_windows']} held-out windows. "
          f"Speed MAE {err['joint']['mae_kph']:.2f} km/h "
          f"(local baseline {err['local_speed_gain']['mae_kph']:.2f}).")
    print(f"report: {out / 'energy_fit.json'}")
    return drag_check(args.session_key, out)


def drag_check(session_key, out) -> int:
    """Check S4's drag intervals against the power bound from untowed running above the MGU-K cutoff."""
    import pandas as pd

    from .models.drag_bound import MIN_KPH, per_car, runs

    table = runs(Session(session_key))
    if table.empty:
        print(f"drag bound: no untowed full-throttle run above {MIN_KPH:.0f} km/h")
        return 0
    table.to_csv(out / "drag_bound.csv", index=False)
    s4 = pd.read_csv(out / "energy_intervals.csv")
    s4 = s4[s4.quantity == "drag_m2"].set_index("driver").sim95_high
    print(f"drag bound from {len(table)} untowed runs above {MIN_KPH:.0f} km/h (report: {out / 'drag_bound.csv'})")
    for r in per_car(table).itertuples():
        upper = s4.get(r.driver, float("nan"))
        verdict = "S4 above the bound" if upper > r.bound_m2 else "S4 below the bound"
        mode = "Overtake allowed" if r.overtake_possible else "normal mode"
        print(f"  {r.driver}  CdA <= {r.bound_m2:.2f} m² ({mode}, {r.runs} run{'s' * (r.runs > 1)}); "
              f"S4 95% upper {upper:.2f}: {verdict}")
    return 0


def brakes(args) -> int:
    from .models.brakes import analyse

    try:
        rows = analyse(Session(args.session_key), args.driver, args.lap, args.fuel,
                       args.disc_half_distance, stint=args.stint)
    except ValueError as error:
        print(f"Brake analysis unavailable: {error}", file=sys.stderr)
        return 1
    selection = f"stint_{args.stint}" if args.stint is not None else f"lap_{args.lap}"
    path = REPORTS / str(args.session_key) / f"brakes_{args.driver}_{selection}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows.to_csv(path, index=False)
    print(f"{args.driver} {selection.replace('_', ' ')}, {len(rows)} sampled braking windows, "
          f"{args.fuel:g} kg assumed fuel per lap")
    if args.stint is not None:
        omitted = sorted(set(rows.attrs["green_laps"]) - set(rows.lap_number))
        print(f"{rows.lap_number.nunique()}/{len(rows.attrs['green_laps'])} green laps with at least one window")
        if omitted:
            print(f"Laps without supported windows: {omitted}")
        print(path)
        return 0
    summary = rows[["corner", "brake_entry_kph", "brake_exit_kph", "conditional_friction_low_mj",
                    "conditional_friction_high_mj", "gap_after"]].copy()
    summary["brake_shift_kj"] = 1000 * (rows.late_close_brake_high_mj - rows.fixed_corner_brake_high_mj)
    summary["incl_coast_shift_kj"] = 1000 * (rows.late_close_lift_high_mj - rows.fixed_corner_lift_high_mj)
    print(summary.round(2).to_string(index=False))
    print("Shifts compare upper wheel-work estimates for late wing closure and corner mode throughout.")
    print("Friction ranges assume negligible engine braking and tyre scrub. See the CSV for sampled boundaries.")
    print(path)
    return 0


def tyres(args) -> int:
    from .sim.stint import run

    try:
        predictions, result = run(Session(args.session_key), args.driver, args.stint, args.bench_races)
    except ValueError as error:
        print(f"S6 forecast unavailable: {error}", file=sys.stderr)
        return 1
    out = REPORTS / str(args.session_key)
    out.mkdir(parents=True, exist_ok=True)
    name = f"s6_{args.driver}_stint_{args.stint}"
    predictions.to_csv(out / f"{name}.csv", index=False)
    (out / f"{name}.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    change = result["pace_change_s"]
    print(f"{args.driver} stint {args.stint}, {result['training_laps']} prior laps, {result['scored_laps']} scored")
    print(f"20-lap forecast change: lap solver {change['simulated_s']:+.3f} s, "
          f"race pace {change['race_pace_s']:+.3f} s")
    observed = result["observed_span_change_s"]
    if observed["actual_s"] is not None:
        print(f"Across {result['observed_span_laps']} observed lap intervals: actual {observed['actual_s']:+.3f} s, "
              f"combined {observed['combined_s']:+.3f} s, race pace {observed['race_pace_s']:+.3f} s")
    print(out / f"{name}.json")
    return 0


def tyre_phases(args) -> int:
    from .models.corner_phases import analyse, stint_change

    try:
        rows = analyse(Session(args.session_key), args.driver, args.stint)
    except ValueError as error:
        print(f"Corner phases unavailable: {error}", file=sys.stderr)
        return 1
    path = REPORTS / str(args.session_key) / f"s6_phases_{args.driver}_stint_{args.stint}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows.to_csv(path, index=False)
    summary_path = path.with_stem(path.stem + "_change")
    stint_change(rows).to_csv(summary_path, index=False)
    print(summary_path)
    print(f"{args.driver} stint {args.stint}, {rows.lap_number.nunique()} green laps")
    print(rows.status.value_counts().to_string())
    print(path)
    return 0


def tyre_backtest(args) -> int:
    from functools import partial

    from .bench.stint_field import MODELS, field_test, fit_stop, race_traffic
    from .bench.tyres import MIN_BENCH_RACES

    if 0 < args.bench_races < MIN_BENCH_RACES:
        print(f"at least {MIN_BENCH_RACES} races per calibration and audit split are required", file=sys.stderr)
        return 1
    out = REPORTS / str(args.session_key)
    try:
        session = Session(args.session_key)
        stops, scored = field_test(session, args.exclude_driver, out,
                                   evaluate=partial(fit_stop, bench_races=args.bench_races), workers=args.workers)
        race_traffic(session).to_csv(out / "traffic_by_position.csv", index=False)
    except ValueError as error:
        print(f"Field comparison unavailable: {error}", file=sys.stderr)
        return 1
    print(f"{stops.status.eq('scored').sum()}/{len(stops)} stops scored, {len(scored)} matched laps")
    for model in MODELS:
        print(f"{model}: {(scored[model] - scored.actual_s).abs().median():.3f} s median absolute lap error")
    if "s6_interval_covers" in stops:
        tested = stops.s6_interval_covers.dropna()
        print(f"S6 95% interval covered {int(tested.sum())}/{len(tested)} stints observed across all 20 laps")
    print(out)
    return 0


def tyre_phase_backtest(args) -> int:
    from .bench.phase_stints import run
    from .bench.tyres import MIN_BENCH_RACES

    if args.bench_races < MIN_BENCH_RACES or args.workers < 1:
        print(f"Use at least {MIN_BENCH_RACES} races per split and at least one worker", file=sys.stderr)
        return 1
    out = REPORTS / str(args.session_key)
    try:
        summary = run(Session(args.session_key), out, args.bench_races, args.workers, args.driver)
    except ValueError as error:
        print(f"Tyre phase comparison unavailable: {error}", file=sys.stderr)
        return 1
    columns = ["group", "model", "issued", "stops", "scored_laps", "median_lap_error_s", "observed_20lap_stints",
               "tested_20lap_stints", "covered_20lap_stints", "median_interval_width_s"]
    print(summary[columns].round(3).to_string(index=False))
    print(out)
    return 0


def debrief(args) -> int:
    from .debrief.build import build, to_json

    s = Session(args.session_key)
    d = build(s, own=args.own_cars)
    gating = [c for c in d["checks"] if c["gating"] and not c["passed"]]
    if gating:
        for c in gating:
            print(f"FAIL  {c['name']:26} {c['detail']}")
        print("not published: a gating data check failed")
        return 1
    out = REPORTS / str(s.key)
    out.mkdir(parents=True, exist_ok=True)
    (out / "debrief.json").write_text(to_json(d))
    t = d["telemetry"]
    print(f"telemetry: {len(t['laps'])} cars, {t['green_laps']} green laps on a {t['dx']:g} m grid over "
          f"{t['L']:.0f} m; lap sim for {len(t['sims'])} {'drivers' if args.own_cars else 'teams'}")
    for f in d["summary"]:
        print("-", f["text"])
    return site(args)


def bench(args) -> int:
    from .bench import identifiability
    from .debrief.build import code_version

    if not args.energy_only:
        from .bench import state

        audit = state.run(quick=args.quick)
        print(f"S5 fuel: {audit['fuel_covered']}/{audit['fuel_scored']} scored lap intervals cover truth; "
              f"mean absolute error {audit['fuel_mae_kg']:.3f} kg")
        for phase, check in audit["phases"].items():
            print(f"S5 {phase}: {check['coverage']:.1%} pointwise coverage, error {check['mae_g']:.3f} g")
        if args.state_only or not audit["passed"]:
            return int(not audit["passed"])
    code = code_version()
    from .bench import energy as bench_energy

    study = bench_energy.run(quick=args.quick)
    for label, fit in (("windows", study), ("battery", study["battery"]), ("linked", study["linked"])):
        for quantity, groups in fit["quantities"].items():
            total = groups["all"]
            print(f"S4 {label} {quantity}: {total['covered_cars']}/{total['cars']} independent audit cars covered")
    pairs = study["family_pairs"]
    print(f"S4 same-engine drag differences: {pairs['covered_pairs']}/{pairs['pairs']} pairs covered, "
          f"error / stated {pairs['sd_z']:.2f}")
    if not args.quick:
        bench_energy.save(study, code)
    if args.energy_only:
        return int(any(not result["calibrated"] for fit in (study, study["battery"], study["linked"])
                       for group in fit["quantities"].values()
                       for result in group.values()) and not args.quick)
    results = identifiability.run(quick=args.quick)
    for model, world, label in (("grip", "confounders", "S3 grip"), ("grip", "line_error", "S3 + line"),
                                ("pace", "confounders", "race pace")):
        for name, sm in results[model][world].items():
            mark = "PASS" if sm["calibrated"] else "WIDE" if sm["sd_z"] < 1 else "FAIL"
            print(f"{mark}  {label:10} {name:12} 95% covers {100 * sm['cover_95']:.0f}%, "
                  f"error / stated {sm['sd_z']:.2f}, mean {sm['mean_z']:+.2f} SE ({sm['n']} estimates)")
    if args.quick:
        print("quick run: not saved")
        return 0
    commit = code["commit"] + ("+" if code["dirty"] else "")
    print(f"saved {identifiability.save(results, commit)} (measured on {commit})")
    return 0


def site(args) -> int:
    from .debrief.build import SCHEMA
    from .site import render

    debriefs = []
    for p in sorted(REPORTS.glob("*/debrief.json")):
        d = json.loads(p.read_text())
        if d.get("schema") == SCHEMA:
            debriefs.append(d)
        else:
            print(f"skipped {p.parent.name}: built by an older version, rebuild it with `parc-ferme debrief`")
    pages = render.write(SITE, debriefs)
    for p in pages:
        print(f"page: {p}")
    print(f"index: {SITE / 'index.html'}")
    return 0


def publish(args) -> int:
    from .paths import ROOT
    from .site.publish import PublishError
    from .site.publish import publish as push_site

    site(args)
    try:
        commit = push_site(SITE, ROOT)
    except PublishError as err:
        print(f"not published: {err}")
        return 1
    print("site unchanged, nothing to publish" if commit is None else f"published {commit[:7]} to gh-pages")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="parc-ferme")
    sub = p.add_subparsers(required=True)

    pi = sub.add_parser("ingest", help="download a session from OpenF1")
    pi.add_argument("session_key", type=int)
    pi.add_argument("--refresh", action="store_true", help="download tables already on disk again")
    pi.set_defaults(func=ingest)

    pc = sub.add_parser("check", help="run the data checks and warm-up analyses on a session")
    pc.add_argument("session_key", type=int)
    pc.add_argument("--overlay", nargs=2, default=("HAM", "LEC"), metavar=("A", "B"))
    pc.set_defaults(func=check)

    ps = sub.add_parser("sim", help="simulate the nominal 2026 car here and compare with a driver's best lap")
    ps.add_argument("session_key", type=int)
    ps.add_argument("--driver", default="HAM")
    ps.add_argument("--fuel", type=float, default=20.0, help="fuel load assumed for the compared lap [kg]")
    ps.add_argument("--two-track", action="store_true", help="run the four-wheel S2 envelope on the same line")
    ps.set_defaults(func=sim)

    backtest = sub.add_parser("barca-backtest", help="fit and score the Barcelona S6/S7 race-lap model")
    backtest.set_defaults(func=barca_backtest)
    paired = sub.add_parser("barca-paired", help="score S2, T2, the full lap and T1 braking on one shared line draw")
    paired.add_argument("--seed", type=int, required=True, help="line search sweep order")
    paired.set_defaults(func=barca_paired)
    field_draw = sub.add_parser("barca-field-draw", help="compare S2 models on a full-field roadmap draw")
    field_draw.add_argument("--seed", type=int, help="use the published page order when omitted")
    field_draw.set_defaults(func=barca_field_draw)
    draw_scores = sub.add_parser("barca-draw-scores", help="compare completed line draws on identical held-out laps")
    draw_scores.add_argument("seeds", type=int, nargs="+")
    draw_scores.set_defaults(func=barca_draw_scores)
    diagnosis = sub.add_parser("barca-t1-diagnosis", help="isolate braking and path errors on frozen Barcelona laps")
    diagnosis.add_argument("--seed", type=int, required=True)
    diagnosis.set_defaults(func=barca_t1_diagnosis)
    braking = sub.add_parser("barca-t1-braking", help="predict T1 braking from each lap's measured approach speed")
    braking.set_defaults(func=barca_t1_braking)
    hybrid = sub.add_parser("barca-hybrid", help="drive the full Barcelona hybrid lap and score its eleven sections")
    hybrid.add_argument("--plot", action="store_true", help="draw the section map and held-out time errors")
    hybrid.set_defaults(func=barca_hybrid)
    turn2 = sub.add_parser("barca-turn2", help="match QSS and score the MPCC corner controller at Barcelona Turn 2")
    turn2.add_argument("--plot", action="store_true", help="plot model and held-out speeds through Turn 2")
    turn2.set_defaults(func=barca_turn2)
    optimal = sub.add_parser("barca-energy", help="solve the energy-optimal Barcelona lap and attribute straight times")
    optimal.add_argument("--plot", action="store_true", help="write the per-driver mesh comparison figure")
    optimal.set_defaults(func=barca_energy)
    barca = sub.add_parser("barca-lap", help="simulate a lap with the fitted Barcelona S6/S7 setup")
    barca.add_argument("--driver", required=True, type=str.upper)
    barca.add_argument("--lap-number", required=True, type=int)
    barca.add_argument("--tyre-age", required=True, type=int, help="completed laps on this tyre set")
    barca.add_argument("--fuel", type=float, help="override the declining fuel assumption [kg]")
    barca.add_argument("--model", choices=("calibrated", "race", "fixed", "s6-s7", "current"), default="calibrated",
                       help="calibrated or previous race conditions, path only, previous S6/S7, or original team sim")
    barca.add_argument("--trace", help="write the simulated distance trace to a CSV file")
    barca.set_defaults(func=barca_lap)

    pg = sub.add_parser("grip", help="S3: each team's mechanical grip and downforce from corner speeds")
    pg.add_argument("session_key", type=int)
    pg.add_argument("--driver", default="HAM", help="driver whose lap the fitted car is compared with")
    pg.add_argument("--fuel", type=float, default=20.0, help="fuel load assumed for the compared lap [kg]")
    pg.set_defaults(func=grip)

    pt = sub.add_parser("tyres", help="S6: forecast a whole stint at the stop and audit it on paired synthetic races")
    pt.add_argument("session_key", type=int)
    pt.add_argument("--driver", required=True, type=str.upper)
    pt.add_argument("--stint", type=int, required=True)
    pt.add_argument("--bench-races", type=int, default=100, help="races per calibration and audit split per layout")
    pt.set_defaults(func=tyres)

    phases = sub.add_parser("tyre-phases", help="measure entry, apex and exit on green laps of a confirmed tyre stint")
    phases.add_argument("session_key", type=int)
    phases.add_argument("--driver", required=True, type=str.upper)
    phases.add_argument("--stint", required=True, type=int)
    phases.set_defaults(func=tyre_phases)

    brakes_parser = sub.add_parser("brakes", help="S7: bound braking work on a green lap or tyre stint")
    brakes_parser.add_argument("session_key", type=int)
    brakes_parser.add_argument("--driver", type=str.upper, required=True)
    selection = brakes_parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--lap", type=int)
    selection.add_argument("--stint", type=int, help="process each green lap on a confirmed tyre set")
    brakes_parser.add_argument("--fuel", type=float, default=20., help="assumed fuel on this lap [kg]")
    brakes_parser.add_argument("--disc-half-distance", type=float, metavar="METRES",
                               help="assumed brake-off distance for ventilation to halve excess front-disc heat")
    brakes_parser.set_defaults(func=brakes)

    pf = sub.add_parser("tyre-backtest", help="compare S6 with race pace at every recorded tyre change")
    pf.add_argument("session_key", type=int)
    pf.add_argument("--exclude-driver", type=str.upper, help="omit a driver previously used to develop the forecast")
    pf.add_argument("--bench-races", type=int, default=0,
                    help="races per calibration and audit split for each stop's 95%% interval (0 skips intervals)")
    pf.add_argument("--workers", type=int, default=1, help="stops evaluated in parallel processes")
    pf.set_defaults(func=tyre_backtest)

    phase_test = sub.add_parser("tyre-phase-backtest", help="test early-stop and phase-assisted S6 forecasts")
    phase_test.add_argument("session_key", type=int)
    phase_test.add_argument("--driver", type=str.upper, help="score only this driver's tyre changes")
    phase_test.add_argument("--bench-races", type=int, default=100, help="races per calibration and audit split")
    phase_test.add_argument("--workers", type=int, default=1, help="stops evaluated in parallel processes")
    phase_test.set_defaults(func=tyre_phase_backtest)

    gears = sub.add_parser("shifts", help="measure each team's gear ratios and what its upshifts give or cost")
    gears.add_argument("session_keys", type=int, nargs="*", help="every ingested session when none is named")
    gears.add_argument("--save", action="store_true", help="write the table the lap model reads")
    gears.set_defaults(func=shifts)

    foot = sub.add_parser("pedal", help="measure how drivers bring the power back after a corner, by circuit")
    foot.add_argument("session_keys", type=int, nargs="*", help="every ingested session when none is named")
    foot.set_defaults(func=pedal)

    pe = sub.add_parser("energy", help="S4: conditional wheel power on each driver's fastest green lap")
    pe.add_argument("session_key", type=int)
    pe.add_argument("--fuel", type=float, default=20.0, help="assumed fuel mass for every compared lap [kg]")
    pe.add_argument("--fit", action="store_true", help="fit across green laps and evaluate held-out speeds")
    pe.set_defaults(func=energy)

    pb = sub.add_parser("bench", help="identifiability bench: check every stated uncertainty against synthetic truth")
    pb.add_argument("--quick", action="store_true", help="a short run that isn't saved")
    only = pb.add_mutually_exclusive_group()
    only.add_argument("--state-only", action="store_true", help="audit S5 fuel and signed acceleration")
    only.add_argument("--energy-only", action="store_true", help="only calibrate and audit S4 on hidden strategies")
    pb.set_defaults(func=bench)

    pd_ = sub.add_parser("debrief", help="build a session's debrief and rebuild the site")
    pd_.add_argument("session_key", type=int)
    pd_.add_argument("--own-cars", action="store_true",
                     help="every driver's own car, from bench.profiles, in place of one fitted to this session")
    pd_.set_defaults(func=debrief)

    pw = sub.add_parser("site", help="rebuild the site from every debrief already built")
    pw.set_defaults(func=site)

    pp = sub.add_parser("publish", help="rebuild the site and push it to the gh-pages branch")
    pp.set_defaults(func=publish)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
