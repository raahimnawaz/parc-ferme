"""Channels for the lap-analysis workspace: every car's fastest and typical lap on one distance axis, the lap sim's
channels for each team's car, and the sim car's parameters with the lap-time effect of each.

Distance is corrected distance, as MoTeC and ATLAS build it: speed integrated over the lap and scaled to the lap
length. The speed channel is right to 0.1% (the speed_scale check), while the position feed's timestamps jitter.
Channels are stored as integers: time in ms, speed in km/h, throttle and brake in %, gear, engine speed in 10 rpm.
Where the feed loses a car it repeats the last row, then writes 104 for throttle and brake. The lap has None there, from
the last reading to the next. A 104 beside a new speed only leaves out that pedal. The clock runs on across the gap: on
the speeds either side for up to MAX_BRIDGE_S, then on the car's positions, and where those stopped too, on what is left
of the lap.
"""

import copy
from dataclasses import replace

import numpy as np
import pandas as pd

from ..core.car import Car
from ..core.track import FEED_UNITS_PER_M, nearest
from ..models.state import MAX_BRIDGE_S, MAX_GAP_S
from ..sim.lapsim import simulate
from ..telemetry import lasting, lost_rows, moving_fixes

DX_M = 10.0
SIM_FUEL_KG = 20.0
CHANNELS = {"v": "speed", "thr": "throttle", "brk": "brake", "gear": "n_gear", "rpm": "rpm"}
SCALE = {"t": 1000, "rpm": 0.1}
MIN_SAMPLES = 100
EDGE_S = 1.0  # car data taken this far either side of the lap, so its ends interpolate
TYPICAL_SHARE = 0.2  # a typical lap is blank where fewer of the car's laps than this have a reading


def _num(v) -> float | None:
    return None if v is None or pd.isna(v) else float(v)


def integers(values, scale=1) -> list:
    """Rounded, with None where a value is missing."""
    rounded = np.rint(np.asarray(values) * scale)
    return np.where(np.isfinite(rounded), np.nan_to_num(rounded).astype(int).astype(object), None).tolist()


def _pack(ch: dict) -> dict:
    return {k: integers(a, SCALE.get(k, 1)) for k, a in ch.items()}


def grid(length_m: float, dx: float = DX_M) -> np.ndarray:
    return np.arange(0.0, length_m, dx)


def distance_clock(t, speed_kph, duration):
    """Cumulative distance and elapsed time at the timing lines and interior speed samples."""
    inside = (t > 0) & (t < duration)
    tt = np.r_[0., t[inside], duration]
    v = np.interp(tt, t, speed_kph) / 3.6
    return np.r_[0., np.cumsum(.5*(v[1:] + v[:-1])*np.diff(tt))], tt


def _readings(car: pd.DataFrame) -> pd.DataFrame:
    """One car's rows in time order, with `lost` marked and the speed run straight across those rows for the clock."""
    car = car.sort_values("date")
    lost, speed = lost_rows(car), car.speed.to_numpy(float)
    t = (car.date - car.date.iloc[0]).dt.total_seconds().to_numpy()
    return car.assign(lost=lost, speed=np.where(lost, np.interp(t, t[~lost], speed[~lost]), speed))


def _path(fixes: pd.DataFrame) -> pd.DataFrame:
    """Metres along one car's position fixes. A fix that repeats the one before holds no new position."""
    fixes = fixes.sort_values("date")
    step = np.hypot(*(np.diff(fixes[k], prepend=fixes[k].iloc[0]) for k in "xy")) / FEED_UNITS_PER_M
    return pd.DataFrame({"date": fixes.date, "m": np.cumsum(step)})[step > 0]


def _in_gap(times, limit, start, end):
    """Which spans, `start` to `end`, touch a gap of over `limit` seconds between `times`. Outside the first and last of
    these the gap runs to the ends of the spans."""
    edges = np.r_[start[0], times, end[-1]]
    edges[[0, -1]] = edges.min(), edges.max()
    wide = np.diff(edges) > limit
    return np.searchsorted(edges[:-1][wide], end) > np.searchsorted(edges[1:][wide], start, side="right")


def bridged(t, v):
    """A lap's speed run straight across the gaps of up to MAX_BRIDGE_S. Longer ones stay NaN."""
    read = np.isfinite(v)
    return np.where(_in_gap(t[read], MAX_BRIDGE_S, t, t), np.nan, np.interp(t, t[read], v[read]))


