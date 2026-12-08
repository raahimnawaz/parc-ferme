"""Where the race replay's leftover gaps at Turn 3's exit and at Turn 9 come from, the two that moving the energy
doesn't explain. Places the drivers' speed and throttle on each draw's line through the position feed and sets them
beside the sim's replays on a 5 m grid through Turns 3 and 4, and from Turn 6 to the back straight: the speed at
points named from the apexes, the minimum speed near Turns 3, 7 and 9 and where it sits, and the time each replay
gains on the drivers between the points, integrated along the line. The replays are the revised path, the race
replay, the race replay deploying its energy on the straights only, the race replay with the rear-axle traction
limit, and the race replay with the curvature scale the path fit gave Turn 3, 7 or 9 set back to the line's own. Each
section's error is also split exactly into a part from the path's length and a part from its mean speed. Every
comparison with the drivers is on the laps whose feed covers the stretch, and the stretch's section errors are given
on those laps too. Nothing is fitted.

    python -m parc_ferme.bench.speed_profiles OUT BACKTEST [BACKTEST ...]     one backtest folder per line-search draw
    python -m parc_ferme.bench.speed_profiles OUT                             prints the report of a run again
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.integrate import cumulative_trapezoid

from ..models.state import MAX_GAP_S
from ..session import Session
from ..sim.barcelona import RACE, RACE_FACTORS, load_setup
from ..sim.barcelona_backtest import split_laps
from ..telemetry import placed_samples
from . import braking_split, energy_split

LAP = energy_split.LAP
STEP_M = 5.
# Points as (corner, metres past its apex). Turn 3 + 155 m and Turn 4 − 105 m bound the approach to Turn 4; Turn 6 +
# 75 m, Turn 8 + 95 m, Turn 9 + 100 m and Turn 10 − 150 m bound T7–T8, T9 and the back straight.
REGIONS = {"T3": ((3, 0), (3, 30), (3, 60), (3, 100), (3, 155), (4, -105)),
           "T9": ((6, 75), (7, 0), (7, 60), (8, 0), (8, 95), (9, 0), (9, 60), (9, 100), (10, -150))}
MINIMA = {3: "T3", 7: "T9", 9: "T9"}
MINIMUM_WINDOW_M = (-100., 60.)
UNSCALED = (3, 7, 9)
GATES = {"T3+155": ("Approach to T4", "entry_kph"), "T4-105": ("Approach to T4", "exit_kph"),
         "T6+75": ("T7–T8", "entry_kph"), "T8+95": ("T9", "entry_kph"), "T9+100": ("T9", "exit_kph"),
         "T10-150": ("Back straight", "exit_kph")}
SECTIONS = ("T1–T3", "Approach to T4", "T4", "T5–T6", "T7–T8", "T9", "Back straight", "Whole lap")
LENGTH_SECTIONS = ("Approach to T4", "T7–T8", "T9")
CHANNELS = ("v_kph", "throttle", "deploy_kw", "straight_mode")
SPLIT_COLUMNS = ("error_s", "length_s", "speed_s", "extra_m", "drivers_kph", "sim_kph")
COVERED = {"T3": ("Approach to T4",), "T9": ("T7–T8", "T9")}
OPENINGS = (3, 9)
TABLES = ("sections", "covered", "lengths", "points", "minima", "gates", "openings")


def point_name(corner, offset):
    return f"T{corner}" if offset == 0 else f"T{corner}{offset:+d}"


def regions(corners):
    """Each region's grid [line m], which holds its points as nodes, and its points by name."""
    out = {}
    for name, points in REGIONS.items():
        named = {point_name(c, o): float(corners[c]) + o for c, o in points}
        x = np.fromiter(named.values(), float)
        out[name] = np.unique(np.r_[np.arange(x.min() - 100., x.max() + 25., STEP_M), x]), named
    return out


