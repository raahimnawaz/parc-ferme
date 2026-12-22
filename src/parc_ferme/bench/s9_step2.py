"""S9 step 2 on the real Barcelona laps: does the race deployment match the energy optimum?

docs/barcelona-s9-two-session-plan.md fixed the rule before any real lap was fit, and bench/s9_rule.py measured it on
simulated fields. The field is fitted once with each race variant, each team's qualifying laps running the optimum or
the field's clip; then the best variant that isn't optimal is compared with the best one that is, by summed lap error
against a threshold and by unseen drivers' race windows. The stages run in this order, none before the one before:

check        the best fit's error per lap, and nothing about its family. The threshold assumes the simulator's noise.
recalibrate  only when the real laps sit above the simulated range: both noise terms are scaled until the simulated
             median error per lap matches the real one, and the calibration is re-run at that noise.
verdict      the rule's verdict, every race variant's fit, each team's fit (descriptive only) and residuals by zone.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..sim.barcelona_energy import CAPS
from .s9_rule import (
    FIELDS_PER_ARM,
    OPTIMAL_RACE,
    QUALI_MODEL,
    QUALI_VARIANTS,
    SEEDS,
    arm_shares,
    calibrate,
    field_costs,
    judge,
    label,
    layout,
    load_predictions,
    observed_fits,
    rates,
    simulate,
    verdicts,
)
from .s9_sessions import ENGINE_KW, FINE, NOISE_KPH, VARIANTS

DESIGN, RULE = "primary", "cost gap, optimum threshold"   # chosen on simulated fields (rule_choice.json)
SIMULATED_KPH = (.9, 3.3)   # best-fit error per lap on simulated fields, as the plan states it
MATCH_SEED, MATCH_FIELDS = 20261226, 3   # noise matching runs its own fields, 3 per truth arm at every scale
MATCH_STEPS, MAX_SCALE = 8, 64.
STAGES = ("check", "recalibrate", "verdict")


def laps_used(where, design=DESIGN):
    """Laps the fit scores: the design's race laps and seen drivers' qualifying laps."""
    race = sum(len(np.unique(where["lap_r"][i])) for i in where["use_r"][design].values())
    return race + sum(len(np.unique(where["lap_q"][i])) for i in where["use_q"].values())


def error_per_lap(fits, laps):
    """The best fit's summed lap error per lap, km/h, whichever race variant it is."""
    return float(fits["cost"].min()/laps)


def real_field(data):
    """The real laps' layout, lap costs and fit, in the chosen lap design with the owner's qualifying model."""
    where = layout(data["race_rows"], data["quali_rows"])
    costs = field_costs(data["race_rows"].exit_kph.to_numpy(float), data["quali_rows"].exit_kph.to_numpy(float),
                        where, data["predictions"])
    return where, costs, observed_fits(costs)[DESIGN, QUALI_MODEL]


def simulated_errors(data, laps, noise_kph, fields_per_arm=MATCH_FIELDS, seed=MATCH_SEED):
    """Best-fit error per lap of simulated fields at one noise size, in the chosen design and qualifying model."""
    records = simulate(seed, data["race_rows"], data["quali_rows"], data["setup"], data["traces"],
                       data["predictions"], fields_per_arm, noise_kph)
    return np.array([error_per_lap(r["fits"], laps) for r in records
                     if (r["design"], r["candidates"]) == (DESIGN, QUALI_MODEL)])


def match_noise(target, median_at, steps=MATCH_STEPS, max_scale=MAX_SCALE):
    """The scale on both noise terms at which median_at(scale), the simulated median error per lap, reaches target,
    from below at 1x: doubled until it brackets target, then bisected. The same draws at every scale keep median_at
    smooth."""
    low, high = 1., 2.
    while median_at(high) < target:
        if high >= max_scale:
            raise RuntimeError(f"simulated error per lap stays below {target:.2f} km/h up to {max_scale:g}x noise")
        low, high = high, 2*high
    for _ in range(steps):
        mid = (low + high)/2
        low, high = (mid, high) if median_at(mid) < target else (low, mid)
    return (low + high)/2


def recalibrate(data, laps, target, fields_per_arm):
    """Both noise terms scaled to match the real error per lap, then the bands re-run there and the evaluation fields
    judged with them."""
    tried = {}

    def median_at(scale):
        tried[scale] = float(np.median(simulated_errors(data, laps, scale*NOISE_KPH)))
        print(f"noise x{scale:.4f}: simulated median {tried[scale]:.3f} km/h per lap", flush=True)
        return tried[scale]

    scale = match_noise(target, median_at)
    matched = simulated_errors(data, laps, scale*NOISE_KPH)
    simulated = {name: simulate(seed, data["race_rows"], data["quali_rows"], data["setup"], data["traces"],
                                data["predictions"], fields_per_arm, scale*NOISE_KPH)
                 for name, seed in SEEDS.items()}
    bands = calibrate(simulated["bands"])
    noise = dict(target_kph=target, scale=scale, noise_kph=scale*NOISE_KPH, median_kph=float(np.median(matched)),
                 range_kph=[float(matched.min()), float(matched.max())],
                 tried={f"{k:.4f}": v for k, v in tried.items()})
    return noise, bands, judge(simulated["evaluation"], bands)


