"""What a change up does to a car, measured from full-throttle telemetry.

The engine turns with the wheels, so a change up slows it and hands part of its spin to the car. The car also loses
some drive while the gears change. The feed shows the difference, as a jump in the car's kinetic energy that engine
power, drag and rolling resistance don't explain:

    push = engine_kgm2 * (turn[g]^2 - turn[g+1]^2) * v^2 / 2 - lost_s * gearbox * crank power

Around each change three numbers are fitted: the energy level, one battery power and the jump. Windows cut where
nothing changed are the control. `split` tells the two parts of the push apart by comparing changes made at different
powers and in different gears. `bench/shifts.py` has simulated cars whose answers are known.
"""

from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from ..core.car import G, rules
from ..core.ers import deploy_fraction_array
from ..session import Session
from ..sim.drivetrain import Drivetrain
from .state import START_FUEL_KG, race_fuel

SIDE = 4  # samples fitted on each side of a change
CAUGHT = 2  # most samples the feed shows while the revs fall
CLEAR_S, REACH_S = 0.12, 1.3  # samples nearer the change, or farther from it, are left out
IN_GEAR = 0.15  # how far speed over revs may sit from a gear's own, counted in gears
GAP_S = 0.6  # longest gap between two samples of one run
MISFIT_MS = 0.45  # a window whose speeds miss by more than this is dropped
GEARS = range(1, 9)

# The car every window assumes. Each window fits its own battery power, which takes up an error in these.
LOSS = Drivetrain._field_defaults
CDA, CLA, RHO = 0.9, 2.5, 1.18
WHEELS_KG = LOSS["front_kg"] + LOSS["rear_kg"]


def full_throttle(car_data: pd.DataFrame, laps: pd.DataFrame) -> pd.DataFrame:
    """Every unbroken full-throttle run above 100 km/h of at least four samples, with its lap and where it began."""
    d = car_data.sort_values(["driver_number", "date"], ignore_index=True)
    d["t"] = (d.date - d.date.min()).dt.total_seconds()
    gap = d.groupby("driver_number").t.diff()
    flat_out = d.throttle.between(95, 100) & (d.brake == 0) & (d.speed > 100) & (d.rpm > 7000)
    d["run"] = (~flat_out | ~(gap <= GAP_S)).cumsum()
    metres = (gap.where(gap < 2, 0) * (d.speed + d.speed.shift()) / 7.2).fillna(0).groupby(d.driver_number).cumsum()

    starts = laps.dropna(subset=["date_start"]).sort_values("date_start")
    starts = starts[["driver_number", "lap_number"]].assign(date=starts.date_start.astype(d.date.dtype))
    d["lap"] = pd.merge_asof(d[["date", "driver_number"]].reset_index().sort_values("date"), starts, on="date",
                             by="driver_number").set_index("index").lap_number
    d["start_m"] = metres - metres.groupby([d.driver_number, d.lap]).transform("first")
    d = d[flat_out & d.lap.notna()]
    d = d[d.groupby("run").t.transform("size") >= 4]
    d["start_m"] = d.groupby("run").start_m.transform("first")
    return d.astype({"lap": int}).reset_index(drop=True)


def gear_ratios(car_data: pd.DataFrame) -> pd.DataFrame:
    """Road speed per 1,000 rpm [km/h] in each gear, by team: the median at full throttle, away from any change. Gears
    1 and 2 use any throttle, since full throttle there is mostly wheelspin at a start. A team that shows fewer than
    five gears is left out."""
    d = car_data
    same = [d.n_gear.eq(d.n_gear.shift(k)) & d.driver_number.eq(d.driver_number.shift(k)) for k in (1, -1)]
    pedal = d.throttle.between(95, 100) | ((d.n_gear <= 2) & (d.speed > 50))
    d = d[same[0] & same[1] & pedal & (d.brake == 0) & (d.rpm > 8000)]
    ratios = (1000 * d.speed / d.rpm).groupby([d.team, d.n_gear]).median().unstack().reindex(columns=GEARS)
    return ratios.dropna(thresh=5)


