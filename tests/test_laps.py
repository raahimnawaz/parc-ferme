import numpy as np
import pandas as pd

from parc_ferme.laps import (
    lap_neutralisations,
    lap_table,
    neutralisation_periods,
    reconcile_stints,
    stops,
    within_stint_slope,
)
from parc_ferme.openf1 import _split_gap
from parc_ferme.telemetry import lap_trace


def _race(n_laps=30, pit_lap=15):
    rows = []
    t0 = pd.Timestamp("2026-06-14T13:00:00Z")
    for drv, base in ((44, 80.0), (16, 80.5)):
        for lap in range(1, n_laps + 1):
            age = lap - 1 if lap <= pit_lap else lap - pit_lap - 1
            rows.append({"driver_number": drv, "lap_number": lap,
                         "date_start": t0 + pd.Timedelta(seconds=80 * (lap - 1)),
                         "lap_duration": base + 0.05 * age + (20.0 if lap == pit_lap else 0.0),
                         "duration_sector_1": 25.0, "duration_sector_2": 30.0,
                         "duration_sector_3": base - 55.0, "i1_speed": 300, "i2_speed": 250,
                         "st_speed": 320, "is_pit_out_lap": lap == pit_lap + 1})
    laps = pd.DataFrame(rows)
    stints = pd.DataFrame([
        {"driver_number": d, "stint_number": k, "lap_start": a, "lap_end": b,
         "compound": c, "tyre_age_at_start": 0}
        for d in (44, 16)
        for k, a, b, c in ((1, 1, pit_lap, "MEDIUM"), (2, pit_lap + 1, n_laps, "HARD"))
    ])
    pit = pd.DataFrame({"driver_number": [44, 16], "lap_number": [pit_lap, pit_lap]})
    return laps, stints, pit


def test_neutralisation_uses_driver_clocks_and_waits_for_track_release():
    start = pd.Timestamp("2026-06-14T13:00:00Z")
    rc = pd.DataFrame({"date": start + pd.to_timedelta([10, 12, 15, 20, 35, 42, 45, 50, 55], unit="s"),
                       "message": ["VSC DEPLOYED", "VSC ENDING", "GREEN FLAG", "TRACK CLEAR",
                                   "SAFETY CAR DEPLOYED", "SAFETY CAR IN THIS LAP", "TRACK CLEAR",
                                   "RED FLAG", "GREEN LIGHT - PIT EXIT OPEN"],
                       "scope": ["Track", None, "Sector", "Track", None, None, "Track", "Track", "Track"],
                       "flag": [None, None, "GREEN", "CLEAR", None, None, "CLEAR", "RED", "GREEN"]})
    laps = pd.DataFrame({"date_start": start + pd.to_timedelta([0, 5, 17, 20, 42, 54], unit="s"),
                         "lap_time": [10, 10, 10, 15, 10, 5]})
    phases, seconds = lap_neutralisations(laps, neutralisation_periods(rc))
    assert phases.tolist() == ["", "VSC", "VSC", "", "SC / Red flag", "Red flag"]
    assert seconds.tolist() == [0, 5, 3, 0, 5, 5]
    rc.loc[0, "message"] = "VIRTUAL SAFETY CAR DEPLOYED"
    assert neutralisation_periods(rc)[0] == (start+pd.Timedelta(seconds=10), start+pd.Timedelta(seconds=20), "VSC")


def test_green_mask_drops_lap_one_and_pit_laps():
    laps, stints, pit = _race()
    t = lap_table(laps, stints, pit, pd.DataFrame())
    ham = t[t.driver_number == 44].set_index("lap_number")
    assert not ham.green[[1, 15, 16]].any()
    assert ham.green.drop([1, 15, 16]).all()
    assert ham.tyre_age[16] == 0 and ham.tyre_age[30] == 14


