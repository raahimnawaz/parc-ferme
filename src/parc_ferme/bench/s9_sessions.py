"""S9 two-session bench: one parc-fermé car's drag and engine fitted across qualifying and race laps.

Step 1 of docs/barcelona-s9-two-session-plan.md. Parc fermé locks the car from qualifying to the race, so one drag
area and one engine offset per team must explain both sessions; only the battery plan differs. A qualifying lap
starts on a charged store and may end it empty; a race lap is charge-neutral and follows one of four families.

Each case is a synthetic field. Every team keeps its real clean-air laps and windows, gets an off-grid drag, a hidden
engine offset and air load, and the field shares one hidden race policy, sometimes at a position the candidates
don't include. The race family is chosen pooled across the field, as step 2 must; each team then gets its own drag
and engine. The same fit on race laps alone is the comparison, and qualifying alone calibrates the band step 2
compares race drags against.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from ..models.drag_bound import DETECTION_GAP_S
from ..session import Session
from ..sim.barcelona import load_setup
from ..sim.barcelona_backtest import split_laps
from ..sim.barcelona_energy import CAPS, QUALI_FUEL_KG, REFERENCE_FUEL, clean_laps, observed_windows, qualifying_windows
from ..sim.energy_attribution import exit_speeds
from ..sim.optimal_energy import EnergyLap

QUALIFYING, RACE = 11303, 11307
FINE = np.round(np.arange(.2, 1.26, .05), 3)
ENGINE_KW = np.arange(-35., 35.1, 5.)
LENGTHS = (100., 200., 300.)    # metres before each long-straight braking point
POWERS = (50., 100., 150.)      # super-clipping floor, kW
LONG_STRAIGHT_M = 300.
QUALI_TYRE_AGE = 1.
QUALI_CAP = 8.5
VARIANTS = (("optimum", 0., 0.), ("speed rule", 0., 0.), *(("cut", m, 0.) for m in LENGTHS),
            *(("clip", m, kw) for m in LENGTHS for kw in POWERS))
RACE_KEYS = [("race", f, m, kw, d, c) for (f, m, kw), d, c in product(VARIANTS, FINE, CAPS)]
QUALI_KEYS = [("qualifying", "optimum", 0., 0., d, c) for d, c in product(FINE, CAPS)]
TRUTHS = ((.425, 3.), (.575, 5.), (.725, 7.))   # off-grid drag area and race harvest cap
POLICIES = (("optimum", 0., 0.), ("speed rule", 0., 0.), ("cut", 200., 0.), ("cut", 150., 0.), ("cut", 250., 0.),
            ("clip", 200., 100.), ("clip", 150., 75.), ("clip", 250., 125.))
QUALI_CLIP = ("clip", 150., 100.)   # sensitivity only: qualifying laps that super-clip, as the first look suggests
FIELDS = {True: 10, False: 5}       # synthetic fields per race policy, engine and air hidden or known
SENSITIVITY_FIELDS = 10
DESIGNS = {"primary": ("train",), "secondary": ("train", "stint")}
NOISE_KPH = .6
UNSOLVED_KPH = 1e6   # finite, so the averaging product stays exact for every other lap
SEED = 20261221
GATE = dict(median_m2=.05, identified=.8)


def straight_ends(solver):
    """Braking points that end the long straights: straight-mode runs of at least LONG_STRAIGHT_M."""
    runs = np.flatnonzero(np.diff(np.r_[0, solver.active.astype(int), 0]))
    start, end = solver.line_knots[runs[::2]], solver.line_knots[runs[1::2]]
    return end[end - start >= LONG_STRAIGHT_M]


def before_braking(solver, length):
    """Mesh intervals within `length` metres before a long-straight braking point."""
    ends = straight_ends(solver)
    return ((solver.mid[:, None] >= ends - length) & (solver.mid[:, None] < ends)).any(axis=1)


def solve_policy(solver, session, family, length, power, drag, cap):
    mask = before_braking(solver, length) if family in ("cut", "clip") else None
    options = dict(threshold=family == "speed rule")
    if family == "cut":
        options["deploy_allowed"] = ~mask
    if family == "clip":
        options["harvest_floor_kw"] = power*mask
    if session == "qualifying":
        options["start_soc_mj"] = solver.store
    stats, trace = solver.solve(drag, cap, **options)
    if session == "race" and abs(stats["deploy_mj"] - stats["recover_mj"]) > 1e-5:
        raise ValueError("race lap did not close its battery balance")
    if family == "cut" and trace.electric_kw[mask].max() > .001:
        raise ValueError("deployment escaped the cut")
    if family == "clip" and (trace.electric_kw[mask] > .001 - power).any():
        raise ValueError("super clipping fell below its floor")
    return trace


def solve_bank(job):
    """Solve one policy across drags. A lap IPOPT can't find is listed, not solved: forced harvest can use up a
    small energy budget, and such a policy can't be run under that cap."""
    setup_path, session, family, length, power, cap, drags = job
    calibration, line, zones = load_setup(setup_path)
    fuel, age = ((QUALI_FUEL_KG, QUALI_TYRE_AGE) if session == "qualifying"
                 else (REFERENCE_FUEL, calibration.reference_age))
    solver = EnergyLap(calibration, line, zones, fuel, age)
    label = dict(session=session, family=family, length_m=length, power_kw=power, cap=cap)
    solved, unsolved = [], []
    for drag in drags:
        try:
            solved.append(solve_policy(solver, session, family, length, power, drag, cap).assign(**label, drag=drag))
        except RuntimeError as error:
            unsolved.append(dict(label, drag=drag, error=str(error).strip().splitlines()[-1]))
    print(f"{session} {family} {length:.0f} m {power:.0f} kW {cap} MJ: {len(solved)}/{len(drags)} drags solved",
          flush=True)
    return pd.concat(solved, ignore_index=True) if solved else None, unsolved


