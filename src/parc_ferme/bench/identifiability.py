"""The identifiability bench: every reported quantity's stated uncertainty, checked against synthetic truth with the
confounders the real feed carries switched on.

`parc-ferme bench` runs it and writes RESULTS, which the debrief reads to say, for each quantity on the page,
whether the bench backs its intervals and what the session's estimates resolve. Full runs take a few minutes;
the tests run a short version on every commit.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from . import coverage as cv
from . import grip as grip_bench
from . import pace as pace_bench

RESULTS = Path(__file__).with_name("coverage.json")

GRIP_QUANTITIES = {"slow_corner": "Grip in slow corners", "fast_corner": "Grip in fast corners",
                   "mech": "Tyre grip (split)", "downforce": "Downforce (split)"}
PACE_QUANTITIES = {"lap": "Race pace, lap gap", "sectors": "Race pace, sector gaps"}


def _summaries(df: pd.DataFrame, key: str, groups: dict) -> dict:
    out = {}
    for name in groups:
        sel = df[key] == name if name != "sectors" else df[key].isin(["s1", "s2", "s3"])
        s = cv.summary(df[sel].z)
        out[name] = s | {"calibrated": cv.calibrated(s)}
    return out


def _field_car(f: pd.DataFrame) -> dict:
    """The field car over the bench races: its fitted mu and ClA against the mean team's [%], with how their stated
    standard errors compare, the fit's corner misfit, and the largest error in any corner's downforce share."""
    out = {"misfit_kph": float(f.rms_kph.median()), "w_err_max": float(f.w_err.max())}
    for q in ("mu", "cla"):
        err, se = f[f"{q}_err_pct"], f[f"{q}_se_pct"]
        out[q] = {"err_mean_pct": float(err.mean()), "err_sd_pct": float(err.std()),
                  "se_median_pct": float(se.median())} | cv.summary(err / se)
    return out


def run(quick: bool = False) -> dict:
    """Grip on synthetic races with every confounder (and on clean laps, which the model-error term rests on), and
    again with each corner off the sim's line by as much as the session's misfit implies, which the field car and
    its downforce shares carry; race pace on a 20-car field as close at the front as Barcelona's, with car-specific
    wear and stint offsets."""
    n_grip, n_clean, n_pace = (4, 3, 10) if quick else (30, 12, 40)
    grip_kw = {"laps": 25} if quick else {}
    grip_real = grip_bench.coverage(range(100, 100 + n_grip), **grip_kw)
    grip_clean = grip_bench.coverage(range(200, 200 + n_clean), grip_bench.CLEAN, **grip_kw)
    grip_line = grip_bench.coverage(range(100, 100 + n_grip), grip_bench.LINE_ERROR, **grip_kw)
    field = pace_bench.field()
    pace_real = pace_bench.coverage(range(100, 100 + n_pace), cars=field)
    return {
        "grip": {"confounders": _summaries(grip_real, "param", GRIP_QUANTITIES),
                 "clean": _summaries(grip_clean, "param", GRIP_QUANTITIES),
                 "line_error": _summaries(grip_line, "param", GRIP_QUANTITIES),
                 "line_error_sd": grip_bench.LINE_ERROR.corner_sd,
                 "field_car": {"confounders": _field_car(grip_real.attrs["field"]),
                               "clean": _field_car(grip_clean.attrs["field"]),
                               "line_error": _field_car(grip_line.attrs["field"])},
                 "races": n_grip, "teams": int(grip_real.team.nunique())},
        "pace": {"confounders": _summaries(pace_real, "param", PACE_QUANTITIES),
                 "races": n_pace, "cars": len(field)},
    }


def save(results: dict, commit: str) -> Path:
    doc = {"commit": commit, "generated_utc": datetime.now(UTC).strftime("%Y-%m-%d %H:%M")} | results
    RESULTS.write_text(json.dumps(doc, indent=1) + "\n")
    return RESULTS


def load() -> dict | None:
    return json.loads(RESULTS.read_text()) if RESULTS.exists() else None


def _worse(benches: list) -> dict | None:
    """Of several bench summaries for one quantity, the one to quote: a failing one first, then the widest errors."""
    benches = [b for b in benches if b]
    return min(benches, key=lambda b: (b["calibrated"], -b["sd_z"])) if benches else None


def session_rows(results: dict | None, grip_rel: pd.DataFrame, pace_cars: pd.DataFrame, pace_ref: str) -> list[dict]:
    """One row per reported quantity: what the bench says of its intervals, and what this session resolves. Grip
    rows quote the worse of the bench with every confounder and the same with the session's line error on top."""
    rows = []

    def add(model, name, label, bench, est, se, unit):
        rows.append(_row(model, name, label, bench, est, se, unit))

    g = (results or {}).get("grip", {})
    for q, label in GRIP_QUANTITIES.items():
        add("S3", q, label, _worse([g.get(w, {}).get(q) for w in ("confounders", "line_error")]),
            grip_rel[f"{q}_pct"].to_numpy(), grip_rel[f"{q}_se"].to_numpy(), "%")
    p = (results or {}).get("pace", {}).get("confounders", {})
    others = pace_cars[pace_cars.driver != pace_ref]
    add("pace", "lap", PACE_QUANTITIES["lap"], p.get("lap"), others.lap.to_numpy(), others.lap_se.to_numpy(), "s")
    est = pd.concat([others[s] for s in ("s1", "s2", "s3")]).to_numpy()
    se = pd.concat([others[f"{s}_se"] for s in ("s1", "s2", "s3")]).to_numpy()
    add("pace", "sectors", PACE_QUANTITIES["sectors"], p.get("sectors"), est, se, "s")
    return rows


