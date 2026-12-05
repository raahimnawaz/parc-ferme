from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.sim.pit_exit import issue, rejoin_gap


def test_exit_gap_uses_only_fresh_fixes_through_exit():
    t = np.array([8., 9., 10., 11.])
    series = {44: (t, np.array([40., 60., 80., 999.]), t*0),
              1: (t, np.array([50., 75., 100., 120.]), t*0),
              2: (t, np.array([30., 40., 79., 110.]), t*0)}
    cutoff = pd.Timestamp(10, unit="s", tz="UTC")
    gap, ahead = rejoin_gap(series, 44, cutoff, 1000.)
    assert ahead == 1 and gap == pytest.approx(.8)
    assert rejoin_gap(series, 44, cutoff + pd.Timedelta(seconds=5), 1000.) == (None, None)


def test_early_forecast_cannot_see_heldout_pace_or_future_laps():
    cutoff = pd.Timestamp("2026-06-14 13:19:00Z")
    stop = SimpleNamespace(driver_number=4, date=cutoff, lap_start=12, tyre_age_at_start=0, compound="HARD")
    rows = pd.DataFrame([dict(driver_number=d, team=str(d), stint_number=1, compound="SOFT", tyre_age=n,
                              lap_number=n, lap_time=82.+n/12+d/6, entry=n/12, exposure=n/15,
                              available=cutoff+pd.Timedelta(minutes=n-12))
                         for d in range(1, 5) for n in range(2, 16)])
    keys = pd.DataFrame({"driver_number": [1, 2, 3], "stint_number": 1})
    names = {i: str(i) for i in range(1, 5)}

    def run(rows):
        return issue(stop, rows, keys, {}, 4500., names, names, [])

    before = run(rows)
    rows.loc[rows.driver_number.eq(4), "lap_time"] += 30.
    rows.loc[rows.available.gt(cutoff), ["lap_time", "exposure", "entry"]] = 1000.
    after = run(rows)
    assert before == after
    assert before["compound_laps"] == 0
    assert before["last_training"] <= before["cutoff"]
    for r in before["laps"].values():
        assert 75 < r["pace"] < 92 and r["pace"] == r["baseline"]
