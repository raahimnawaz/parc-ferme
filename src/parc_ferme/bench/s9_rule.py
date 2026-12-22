"""S9 step 2's decision rule, measured on simulated fields before any real lap.

Step 1 (s9_sessions) measured drag and race-family calls. Step 2 of docs/barcelona-s9-two-session-plan.md turns them
into a verdict: not energy-optimal, optimal (super clipping included), or can't tell. Simulated fields with known race
and qualifying policies show how often each version of the rule gives each verdict. Bands and thresholds come from one
set of fields and verdict rates from a second set on another seed, all with engine and air hidden. Each team's
qualifying laps may run the optimum or the field's clip (the owner's amendment of 12-21), and the same fields re-run
step 1's gate with qualifying truths that clip.
"""

import argparse
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from ..sim.barcelona import load_setup
from .s9_sessions import (
    CAPS,
    COLUMNS,
    DESIGNS,
    ENGINE_KW,
    FINE,
    LENGTHS,
    NOISE_KPH,
    POLICIES,
    POWERS,
    QUALI_CAP,
    QUALI_CLIP,
    RACE_KEYS,
    TRUTHS,
    VARIANTS,
    check_recharge,
    draw_field,
    lap_costs,
    predict,
    session_windows,
    solve_bank,
)

QUALI_VARIANTS = (("optimum", 0., 0.), *(("clip", m, kw) for m in LENGTHS for kw in POWERS))
QUALI_ALL = [("qualifying", f, m, kw, d, c) for (f, m, kw), d, c in product(QUALI_VARIANTS, FINE, CAPS["qualifying"])]
CANDIDATES = {"plan": 1, "super clipping": len(QUALI_VARIANTS)}   # qualifying variants a fit may choose from
# The owner's amendment (12-21): each team's qualifying laps run the optimum or the field's pooled clip.
QUALI_MODEL = "super clipping"
OPTIMAL = ("optimum", "clip")   # step 2 counts the optimum and super clipping as optimal
OPTIMAL_RACE = np.array([family in OPTIMAL for family, _, _ in VARIANTS])
# Qualifying truths: 150 m and 250 m/75 kW aren't on the candidate grid; "mixed" has alternate teams clip at 150 m.
QUALI_TRUTHS = (QUALI_VARIANTS[0], QUALI_CLIP, ("clip", 200., 100.), ("clip", 250., 75.), "mixed")
NEW_QUALI_TRUTHS = QUALI_TRUTHS[2:4]   # truth laps the step 1 bank doesn't have
ARMS = list(product(POLICIES, QUALI_TRUTHS))
FIELDS_PER_ARM = 100
# Earlier models used 20261222-20261225; these fields are fresh for the one with each session's own rules.
SEEDS = {"bands": 20261227, "evaluation": 20261228}
RULES = ("as written", "pooled band", "cost gap", "cost gap, optimum threshold")
MIN_TEAMS = 7
LEVEL = .95
# Half the allowed false rate: on 200 fresh optimum fields the rate itself carries +-1.5% sampling error.
OPTIMUM_LEVEL = .975
FALSE_RATE = .05


def label(policy):
    if policy == "mixed":
        return policy
    family, length, power = policy
    return family if family in ("optimum", "speed rule") else (
        f"{family} {length:.0f} m" + (f" {power:.0f} kW" if family == "clip" else ""))


def build_quali_bank(setup_path, session, out, workers):
    """Qualifying laps that super-clip before the long-straight braking points, on the drag grid and caps."""
    jobs = [(setup_path, session, f, m, kw, cap, FINE)
            for (f, m, kw), cap in product(QUALI_VARIANTS[1:], CAPS["qualifying"])]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(solve_bank, jobs))
    bank = pd.concat([traces for traces, _ in results if traces is not None], ignore_index=True)
    check_recharge(bank)
    unsolved = pd.DataFrame([row for _, missing in results for row in missing], columns=[*COLUMNS, "error"])
    bank.to_parquet(out/"bank_quali_clip.parquet", index=False)
    unsolved.to_csv(out/"unsolved_quali_clip.csv", index=False)
    return bank, unsolved


def build_quali_truths(setup_path, session, out, workers):
    """Qualifying truth laps the step 1 bank doesn't have, at each truth drag on a full store."""
    jobs = [(setup_path, session, f, m, kw, QUALI_CAP, [drag]) for (f, m, kw), (drag, _) in
            product(NEW_QUALI_TRUTHS, TRUTHS)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(solve_bank, jobs))
    if any(missing for _, missing in results):
        raise RuntimeError("a qualifying truth has no solved lap")
    bank = pd.concat([traces for traces, _ in results], ignore_index=True)
    bank.to_parquet(out/"bank_quali_truths.parquet", index=False)
    return bank