def build_bank(setup_path, out, workers):
    """Candidate race and qualifying policies on the drag grid, then the off-grid truth policies."""
    jobs = [(setup_path, "race", f, m, kw, cap, FINE) for (f, m, kw), cap in product(VARIANTS, CAPS)]
    jobs += [(setup_path, "qualifying", "optimum", 0., 0., cap, FINE) for cap in CAPS]
    truths = len(jobs)
    for drag, cap in TRUTHS:
        jobs += [(setup_path, "race", f, m, kw, cap, [drag]) for f, m, kw in POLICIES]
        jobs += [(setup_path, "qualifying", f, m, kw, QUALI_CAP, [drag])
                 for f, m, kw in (("optimum", 0., 0.), QUALI_CLIP)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(solve_bank, jobs))
    if any(missing for _, missing in results[truths:]):
        raise RuntimeError("a truth policy has no solved lap")
    bank = pd.concat([traces for traces, _ in results if traces is not None], ignore_index=True)
    unsolved = pd.DataFrame([row for _, missing in results for row in missing],
                            columns=["session", "family", "length_m", "power_kw", "cap", "drag", "error"])
    bank.to_parquet(out/"bank.parquet", index=False)
    unsolved.to_csv(out/"unsolved.csv", index=False)
    return bank, unsolved


def session_windows(setup, out, reuse):
    """Clean-air full-throttle windows: race laps clear of Overtake with their backtest split, and qualifying push
    laps flagged when the driver is one of the race's unseen drivers."""
    paths = out/"windows_race.parquet", out/"windows_qualifying.parquet"
    if reuse and all(p.exists() for p in paths):
        return tuple(pd.read_parquet(p) for p in paths)
    race = Session(RACE)
    split = split_laps(race)
    clean = clean_laps(race, detection_s=DETECTION_GAP_S)
    rows = observed_windows(race, setup).merge(clean[["driver", "lap_number", "team"]], on=["driver", "lap_number"])
    quali = qualifying_windows(Session(QUALIFYING), setup)
    quali["unseen"] = quali.driver.isin(split.driver[split.split == "driver"])
    for frame, path in zip((rows, quali), paths, strict=True):
        frame.to_parquet(path, index=False)
    return rows, quali