def drivers_on_grid(samples, line, grid):
    """Each lap's speed [km/h] and throttle [%] at the grid points, from its car data placed on the line, for the laps
    whose samples run forward past both ends of the grid with no gap in either feed longer than the feed allows."""
    rows = []
    for (driver, number), lap in samples.groupby(LAP, sort=False):
        d = line.lap_distance(lap.s.to_numpy(float))
        inside = np.flatnonzero(np.isfinite(d) & (d >= grid[0]) & (d <= grid[-1]))
        if len(inside) == 0 or inside[0] == 0 or inside[-1] == len(d) - 1:
            continue
        window = slice(inside[0] - 1, inside[-1] + 2)
        t, d = lap.t.to_numpy(float)[window], d[window]
        if not (np.isfinite(d).all() and np.all(np.diff(t) <= MAX_GAP_S) and np.all(np.diff(d) > -1.)
                and d[0] <= grid[0] and d[-1] >= grid[-1]):
            continue
        ahead = np.maximum.accumulate(d)
        rows.append(pd.DataFrame({"driver_number": driver, "lap_number": number, "x": grid,
                                  "v_kph": np.interp(grid, ahead, lap.v.to_numpy(float)[window] * 3.6),
                                  "throttle": np.interp(grid, ahead, lap.throttle.to_numpy(float)[window])}))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=[*LAP, "x", "v_kph", "throttle"])


def sim_on_grid(lap, grid):
    tr = lap.trace
    return {c: np.interp(grid, tr.distance.to_numpy(), tr[c].to_numpy(float)) for c in CHANNELS}


def time_gained(grid, sim_kph, drivers_kph):
    """The sim's time from the grid's start minus the drivers' [s], each its pace integrated along the line: negative
    where the sim has gained. It leaves out how far either path runs longer than the line."""
    return cumulative_trapezoid(3.6 / np.asarray(sim_kph) - 3.6 / np.asarray(drivers_kph), grid, initial=0.)


def minimum(grid, v, apex):
    """The slowest point near the apex [line m]: its speed and how far past the apex it sits [m]."""
    lo, hi = MINIMUM_WINDOW_M
    near = np.flatnonzero((grid >= apex + lo) & (grid <= apex + hi))
    i = near[np.argmin(v[near])]
    return float(v[i]), float(grid[i] - apex)


def tightest(line, apex):
    """How far past the apex [line m] the line turns tightest near it [m]."""
    lo, hi = MINIMUM_WINDOW_M
    d = line.lap_distance(line.s)
    near = np.flatnonzero((d >= apex + lo) & (d <= apex + hi))
    return float(d[near[np.argmax(np.abs(line.kappa[near]))]] - apex)


def zone_openings(line, zones, apexes):
    """Where a straight-mode zone opens [line m] within 160 m past each apex, for the apexes that have one."""
    d = line.lap_distance(line.s)
    opens = d[np.flatnonzero(np.diff(np.r_[zones[-1], zones].astype(int)) == 1)]
    return {c: float(opens[(opens > x) & (opens < x + 160.)].min()) for c, x in apexes.items()
            if ((opens > x) & (opens < x + 160.)).any()}


def dip(lap, at, before_m=20., after_m=60.):
    """The replay's largest fall in speed between neighbouring points from `before_m` ahead of `at` [line m] to
    `after_m` past it, and its gain across that stretch [km/h]."""
    tr = lap.trace
    x, v = tr.distance.to_numpy(), tr.v_kph.to_numpy(float)
    v = v[(x >= at - before_m) & (x <= at + after_m)]
    return max(0., float(-np.diff(v).min())), float(v[-1] - v[0])


def length_split(sections, geometry, column):
    """Each timed section's error against the drivers, split exactly into a part from the path's length and a part
    from its mean speed: T_sim − T_obs = (D_sim − D_obs) / V_obs + D_sim (1 / V_sim − 1 / V_obs), with V = D / T,
    D_sim the fitted section length and D_obs the distance the drivers' speed trace integrates to."""
    s = sections.dropna(subset=["observed_s", "driven_m", column])
    fitted = s.section.map(geometry.set_index("section").fitted_m)
    v_obs, v_sim = s.driven_m / s.observed_s, fitted / s[column]
    return s[[*LAP, "section"]].assign(error_s=s[column] - s.observed_s, length_s=(fitted - s.driven_m) / v_obs,
                                       speed_s=fitted * (1 / v_sim - 1 / v_obs), extra_m=s.driven_m - fitted,
                                       drivers_kph=3.6 * v_obs, sim_kph=3.6 * v_sim)