def _row(model, name, label, bench, est, se, unit, groups=None) -> dict:
    ok = bool(bench and bench["calibrated"])
    return {"model": model, "quantity": name, "label": label, "unit": unit,
            "bench_cover_95": None if not bench else bench["cover_95"],
            "bench_sd_z": None if not bench else bench["sd_z"], "calibrated": ok,
            "status": cv.resolution(est, se, ok, groups), "median_se": float(pd.Series(se).median()),
            "spread": float(pd.Series(est).std()) if len(est) > 1 else 0.0}


def _relative(estimate: np.ndarray, se: np.ndarray, groups: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Each estimate minus its group's mean, with the mean's own uncertainty (independent estimates)."""
    rel, rel_se = np.empty(len(estimate)), np.empty(len(estimate))
    for g in np.unique(groups):
        k = groups == g
        m = k.sum()
        rel[k] = estimate[k] - estimate[k].mean()
        rel_se[k] = np.sqrt(se[k]**2 * (1 - 2/m) + np.sum(se[k]**2) / m**2)
    return rel, rel_se


def drag_rows(intervals: list[dict], team_of: dict, families: dict, car_bench: dict | None,
              pair_bench: dict | None) -> list[dict]:
    """S4's effective straight-mode drag area: each car against the field, and against the cars that share its
    engine, whose combustion power cancels. The calibrated 95% intervals become standard errors."""
    family_of = {team: family for family, teams in families.items() for team in teams}
    d = pd.DataFrame(intervals)
    d["family"] = d.driver.map(team_of).map(family_of)
    d["se"] = (d.sim95_high - d.sim95_low) / (2 * cv.Z95)
    rows = []
    est, se = _relative(d.estimate.to_numpy(), d.se.to_numpy(), np.zeros(len(d)))
    rows.append(_row("S4", "drag", "Drag area, each car", car_bench, est, se, "m²"))
    shared = d[d.family.notna() & d.family.duplicated(keep=False)]
    if len(shared):
        groups = shared.family.to_numpy()
        est, se = _relative(shared.estimate.to_numpy(), shared.se.to_numpy(), groups)
        rows.append(_row("S4", "drag_family", "Drag area against same-engine cars", pair_bench, est, se, "m²",
                         groups))
    return rows
