"""Measure and compare tyre phases and brake work across confirmed Barcelona race stints."""

import numpy as np
import pandas as pd

from .. import warmup
from ..core.car import Car, air_density
from ..sim.barcelona import fuel
from ..sim.stint import confirmed_laps, tyre_transitions
from ..telemetry import corner_samples
from . import brakes, corner_phases, track_traffic
from .state import MAX_GAP_S

LAP = ["driver_number", "lap_number"]
SET = ["driver", "stint", "compound"]
PHASE = ["corner_time_s", "entry_to_apex_s", "apex_kph", "apex_to_exit_s"]


def measure(session, *, fuel_cases=None):
    sets = tyre_transitions(session.stints, session.pit)
    laps = confirmed_laps(session.laps, sets, session.pit, session.race_control)
    selected = laps[laps.green].copy()
    selected["driver"] = selected.driver_number.map(session.acronyms)
    race = warmup.laps(session)
    ref, corners, samples = corner_samples(session, race[race.green], selected, MAX_GAP_S)
    fractions = {n: ref.lap_distance(s)/ref.length for n, s in corners.items()}
    traffic = track_traffic.corner_gaps(session.location, selected, ref, fractions)
    phase = corner_phases.passages(selected, ref, corners, samples, traffic)
    print(f"Measured {len(phase)} corner passages", flush=True)
    wx = session.weather
    rho = air_density(wx.pressure.median(), wx.air_temperature.median(), wx.humidity.median())
    metadata = selected.set_index(LAP)
    cars = {f"fixed_{fuel}": Car(fuel_kg=fuel, rho=rho) for fuel in (5, 20, 60)}
    zones = cars["fixed_20"].rules["active_aero"]["zones"][str(session.meta["circuit_key"])]
    parts = []
    for key, trace in samples.groupby(LAP, sort=False):
        lap = metadata.loc[key]
        declining = Car(fuel_kg=fuel(key[1]), rho=rho)
        for case, car in (cars | {"declining": declining}).items():
            if fuel_cases is not None and case not in fuel_cases:
                continue
            rows = brakes.windows(trace, ref, corners, car, zones)
            if not rows.empty:
                parts.append(rows.assign(driver=lap.driver, driver_number=key[0], lap_number=key[1],
                                         stint=lap.stint_number, compound=lap.compound,
                                         fuel_case=case, fuel_kg=car.fuel_kg))
    windows = pd.concat(parts, ignore_index=True)
    coverage = sets[["driver_number", "stint_number", "compound", "lap_start", "date"]].copy()
    coverage["driver"] = coverage.driver_number.map(session.acronyms)
    initial = coverage.stint_number.eq(1) & coverage.lap_start.eq(1)
    coverage["confirmed"] = initial | coverage.date.notna()
    counts = selected.groupby(["driver_number", "stint_number"]).size().rename("green_laps")
    coverage = coverage.join(counts, on=["driver_number", "stint_number"])
    coverage["green_laps"] = coverage.green_laps.fillna(0).astype(int)
    return phase, windows, coverage


def tyre_changes(phase):
    records = []
    for key, group in phase.groupby(SET):
        for label in ("all", "clear"):
            working = group.copy()
            if label == "clear":
                # Preserve the original lap thirds and remove unsupported observations within them.
                working.loc[~working.corner_gap.ge(2), PHASE] = np.nan
            result = corner_phases.stint_change(working)
            records.append(result.assign(**dict(zip(SET, key, strict=True)), traffic=label))
    return pd.concat(records, ignore_index=True)


def brake_pairs(windows):
    # One uninterrupted, assigned window at each corner on the same driver-lap.
    # Exclude a split window even when just one of its pieces has intact boundaries.
    keys = ["fuel_case", *SET, "lap_number", "corner"]
    unique = ~windows.duplicated(keys, keep=False)
    good = windows[unique & windows.friction_bounds_compatible & ~windows.gap_before
                   & ~windows.gap_after & windows.corner.isin([1, 7, 10])]
    wide = good.pivot(index=keys[:-1], columns="corner", values=["brake_work_low_mj", "brake_work_high_mj"])
    wide.columns = [f"{metric}_t{int(n)}" for metric, n in wide.columns]
    return wide.reset_index()