def corner_index(path, corner_m):
    """Where the fitted path keeps the corner at `corner_m` [line m]."""
    gap = np.abs(np.asarray(path.corner_m, float) - corner_m)
    i = int(np.argmin(gap))
    if gap[i] > 1.:
        raise ValueError(f"no fitted corner within 1 m of {corner_m:.1f} m")
    return i


def unscaled(cal, corner_m):
    """The calibration with the fitted curvature scale of the corner at `corner_m` [line m] set back to the line's
    own."""
    scales = list(cal.path.log_curvature_scale)
    scales[corner_index(cal.path, corner_m)] = 0.
    return replace(cal, path=replace(cal.path, log_curvature_scale=scales))


def replays(cal, line, zones, lap, conditions, unscaled_at):
    """One lap's replays by name: the revised path and the race replay as the backtest runs them, the race replay
    deploying only on the straights with the energy it spends anywhere, the race replay with the rear-axle traction
    limit, and the race replay with one corner's fitted curvature scale set back to the line's own, for each name
    and apex [line m] in `unscaled_at`."""
    race = braking_split.replay(cal, line, zones, lap, conditions, factors=RACE_FACTORS)
    out = {"revised": braking_split.replay(cal, line, zones, lap, conditions), "race": race,
           "straights": energy_split.replay(cal, line, zones, lap, conditions, straights_only=True,
                                            budget_mj=race.deploy_mj),
           "traction": energy_split.replay(cal, line, zones, lap, conditions, traction=True)}
    for name, apex in unscaled_at.items():
        out[f"race, {name} unscaled"] = braking_split.replay(unscaled(cal, apex), line, zones, lap, conditions,
                                                             factors=RACE_FACTORS)
    return out


def run(folder):
    """Every replay of every lap the backtest scores against the release: a lap table, a section table, and at each
    region's points and corner minima the replays beside the drivers, on the laps whose feed covers the region."""
    folder = Path(folder)
    cal, line, zones = load_setup(folder / "setup.npz")
    corners = pd.read_csv(folder / "corner_geometry.csv").set_index("corner").line_m
    gates = pd.read_csv(folder / "section_geometry.csv")
    conditions = pd.read_csv(folder / "race_conditions.csv").set_index(LAP)
    laps = pd.read_csv(folder / "lap_predictions.csv").dropna(subset=["published_physics"])
    session = Session(RACE)
    laps = laps.merge(split_laps(session)[[*LAP, "date_start"]], on=LAP, validate="one_to_one")
    samples = placed_samples(session.car_data, session.location, laps, line, max_location_gap_s=MAX_GAP_S)
    grids = regions(corners)
    seen = {name: dict(list(drivers_on_grid(samples, line, grid).groupby(LAP))) for name, (grid, _) in grids.items()}
    unscaled_at = {f"T{c}": float(corners[c]) for c in UNSCALED}
    opens = zone_openings(line, zones, {c: float(corners[c]) for c in OPENINGS})
    lap_rows, section_rows, point_rows, minimum_rows, opening_rows = [], [], [], [], []
    for r in laps.itertuples():
        key = dict(driver_number=r.driver_number, lap_number=r.lap_number, split=r.split)
        sims = replays(cal, line, zones, r, conditions.loc[(r.driver_number, r.lap_number)], unscaled_at)
        for name, lap in sims.items():
            lap_rows.append(key | {"variant": name, "sim_s": lap.lap_time, "deploy_mj": lap.deploy_mj})
            section_rows.append(energy_split.sections(lap, line.length, gates).assign(variant=name, **key))
        for corner, at in opens.items():
            fall, gain = dip(sims["race"], at)
            opening_rows.append(key | {"corner": corner, "past_apex_m": at - float(corners[corner]), "fall_kph": fall,
                                       "gain_kph": gain})
        for region, (grid, points) in grids.items():
            drivers = seen[region].get((r.driver_number, r.lap_number))
            if drivers is None:
                continue
            at = np.searchsorted(grid, list(points.values()))
            observed = drivers.v_kph.to_numpy()
            profiles = {"drivers": {"v_kph": observed, "throttle": drivers.throttle.to_numpy()}}
            profiles |= {name: sim_on_grid(lap, grid) for name, lap in sims.items()}
            for name, p in profiles.items():
                gained = time_gained(grid, p["v_kph"], observed)[at]
                for j, point in enumerate(points):
                    point_rows.append(key | {"region": region, "point": point, "variant": name,
                                             **{c: v[at[j]] for c, v in p.items()}, "gained_s": gained[j] - gained[0]})
                for corner in (c for c, home in MINIMA.items() if home == region):
                    low, past = minimum(grid, p["v_kph"], corners[corner])
                    minimum_rows.append(key | {"corner": corner, "variant": name, "v_kph": low, "at_m": past})
    per_draw = {f"T{c}": float(np.exp(cal.path.log_curvature_scale[corner_index(cal.path, x)]))
                for c, x in corners.items()}
    per_draw |= {f"T{c} tightest_m": tightest(line, float(corners[c])) for c in MINIMA}
    return (pd.DataFrame(lap_rows), pd.concat(section_rows, ignore_index=True), pd.DataFrame(point_rows),
            pd.DataFrame(minimum_rows), pd.DataFrame(opening_rows), per_draw)


