"""Do the braking-split tests catch a replay that drops the utilisation or the wings, and a table that times the
drivers' braking over the sim's section time?"""
import sys

import pandas as pd

sys.path.insert(0, "tests")
import test_braking_split as T  # noqa: E402

from parc_ferme.bench import braking_split as B  # noqa: E402

real_replay, real_table = B.replay, B.section_table


def no_utilisation(cal, line, zones, lap, conditions, *, utilisation=None, wing_close_s=0., factors=None):
    return real_replay(cal, line, zones, lap, conditions, wing_close_s=wing_close_s, factors=factors)


def no_wings(cal, line, zones, lap, conditions, *, utilisation=None, wing_close_s=0., factors=None):
    return real_replay(cal, line, zones, lap, conditions, utilisation=utilisation, factors=factors)


def sim_clock(sections, observed):
    observed = observed.assign(observed_s=observed.observed_s)
    t = real_table(sections, observed)
    return t.assign(drivers_brake_s=t.drivers_brake_s / t.error_s.abs().clip(lower=1e-9) * 0 + t.brake_s)


for name, attr, fake, test in (("drops utilisation", "replay", no_utilisation, "test_each_variant_changes_one_thing"),
                               ("drops wings", "replay", no_wings, "test_each_variant_changes_one_thing"),
                               ("sim braking as drivers'", "section_table", sim_clock, "test_section_table_sets")):
    setattr(B, attr, fake)
    fn = next(getattr(T, n) for n in dir(T) if n.startswith(test))
    try:
        fn()
        print(f"{name:24s} passes (not caught)")
    except AssertionError as e:
        print(f"{name:24s} FAILS: {(str(e).splitlines() or ['assert'])[0][:90]}")
    B.replay, B.section_table = real_replay, real_table