def quali_truths(arm, teams):
    """Each team's qualifying policy in a truth arm: one policy for all, or alternate teams clipping at 150 m."""
    if arm == "mixed":
        return {t: QUALI_CLIP if i % 2 else QUALI_VARIANTS[0] for i, t in enumerate(teams)}
    return dict.fromkeys(teams, arm)


def team_choice(best):
    """Each team's qualifying variant: the optimum or the field's clip, whichever fits that team better. The clip is
    pooled over the field, one per leading index (race variant); with no clip candidates every team runs the optimum.

    best maps team -> cost of each qualifying variant on its last axis, already minimised over drag and engine.
    Returns the clip (0 when there is none), each team's choice and the field's cost, over the leading axes. Ties go
    to the optimum, so a team without qualifying laps never moves the clip."""
    stack = np.stack(list(best.values()))   # teams, ..., qualifying variants
    if stack.shape[-1] == 1:
        choice = np.zeros(stack.shape[:-1], int)
        return choice[0], dict(zip(best, choice, strict=True)), stack[..., 0].sum(axis=0)
    pooled = np.minimum(stack[..., :1], stack[..., 1:]).sum(axis=0)
    clip = pooled.argmin(axis=-1) + 1
    with_clip = np.take_along_axis(stack, np.broadcast_to(clip[..., None], (*stack.shape[:-1], 1)), axis=-1)[..., 0]
    choice = np.where(stack[..., 0] <= with_clip, 0, clip)
    cost = np.take_along_axis(pooled, clip[..., None] - 1, axis=-1)[..., 0]
    return clip, dict(zip(best, choice, strict=True)), cost


