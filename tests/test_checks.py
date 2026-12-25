"""The data checks, run whole on a small race made from one simulated lap."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme import checks, cli
from parc_ferme.bench.fake import GEARING, render
from parc_ferme.bench.grip import rounded_rectangle
from parc_ferme.circuit import Circuit
from parc_ferme.core.car import Car
from parc_ferme.debrief import build
from parc_ferme.sim.lapsim import simulate

DRIVERS, LAPS = {1: "AAA", 2: "BBB", 3: "CCC"}, 20


@pytest.fixture
def race(monkeypatch):
    """A race of three cars and twenty laps with no stops, on `compound`, at a circuit whose official lap is
    `official` times the one they drive."""
    track, _ = rounded_rectangle()
    lap = simulate(track, Car(fuel_kg=20.0), np.zeros(len(track.s), bool))
    rng, start, t = np.random.default_rng(1), pd.Timestamp("2026-06-14 13:00", tz="UTC"), lap.lap_time
    feed, rows = [], []
    for number in DRIVERS:
        for n in range(LAPS):
            began = start + pd.Timedelta(seconds=n * t)
            feed.append(render(lap, GEARING, began, number, np.array([0.2, 0.24, 0.28]), rng))
            rows.append({"driver_number": number, "lap_number": n + 1, "date_start": began, "lap_duration": t,
                         "duration_sector_1": 0.3 * t, "duration_sector_2": 0.3 * t, "duration_sector_3": 0.4 * t,
                         "i1_speed": 250, "i2_speed": 250, "st_speed": 300, "is_pit_out_lap": False})
    each = pd.DataFrame({"driver_number": list(DRIVERS)})
    official_result = each.assign(code=list(DRIVERS.values()), position=each.driver_number, classified=True)
    monkeypatch.setattr(checks.jolpica, "race_round", lambda *_: 9)
    monkeypatch.setattr(checks.jolpica, "race_results", lambda *_: official_result)

    def session(name="Race", compound="HARD", official=1.01, pit=None):
        tables = {"car_data": pd.concat([c for c, _ in feed], ignore_index=True), "laps": pd.DataFrame(rows),
                  "location": pd.concat([p for _, p in feed], ignore_index=True), "drivers": each,
                  "stints": each.assign(stint_number=1, lap_start=1, lap_end=LAPS, compound=compound,
                                        tyre_age_at_start=0),
                  "pit": pd.DataFrame(), "race_control": pd.DataFrame(),
                  "session_result": each.assign(position=each.driver_number, number_of_laps=LAPS, duration=LAPS * t)}
        circuit = SimpleNamespace(name="rectangle", centreline=None, length_m=official and official * track.length)
        return SimpleNamespace(**tables | ({} if pit is None else {"pit": pit}), table=tables.__getitem__, key=1,
                               name=f"a {name}", circuit=circuit, acronyms=DRIVERS, teams=dict.fromkeys(DRIVERS, "one"),
                               meta={"session_name": name, "year": 2026, "date_start": f"{start:%Y-%m-%d}"})

    return session


def by_name(session):
    return {c.name: c for c in checks.run(session)[0]}


def test_a_dry_race_gets_every_check(race):
    found = by_name(race())
    assert list(found) == ["drivers", "lap_count", "sectors_sum_to_lap", "stints_contiguous",
                           "stints_agree_with_pit_log", "pit_stops_match_stints", "car_data_rate", "lap_distance",
                           "speed_scale", "centreline_matches_layout", "results_match_official", "green_laps",
                           "degradation_fits", "long_runs"]
    assert [name for name, c in found.items() if c.gating and not c.passed] == ["drivers"]  # there are three


@pytest.mark.parametrize("official, passed", [(1.0, True), (1.02, True), (1.04, False), (0.98, False), (None, False)])
def test_the_driven_line_must_be_as_long_as_the_official_lap(race, official, passed):
    """The line and the laps both come from the feed, so on a feed of the wrong length they still agree."""
    check = by_name(race(official=official))["lap_distance"]
    assert check.passed == passed and ("official" in check.detail)


def test_a_wet_race_fails_a_check_instead_of_stopping_them(race):
    """Laps on wet tyres are never green, and the line is drawn from the green ones."""
    found = by_name(race(compound="INTERMEDIATE"))
    assert not found["green_laps"].passed and found["green_laps"].gating
    assert found["results_match_official"].passed and found["speed_scale"].passed and "lap_distance" not in found


@pytest.mark.parametrize("name", ["Qualifying", "Sprint", "Practice 1"])
def test_other_sessions_fail_one_check_that_says_why(race, name):
    check, = checks.run(race(name=name))[0]
    assert check.gating and not check.passed and name in check.detail


def test_a_rebuilt_pit_log_says_so(race):
    """Two of the season's races have a pit log that is rebuilt from the timing's out-laps."""
    rebuilt = pd.DataFrame({"driver_number": [1], "lap_number": [9]})
    assert "rebuilt" not in by_name(race())["pit_stops_match_stints"].detail
    assert "rebuilt" in by_name(race(pit=rebuilt))["pit_stops_match_stints"].detail


def test_speed_is_checked_against_the_feeds_own_positions(race):
    """Positions reckoned from the speed channel would always agree with it."""
    s = race()
    s.location = s.location.assign(x=2 * s.location.x, y=2 * s.location.y)
    assert checks.speed_scale(s).value == pytest.approx(1, abs=0.01)


@pytest.mark.parametrize("session", [{"name": "Qualifying"}, {"compound": "WET"}])
def test_the_check_command_reports_a_session_it_cannot_analyse(race, session, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "Session", lambda key: race(**session))
    monkeypatch.setattr(cli, "REPORTS", tmp_path)
    assert cli.check(SimpleNamespace(session_key=1, overlay=("AAA", "BBB"))) == 1
    assert sorted(p.name for p in (tmp_path / "1").iterdir()) == ["checks.json", "checks.md", "laps.csv"]


def test_no_page_is_built_from_a_session_that_fails_a_check(race):
    d = build.build(race(compound="WET"))
    assert list(d) == ["checks"] and not all(c["passed"] for c in d["checks"])


def test_a_circuit_on_neither_list_is_ingested_without_a_length(monkeypatch, capsys):
    """Sakhir, where the cars were tested before the season."""
    corners = pd.DataFrame({"number": range(1, 16)})
    sakhir = Circuit(63, 2026, "Sakhir", corners, None, None, {}, 0.0)
    assert sakhir.length_m is None
    monkeypatch.setattr(cli, "fetch_session", lambda key, refresh: {"circuit_key": 63, "year": 2026})
    monkeypatch.setattr(cli, "load_circuit", lambda key, year: sakhir)
    assert cli.ingest(SimpleNamespace(session_key=11465, refresh=False)) == 0
    assert "15 corners" in capsys.readouterr().out