def predict(windows, setup, traces, keys, unsolved=frozenset()):
    """Exit speed of every window under each keyed policy, and its slope in engine power (km/h per kW). An unsolved
    policy gets an exit speed no fit can choose."""
    base, slope = [], []
    for key in keys:
        if key not in traces:
            if key not in unsolved:
                raise KeyError(f"policy missing from the bank: {key}")
            base.append(np.full(len(windows), UNSOLVED_KPH))
            slope.append(np.zeros(len(windows)))
            continue
        trace, drag = traces[key], key[4]
        base.append(exit_speeds(windows, trace, setup, drag))
        up, down = (exit_speeds(windows, trace, setup, drag, ice_offset_kw=kw) for kw in (35., -35.))
        slope.append((up - down)/70.)
    return np.stack(base, axis=1), np.stack(slope, axis=1)


def lap_costs(base, slope, laps, observed, n_policies):
    """Mean absolute exit error of each lap under every policy, drag, cap and engine offset."""
    err = np.abs(observed[:, None, None] - base[:, :, None] - slope[:, :, None]*ENGINE_KW)
    _, group, n = np.unique(laps, return_inverse=True, return_counts=True)
    mean = np.zeros((len(n), len(observed)))
    mean[group, np.arange(len(observed))] = 1./n[group]
    return (mean @ err.reshape(len(observed), -1)).reshape(len(n), n_policies, len(FINE), len(CAPS), len(ENGINE_KW))


def field_fit(race, quali, n_policies):
    """Pooled race policy, then each team's drag, engine offset and typical race cap.

    race and quali map team -> lap_costs. Every lap is one vote and picks its own cap. A team with no laps in
    either session isn't fitted; with no race laps it gets no race cap."""
    totals = {}
    for team in sorted(set(race) | set(quali)):
        total = np.zeros((n_policies, len(FINE), len(ENGINE_KW)))
        for costs in (race.get(team), quali.get(team)):
            if costs is not None:
                total = total + costs.min(axis=3).sum(axis=0)
        totals[team] = total
    pooled = sum(t.reshape(n_policies, -1).min(axis=1) for t in totals.values())
    v = int(np.argmin(pooled))
    fits = {}
    for team, total in totals.items():
        d, e = np.unravel_index(total[v].argmin(), total[v].shape)
        cap = int(race[team][:, v, d, :, e].mean(axis=0).argmin()) if team in race else None
        own = int(total.reshape(n_policies, -1).min(axis=1).argmin())
        fits[team] = (int(d), int(e), cap, own)
    return v, fits


def draw_field(rng, offset, policy, quali_policy, hidden, teams, windows, traces, setup, noise_kph=NOISE_KPH):
    """One synthetic field: each team's drag, cap, engine and air, and the exit speeds its race and qualifying
    windows would show, then with a bias per lap and noise per window (both of size noise_kph) and rounding to whole
    km/h.

    windows holds (rows, team -> window indices, lap labels) for the race, then qualifying. quali_policy is one
    policy for every team or a dict of them by team. The random stream is the same whatever it and noise_kph are, so
    a larger noise_kph scales the same draws."""
    truth, actual = {}, [np.empty(len(rows)) for rows, _, _ in windows]
    for i, team in enumerate(teams):
        drag, cap = TRUTHS[(i + offset) % len(TRUTHS)]
        engine, air = (rng.uniform(-35., 35.), rng.uniform(.85, 1.15)) if hidden else (0., 1.)
        truth[team] = drag, cap, engine, air
        quali = quali_policy[team] if isinstance(quali_policy, dict) else quali_policy
        keys = ("race", *policy, drag, cap), ("qualifying", *quali, drag, QUALI_CAP)
        for (rows, own, _), values, key in zip(windows, actual, keys, strict=True):
            if len(own[team]):
                values[own[team]] = exit_speeds(rows.iloc[own[team]], traces[key], setup, drag, ice_offset_kw=engine,
                                                aero_factor=air)
    observed = []
    for (_, _, laps), values in zip(windows, actual, strict=True):
        names, group = np.unique(laps, return_inverse=True)
        bias = rng.normal(0., noise_kph, len(names))[group]
        observed.append(np.rint(values + bias + rng.normal(0., noise_kph, len(values))))
    return truth, actual, observed