def _across(gap, step, tt, fixes, metres, length_m):
    """A lap's distance steps between the times `tt`, measured again where `gap` is set: along the car's position
    `fixes`, or where those stopped too, what the other steps leave of the lap, in the shares the speeds gave."""
    stopped = gap & _in_gap(fixes, MAX_GAP_S, tt[:-1], tt[1:])
    if (gap & ~stopped).any():
        step = np.where(gap & ~stopped, np.diff(np.interp(tt, fixes, metres)), step)
    if stopped.any():
        share = np.maximum(step[stopped], 1e-3)
        step[stopped] = max(length_m - step[~stopped].sum(), 1.0) * share / share.sum()
    return step


def lap_grid(car_data: pd.DataFrame, laps: pd.DataFrame, length_m: float, dx: float = DX_M, location=None) -> dict:
    """Every green lap's channels on the distance grid, keyed (driver, lap number), with its timing. `t` is the
    time into the lap [s]. The other channels are NaN where the feed lost the car. `location` measures long gaps."""
    xg = grid(length_m, dx)
    by = {d: _readings(g) for d, g in car_data.groupby("driver_number")}
    read = {d: g.date[~g.lost] for d, g in by.items()}
    paths = {} if location is None else {d: _path(g) for d, g in moving_fixes(location).groupby("driver_number")}
    nowhere = pd.DataFrame({"date": car_data.date[:0], "m": 0.0})
    out = {}
    for w in laps[laps.green].itertuples():
        g = by.get(w.driver_number)
        if g is None or pd.isna(w.date_start) or not np.isfinite(w.lap_time):
            continue
        i0, i1 = g.date.searchsorted([w.date_start - lasting(EDGE_S), w.date_start + lasting(w.lap_time + EDGE_S)])
        c, path = g.iloc[i0:i1], paths.get(w.driver_number, nowhere)
        if len(c) < MIN_SAMPLES:
            continue
        tc, readings, fixes = ((d - w.date_start).dt.total_seconds().to_numpy()
                               for d in (c.date, read[w.driver_number], path.date))
        dist, tt = distance_clock(tc, c.speed.to_numpy(float), w.lap_time)
        gap = _in_gap(readings, MAX_BRIDGE_S, tt[:-1], tt[1:])
        if gap.any():
            dist = np.r_[0.0, np.cumsum(_across(gap, np.diff(dist), tt, fixes, path.m.to_numpy(), length_m))]
        if dist[-1] <= 0:
            continue
        xx = dist / dist[-1] * length_m
        lap = {"t": np.interp(xg, xx, tt)}
        blank = _in_gap(readings, MAX_BRIDGE_S, lap["t"], lap["t"])
        for k, col in CHANNELS.items():
            values = c[col].to_numpy(float)
            missing = c.lost | (values > 100) if k in ("thr", "brk") else c.lost
            on_grid = np.interp(xg, xx, np.interp(tt, tc, np.where(missing, np.nan, values)))
            lap[k] = np.where(blank, np.nan, on_grid)
        if np.isnan(lap["v"]).all():
            continue
        lap |= {"lap_time": float(w.lap_time), "s": [_num(w.s1), _num(w.s2), _num(w.s3)], "st": _num(w.st_speed)}
        out[(w.driver, int(w.lap_number))] = lap
    return out


def car_laps(laps_on_grid: dict, length_m: float, dx: float = DX_M) -> dict:
    """Per driver: the fastest lap, the typical lap (every green lap's channels, median point by point, over the laps
    with a reading there, blank where few have one) and the driver's best lap and sector times."""
    xg = grid(length_m, dx)
    by: dict[str, dict] = {}
    for (code, n), lap in laps_on_grid.items():
        by.setdefault(code, {})[n] = lap
    out = {}
    for code, laps in by.items():
        n_fast = min(laps, key=lambda n: laps[n]["lap_time"])
        fast = laps[n_fast]
        stack = {k: np.array([lap[k] for lap in laps.values()]) for k in CHANNELS}
        for channel in stack.values():
            channel[:, np.isfinite(channel).mean(0) < TYPICAL_SHARE] = np.nan  # the few left are often late ones
        times = np.array([lap["lap_time"] for lap in laps.values()])
        sectors = np.array([[np.nan if x is None else x for x in lap["s"]] for lap in laps.values()])
        traps = [lap["st"] for lap in laps.values() if lap["st"] is not None]
        middle = {k: np.ma.median(np.ma.masked_invalid(stack[k]), 0).filled(np.nan) for k in CHANNELS}
        middle["brk"] = 100 * (np.ma.masked_invalid(stack["brk"]) > 50).mean(0).filled(np.nan)
        v = middle["v"]
        steps = np.r_[dx / (0.5 * (v[1:] + v[:-1]) / 3.6), (length_m - xg[-1]) / (v[-1] / 3.6)]
        # where that is blank, the time the laps themselves took
        own = np.median([np.diff(np.r_[lap["t"], lap["lap_time"]]) for lap in laps.values()], 0)
        t = np.r_[0.0, np.cumsum(np.where(np.isnan(steps), own, steps))]
        # the median speed trace integrates to a time no lap took: scale it to the median lap from timing
        median_lap = float(np.median(times))
        t = t[:-1] * (median_lap / t[-1])
        out[code] = {
            "fastest": {"lap": n_fast, "time": fast["lap_time"], "s": fast["s"], "st": fast["st"],
                        "ch": _pack({k: fast[k] for k in ("t", *CHANNELS)})},
            "typical": {"laps": len(laps), "time": median_lap,
                        "s": [_num(x) for x in np.nanmedian(sectors, 0)],
                        "st": float(np.median(traps)) if traps else None,
                        "ch": _pack({"t": t} | middle)},
            "pb": [_num(x) for x in np.nanmin(sectors, 0)],
            "pb_lap": float(times.min()),
        }
    return out