def stage_inputs(stage, out):
    """What a stage needs from the ones before it: nothing for check, then check's result; stops if it is missing."""
    path = out/"step2_check.json"
    if stage == "check":
        return {}
    if not path.exists():
        raise SystemExit(f"run the check stage first: {path} is missing")
    check = json.loads(path.read_text())
    if stage == "recalibrate" and not check["recalibrate"]:
        raise SystemExit("the real laps sit inside the simulated range, so the calibration stands as it is")
    if stage == "verdict" and check["recalibrate"] and not (out/"step2_bands.json").exists():
        raise SystemExit("the real laps sit above the simulated range: run the recalibrate stage first")
    return check


def residuals(fits, costs, where, data, v, design=DESIGN):
    """Observed minus fitted exit speed of every window the fit scores, under race variant v: each team's drag,
    engine and qualifying choice, and each lap's own cap, as the fit chose them."""
    base_r, slope_r, base_q, slope_q = data["predictions"]
    race, quali, _ = costs
    frames = []
    for t in sorted(fits["fitted"]):
        d, e = fits["fitted"][t][v]
        for session, cost, index, labels, base, slope, rows, variant in (
                ("race", race[design].get(t), where["use_r"][design][t], where["lap_r"], base_r, slope_r,
                 data["race_rows"], v),
                ("qualifying", quali.get(t), where["use_q"][t], where["lap_q"], base_q, slope_q, data["quali_rows"],
                 fits["quali_choice"][t][v])):
            if cost is None:
                continue
            _, group = np.unique(labels[index], return_inverse=True)
            column = (variant*len(FINE) + d)*len(CAPS) + cost[:, variant, d, :, e].argmin(axis=1)[group]
            frames.append(rows.iloc[index][["driver", "lap", "zone", "phase", "entry_m"]].assign(
                session=session, team=t, lap_label=labels[index], observed=rows.exit_kph.to_numpy()[index],
                fitted=base[index, column] + ENGINE_KW[e]*slope[index, column]))
    out = pd.concat(frames, ignore_index=True)
    return out.assign(residual=out.observed - out.fitted)


def contributions(res):
    """Each window's share of the fit's cost: its absolute residual over the number of windows in its lap."""
    return res.residual.abs()/res.groupby(["team", "session", "lap_label"]).residual.transform("size")


def zone_table(res_optimal, res_not):
    """Residuals by session and zone under the best optimal and best not-optimal variants, and each zone's share of
    the cost gap between them; the shares sum to the field's gap."""
    keys = ["session", "zone", "phase"]
    parts = [res.assign(share=contributions(res)).groupby(keys).agg(
        **{f"{name}_mean_kph": ("residual", "mean"), f"{name}_cost_kph": ("share", "sum")})
        for name, res in (("optimal", res_optimal), ("not_optimal", res_not))]
    table = parts[0].join(parts[1])
    table.insert(0, "windows", res_optimal.groupby(keys).size())
    return table.assign(gap_kph=table.optimal_cost_kph - table.not_optimal_cost_kph).reset_index()


def variant_table(fits):
    """Every race variant's field cost and unseen drivers' error, and the qualifying clip it pairs with."""
    return pd.DataFrame([dict(
        variant=label(variant), optimal=bool(OPTIMAL_RACE[v]), cost_kph=float(fits["cost"][v]),
        heldout_kph=float(fits["heldout"][v]),
        qualifying_clip=label(QUALI_VARIANTS[int(fits["paired"][v])]) if fits["paired"][v] else "none",
        teams_clipping=sum(int(c[v] != 0) for c in fits["quali_choice"].values()))
        for v, variant in enumerate(VARIANTS)])