def audit(race_rows, quali_rows, setup, bank, unsolved):
    """Every synthetic field under both lap designs, scored for the joint, race-only and qualifying-only fits."""
    columns = ["session", "family", "length_m", "power_kw", "drag", "cap"]
    traces = {k: g for k, g in bank.groupby(columns)}
    missing = set(unsolved[columns].itertuples(index=False, name=None))
    base_r, slope_r = predict(race_rows, setup, traces, RACE_KEYS, missing)
    base_q, slope_q = predict(quali_rows, setup, traces, QUALI_KEYS, missing)
    lap_r = (race_rows.driver + ":" + race_rows.lap.astype(str)).to_numpy()
    lap_q = (quali_rows.driver + ":" + quali_rows.lap.astype(str)).to_numpy()
    teams = sorted(set(race_rows.team) | set(quali_rows.team))
    own_r = {t: np.flatnonzero(race_rows.team.to_numpy() == t) for t in teams}
    own_q = {t: np.flatnonzero(quali_rows.team.to_numpy() == t) for t in teams}
    seen_q = ~quali_rows.unseen.to_numpy()
    split = race_rows.split.to_numpy()
    rng = np.random.default_rng(SEED)
    cases = [(p, ("optimum", 0., 0.), hidden, False) for p in POLICIES for hidden in (True, False)
             for _ in range(FIELDS[hidden])]
    cases += [(("optimum", 0., 0.), QUALI_CLIP, True, True)]*SENSITIVITY_FIELDS
    windows = (race_rows, own_r, lap_r), (quali_rows, own_q, lap_q)
    records = []
    for case, (policy, quali_policy, hidden, sensitivity) in enumerate(cases):
        truth, (actual_r, _), (y_r, y_q) = draw_field(rng, case, policy, quali_policy, hidden, teams, windows, traces,
                                                      setup)
        for design, splits in DESIGNS.items():
            use_r = {t: own_r[t][np.isin(split[own_r[t]], splits)] for t in teams}
            use_q = {t: own_q[t][seen_q[own_q[t]]] for t in teams}
            race = {t: lap_costs(base_r[i], slope_r[i], lap_r[i], y_r[i], len(VARIANTS))
                    for t, i in use_r.items() if len(i)}
            quali = {t: lap_costs(base_q[i], slope_q[i], lap_q[i], y_q[i], 1) for t, i in use_q.items() if len(i)}
            for method, (r, q, n) in {"joint": (race, quali, len(VARIANTS)), "race only": (race, {}, len(VARIANTS)),
                                      "qualifying only": ({}, quali, 1)}.items():
                v, fits = field_fit(r, q, n)
                fitted = VARIANTS[v] if r else (None, np.nan, np.nan)
                for team, (d, e, cap, own) in fits.items():
                    drag, true_cap, engine, air = truth[team]
                    unseen = own_r[team][split[own_r[team]] == "driver"]
                    error = np.nan
                    if cap is not None and len(unseen):
                        j = (v*len(FINE) + d)*len(CAPS) + cap
                        pred = base_r[unseen, j] + ENGINE_KW[e]*slope_r[unseen, j]
                        error = float(np.mean(np.abs(pred - actual_r[unseen])))
                    records.append(dict(
                        case=case, design=design, method=method, family=policy[0], length_m=policy[1],
                        power_kw=policy[2], announced=policy in VARIANTS, hidden=hidden, sensitivity=sensitivity,
                        team=team, race_laps=len(np.unique(lap_r[use_r[team]])),
                        quali_laps=len(np.unique(lap_q[use_q[team]])),
                        truth_m2=drag, cap_mj=true_cap, engine_kw=engine, air=air, effective_m2=drag*air,
                        fitted_family=fitted[0], fitted_length_m=fitted[1], fitted_power_kw=fitted[2],
                        correct=float(fitted[0] == policy[0]) if r else np.nan,
                        team_correct=float(VARIANTS[own][0] == policy[0]) if team in r else np.nan,
                        fitted_m2=FINE[d], error_m2=FINE[d] - drag*air, nominal_error_m2=FINE[d] - drag,
                        fitted_kw=ENGINE_KW[e], engine_error_kw=ENGINE_KW[e] - engine, unseen_kph=error))
        print(f"case {case + 1}/{len(cases)}: {policy[0]} {policy[1]:.0f} m {policy[2]:.0f} kW"
              f"{' hidden' if hidden else ''}{' (qualifying clips)' if sensitivity else ''}", flush=True)
    return pd.DataFrame(records)