def field_fits(race, quali, unseen):
    """Every fit step 2 needs on one field.

    race and quali map team -> lap costs (laps, variants, drags, caps, engines); unseen maps team -> (base, slope,
    observed) of its unseen drivers' race windows, columns in RACE_KEYS order. For each race variant every team's
    qualifying laps run the optimum or the field's clip (team_choice), with one drag and engine across sessions;
    team_cost is each team's share of each variant's cost."""
    shape, n_race, n_quali = (len(FINE), len(ENGINE_KW)), len(VARIANTS), next(iter(quali.values())).shape[1]
    teams = sorted(set(race) | set(quali))
    totals_r = {t: race[t].min(axis=3).sum(axis=0) if t in race else np.zeros((n_race, *shape)) for t in teams}
    totals_q = {t: quali[t].min(axis=3).sum(axis=0) if t in quali else np.zeros((n_quali, *shape)) for t in teams}
    joint = {t: (totals_r[t][:, None] + totals_q[t][None]).reshape(n_race, n_quali, -1) for t in teams}
    best = {t: j.min(axis=2) for t, j in joint.items()}
    paired, choice, cost = team_choice(best)
    fitted = {t: np.array([np.unravel_index(j[v, choice[t][v]].argmin(), shape) for v in range(n_race)])
              for t, j in joint.items()}
    q, q_choice, _ = team_choice({t: totals_q[t].reshape(n_quali, -1).min(axis=1) for t in quali})
    errors, count = np.zeros(n_race), 0
    for t, (base, slope, observed) in unseen.items():
        if t not in race:
            continue
        for v, (d, e) in enumerate(fitted[t]):
            j = (v*len(FINE) + d)*len(CAPS["race"]) + race[t][:, v, d, :, e].mean(axis=0).argmin()
            errors[v] += np.abs(base[:, j] + ENGINE_KW[e]*slope[:, j] - observed).sum()
        count += len(observed)
    return dict(
        cost=cost, paired=paired, quali_choice=choice, fitted=fitted,
        team_cost={t: np.take_along_axis(b, choice[t][:, None], axis=1)[:, 0] for t, b in best.items()},
        race_cost=sum(totals_r[t].reshape(n_race, -1).min(axis=1) for t in race),
        race_drag={t: FINE[totals_r[t].reshape(n_race, -1).argmin(axis=1)//len(ENGINE_KW)] for t in race},
        quali_variant=int(q),
        quali_drag={t: FINE[totals_q[t][int(q_choice[t])].argmin()//len(ENGINE_KW)] for t in quali},
        heldout=errors/count if count else np.full(n_race, np.nan))


def verdicts(fits, band):
    """Step 2's verdict on one field under each rule, and what decided it.

    band holds the band fields' calibration: 'team' (team -> qualifying drag band, m²), 'weights' and 'pooled' for
    the pooled band, 'gap_not' and 'gap_optimal' for the cost gap, and 'gap_not_optimum', the 'not optimal'
    threshold set at OPTIMUM_LEVEL on fields whose race runs the optimum itself."""
    cost, heldout = fits["cost"], fits["heldout"]
    win = int(cost.argmin())
    optimal = bool(OPTIMAL_RACE[win])
    best_optimal = int(np.flatnonzero(OPTIMAL_RACE)[cost[OPTIMAL_RACE].argmin()])
    best_not = int(np.flatnonzero(~OPTIMAL_RACE)[cost[~OPTIMAL_RACE].argmin()])
    # As written: a winner that isn't optimal is tested against the optimum itself; an optimal winner against the
    # best variant that isn't.
    rival = best_not if optimal else 0
    claim = "optimal" if optimal else "not optimal"
    beats = bool(heldout[win] < heldout[rival])   # no unseen windows (NaN) never beats
    race_drag, quali_drag = fits["race_drag"], fits["quali_drag"]
    teams = [t for t in race_drag if t in quali_drag]
    shift = {v: np.array([race_drag[t][v] - quali_drag[t] for t in teams]) for v in (win, rival)}
    within = np.array([band["team"][t] for t in teams])
    count = int(np.sum((np.abs(shift[win]) <= within) & (np.abs(shift[rival]) > within)))
    weights = np.array([band["weights"][t] for t in teams])
    pooled = {v: abs(weights @ s/weights.sum()) for v, s in shift.items()}
    gap = cost[best_optimal] - cost[best_not]
    by_gap = {}
    for rule, threshold in (("cost gap", band["gap_not"]), ("cost gap, optimum threshold", band["gap_not_optimum"])):
        if gap > threshold and heldout[best_not] < heldout[best_optimal]:
            by_gap[rule] = "not optimal"
        elif -gap > band["gap_optimal"] and heldout[best_optimal] < heldout[best_not]:
            by_gap[rule] = "optimal"
        else:
            by_gap[rule] = "can't tell"
    return ({"as written": claim if count >= MIN_TEAMS and beats else "can't tell",
             "pooled band": claim if pooled[win] <= band["pooled"] < pooled[rival] and beats else "can't tell",
             **by_gap},
            dict(winner=label(VARIANTS[win]), teams_inside=count, pooled_winner_m2=pooled[win],
                 pooled_rival_m2=pooled[rival], gap=gap, heldout_beats=beats))


def layout(race_rows, quali_rows):
    """Which windows each fit uses: every team's race and qualifying windows, lap labels, each lap design's race
    windows, seen drivers' qualifying windows and unseen drivers' race windows."""
    teams = sorted(set(race_rows.team) | set(quali_rows.team))
    own_r = {t: np.flatnonzero(race_rows.team.to_numpy() == t) for t in teams}
    own_q = {t: np.flatnonzero(quali_rows.team.to_numpy() == t) for t in teams}
    split, seen = race_rows.split.to_numpy(), ~quali_rows.unseen.to_numpy()
    return dict(
        teams=teams, own_r=own_r, own_q=own_q,
        lap_r=(race_rows.driver + ":" + race_rows.lap.astype(str)).to_numpy(),
        lap_q=(quali_rows.driver + ":" + quali_rows.lap.astype(str)).to_numpy(),
        use_r={design: {t: own_r[t][np.isin(split[own_r[t]], splits)] for t in teams}
               for design, splits in DESIGNS.items()},
        use_q={t: own_q[t][seen[own_q[t]]] for t in teams},
        held={t: own_r[t][split[own_r[t]] == "driver"] for t in teams})


def field_costs(y_r, y_q, where, predictions):
    """Lap costs of one field's observed race and qualifying exit speeds: race laps by lap design and team, seen
    drivers' qualifying laps by team, and unseen drivers' race windows as (base, slope, observed)."""
    base_r, slope_r, base_q, slope_q = predictions
    quali = {t: lap_costs(base_q[i], slope_q[i], where["lap_q"][i], y_q[i], len(QUALI_VARIANTS))
             for t, i in where["use_q"].items() if len(i)}
    unseen = {t: (base_r[i], slope_r[i], y_r[i]) for t, i in where["held"].items() if len(i)}
    race = {design: {t: lap_costs(base_r[i], slope_r[i], where["lap_r"][i], y_r[i], len(VARIANTS))
                     for t, i in use.items() if len(i)} for design, use in where["use_r"].items()}
    return race, quali, unseen


def laps_used(where, design):
    """Laps the fit scores: the design's race laps and seen drivers' qualifying laps."""
    race = sum(len(np.unique(where["lap_r"][i])) for i in where["use_r"][design].values())
    return race + sum(len(np.unique(where["lap_q"][i])) for i in where["use_q"].values())


def errors_per_lap(records, data, design):
    """Each simulated field's best-fit error per lap in one design, with the owner's qualifying model, km/h."""
    laps = laps_used(layout(data["race_rows"], data["quali_rows"]), design)
    return np.array([r["fits"]["cost"].min()/laps for r in records
                     if (r["design"], r["candidates"]) == (design, QUALI_MODEL)])


def observed_fits(costs):
    """field_fits of one field's lap costs, per lap design and qualifying candidate set."""
    race, quali, unseen = costs
    return {(design, name): field_fits(race[design], {t: c[:, :n] for t, c in quali.items()}, unseen)
            for design in race for name, n in CANDIDATES.items()}


def simulate(seed, data, fields_per_arm, noise_kph=NOISE_KPH):
    """Fits of every simulated field, per lap design and qualifying candidate set. data is load_predictions' result."""
    race_rows, quali_rows = data["race_rows"], data["quali_rows"]
    where = layout(race_rows, quali_rows)
    teams = where["teams"]
    windows = (race_rows, where["own_r"], where["lap_r"]), (quali_rows, where["own_q"], where["lap_q"])
    rng = np.random.default_rng(seed)
    records = []
    for field, (policy, quali_policy) in enumerate(arm for arm in ARMS for _ in range(fields_per_arm)):
        quali_truth = quali_truths(quali_policy, teams)
        truth, _, (y_r, y_q) = draw_field(rng, field, policy, quali_truth, True, teams, windows, data["traces"],
                                          data["setup"], data["sessions"], noise_kph)
        for (design, name), fits in observed_fits(field_costs(y_r, y_q, where, data["predictions"])).items():
            records.append(dict(field=field, policy=policy, quali_policy=quali_policy, quali_truth=quali_truth,
                                design=design, candidates=name, truth=truth, fits=fits))
        if (field + 1) % 400 == 0:
            print(f"seed {seed}: field {field + 1}/{len(ARMS)*fields_per_arm}", flush=True)
    return records


def calibrate(records):
    """Bands and thresholds from the band fields, per lap design and qualifying candidate set."""
    groups = defaultdict(list)
    for r in records:
        groups[r["design"], r["candidates"]].append(r)
    out = {}
    for key, group in groups.items():
        errors, shifts, fields, gaps = defaultdict(list), defaultdict(list), [], defaultdict(list)
        for r in group:
            fits = r["fits"]
            for t, d in fits["quali_drag"].items():
                drag, _, _, air = r["truth"][t]
                errors[t].append(abs(d - drag*air))
            if r["policy"] in VARIANTS:   # the pooled band is calibrated where the right variant is a candidate
                v = VARIANTS.index(r["policy"])
                shift = {t: fits["race_drag"][t][v] - fits["quali_drag"][t] for t in fits["race_drag"]}
                fields.append(shift)
                for t, s in shift.items():
                    shifts[t].append(s)
            cost = fits["cost"]
            gap = cost[OPTIMAL_RACE].min() - cost[~OPTIMAL_RACE].min()
            gaps["not"].append(gap) if r["policy"][0] in OPTIMAL else gaps["optimal"].append(-gap)
            if r["policy"][0] == "optimum":
                gaps["optimum"].append(gap)
        weights = {t: 1/max(np.mean(np.square(s)), 1e-6) for t, s in shifts.items()}
        pooled = [abs(sum(weights[t]*s for t, s in f.items())/sum(weights[t] for t in f)) for f in fields]
        out[key] = dict(team={t: float(np.quantile(e, LEVEL)) for t, e in errors.items()},
                        weights={t: float(w) for t, w in weights.items()}, pooled=float(np.quantile(pooled, LEVEL)),
                        gap_not=max(0., float(np.quantile(gaps["not"], LEVEL))),
                        gap_optimal=max(0., float(np.quantile(gaps["optimal"], LEVEL))),
                        gap_not_optimum=max(0., float(np.quantile(gaps["optimum"], OPTIMUM_LEVEL))))
    return out


def judge(records, bands):
    rows = []
    for r in records:
        verdict, detail = verdicts(r["fits"], bands[r["design"], r["candidates"]])
        for rule, v in verdict.items():
            rows.append(dict(field=r["field"], design=r["design"], candidates=r["candidates"], rule=rule,
                             race=label(r["policy"]), qualifying=label(r["quali_policy"]),
                             optimal=r["policy"][0] in OPTIMAL, verdict=v, **detail))
    return pd.DataFrame(rows)


def rates(table):
    """False and correct verdict shares per lap design, candidate set and rule."""
    def summary(t):
        right, wrong = t[t.optimal], t[~t.optimal]
        return pd.Series(dict(
            false_not_optimal=(right.verdict == "not optimal").mean(),
            false_not_on_optimum=(t[t.race == "optimum"].verdict == "not optimal").mean(),
            false_optimal=(wrong.verdict == "optimal").mean(),
            detects=(wrong.verdict == "not optimal").mean(), confirms=(right.verdict == "optimal").mean(),
            cant_tell=(t.verdict == "can't tell").mean(),
            correct=(t.verdict == np.where(t.optimal, "optimal", "not optimal")).mean(), fields=float(len(t))))
    return table.groupby(["design", "candidates", "rule"]).apply(summary, include_groups=False).reset_index()


def arm_shares(table):
    """Share of each verdict per lap design, candidate set, rule and truth arm."""
    return (table.groupby(["design", "candidates", "rule", "race", "qualifying"]).verdict.value_counts(normalize=True)
            .unstack(fill_value=0.))


def choose(table):
    """With the owner's qualifying model: at most 5% false verdicts each way, and at most 5% 'not optimal' where the
    race runs the optimum itself (the first run's class rate hid 12-15% there behind easy super-clipping fields); then
    the most correct verdicts. Ties go to the simpler rule, then race training laps alone."""
    ok = table[(table.candidates == QUALI_MODEL) & (table.false_not_optimal <= FALSE_RATE)
               & (table.false_optimal <= FALSE_RATE) & (table.false_not_on_optimum <= FALSE_RATE)]
    if ok.empty:
        return None
    ranked = ok.assign(rank_rule=ok.rule.map(RULES.index), rank_design=ok.design.map(list(DESIGNS).index))
    best = ranked.sort_values(["correct", "rank_rule", "rank_design"], ascending=[False, True, True]).iloc[0]
    return {k: (v.item() if hasattr(v, "item") else v) for k, v in best[table.columns].items()}


def gate(records):
    """Step 1's measures again, per qualifying candidate set and qualifying truth, and how often each team's
    qualifying family (optimum or clip) is named, which is reported but not gated."""
    rows = []
    for r in records:
        fits = r["fits"]
        win, race_win = int(fits["cost"].argmin()), int(fits["race_cost"].argmin())
        for t, (drag, _, _, air) in r["truth"].items():
            quali_named = (QUALI_VARIANTS[fits["quali_choice"][t][win]][0] == r["quali_truth"][t][0]
                           if t in fits["quali_drag"] else np.nan)   # only teams with qualifying laps
            rows.append(dict(field=r["field"], design=r["design"], candidates=r["candidates"],
                             qualifying=label(r["quali_policy"]), team=t,
                             joint_m2=FINE[fits["fitted"][t][win][0]] - drag*air,
                             race_m2=fits["race_drag"][t][race_win] - drag*air if t in fits["race_drag"] else np.nan,
                             joint_named=VARIANTS[win][0] == r["policy"][0],
                             race_named=VARIANTS[race_win][0] == r["policy"][0], quali_named=quali_named))
    teams = pd.DataFrame(rows)

    def summary(t):
        both = t.dropna(subset=["race_m2"])
        fields = t.groupby("field")[["joint_named", "race_named"]].first()
        return pd.Series(dict(median_m2=t.joint_m2.abs().median(), median_m2_same_teams=both.joint_m2.abs().median(),
                              race_only_median_m2=both.race_m2.abs().median(), named=fields.joint_named.mean(),
                              race_only_named=fields.race_named.mean(),
                              quali_named=t.quali_named.astype(float).mean()))
    split = teams.groupby(["design", "candidates", "qualifying"]).apply(summary, include_groups=False)
    pooled = teams.assign(qualifying="all").groupby(["design", "candidates", "qualifying"]).apply(
        summary, include_groups=False)
    return pd.concat([split, pooled]).sort_index()


def policy_costs(bank):
    """Lap time each simulated race policy loses to the optimum at the same drag and budget."""
    race = bank[bank.session == "race"]
    rows = []
    for drag, cap in TRUTHS:
        lap = race[(race.drag == drag) & (race.cap == cap)].groupby(["family", "length_m", "power_kw"]).dt_s.sum()
        rows += [dict(policy=label(p), point=f"{drag} m², {cap:g} MJ", lost_s=lap[p] - lap[POLICIES[0]])
                 for p in POLICIES]
    return pd.DataFrame(rows).pivot(index="policy", columns="point", values="lost_s")


def load_predictions(setup_path, out, reuse, workers):
    """Step 1's windows and every candidate's predicted exit speeds, from the race bank, the qualifying clips (solved
    unless reused) and the qualifying truth laps (solved if missing)."""
    setup = load_setup(setup_path)
    race_rows, quali_rows, sessions = session_windows(setup, out, True)
    if reuse:
        clip, clip_unsolved = pd.read_parquet(out/"bank_quali_clip.parquet"), pd.read_csv(out/"unsolved_quali_clip.csv")
    else:
        clip, clip_unsolved = build_quali_bank(setup_path, sessions["qualifying"], out, workers)
    truth_path = out/"bank_quali_truths.parquet"
    quali_truth_laps = (pd.read_parquet(truth_path) if reuse and truth_path.exists()
                        else build_quali_truths(setup_path, sessions["qualifying"], out, workers))
    bank = pd.concat([pd.read_parquet(out/"bank.parquet"), clip, quali_truth_laps], ignore_index=True)
    unsolved = pd.concat([pd.read_csv(out/"unsolved.csv"), clip_unsolved], ignore_index=True)
    traces = {k: g for k, g in bank.groupby(COLUMNS)}
    missing = set(unsolved[COLUMNS].itertuples(index=False, name=None))
    predictions = (*predict(race_rows, setup, sessions, traces, RACE_KEYS, missing),
                   *predict(quali_rows, setup, sessions, traces, QUALI_ALL, missing))
    return dict(setup=setup, sessions=sessions, race_rows=race_rows, quali_rows=quali_rows, bank=bank,
                clip_unsolved=clip_unsolved, traces=traces, predictions=predictions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("setup", type=Path)
    parser.add_argument("out", type=Path, help="step 1's output folder: its windows, bank and unsolved laps")
    parser.add_argument("--reuse", action="store_true",
                        help="load the qualifying super-clipping and truth laps from out (truth laps solve if missing)")
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--fields", type=int, default=FIELDS_PER_ARM, help="simulated fields per truth arm")
    parser.add_argument("--evaluation-seed", type=int, default=SEEDS["evaluation"])
    args = parser.parse_args()
    data = load_predictions(args.setup, args.out, args.reuse, args.workers)
    bank, clip_unsolved = data["bank"], data["clip_unsolved"]
    seeds = dict(SEEDS, evaluation=args.evaluation_seed)
    with ProcessPoolExecutor(len(seeds)) as pool:
        jobs = {name: pool.submit(simulate, seed, data, args.fields) for name, seed in seeds.items()}
        simulated = {name: job.result() for name, job in jobs.items()}
    bands = calibrate(simulated["bands"])
    table = judge(simulated["evaluation"], bands)
    summary = rates(table)
    choice = choose(summary)
    arms = arm_shares(table)
    table.to_csv(args.out/"rule_verdicts.csv", index=False)
    summary.to_csv(args.out/"rule_rates.csv", index=False)
    arms.to_csv(args.out/"rule_arms.csv")
    gate(simulated["evaluation"]).to_csv(args.out/"rule_gate.csv")
    policy_costs(bank).to_csv(args.out/"policy_costs.csv")
    (args.out/"rule_bands.json").write_text(json.dumps({" | ".join(k): v for k, v in bands.items()}, indent=1) + "\n")
    errors = {d: errors_per_lap(simulated["evaluation"], data, d) for d in DESIGNS}
    (args.out/"rule_choice.json").write_text(json.dumps(
        dict(choice=choice, unsolved_quali=len(clip_unsolved),
             simulated_kph={d: [float(e.min()), float(e.max())] for d, e in errors.items()}), indent=2) + "\n")
    pd.set_option("display.width", 250)
    print(summary.round(3).to_string(index=False))
    print(json.dumps(choice, indent=2))


if __name__ == "__main__":
    main()
