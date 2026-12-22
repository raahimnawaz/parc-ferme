"""Diagnose the Barcelona S9 engine floor without changing the two-session decision rule.

Run against the same setup and cached policy bank as s9_step2. Keep the original
holdout intact when deleting training zones. A zero-offset control still refits
the drag, harvest caps and qualifying clipping. All comparisons are exploratory.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from ..sim.barcelona_energy import CAPS
from .s9_rule import QUALI_ALL, QUALI_VARIANTS, field_fits, label, layout, load_predictions
from .s9_sessions import ENGINE_KW, FINE, RACE_KEYS, VARIANTS, lap_costs, predict
from .s9_step2 import DESIGN, laps_used, residuals


def fit_subset(data, *, race=True, qualifying=True, omit=(), only=None, zero=False):
    """Profile the same field after dropping specified observations from training only."""
    r, q = data["race_rows"], data["quali_rows"]
    where = layout(r, q)
    costs = []
    br, sr, bq, sq = data["predictions"]
    for rows, enabled, use, laps, base, slope, variants in (
            (r, race, where["use_r"][DESIGN], where["lap_r"], br, sr, VARIANTS),
            (q, qualifying, where["use_q"], where["lap_q"], bq, sq, QUALI_VARIANTS)):
        mask = enabled & ~rows.zone.isin(omit).to_numpy()
        if only is not None:
            mask &= rows.zone.isin(only).to_numpy()
        per_team = {}
        for team, indices in use.items():
            idx = use[team] = indices[mask[indices]]
            if not len(idx):
                continue
            loss = lap_costs(base[idx], slope[idx], laps[idx], rows.exit_kph.to_numpy()[idx], len(variants))
            if zero:
                loss[..., ENGINE_KW != 0] = np.inf
            per_team[team] = loss
        costs.append(per_team)
    unseen = {t: (br[i], sr[i], r.exit_kph.to_numpy()[i]) for t, i in where["held"].items() if len(i)}
    if not costs[1]:
        # field_fits reads the qualifying grid shape from its first team. Zero laps add zero cost.
        shape = (0, len(QUALI_VARIANTS), len(FINE), len(CAPS), len(ENGINE_KW))
        costs[1][next(iter(costs[0]))] = np.empty(shape)
    # Swap the scoring rows without changing the training sample or fitting to final stints.
    late = {}
    for team in costs[0]:
        idx = np.flatnonzero((r.split == "stint") & (r.team == team))
        if len(idx):
            late[team] = br[idx], sr[idx], r.exit_kph.to_numpy()[idx]
    fits = field_fits(*costs, unseen)
    final = field_fits(*costs, late)
    np.testing.assert_array_equal(final["cost"], fits["cost"])
    fits.update(final_mae=final["heldout"], final_windows=sum(len(y) for _, _, y in late.values()))
    return where, ({DESIGN: costs[0]}, costs[1], unseen), fits


def profile(name, where, costs, fits, v):
    """Count strict boundary minima separately from ties and measure finite changes at the floor."""
    race, quali, unseen = costs
    fitted = fits["fitted"]
    engines, drags, margins = [], [], []
    for team, fit in fitted.items():
        d, e = fit[v]
        engines.append(ENGINE_KW[e])
        drags.append(FINE[d])
        joint = np.zeros((len(FINE), len(ENGINE_KW)))
        if team in race[DESIGN]:
            joint += race[DESIGN][team][:, v].min(axis=2).sum(axis=0)
        if team in quali:
            # Allow the team to switch between the optimum and the shared qualifying clip.
            q = quali[team].min(axis=3).sum(axis=0)
            joint += np.minimum(q[0], q[fits["paired"][v]])
        curve = joint.min(axis=0)
        margins.append(curve[1:].min()-curve[0])
    held = sum(len(y) for t, (_, _, y) in unseen.items() if t in race[DESIGN])
    return dict(sample=name, policy=label(VARIANTS[v]), laps=laps_used(where), teams=len(fitted),
                floor=engines.count(ENGINE_KW[0]), strict_floor=int((np.array(margins) > 1e-7).sum()),
                ceiling=engines.count(ENGINE_KW[-1]), median_kw=np.median(engines), median_drag=np.median(drags),
                train_mae=fits["cost"][v]/laps_used(where), scored=held, unseen_mae=fits["heldout"][v],
                final_windows=fits["final_windows"], final_mae=fits["final_mae"][v])


def motor_test(data, zones, scale):
    """Rerun each affected exit integration with less positive electric power, preserving harvest.

    This is a sensitivity of open windows, not a charge-balanced alternative lap.
    Keep unsolved policies unavailable and copy all inputs so the baseline is reusable.
    """
    predictions = []
    for phase, keys, j in (("race", RACE_KEYS, 0), ("quali", QUALI_ALL, 2)):
        base, slope = (x.copy() for x in data["predictions"][j:j+2])
        rows = data[phase+"_rows"]
        mask = rows.zone.isin(zones).to_numpy()
        solved = [i for i, k in enumerate(keys) if k in data["traces"]]
        traces = {}
        for i in solved:
            key = keys[i]
            trace = data["traces"][key]
            kw = trace.electric_kw
            traces[key] = trace.assign(electric_kw=np.where(kw > 0, scale*kw, kw))
        changed = predict(rows[mask], data["setup"], traces, [keys[i] for i in solved])
        for dst, src in zip((base, slope), changed, strict=True):
            dst[np.ix_(mask, solved)] = src
        predictions.extend((base, slope))
    return tuple(predictions)


def audit(data, out):
    """Vary one assumption at a time, scoring the original policies on the same unseen drivers."""
    out.mkdir(parents=True, exist_ok=True)
    for rows in (data["race_rows"], data["quali_rows"]):
        if not np.allclose(rows.track_m, data["setup"][1].length, rtol=0., atol=.01):
            raise ValueError("Reference line differs from the cached windows")
    where, costs, fits = fit_subset(data)
    winner = int(fits["cost"].argmin())
    results = [profile("original", where, costs, fits, v) for v in range(len(VARIANTS))]
    tables = []
    for name, kw in [("original", {}), ("fixed 400 kW", dict(zero=True)), ("race", dict(qualifying=False)),
                     ("qualifying", dict(race=False)), ("zone 1 alone", dict(only=[1])),
                     ("omit 5 and 11", dict(omit=[5, 11])),
                     *((f"omit {z}", dict(omit=[z])) for z in sorted(data["race_rows"].zone.unique()))]:
        if kw:
            where, costs, fits = fit_subset(data, **kw)
            results.extend(profile(name, where, costs, fits, v) for v in sorted({0, 1, winner}))
        if name in ("original", "fixed 400 kW"):
            for v in sorted({0, 1, winner}):
                res = residuals(fits, costs, where, data, v)
                table = res.groupby(["session", "zone"]).residual.agg(
                    windows="size", observed_minus_fit="mean", mae=lambda a: a.abs().mean())
                tables.append(table.reset_index().assign(sample=name, policy=label(VARIANTS[v])))
    changed = motor_test(data, (5, 11), .5)
    original = data["predictions"]
    for name, predictions in (("half motor race", changed[:2]+original[2:]),
                              ("half motor qualifying", original[:2]+changed[2:]),
                              ("half motor both", changed)):
        modified = dict(data, predictions=predictions)
        where, costs, fits = fit_subset(modified)
        results.extend(profile(name, where, costs, fits, v) for v in sorted({0, 1, winner}))
        res = residuals(fits, costs, where, modified, winner)
        table = res.groupby(["session", "zone"]).residual.agg(
            windows="size", observed_minus_fit="mean", mae=lambda a: a.abs().mean())
        tables.append(table.reset_index().assign(sample=name, policy=label(VARIANTS[winner])))
    # Can the same intervention explain the overspeed with the engine held at nominal power?
    where, costs, fits = fit_subset(dict(data, predictions=changed), zero=True)
    results.extend(profile("half motor both fixed 400 kW", where, costs, fits, v) for v in sorted({0, 1, winner}))
    pd.DataFrame(results).to_csv(out/"profiles.csv", index=False)
    pd.concat(tables, ignore_index=True).to_csv(out/"zones.csv", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("setup", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    audit(load_predictions(args.setup, args.bank, True, 1), args.out)