def _shown_gear(samples, ratios):
    """The gear that speed over revs points to: a whole number in gear, something between while the revs fall."""
    size = np.log(1000 * samples.speed / samples.rpm).to_numpy()
    shown = np.full(len(samples), np.nan)
    for team, ratio in np.log(ratios).iterrows():
        ratio = ratio.dropna()
        own = (samples.team == team).to_numpy()
        shown[own] = np.interp(size[own], ratio, ratio.index.to_numpy(float), left=np.nan)
    gear = np.rint(shown)
    return np.where(np.abs(shown - gear) < IN_GEAR, gear, shown)


def _changes(shown, run, shift):
    """The last sample in a gear and the first in the next. The control skips a sample inside one gear instead, as a
    change usually hides one."""
    if shift:
        whole = np.flatnonzero(shown == np.rint(shown))
        i, j = whole[:-1], whole[1:]
        ok = (j - i <= CAUGHT + 1) & (shown[j] == shown[i] + 1)
    else:
        i = np.arange(len(shown) - 2)
        j = i + 2
        ok = (shown[j] == shown[i]) & (shown[i + 1] == shown[i]) & (shown[i] < 8)
    ok &= (shown[i] >= 3) & (i >= SIDE - 1) & (j + SIDE <= len(run))
    i, j = i[ok], j[ok]
    ok = run[i - SIDE + 1] == run[j + SIDE - 1]
    return i[ok], j[ok]


def jumps(samples: pd.DataFrame, ratios: pd.DataFrame, *, shift: bool = True) -> pd.DataFrame:
    """The jump in kinetic energy at every change up, or with `shift=False` at places where nothing changed.

    `samples` are runs from `full_throttle` with a `team` and a `mass_kg`. `spin_kj` is the energy the change would
    hand over per kg m^2 of engine inertia."""
    s = samples.sort_values(["run", "t"], ignore_index=True)
    shown = _shown_gear(s, ratios)
    first, last = _changes(shown, s.run.to_numpy(), shift)
    g = shown[first].astype(int)
    mass = s.mass_kg.to_numpy(float)[first]
    turn = 120 * np.pi / ratios.to_numpy(float)
    team = ratios.index.get_indexer(s.team.to_numpy()[first])
    turns = turn[team, g - 1], turn[team, g - 1 + shift]

    column = np.arange(2 * SIDE + CAUGHT)
    ix = first[:, None] + 1 - SIDE + column
    end = (last + SIDE - 1)[:, None]
    inside, ix = ix <= end, np.minimum(ix, end)
    before = np.broadcast_to(column < SIDE, ix.shape)
    t = s.t.to_numpy()
    since = t[ix] - 0.5 * (t[first] + t[last])[:, None]
    v, rpm = s.speed.to_numpy(float)[ix] / 3.6, s.rpm.to_numpy(float)[ix]
    use = (inside & (before | (ix >= last[:, None])) & (np.abs(since) > CLEAR_S) & (np.abs(since) < REACH_S)
           & (shown[ix] == g[:, None] + shift * ~before))
    enough = ((use & before).sum(1) >= 2) & ((use & ~before).sum(1) >= 2) & (use.sum(1) >= 5)

    def integral(power):
        steps = 0.5 * (power[:, 1:] + power[:, :-1]) * np.diff(since, axis=1)
        return np.c_[np.zeros(len(power)), np.cumsum(steps, axis=1)]

    ice_kw = rules()["power_unit"]["ice_kw"]
    at_road = 1000 * LOSS["gearbox"]
    load = mass[:, None] * G + 0.5 * RHO * CLA * v ** 2
    known = (at_road * ice_kw * np.minimum(1, (0.27 * rpm + 165) / 3000) - 0.5 * RHO * CDA * v ** 3
             - LOSS["rolling"] * load * v)
    engaged = np.where(before, turns[0][:, None], turns[1][:, None])
    moving = mass[:, None] + WHEELS_KG + LOSS["engine_kgm2"] * engaged ** 2
    energy = 0.5 * moving * v ** 2 - integral(known)
    battery = integral(at_road * LOSS["motor"] * deploy_fraction_array(v))
    w = use / (mass[:, None] * v)  # turns an energy error into a speed error
    a, y = (np.stack([np.ones_like(v), battery, ~before], axis=2) * w[:, :, None])[enough], (energy * w)[enough]
    inverse = np.linalg.pinv(np.einsum("nsi,nsj->nij", a, a), hermitian=True)
    x = np.einsum("nij,nsj,ns->ni", inverse, a, y)
    misfit = np.sqrt(((y - np.einsum("nsi,ni->ns", a, x)) ** 2).sum(1) / use[enough].sum(1))

    first, last, g = first[enough], last[enough], g[enough]
    speed = 0.5 * (s.speed.to_numpy(float)[first] + s.speed.to_numpy(float)[last]) / 3.6
    before_rpm = turns[0][enough] * speed * 30 / np.pi
    spin_kj = 0.0005 * (turns[0][enough] ** 2 - turns[1][enough] ** 2) * speed ** 2
    out = s.loc[first, ["team", "driver_number", "lap", "run"]].reset_index(drop=True).assign(
        straight=np.round(s.start_m.to_numpy()[first] / 150), gear=g, kph=3.6 * speed, rpm=before_rpm,
        spin_kj=spin_kj, push_kj=x[:, 2] / 1000 + LOSS["engine_kgm2"] * spin_kj,
        push_se=np.sqrt(inverse[:, 2, 2]) / 1000,
        crank_kw=(ice_kw * np.minimum(1, (0.27 * before_rpm + 165) / 3000)
                  + LOSS["motor"] * x[:, 1] * deploy_fraction_array(speed)))
    return out[(misfit < MISFIT_MS) & (np.abs(x[:, 1]) < 1500) & (out.push_kj.abs() < 150)]


