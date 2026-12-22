"""Practice-only driver profiles and opt-in full-lap predictions for five circuits."""

import json
import pickle
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree

from ..circuit import load_circuit
from ..paths import DATA, REPORTS
from ..sim.qualifying import Entry, solve_flying_lap

# Circuit ID, FP3, qualifying, map rotation from registered east/north GeoJSON.
TRACKS = {
    "Barcelona": (15, 11302, 11303, 0.01102),
    "Spielberg": (19, 11310, 11311, 0.00229),
    "Budapest": (4, 11337, 11338, 0.02265),
    "Monza": (39, 11356, 11357, -0.00127),
    "Mexico": (65, 11399, 11400, -0.00095),
}
CACHE = REPORTS / "pace-transfer"
DEST = REPORTS / "driver-weekends"
GRIP = Path(__file__).with_name("qualifying_grip.json")


def field_level(name, path=GRIP):
    """The circuit's field grip from FP3 corner speeds, or 1 where FP3 has not identified it."""
    return (json.loads(path.read_text())["circuits"][name]["level"] or 1.0) if path.exists() else 1.0


def previous_profiles(name, source):
    """Only completed events can supply a prior. Barcelona qualifying precedes the archived race."""
    if name == "Barcelona" or not source.is_file():
        return {}
    data = json.loads(source.read_text())
    if data["session"]["key"] != 11307:
        raise ValueError("wrong archived event")
    teams = {z["team"]: z for z in data["grip"]["teams"]}
    prior = {}
    for team in data["profiles"]["teams"]:
        baseline = team.get("field")
        grip = teams.get(team["team"])
        if not baseline or not grip:
            continue
        for car in team["drivers"]:
            code = car["code"]
            b = car["field"].get("budget")
            burns = [
                x["burn"][1] for x in data["state_fit"]["drivers"].get(code, []) if x["phase"] == "green" and x["burn"]
            ]
            if not b or not burns:
                continue
            prior[team["team"], code] = dict(
                slow=grip["slow_corner_pct"],
                fast=grip["fast_corner_pct"],
                sigma=max(grip["slow_corner_se"], grip["fast_corner_se"]),
                burn=float(np.median(burns)),
                corner=b["corners"] - baseline["corners"],
                straight=b["straights"] - baseline["straights"],
                matches=car["field"]["laps"],
            )
    return prior


def prepare(name, cache=CACHE, source=REPORTS / "11307/debrief.json"):
    """Read the practice split only. The target session key is reserved for scoring."""
    circuit, p, _, rotation = TRACKS[name]
    folder = DATA / "sessions" / str(p)
    if not (folder / "drivers.parquet").exists():
        folder = cache / "sessions" / str(p)
    line = pickle.loads((cache / f"{name}.pkl").read_bytes())
    laps = pd.read_csv(cache / f"{p}-laps.csv")
    samples = pd.read_parquet(cache / f"{p}-samples.parquet")
    assert laps.phase.eq("P").all() and laps.session.eq(p).all()
    roster = pd.read_parquet(folder / "drivers.parquet").drop_duplicates("driver_number")
    wx = pd.read_parquet(folder / "weather.parquet").sort_values("date")
    angle = np.deg2rad(wx.wind_direction)
    east, north = (np.sin(angle) * wx.wind_speed).mean(), (np.cos(angle) * wx.wind_speed).mean()
    weather = dict(
        wind_ms=np.hypot(east, north),
        direction=np.rad2deg(np.arctan2(east, north)),
        rotation=rotation,
        rho=laps.rho.median(),
        air=wx.air_temperature.median(),
        track=wx.track_temperature.median(),
    )
    c = load_circuit(circuit, 2026)
    error, i = cKDTree(np.c_[line.x, line.y]).query(c.corners[["x_m", "y_m"]])
    labels = [
        "T" + str(num) + str(letter or "") for num, letter in zip(c.corners.number, c.corners.letter, strict=True)
    ]
    markers = dict(zip(labels, line.s[i], strict=True))
    corners = {int(label[1:]): pos for label, pos in markers.items() if label[1:].isdigit()}
    assert error.max() < 15 and np.all(np.diff(line.s[i]) > 0)
    # Refine tight bends and include all apex markers in the solver grid.
    marks = np.r_[0.0, line.s[i], line.length]
    nodes = []
    for start, end in zip(marks[:-1], marks[1:], strict=True):
        coarse = np.linspace(start, end, int(np.ceil((end - start) / 19)) + 1)
        nodes.extend(coarse[:-1])
        mids = 0.5 * (coarse[:-1] + coarse[1:])
        nodes.extend(mids[np.interp(mids, line.s, abs(line.kappa)) > 0.011])
    s = np.r_[np.sort(nodes), line.length]
    schedules = {}
    for (code, lap), g in samples.groupby(["driver", "lap_number"]):
        # Prevent position jitter or isolated braking samples from dominating a decision.
        z = np.array([np.interp(s, g.s, g[k], period=line.length) for k in ["v", "throttle", "brake", "near"]])
        z[1:3] /= 100
        schedules[code, lap] = z
    rows = {}
    for code, a in laps.groupby("driver"):
        pick = a.sort_values("lap_time").head(3)
        rows[code] = np.stack([schedules[code, r.lap_number] for r in pick.itertuples()])
    field = np.median(np.stack([np.median(z[:, :3], axis=0) for z in rows.values()]), axis=0)
    curve = abs(np.interp(s, line.s, line.kappa, period=line.length)) > 0.006
    prior = previous_profiles(name, source)
    profiles = {}
    level = field_level(name)
    for r in roster.itertuples():
        code, team = r.name_acronym, r.team_name
        teammates = [d for d in roster[roster.team_name == team].name_acronym if d in rows]
        base = np.mean([np.median(rows[d][:, :3], axis=0) for d in teammates], axis=0) if teammates else field
        support = len(rows.get(code, []))
        if support:
            own = rows[code]
            weights = (1.0 - 0.9 * own[:, 3]) / (1 + np.arange(support)[:, None])
            guide = ((own[:, :3] * weights[:, None, :]).sum(0) + 0.55 * base + 0.35 * field) / (weights.sum(0) + 0.9)
        else:
            guide = 0.6 * base + 0.4 * field
        # S3 and the same-team section deltas are deliberately weak across weekends.
        earlier = prior.get((team, code))
        historical = 0.0
        burn = 1.0
        strength = 0.0
        if earlier:
            historical = np.clip((earlier["slow"] + earlier["fast"]) / 200.0 - 0.012 * earlier["corner"], -0.05, 0.05)
            strength = 0.28 * np.exp(-0.48 * (list(TRACKS).index(name) - 1)) / (1 + (earlier["sigma"] / 3) ** 2)
            burn += strength * np.clip(earlier["burn"] / 0.976 - 1, -0.1, 0.1)
        weekend = np.clip(np.median((guide[0, curve] / field[0, curve]) ** 2 - 1), -0.05, 0.05)
        strength /= 1 + ((weekend - historical) / 0.035) ** 2
        mu = 1 + (1 - strength) * weekend + strength * historical
        v, th, br = gaussian_filter1d(guide, 0.55, axis=1, mode="wrap")
        # A personal approach and pickup history is a soft preference, not a forced action.
        pace = np.array([v, np.clip(th, 0, 1), np.clip(br, 0, 1)])
        pace[:, -1] = pace[:, 0]
        k = np.interp(s, line.s, line.kappa, period=line.length)
        target = np.sign(k) * np.clip((field[0] - v) / 2, -1.0, 1.0) * np.minimum(abs(k) / 0.012, 1.0)
        offset = gaussian_filter1d(target, 1.0, mode="wrap")
        offset[-1] = offset[0]
        entry = Entry(code, team, level * mu, 5.0, burn_scale=burn)
        profiles[code] = dict(
            entry=entry,
            pace=pace,
            offset=offset,
            support=support,
            history=earlier,
            old_weight=strength,
            weekend=weekend,
        )
    return line, circuit, corners, markers, s, weather, profiles