def score(folder, laps, sections, points, minima, openings, per_draw):
    """By held-out split: each replay's section and lap errors, the exact length split of the revised and race
    errors, the mean at each point and corner minimum, the check that the revised and race replays are the
    backtest's laps, and the drivers' speeds at the gates against the backtest's own gate speeds."""
    folder = Path(folder)
    stored = pd.read_csv(folder / "lap_predictions.csv")[[*LAP, "lap_time", "fixed", "race"]]
    observed = pd.read_csv(folder / "section_predictions.csv")
    geometry = pd.read_csv(folder / "section_geometry.csv")
    scored = laps.merge(stored, on=LAP, validate="many_to_one")
    check = max(float((scored[scored.variant.eq(name)].sim_s - scored[scored.variant.eq(name)][column]).abs().max())
                for name, column in (("revised", "fixed"), ("race", "race")))
    timed = sections.merge(observed[[*LAP, "section", "observed_s"]], on=[*LAP, "section"],
                           validate="many_to_one").dropna(subset=["observed_s"])
    errors = (timed.assign(error_s=timed.time_s - timed.observed_s).groupby(["split", "variant", "section"], sort=False)
              .agg(timed=("error_s", "size"), error_s=("error_s", "mean"), deploy_mj=("deploy_mj", "mean")))
    whole = (scored.assign(error_s=scored.sim_s - scored.lap_time, section="Whole lap")
             .groupby(["split", "variant", "section"], sort=False)
             .agg(timed=("error_s", "size"), error_s=("error_s", "mean"), deploy_mj=("deploy_mj", "mean")))
    covered = points.loc[points.variant.eq("drivers"), [*LAP, "region"]].drop_duplicates()
    subset = []
    for region, names in COVERED.items():
        t = timed[timed.section.isin(names)].merge(covered.loc[covered.region.eq(region), LAP], on=LAP)
        subset.append(t.assign(error_s=t.time_s - t.observed_s).groupby(["split", "variant", "section"], sort=False)
                      .agg(timed=("error_s", "size"), error_s=("error_s", "mean")).reset_index())
    keys = laps[[*LAP, "split"]].drop_duplicates()
    rows = observed.merge(keys[LAP], on=LAP)
    lengths = pd.concat([length_split(rows, geometry, column).merge(keys, on=LAP).assign(variant=name)
                         for name, column in (("revised", "fixed"), ("race", "race"))])
    lengths = (lengths.drop(columns=LAP).groupby(["split", "variant", "section"], sort=False)
               .agg(timed=("error_s", "size"), **{c: (c, "mean") for c in SPLIT_COLUMNS}))
    at_points = (points.drop(columns=LAP).groupby(["split", "region", "point", "variant"], sort=False)
                 .agg(laps=("v_kph", "size"), **{c: (c, "mean") for c in (*CHANNELS, "gained_s")}))
    at_minima = minima.groupby(["split", "corner", "variant"], sort=False).agg(
        laps=("v_kph", "size"), v_kph=("v_kph", "mean"), at_m=("at_m", "mean"))
    drivers = points[points.variant.eq("drivers")]
    gate_rows = []
    for point, (section, column) in GATES.items():
        both = drivers[drivers.point.eq(point)].merge(observed[observed.section.eq(section)][[*LAP, column]],
                                                      on=LAP).dropna(subset=[column])
        gate_rows.append({"point": point, "laps": len(both), "difference_kph": (both.v_kph - both[column]).mean(),
                          "absolute_kph": (both.v_kph - both[column]).abs().mean()})
    at_openings = openings.groupby(["split", "corner"]).agg(
        laps=("fall_kph", "size"), past_apex_m=("past_apex_m", "mean"), fall_kph=("fall_kph", "max"),
        gain_kph=("gain_kph", "mean"))
    return (check, pd.concat([errors, whole]).reset_index(), pd.concat(subset, ignore_index=True),
            lengths.reset_index(), at_points.reset_index(), at_minima.reset_index(), pd.DataFrame(gate_rows),
            at_openings.reset_index(), per_draw)