def _groups(d, *columns):
    return d.groupby([c for c in ("session_key", *columns) if c in d], sort=False)


def mean_push(d: pd.DataFrame) -> tuple[float, float]:
    """Mean push [kJ] and its standard error, with the changes of one lap taken as one piece of evidence."""
    w = 1 / d.push_se ** 2
    mean = np.average(d.push_kj, weights=w)
    lap = _groups(d, "driver_number", "lap").ngroup()
    return mean, float(np.sqrt(((w * (d.push_kj - mean)).groupby(lap).sum() ** 2).sum()) / w.sum())


def split(changes: pd.DataFrame, control_kj: float = 0.0) -> pd.Series:
    """Engine inertia and drive lost that best explain the pushes, with standard errors.

    A window's battery power and its jump share their noise, which would bias a plain fit. So each change's power is
    stood in for by the mean of the same driver's other changes in that gear on that straight."""
    d = changes[changes.gear >= 4]
    alike = _groups(d, "driver_number", "straight", "gear").crank_kw
    n = alike.transform("size")
    others = ((alike.transform("sum") - d.crank_kw) / (n - 1))[n >= 6]
    d = d[n >= 6]
    w = 1 / d.push_se.to_numpy()
    x = np.c_[d.spin_kj, -LOSS["gearbox"] * d.crank_kw] * w[:, None]
    z = np.c_[d.spin_kj, -LOSS["gearbox"] * others] * w[:, None]
    y = (d.push_kj.to_numpy() - control_kj) * w
    a = np.linalg.inv(z.T @ x)
    found = a @ (z.T @ y)
    straight = _groups(d, "driver_number", "straight").ngroup().to_numpy()
    score = np.stack([np.bincount(straight, z[:, k] * (y - x @ found)) for k in (0, 1)])
    se = np.sqrt(np.diag(a @ (score @ score.T) @ a.T))
    return pd.Series({"engine_kgm2": found[0], "engine_se": se[0], "lost_s": found[1], "lost_se": se[1]})


