from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme import checks

NAMES = {1: "AAA", 2: "BBB"}
STINTS = pd.DataFrame({"driver_number": [1, 1, 2], "stint_number": [1, 2, 1]})
START = pd.Timestamp("2026-06-13 14:00", tz="UTC")


def session(kind, **tables):
    return SimpleNamespace(meta={"session_type": kind}, acronyms=NAMES, **tables)


def test_pits_skips_sessions_without_a_pit_log():
    check = checks.pits(session("Qualifying", pit=pd.DataFrame(), stints=STINTS))
    assert check.passed and not check.gating


def test_pits_counts_an_empty_race_log_as_no_stops():
    check = checks.pits(session("Race", pit=pd.DataFrame(), stints=STINTS))
    assert not check.passed and check.gating and "AAA" in check.detail
    assert checks.pits(session("Race", pit=pd.DataFrame(), stints=STINTS[STINTS.stint_number == 1])).passed


def test_car_data_rate_ends_a_qualifying_session_at_its_last_lap():
    laps = pd.DataFrame({"driver_number": [1, 1, 2], "date_start": [START, START + pd.Timedelta(seconds=90), START],
                         "lap_duration": [90., 80., 85.]})
    # Outside a race OpenF1's duration is a best lap, one per qualifying segment.
    best = pd.DataFrame({"driver_number": [1, 2],
                         "duration": [np.array([80., 79.5, 79.]), np.array([85., 84., np.nan])]})
    times = pd.date_range(START, START + pd.Timedelta(seconds=170), freq="250ms")
    car_data = pd.concat([pd.DataFrame({"driver_number": n, "date": times}) for n in NAMES])
    check = checks.car_data_rate(session("Qualifying", laps=laps, session_result=best, car_data=car_data))
    assert check.passed and check.value == pytest.approx(4.)
    race = session("Race", laps=laps, session_result=best.assign(duration=[170., 160.]), car_data=car_data)
    assert checks.car_data_rate(race).passed


def test_run_leaves_race_only_checks_to_races(monkeypatch):
    called = []

    def stub(name):
        def check(*args):
            called.append(name)
            return checks.Check(name, True, "")
        return check

    for name in ("drivers", "lap_count", "sectors", "pits", "car_data_rate", "lap_distance", "speed_scale", "layout",
                 "results"):
        monkeypatch.setattr(checks, name, stub(name))
    monkeypatch.setattr(checks, "stints", lambda s: [checks.Check("stints", True, "")])
    monkeypatch.setattr(checks, "warmups", lambda t: called.append("warmups") or [])
    monkeypatch.setattr(checks.warmup, "laps", lambda s: pd.DataFrame())
    checks.run(session("Qualifying"))
    assert "results" not in called and "warmups" not in called and "car_data_rate" in called
    called.clear()
    checks.run(session("Race"))
    assert "results" in called and "warmups" in called
