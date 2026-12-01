"""Reproduce the Barcelona field comparisons with the project's S6 and S7 estimators."""

import pandas as pd

from parc_ferme.models.stint_patterns import brake_pairs, braking_changes, measure, tyre_changes, tyre_resets
from parc_ferme.paths import REPORTS
from parc_ferme.session import Session

OUT = REPORTS / "11307" / "stint_field"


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


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    phase, windows, coverage = measure(Session(11307))
    changes = tyre_changes(phase)
    resets = tyre_resets(phase, coverage)
    windows["gain_mj"] = windows.conditional_friction_low_mj - windows.whole_window_friction_low_mj
    for name, rows in (("passages", phase), ("braking_windows", windows), ("roster", coverage),
                       ("stint_changes", changes), ("matched_braking", brake_pairs(windows)),
                       ("same_compound_resets", resets), ("reset_controls", reset_controls(phase, resets, coverage)),
                       ("braking_changes", braking_changes(windows, phase))):
        rows.to_csv(OUT / f"{name}.csv.gz", index=False)
    print(OUT)