def measure(session_key: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One session's gear ratios and its jumps, at changes (`change` true) and at the control's places."""
    session = Session(session_key)
    car_data = session.car_data.assign(team=session.car_data.driver_number.map(session.teams))
    car_data = car_data.sort_values(["driver_number", "date"])
    samples = full_throttle(car_data, session.laps)
    kind = session.meta["session_name"]
    burn = START_FUEL_KG / max(samples.lap.max(), 1)
    fuel = race_fuel(samples.lap, burn) / (3 if kind == "Sprint" else 1) if kind in ("Race", "Sprint") else 8.0
    samples["mass_kg"] = rules()["mass"]["minimum_kg"] + fuel
    ratios = gear_ratios(car_data)
    found = pd.concat([jumps(samples, ratios, shift=shift).assign(change=shift) for shift in (True, False)])
    when = {"session_key": session_key, "date": session.meta["date_start"][:10]}
    return ratios.reset_index().assign(**when), found.assign(**when)


def season(session_keys) -> tuple[pd.DataFrame, pd.DataFrame]:
    with ProcessPoolExecutor() as pool:
        ratios, found = zip(*pool.map(measure, session_keys), strict=True)
    return pd.concat(ratios, ignore_index=True), pd.concat(found, ignore_index=True)


def by_team(found: pd.DataFrame, engine_kgm2: float = LOSS["engine_kgm2"]) -> pd.DataFrame:
    """Each team's push per change up less its control, and the drive lost if its engine has `engine_kgm2`."""
    rows = {}
    for team, d in found.groupby("team"):
        d = d[d.gear.between(3, 7)]
        changes, control = d[d.change], d[~d.change]
        (push, se), (still, still_se) = mean_push(changes), mean_push(control)
        net = push - still
        lost_s = (engine_kgm2 * changes.spin_kj.mean() - net) / (LOSS["gearbox"] * changes.crank_kw.mean())
        rows[team] = {"changes": len(changes), "push_kj": push, "control_kj": still, "net_kj": net,
                      "net_se": np.hypot(se, still_se), "lost_ms": 1000 * lost_s}
    return pd.DataFrame(rows).T


def cars(ratios: pd.DataFrame, found: pd.DataFrame) -> list[dict]:
    """Each team's gears and shifts, with a second entry from the day it used the season's one permitted change of
    ratios (FIA C9.6.2). Gears 1 and 2 change up at third gear's revs, as few laps use them at full throttle."""
    entries = []
    for team, r in ratios.sort_values("date").groupby("team"):
        top = r[[5, 6, 7, 8]]
        moved = (top / top.iloc[:10].median() - 1).median(axis=1).abs() > 0.02
        since = [r.date.iloc[0]] + ([r.date[moved].iloc[0]] if moved.sum() > 1 else [])
        for start, end in zip(since, [*since[1:], "9999"], strict=True):
            gears = r[(r.date >= start) & (r.date < end)][list(GEARS)].median()
            d = found[(found.team == team) & (found.date >= start) & (found.date < end)]
            revs = d[d.change].groupby("gear").rpm.median().reindex(range(1, 8)).bfill()
            push = by_team(d).iloc[0]
            entries.append({"team": team, "since": start, "kph_per_krpm": gears.round(2).tolist(),
                            "upshift_rpm": revs.round(-1).astype(int).tolist(),
                            "net_push_kj": round(push.net_kj, 1), "lost_ms": round(push.lost_ms, 1)})
    return entries


def to_toml(entries: list[dict]) -> str:
    text = """# Written by `parc-ferme shifts --save` from every ingested session. Read by `Drivetrain.team`.
# kph_per_krpm: road speed per 1,000 rpm in each gear. upshift_rpm: median revs at the change out of each.
# net_push_kj: energy each change up gives the car, less the control's. Measured to about 1.5 kJ.
# lost_ms: the drive lost if the engine has the inertia `Drivetrain` assumes. Good to about 5 ms.
"""
    for car in entries:
        text += f'\n[[car]]\nteam = "{car["team"]}"\nsince = {car["since"]}\n'
        text += "".join(f"{key} = {value}\n" for key, value in car.items() if key not in ("team", "since"))
    return text
