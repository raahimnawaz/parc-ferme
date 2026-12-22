"""Measure and compare tyre phases and brake work across confirmed Barcelona race stints."""

import numpy as np
import pandas as pd

from ..core.car import Car, air_density
from ..laps import LAP_KEY as LAP
from ..laps import thirds
from ..sim.barcelona import fuel
from ..sim.lapsim import straight_zones
from ..sim.stint import race_laps
from . import brakes, corner_phases
from .pace import CLEAR_AIR_S

SET = ["driver", "stint", "compound"]
FERRARI = ("HAM", "LEC")


def measure(session, *, fuel_cases=None):
    sets, laps = race_laps(session)
    selected = laps[laps.green]
    ref, corners, samples, phase = corner_phases.field_passages(session, selected)
    print(f"Measured {len(phase)} corner passages", flush=True)
    wx = session.weather
    rho = air_density(wx.pressure.median(), wx.air_temperature.median(), wx.humidity.median())
    metadata = selected.set_index(LAP)
    cars = {f"fixed_{fuel}": Car(fuel_kg=fuel, rho=rho) for fuel in (5, 20, 60)}
    zones = straight_zones(ref, corners.to_dict(), session.meta["circuit_key"])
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
                working.loc[~working.corner_gap.ge(CLEAR_AIR_S), corner_phases.PHASE_METRICS] = np.nan
            result = corner_phases.stint_change(working)
            records.append(result.assign(**dict(zip(SET, key, strict=True)), traffic=label))
    return pd.concat(records, ignore_index=True)


def brake_pairs(windows):
    """Usable work bounds at each braking corner, side by side for the same driver-lap."""
    keys = ["fuel_case", *SET, "lap_number", "corner"]
    good = windows[brakes.usable_windows(windows, keys) & windows.corner.isin(brakes.BRAKE_CORNERS)]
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


def reset_sides(passages, driver, stint, start):
    """A driver's passages on the seven race laps before a stop and the seven from it, on the old and new set."""
    own = passages[passages.driver.eq(driver)]
    return (own[own.stint.eq(stint-1) & own.lap_number.between(start-7, start-1)],
            own[own.stint.eq(stint) & own.lap_number.between(start, start+6)])


def tyre_resets(phase, roster):
    """Compare Turn 10 on the seven race laps either side of a confirmed same-compound change."""
    records = []
    turn = phase[phase.corner.eq(10)]
    for row in roster[roster.confirmed & roster.stint_number.gt(1)].itertuples():
        old, new = reset_sides(turn[turn.compound.eq(row.compound)], row.driver, row.stint_number, row.lap_start)
        for label in ("all", "clear"):
            before = old if label == "all" else old[old.corner_gap.ge(CLEAR_AIR_S)]
            after = new if label == "all" else new[new.corner_gap.ge(CLEAR_AIR_S)]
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
    t10 = windows[windows.corner.eq(10) & brakes.usable_windows(windows, keys)]
    metrics = ["brake_work_low_mj", "brake_work_high_mj", "conditional_friction_low_mj", "brake_entry_kph"]
    records = []
    for key, group in phase[phase.corner.eq(10)].groupby(SET):
        driver, stint, _ = key
        early_laps, late_laps = thirds(group.lap_number)
        selection = t10[t10.driver.eq(driver) & t10.stint.eq(stint)]
        for case, g in selection.groupby("fuel_case"):
            early, late = g[g.lap_number.isin(early_laps)], g[g.lap_number.isin(late_laps)]
            if min(len(early), len(late)) < 3:
                continue
            change = late[metrics].median() - early[metrics].median()
            records.append({**dict(zip(SET, key, strict=True)), "fuel_case": case, "early": len(early),
                            "late": len(late), **change.add_prefix("change_").to_dict()})
    return pd.DataFrame(records)
