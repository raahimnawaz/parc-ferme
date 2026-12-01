"""Reproduce the Barcelona field comparisons with the project's S6 and S7 estimators."""

import numpy as np
import pandas as pd

from parc_ferme import warmup
from parc_ferme.core.car import Car, air_density
from parc_ferme.models import brakes, corner_phases, track_traffic
from parc_ferme.models.state import MAX_GAP_S
from parc_ferme.paths import REPORTS
from parc_ferme.session import Session
from parc_ferme.sim.stint import confirmed_laps, tyre_transitions
from parc_ferme.telemetry import corner_samples

OUT = REPORTS / "11307" / "stint_field"
LAP = ["driver_number", "lap_number"]
SET = ["driver", "stint", "compound"]
PHASE = ["corner_time_s", "entry_to_apex_s", "apex_kph", "apex_to_exit_s"]


def measure():
    session = Session(11307)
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
        declining = Car(fuel_kg=max(0., 70. - .976*(key[1]-1)), rho=rho)
        for case, car in (cars | {"declining": declining}).items():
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


def reset_controls(phase, resets, roster):
    """Contrast each non-Ferrari stop with uninterrupted sets on the same compound and race laps."""
    turn = phase[phase.corner.eq(10) & ~phase.driver.isin(["HAM", "LEC"])]
    starts = roster.set_index(["driver", "stint_number"]).lap_start
    results = []
    for stop in resets[~resets.driver.isin(["HAM", "LEC"])].itertuples():
        start = starts.loc[stop.driver, stop.new_stint]
        timed = turn[turn.compound.eq(stop.compound)].dropna(subset=["corner_time_s", "tyre_age"])
        if stop.traffic == "clear":
            timed = timed[timed.corner_gap.ge(2)]
        old = timed[timed.driver.eq(stop.driver) & timed.stint.eq(stop.new_stint-1)
                    & timed.lap_number.between(start-7, start-1)]
        new = timed[timed.driver.eq(stop.driver) & timed.stint.eq(stop.new_stint)
                    & timed.lap_number.between(start, start+6)]
        target = pd.concat([old, new]).set_index("lap_number")
        field = timed[timed.driver.ne(stop.driver) & timed.lap_number.isin(target.index)]
        for (driver, stint), g in field.groupby(["driver", "stint"]):
            before, after = g[g.lap_number < start], g[g.lap_number >= start]
            if min(len(before), len(after)) < 3:
                continue
            own_before = target.loc[before.lap_number]
            own_after = target.loc[after.lap_number]
            if own_after.tyre_age.median() >= own_before.tyre_age.median():
                continue
            own_change = own_after.corner_time_s.median() - own_before.corner_time_s.median()
            control_change = after.corner_time_s.median() - before.corner_time_s.median()
            results.append({"driver": stop.driver, "new_stint": stop.new_stint, "traffic": stop.traffic,
                            "control": driver, "control_stint": stint, "before_laps": len(before),
                            "after_laps": len(after), "prior_age_difference": (own_before.tyre_age.median()
                                                                              - before.tyre_age.median()),
                            "stopping_change_s": own_change, "staying_change_s": control_change,
                            "relative_change_s": own_change-control_change})
    return pd.DataFrame(results)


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


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    phase, windows, coverage = measure()
    changes = tyre_changes(phase)
    resets = tyre_resets(phase, coverage)
    windows["gain_mj"] = windows.conditional_friction_low_mj - windows.whole_window_friction_low_mj
    for name, rows in (("passages", phase), ("braking_windows", windows), ("roster", coverage),
                       ("stint_changes", changes), ("matched_braking", brake_pairs(windows)),
                       ("same_compound_resets", resets), ("reset_controls", reset_controls(phase, resets, coverage)),
                       ("braking_changes", braking_changes(windows, phase))):
        rows.to_csv(OUT / f"{name}.csv.gz", index=False)
    print(OUT)