def simulate(context, code, *, override=None, gap_s=np.inf, seed=None, **kwargs):
    line, circuit, corners, _, s, weather, profiles = context
    model = profiles[code]
    entry = override or model["entry"]
    return solve_flying_lap(
        line, circuit, corners, entry, s, model["pace"], model["offset"], weather, gap_s=gap_s, seed=seed, **kwargs
    )


def run_driver(job):
    import time

    name, code, out = job
    base = out / name
    start = time.monotonic()
    ctx = pickle.loads((base / "inputs.pkl").read_bytes())
    for credit in [0.78, 0.5, 0.0]:
        try:
            tr, seed = simulate(ctx, code, credit=credit)
            tr["recovery_credit"] = credit
            (base / f"{code}.pkl").write_bytes(pickle.dumps(seed))
            tr.to_parquet(base / f"{code}.parquet", index=False)
            return name, code, round(tr.dt_s.sum(), 3), round(time.monotonic() - start, 2), credit
        except (RuntimeError, ValueError) as exc:
            if credit == 0:
                raise
            print("retry", name, code, credit, str(exc)[-140:], flush=True)


def run(names, workers=4, out=DEST, resume=False):
    from concurrent.futures import ProcessPoolExecutor, as_completed

    rows = []
    jobs = []
    for name in names:
        folder = out / name
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "inputs.pkl"
        if resume and path.exists():
            ctx = pickle.loads(path.read_bytes())
        else:
            ctx = prepare(name)
            path.write_bytes(pickle.dumps(ctx))
        for code, model in ctx[-1].items():
            rows.append(
                dict(
                    track=name,
                    **asdict(model["entry"]),
                    practice_laps=model["support"],
                    weekend_signal=model["weekend"],
                    history_weight=model["old_weight"],
                    **{"prior_" + k: v for k, v in (model["history"] or {}).items()},
                )
            )
            if resume and (folder / f"{code}.parquet").exists():
                continue
            jobs.append((name, code, out))
    pd.DataFrame(rows).to_csv(out / "profiles.csv", index=False)
    failures = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(run_driver, j): j for j in jobs}
        for f in as_completed(futures):
            try:
                print(*f.result(), flush=True)
            except Exception as e:
                failures.append(futures[f][:2])
                print("failed", failures[-1], str(e)[-220:], flush=True)
    if failures:
        raise RuntimeError(f"failed solves {failures}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    run(list(TRACKS), args.workers, resume=args.resume)