def test_within_stint_slope_recovers_known_degradation():
    laps, stints, pit = _race()
    t = lap_table(laps, stints, pit, pd.DataFrame())
    slope, se, n = within_stint_slope(t[t.green])
    assert abs(slope - 0.05) < 1e-9 and n == 2 * 27


def test_lap_trace_integrates_constant_speed():
    t0 = pd.Timestamp("2026-06-14T13:00:00Z")
    cd = pd.DataFrame({"date": t0 + pd.to_timedelta(np.arange(-1, 82, 0.27), unit="s"),
                       "speed": 216.0, "throttle": 100, "brake": 0, "n_gear": 8, "rpm": 11000})
    tr = lap_trace(cd, t0, 80.0)
    assert abs(tr.distance.iloc[-1] - 60.0 * 80.0) < 1e-6


def test_split_gap_separates_lapped_cars():
    secs, laps = _split_gap(pd.Series([1.5, "+1 LAP", None, "+2 LAPS"], dtype=object))
    assert secs.iloc[0] == 1.5 and np.isnan(secs.iloc[1])
    assert list(laps) == [0, 1, 0, 2]


def test_reconcile_stints_moves_boundary_to_pit_lap():
    laps, stints, pit = _race(pit_lap=15)
    wrong = stints.copy()
    wrong.loc[(wrong.driver_number == 44) & (wrong.stint_number == 1), "lap_end"] = 10
    wrong.loc[(wrong.driver_number == 44) & (wrong.stint_number == 2), "lap_start"] = 11
    fixed, moved = reconcile_stints(wrong, pit, laps)
    ham = fixed[fixed.driver_number == 44].sort_values("stint_number")
    assert list(ham.lap_end) == [15, 30] and list(ham.lap_start) == [1, 16]
    assert set(moved) == {44}


def race(out_laps, laps=60, lap_s=90.0):
    """One car's laps from 14:00, with the given out-laps flagged."""
    start = pd.Timestamp("2026-03-08 14:00", tz="UTC")
    n = np.arange(1, laps + 1)
    return pd.DataFrame({"driver_number": 1, "lap_number": n, "is_pit_out_lap": np.isin(n, out_laps),
                         "date_start": start + pd.to_timedelta((n - 1) * lap_s, unit="s")})


def entry(laps, out_lap, label=None, logged_s=19.0):
    """The pit log's entry for the stop before an out-lap, logged some seconds into it."""
    date = laps.set_index("lap_number").date_start[out_lap] + pd.Timedelta(seconds=logged_s)
    return {"driver_number": 1, "lap_number": out_lap - 1 if label is None else label, "date": date,
            "lane_duration": 22.0, "session_key": 9}


def test_a_pit_log_that_matches_the_out_laps_is_left_alone():
    laps = race([1, 20, 40])  # a car's first lap can be flagged too: it left the pits for the grid
    log = pd.DataFrame([entry(laps, 40), entry(laps, 20)])  # in no order
    assert stops(log, laps) is log


def test_a_stop_logged_on_the_wrong_lap_goes_where_its_time_says():
    laps = race([20, 40])
    log = pd.DataFrame([entry(laps, 20, label=46), entry(laps, 40, logged_s=68.0)])
    fixed = stops(log, laps)
    assert fixed.lap_number.tolist() == [19, 39]
    assert fixed.date.tolist() == log.date.tolist() and fixed.lane_duration.tolist() == [22.0, 22.0]
    assert fixed.columns.tolist() == log.columns.tolist()


def test_a_stop_the_log_missed_is_added_and_entries_from_before_the_race_are_dropped():
    laps = race([20, 40])
    grid = entry(laps, 1, label=1, logged_s=-3300.0)
    fixed = stops(pd.DataFrame([grid, entry(laps, 40)]), laps)
    assert fixed.lap_number.tolist() == [19, 39]
    assert fixed.date[0] == laps.date_start[19] and np.isnan(fixed.lane_duration[0])
    assert (fixed.session_key == 9).all()