def zone_spans(mask: np.ndarray, frac: np.ndarray) -> list[list[float]]:
    """[start, end] lap fractions of each run of True in a closed-loop mask. A run across the line ends before it
    starts."""
    if mask.all():
        return [[0.0, 1.0]]
    starts = np.flatnonzero(mask & ~np.roll(mask, 1))
    ends = np.flatnonzero(mask & ~np.roll(mask, -1))
    return [[float(frac[i]), float(frac[ends[ends >= i][0] if (ends >= i).any() else ends[0]])] for i in starts]


def _plain(car: Car) -> dict:
    """The default lap needs nothing more than the car."""
    return {}


def car_sims(model, cars: dict[str, Car], length_m: float, dx: float = DX_M, driven=_plain) -> dict:
    """Each car in the lap sim, placed on the distance axis by position as the real cars are, so the corners line up.
    `driven(car)` is what `simulate` needs to drive the line the way it was searched."""
    xg = grid(length_m, dx)
    ref = model.reference
    out = {}
    for name, car in cars.items():
        lap = simulate(model.line, car, model.zones, **driven(car))
        tr = lap.trace
        _, j = nearest(np.c_[ref.x, ref.y], np.c_[tr.x, tr.y])
        f = np.unwrap(ref.s[j[:, 0]] * 2 * np.pi / ref.length) / (2 * np.pi)
        f -= np.round(f[0])  # the line starts just before or just after the start line
        x = np.r_[f - 1, f, f + 1] * length_m
        o = np.argsort(x, kind="stable")

        def on_grid(col, at=xg, lap_adds=0.0, x=x[o], o=o, tr=tr):
            y = tr[col].to_numpy(float)
            return np.interp(at, x, np.r_[y - lap_adds, y, y + lap_adds][o])

        begin = on_grid("t", 0.0, lap.lap_time)
        ch = {"t": on_grid("t", lap_adds=lap.lap_time) - begin, "v": on_grid("v_kph"), "thr": on_grid("throttle"),
              "brk": on_grid("brake"), "sm": on_grid("straight_mode"), "dep": on_grid("deploy_kw"),
              "reg": on_grid("regen_kw"), "soc": 100 * on_grid("soc_mj")}
        out[name] = {"time": lap.lap_time, "mu": car.mu, "cla": car.cla_corner, "deploy_mj": lap.deploy_mj,
                     "harvest_mj": lap.harvest_mj, "ch": _pack(ch)}
    return out


def team_sims(model, teams: list[dict], field_car: Car, length_m: float, dx: float = DX_M) -> dict:
    """Each team's car in the lap sim: the field car with the team's grip and downforce."""
    cars = {r["team"]: replace(field_car, mu=field_car.mu * np.exp(r["mech_pct"] / 100),
                               cla_corner=field_car.cla_corner * np.exp(r["downforce_pct"] / 100)) for r in teams}
    return car_sims(model, cars, length_m, dx)


def _with_power_unit(car: Car, key: str, factor: float) -> Car:
    rules = copy.deepcopy(car.rules)
    rules["power_unit"][key] *= factor
    return replace(car, rules=rules)