def team_table(fits, where, v, best_optimal, best_not, design=DESIGN):
    """Each team's fit under race variant v, descriptive only (the plan never picks a family per team), and how much
    its laps favour the best not-optimal variant over the best optimal one (positive: not optimal fits better)."""
    rows = []
    for t in sorted(fits["fitted"]):
        d, e = fits["fitted"][t][v]
        edge = d in (0, len(FINE) - 1) or e in (0, len(ENGINE_KW) - 1)
        rows.append(dict(
            team=t, race_laps=len(np.unique(where["lap_r"][where["use_r"][design][t]])),
            quali_laps=len(np.unique(where["lap_q"][where["use_q"][t]])), unseen_windows=len(where["held"][t]),
            drag_m2=FINE[d], engine_kw=ENGINE_KW[e], grid_edge=bool(edge),
            qualifying=label(QUALI_VARIANTS[fits["quali_choice"][t][v]]),
            race_only_m2=fits["race_drag"][t][v] if t in fits["race_drag"] else np.nan,
            quali_only_m2=fits["quali_drag"].get(t, np.nan),
            gap_kph=float(fits["team_cost"][t][best_optimal] - fits["team_cost"][t][best_not])))
    return pd.DataFrame(rows)


def verdict(fits, band, costs, where, data):
    """The rule's verdict on the real field, with what decided it and the tables behind it."""
    decided, detail = verdicts(fits, band)
    cost, heldout = fits["cost"], fits["heldout"]
    win = int(cost.argmin())
    best_optimal = int(np.flatnonzero(OPTIMAL_RACE)[cost[OPTIMAL_RACE].argmin()])
    best_not = int(np.flatnonzero(~OPTIMAL_RACE)[cost[~OPTIMAL_RACE].argmin()])
    res = {v: residuals(fits, costs, where, data, v) for v in {win, best_optimal, best_not}}
    for v, r in res.items():   # the residuals must rebuild the fit's own cost
        if not np.isclose(contributions(r).sum(), cost[v]):
            raise AssertionError(f"residuals of {label(VARIANTS[v])} don't rebuild its cost")
    result = dict(
        verdict=decided[RULE], rule=RULE, design=DESIGN, qualifying_model=QUALI_MODEL,
        threshold_kph=band["gap_not_optimum"], optimal_threshold_kph=band["gap_optimal"],
        winner=label(VARIANTS[win]), best_optimal=label(VARIANTS[best_optimal]),
        best_not_optimal=label(VARIANTS[best_not]), gap_kph=float(detail["gap"]),
        heldout_best_optimal_kph=float(heldout[best_optimal]), heldout_best_not_optimal_kph=float(heldout[best_not]),
        superseded_rules={r: v for r, v in decided.items() if r != RULE}, teams_inside=detail["teams_inside"])
    tables = dict(variants=variant_table(fits), teams=team_table(fits, where, win, best_optimal, best_not),
                  zones=zone_table(res[best_optimal], res[best_not]),
                  residuals=pd.concat([r.assign(variant=label(VARIANTS[v])) for v, r in res.items()]))
    return result, tables


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("setup", type=Path)
    parser.add_argument("out", type=Path, help="step 1's output folder, holding the rule's calibration")
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("--fields", type=int, default=FIELDS_PER_ARM,
                        help="recalibration: simulated fields per truth arm")
    args = parser.parse_args()
    check = stage_inputs(args.stage, args.out)
    data = load_predictions(args.setup, args.out, True, 1)
    where, costs, fits = real_field(data)
    laps = laps_used(where)
    pd.set_option("display.width", 250)
    if args.stage == "check":
        error = error_per_lap(fits, laps)
        result = dict(error_per_lap_kph=error, laps=laps, simulated_kph=list(SIMULATED_KPH),
                      recalibrate=bool(error > SIMULATED_KPH[1]))
        (args.out/"step2_check.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
        return
    if args.stage == "recalibrate":
        noise, bands, table = recalibrate(data, laps, check["error_per_lap_kph"], args.fields)
        summary = rates(table)
        (args.out/"step2_noise.json").write_text(json.dumps(noise, indent=2) + "\n")
        (args.out/"step2_bands.json").write_text(
            json.dumps({" | ".join(k): v for k, v in bands.items()}, indent=1) + "\n")
        summary.to_csv(args.out/"step2_rates.csv", index=False)
        arm_shares(table).to_csv(args.out/"step2_arms.csv")
        print(json.dumps({k: v for k, v in noise.items() if k != "tried"}, indent=2))
        print(summary.round(3).to_string(index=False))
        return
    bands_path = args.out/("step2_bands.json" if check["recalibrate"] else "rule_bands.json")
    band = json.loads(bands_path.read_text())[f"{DESIGN} | {QUALI_MODEL}"]
    result, tables = verdict(fits, band, costs, where, data)
    result.update(error_per_lap_kph=check["error_per_lap_kph"], bands=bands_path.name)
    (args.out/"step2_verdict.json").write_text(json.dumps(result, indent=2) + "\n")
    for name, table in tables.items():
        table.to_csv(args.out/f"step2_{name}.csv", index=False)
    print(json.dumps(result, indent=2))
    for name in ("variants", "teams", "zones"):
        print(tables[name].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