def summarise(trials):
    trials = trials.assign(policy=np.where(trials.announced, trials.family, trials.family + " (unannounced)"))
    fields = trials.groupby(["design", "hidden", "sensitivity", "policy", "method", "case"]).correct.first()
    identified = fields.groupby(level=[0, 1, 2, 3, 4]).agg(["size", "mean"]).rename(
        columns={"size": "fields", "mean": "identified"})
    abs_error = trials.assign(abs_m2=trials.error_m2.abs(), abs_kw=trials.engine_error_kw.abs())
    teams = abs_error.groupby(["design", "hidden", "sensitivity", "policy", "method"]).agg(
        team_fits=("team", "size"), median_m2=("abs_m2", "median"), p95_m2=("abs_m2", lambda x: x.quantile(.95)),
        nominal_median_m2=("nominal_error_m2", lambda x: x.abs().median()), engine_mae_kw=("abs_kw", "mean"),
        team_identified=("team_correct", "mean"), unseen_kph=("unseen_kph", "mean"))
    return identified.join(teams)


def verdict(trials):
    """The pre-registered step-1 gate on hidden fields of one lap design."""
    out = {}
    for design in DESIGNS:
        t = trials[(trials.design == design) & trials.hidden & ~trials.sensitivity]
        joint, race = t[t.method == "joint"], t[t.method == "race only"]
        paired = joint.merge(race[["case", "team"]], on=["case", "team"])
        result = dict(
            median_m2=float(joint.error_m2.abs().median()),
            identified=float(joint.groupby("case").correct.first().mean()),
            race_only_median_m2=float(race.error_m2.abs().median()),
            joint_median_m2_same_teams=float(paired.error_m2.abs().median()),
            race_only_identified=float(race.groupby("case").correct.first().mean()),
            fields=int(joint.case.nunique()), team_fits=len(joint), race_only_team_fits=len(race))
        result["passed"] = bool(result["median_m2"] <= GATE["median_m2"]
                                and result["identified"] >= GATE["identified"]
                                and result["joint_median_m2_same_teams"] < result["race_only_median_m2"]
                                and result["identified"] > result["race_only_identified"])
        out[design] = result
    return out


def bands(trials):
    """Qualifying-only drag error, 95th percentile per team: the band step 2 compares race drags against."""
    t = trials[(trials.design == "primary") & trials.hidden & ~trials.sensitivity
               & (trials.method == "qualifying only")]
    per_team = t.groupby("team").agg(quali_laps=("quali_laps", "first"),
                                     band_m2=("error_m2", lambda x: x.abs().quantile(.95)),
                                     median_m2=("error_m2", lambda x: x.abs().median()))
    per_team.loc["pooled"] = [np.nan, t.error_m2.abs().quantile(.95), t.error_m2.abs().median()]
    return per_team


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("setup", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--reuse", action="store_true", help="load the solved bank and windows from out")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    setup = load_setup(args.setup)
    race_rows, quali_rows = session_windows(setup, args.out, args.reuse)
    if args.reuse:
        bank, unsolved = pd.read_parquet(args.out/"bank.parquet"), pd.read_csv(args.out/"unsolved.csv")
    else:
        bank, unsolved = build_bank(args.setup, args.out, args.workers)
    trials = audit(race_rows, quali_rows, setup, bank, unsolved)
    trials.to_csv(args.out/"trials.csv", index=False)
    summary = summarise(trials)
    summary.to_csv(args.out/"summary.csv")
    bands(trials).to_csv(args.out/"bands.csv")
    result = verdict(trials)
    (args.out/"verdict.json").write_text(json.dumps(result, indent=2) + "\n")
    pd.set_option("display.width", 250)
    print(summary.round(3).to_string())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