def draw(folder):
    return Path(folder).name, *score(folder, *run(folder))


def spread(x, digits=3):
    return f"{x.mean():+.{digits}f} ({x.min():+.{digits}f} to {x.max():+.{digits}f})"


def main(out, folders):
    with ProcessPoolExecutor(max_workers=min(len(folders), 4)) as pool:
        results = list(pool.map(draw, folders))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for i, name in enumerate(TABLES):
        pd.concat([r[i + 2].assign(draw=r[0]) for r in results], ignore_index=True).to_csv(out / f"{name}.csv",
                                                                                         index=False)
    pd.DataFrame([{"draw": r[0], "replay_check_s": r[1], **r[-1]} for r in results]).to_csv(out / "draws.csv",
                                                                                          index=False)
    report(out)


def report(out):
    """Print what a run wrote to OUT."""
    tables = {name: pd.read_csv(Path(out) / f"{name}.csv") for name in TABLES}
    draws = pd.read_csv(Path(out) / "draws.csv")
    print("replay check, largest difference from the backtest's revised and race laps [s]:",
          draws.replay_check_s.max())
    print("fitted curvature scale over the draws:",
          "  ".join(f"{c} {draws[c].mean():.3f} ({draws[c].min():.3f} to {draws[c].max():.3f})"
                    for c in ("T3", "T7", "T8", "T9")))
    print("where each draw's line turns tightest, past the apex [m]:",
          "  ".join(f"T{c} {spread(draws[f'T{c} tightest_m'], 1)}" for c in MINIMA))
    g = tables["gates"].groupby("point", sort=False)
    print("drivers' speed at the gates, minus the backtest's gate speed [km/h], mean over the draws:",
          "  ".join(f"{p} {x.difference_kph.mean():+.2f} (|{x.absolute_kph.mean():.2f}|, {x.laps.min()} laps)"
                    for p, x in g))
    for split, label in (("driver", "unseen drivers"), ("stint", "final stints")):
        s = tables["sections"][tables["sections"].split.eq(split)]
        by = s.pivot_table(index=["variant", "draw"], columns="section", values="error_s", sort=False)
        deploy = s.pivot_table(index="variant", columns="section", values="deploy_mj", sort=False)
        timed = s[s.variant.eq("race")].groupby("section").timed.min()
        print(f"\n{label}: mean signed error [s] over the draws (min to max), and the replay's deployment there [MJ]")
        print("   timed laps, fewest over the draws:", "  ".join(f"{c} {timed[c]}" for c in SECTIONS))
        for variant in by.index.get_level_values(0).unique():
            e = by.loc[variant]
            print(f"   {variant:20s} " + "  ".join(f"{c} {spread(e[c])} [{deploy.loc[variant, c]:.2f}]"
                                                    for c in SECTIONS))
        c = tables["covered"][tables["covered"].split.eq(split)]
        both = c.pivot_table(index="draw", columns=["variant", "section"], values="error_s", sort=False)
        print(f"{label}: the same on the laps whose feed covers the stretch [s] (laps, fewest over the draws)")
        for variant in ("revised", "race"):
            print(f"   {variant:20s} " + "  ".join(
                f"{name} {spread(both[variant, name])} ({c[c.section.eq(name)].timed.min()})"
                for names in COVERED.values() for name in names))
        n = tables["lengths"][tables["lengths"].split.eq(split)]
        print(f"{label}: error split exactly into path length and mean speed [s], over the draws")
        for (variant, section), x in n[n.section.isin(LENGTH_SECTIONS)].groupby(["variant", "section"], sort=False):
            print(f"   {variant:8s} {section:15s} error {spread(x.error_s)}  length {spread(x.length_s)}  "
                  f"speed {spread(x.speed_s)}  drivers' extra {spread(x.extra_m, 2)} m  "
                  f"mean speed sim {x.sim_kph.mean():.1f} drivers {x.drivers_kph.mean():.1f} km/h  "
                  f"({x.timed.min()} laps)")
        p = tables["points"][tables["points"].split.eq(split)]
        v = p.pivot_table(index=["region", "point", "draw"], columns="variant", values="v_kph", sort=False)
        gained = p.pivot_table(index=["region", "point", "draw"], columns="variant", values="gained_s", sort=False)
        variants = [c for c in v.columns if c != "drivers"]
        print(f"{label}: speed at the points [km/h], the drivers' and each replay's minus theirs, over the draws "
              f"(laps, fewest over the draws)")
        for (region, point), x in v.groupby(level=[0, 1], sort=False):
            laps = p[p.region.eq(region) & p.point.eq(point) & p.variant.eq("drivers")].laps.min()
            print(f"   {point:8s} drivers {x.drivers.mean():6.1f} ({laps})  " +
                  "  ".join(f"{c} {spread(x[c] - x.drivers, 1)}" for c in variants))
        m = tables["minima"][tables["minima"].split.eq(split)]
        low = m.pivot_table(index=["corner", "draw"], columns="variant", values="v_kph", sort=False)
        print(f"{label}: minimum speed from 100 m before to 60 m after the apex [km/h]")
        for corner, x in low.groupby(level=0, sort=False):
            print(f"   T{corner} drivers {x.drivers.mean():6.1f}  " +
                  "  ".join(f"{c} {spread(x[c] - x.drivers, 1)}" for c in variants))
        where = m.pivot_table(index=["corner", "draw"], columns="variant", values="at_m", sort=False)
        print(f"{label}: where that minimum sits, past the apex [m], mean over the laps")
        for corner, x in where.groupby(level=0, sort=False):
            print(f"   T{corner} " + "  ".join(f"{c} {spread(x[c], 1)}" for c in ["drivers", *variants]))
        print(f"{label}: time each replay gains on the drivers between the points, along the line [s]")
        for region, x in gained.groupby(level=0, sort=False):
            print(f"   {region}")
            per = x.droplevel(0)
            points = list(dict.fromkeys(per.index.get_level_values(0)))
            for c in variants:
                cum = per[c].unstack("draw").loc[points]
                d = cum.diff().iloc[1:]
                print(f"   {c:20s} " + "  ".join(f"{a}→{b} {spread(d.loc[b])}" for a, b in
                                                 zip(points[:-1], points[1:], strict=True)))
        o = tables["openings"][tables["openings"].split.eq(split)].groupby("corner")
        print(f"{label}: where the straight-mode zones open past Turns 3 and 9, the race replay's largest fall in "
              f"speed between neighbouring points from 20 m before to 60 m after, and its gain across")
        for corner, x in o:
            print(f"   T{corner} opens {x.past_apex_m.min():.1f} to {x.past_apex_m.max():.1f} m past the apex, "
                  f"largest fall {x.fall_kph.max():.2f} km/h, gain {x.gain_kph.mean():.1f} km/h ({x.laps.min()} laps)")
        t = p[p.variant.isin(["drivers", "race", "straights"])].pivot_table(
            index=["region", "point"], columns="variant", values=["throttle", "deploy_kw", "straight_mode"],
            sort=False)
        print(f"{label}: throttle [%] (drivers, race, straights), the race and straights replays' deployment [kW] "
              f"and straight mode, mean over the draws")
        for (_, point), x in t.iterrows():
            print(f"   {point:8s} throttle {x['throttle', 'drivers']:5.1f} {x['throttle', 'race']:5.1f} "
                  f"{x['throttle', 'straights']:5.1f}   deploy {x['deploy_kw', 'race']:5.0f} "
                  f"{x['deploy_kw', 'straights']:5.0f} kW   straight mode {x['straight_mode', 'race']:.2f}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:]) if len(sys.argv) > 2 else report(sys.argv[1])