def tyre_summary(changes):
    records = []
    metrics = [c for c in changes if c.startswith("change_")]
    for (traffic, corner), group in changes.groupby(["traffic", "corner"]):
        for metric in metrics:
            values = group.set_index("driver")[metric].dropna()
            drivers = values.groupby(level="driver").median()
            records.append({"corner": corner, "traffic": traffic, "metric": metric, "stints": len(values),
                            "up": values.gt(0).sum(), "down": values.lt(0).sum(), "stint_median": values.median(),
                            "drivers": len(drivers), "drivers_up": drivers.gt(0).sum(),
                            "drivers_down": drivers.lt(0).sum(), "driver_median": drivers.median(),
                            "driver_q25": drivers.quantile(.25), "driver_q75": drivers.quantile(.75)})
    return pd.DataFrame(records)


def pair_summary(pairs):
    records = []
    for case, g in pairs.groupby("fuel_case"):
        for a, b in [(1, 10), (10, 7), (1, 7)]:
            margin = g[f"brake_work_low_mj_t{a}"] - g[f"brake_work_high_mj_t{b}"]
            reverse = g[f"brake_work_low_mj_t{b}"] - g[f"brake_work_high_mj_t{a}"]
            sample = g.assign(margin=margin).dropna(subset=["margin"])
            stints = sample.groupby(["driver", "stint"]).margin.median()
            drivers = stints.groupby("driver").median()
            records.append({"fuel_case": case, "a": a, "b": b, "pairs": len(sample), "a_greater": margin.gt(0).sum(),
                            "overlap": ((margin <= 0) & (reverse <= 0)).sum(), "b_greater": reverse.gt(0).sum(),
                            "stints": len(stints), "stints_positive_margin": stints.gt(0).sum(),
                            "drivers": len(drivers), "drivers_positive_margin": drivers.gt(0).sum()})
    return pd.DataFrame(records)


def tyre_resets(phase, roster):
    """Compare Turn 10 on the seven race laps either side of a confirmed same-compound change."""
    records = []
    turn = phase[phase.corner.eq(10)]
    for row in roster[roster.confirmed & roster.stint_number.gt(1)].itertuples():
        driver = turn[turn.driver.eq(row.driver) & turn.compound.eq(row.compound)]
        old = driver[driver.stint.eq(row.stint_number-1) & driver.lap_number.between(row.lap_start-7, row.lap_start-1)]
        new = driver[driver.stint.eq(row.stint_number) & driver.lap_number.between(row.lap_start, row.lap_start+6)]
        for label in ("all", "clear"):
            before = old if label == "all" else old[old.corner_gap.ge(2)]
            after = new if label == "all" else new[new.corner_gap.ge(2)]
            before, after = (g.dropna(subset=["corner_time_s", "tyre_age"]) for g in (before, after))
            if min(len(before), len(after)) < 3 or after.tyre_age.median() >= before.tyre_age.median():
                continue
            records.append({"driver": row.driver, "new_stint": row.stint_number, "compound": row.compound,
                            "traffic": label, "before_laps": len(before), "after_laps": len(after),
                            "age_change": after.tyre_age.median()-before.tyre_age.median(),
                            "change_corner_time_s": after.corner_time_s.median()-before.corner_time_s.median()})
    return pd.DataFrame(records)


def braking_changes(windows, phase):
    """Compare sampled Turn 10 work over the same early and late groups as the tyre analysis."""
    keys = ["driver", "lap_number", "corner", "fuel_case"]
    t10 = windows[windows.corner.eq(10) & ~windows.duplicated(keys, keep=False)
                  & windows.friction_bounds_compatible & ~windows.gap_before & ~windows.gap_after]
    records = []
    for key, group in phase[phase.corner.eq(10)].groupby(SET):
        driver, stint, _ = key
        nums = np.sort(group.lap_number.unique())
        third = len(nums)//3
        selection = t10[t10.driver.eq(driver) & t10.stint.eq(stint)]
        for case, g in selection.groupby("fuel_case"):
            early, late = g[g.lap_number.isin(nums[:third])], g[g.lap_number.isin(nums[len(nums)-third:])]
            if min(len(early), len(late)) < 3:
                continue
            metrics = ["brake_work_low_mj", "brake_work_high_mj", "conditional_friction_low_mj", "brake_entry_kph"]
            change = late[metrics].median() - early[metrics].median()
            records.append({**dict(zip(SET, key, strict=True)), "fuel_case": case, "early": len(early),
                            "late": len(late), **change.add_prefix("change_").to_dict()})
    return pd.DataFrame(records)