def parameter_effects(line, zones: np.ndarray, car: Car, driven=_plain) -> dict:
    """The sim car's parameters, where each value comes from, and the lap-time change for +1% on each. `driven` as in
    `car_sims`."""
    options = driven(car)
    unused = {"η", "C_rr", "E"} if "train" in options else set()  # the measured losses and battery use replace them
    base = simulate(line, car, zones, **options)
    pu = car.rules["power_unit"]
    rows = [
        ("Tyre grip coefficient", "μ", car.mu, "", "Fitted", lambda c, k: replace(c, mu=c.mu * k)),
        ("Downforce, corner mode", "C_L·A", car.cla_corner, "m²", "Fitted",
         lambda c, k: replace(c, cla_corner=c.cla_corner * k)),
        ("Downforce, straight mode", "C_L·A", car.cla_straight, "m²", "Nominal",
         lambda c, k: replace(c, cla_straight=c.cla_straight * k)),
        ("Drag, corner mode", "C_D·A", car.cda_corner, "m²", "Nominal",
         lambda c, k: replace(c, cda_corner=c.cda_corner * k)),
        ("Drag, straight mode", "C_D·A", car.cda_straight, "m²", "Nominal",
         lambda c, k: replace(c, cda_straight=c.cda_straight * k)),
        (f"Mass with {car.fuel_kg:g} kg fuel", "m", car.mass, "kg", "Rules",
         lambda c, k: replace(c, fuel_kg=c.fuel_kg + (k - 1) * c.mass)),
        ("Combustion engine power", "P_ICE", pu["ice_kw"], "kW", "Rules",
         lambda c, k: _with_power_unit(c, "ice_kw", k)),
        ("MGU-K power", "P_K", pu["mgu_k_kw"], "kW", "Rules", lambda c, k: _with_power_unit(c, "mgu_k_kw", k)),
        ("Energy harvest per lap", "E", pu["harvest_per_lap_mj"], "MJ", "Rules",
         lambda c, k: _with_power_unit(c, "harvest_per_lap_mj", k)),
        ("Driveline efficiency", "η", car.driveline_eff, "", "Nominal",
         lambda c, k: replace(c, driveline_eff=c.driveline_eff * k)),
        ("Rolling resistance", "C_rr", car.crr, "", "Nominal", lambda c, k: replace(c, crr=c.crr * k)),
        ("Air density", "ρ", car.rho, "kg/m³", "Measured", lambda c, k: replace(c, rho=c.rho * k)),
    ]
    params = []
    for name, sym, value, unit, source, bump in rows:
        if sym in unused:
            continue
        more = bump(car, 1.01)
        effect = simulate(line, more, zones, **driven(more)).lap_time - base.lap_time
        params.append({"name": name, "sym": sym, "value": float(value), "unit": unit, "source": source,
                       "effect_s": float(effect), "note": None})
    if "E" not in unused and base.harvest_mj < pu["harvest_per_lap_mj"]:
        harvest = next(p for p in params if p["sym"] == "E")
        harvest["note"] = f"not reached: the sim harvests {base.harvest_mj:.1f} MJ, only under braking (S4)"
    return {"fuel_kg": car.fuel_kg, "base_lap_s": base.lap_time, "params": params}


def telemetry(car_data: pd.DataFrame, location: pd.DataFrame | None, laps: pd.DataFrame, model, sectors: list[dict],
              teams: list[dict], field_car: Car, length_m: float, dx: float = DX_M, own: dict | None = None) -> dict:
    """Everything the lap-analysis workspace draws, on one distance grid of `length_m` (the speed-integrated lap). The
    simulated laps are the teams', or every driver's in their `own` car.
    `location` is the feed's own table: positions reckoned from the speed can't measure where the speed was lost."""
    on_grid = lap_grid(car_data, laps, length_m, dx, location)
    line = model.line
    sector_times = np.array([[np.nan if x is None else x for x in lap["s"]] for lap in on_grid.values()])
    return {
        "L": length_m, "dx": dx, "n": len(grid(length_m, dx)), "green_laps": len(on_grid),
        "sectors": [{"k": s["sector"], "x0": s["from"] * length_m, "x1": s["to"] * length_m,
                     "corners": s["corners"]} for s in sectors],
        "corners": [{"n": int(n), "x": f * length_m} for n, f in sorted(model.corner_fraction.items())],
        "zones": [[a * length_m, b * length_m] for a, b in zone_spans(model.zones, line.s / line.length)],
        "laps": car_laps(on_grid, length_m, dx),
        "best": {"s": [_num(x) for x in np.nanmin(sector_times, 0)],
                 "lap": min(lap["lap_time"] for lap in on_grid.values())},
        "sims": (team_sims(model, teams, field_car, length_m, dx) if own is None else
                 car_sims(model, own, length_m, dx, model.driven)),
    }
