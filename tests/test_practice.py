"""Practice long runs, and a weekend's practice sessions read as one."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme import practice

START = pd.Timestamp("2026-06-12 11:30", tz="UTC")


def session(sets, start=START, stuck=(), silent=()):
    """A practice session from its sets of tyres: driver, first lap and the time of every lap [s]. The cars go round a
    circle, but the positions of the laps in `stuck` (driver, lap) don't move, and those in `silent` have no
    telemetry."""
    laps, stints, positions, telemetry = [], [], [], []
    for k, (driver, first, times) in enumerate(sets, 1):
        for i, seconds in enumerate(times):
            laps.append({"driver_number": driver, "lap_number": first + i, "lap_duration": seconds,
                         "date_start": start + pd.Timedelta(seconds=100 * (first + i)), "duration_sector_1": 25.0,
                         "duration_sector_2": 30.0, "duration_sector_3": 25.0, "i1_speed": 300, "i2_speed": 250,
                         "st_speed": 320, "is_pit_out_lap": i == 0})
            t = np.linspace(0, seconds, 200, endpoint=False)
            angle = np.where((driver, first + i) in stuck, 1.0, 2 * np.pi * t / seconds)
            positions.append(pd.DataFrame({"date": laps[-1]["date_start"] + pd.to_timedelta(t, unit="s"),
                                           "driver_number": driver, "x": 7000 * np.cos(angle),
                                           "y": 7000 * np.sin(angle), "z": 0}))
            speed, throttle = (0, 104) if (driver, first + i) in silent else (200, 50)
            telemetry.append(positions[-1][["date", "driver_number"]].assign(speed=speed, throttle=throttle))
        stints.append({"driver_number": driver, "stint_number": k, "lap_start": first,
                       "lap_end": first + len(times) - 1, "compound": "MEDIUM", "tyre_age_at_start": 0})
    drivers = sorted({driver for driver, *_ in sets})
    return SimpleNamespace(
        laps=pd.DataFrame(laps), stints=pd.DataFrame(stints), pit=pd.DataFrame(), race_control=pd.DataFrame(),
        acronyms={d: f"D{d}" for d in drivers}, teams=dict.fromkeys(drivers, "one"), meta={"circuit_key": 15},
        circuit="Barcelona", weather=pd.DataFrame({"date": [start], "air_temperature": [20.0]}),
        car_data=pd.concat(telemetry, ignore_index=True),
        location=pd.concat(positions, ignore_index=True))


def green(table):
    return {(d, n) for d, n in zip(table.driver_number, table.lap_number, strict=True)
            if table.green[(table.driver_number == d) & (table.lap_number == n)].item()}


def test_the_first_and_last_lap_of_a_set_dont_count():
    table = practice.long_runs(session([(44, 1, [80.0] * 10)]))
    assert green(table) == {(44, n) for n in range(2, 10)}
    assert set(table.driver) == {"D44"} and set(table.team) == {"one"}


def test_a_run_needs_four_laps_without_a_break():
    slow = [80.0, 80.0, 80.0, 120.0, 80.0, 80.0, 80.0, 80.0]  # the fourth lap is a cool-down lap
    table = practice.long_runs(session([(44, 1, [80.0] * 6), (16, 1, [80.0] * 5), (63, 1, slow)]))
    assert green(table) == {(44, n) for n in range(2, 6)}


def test_a_run_far_off_the_sessions_pace_doesnt_count():
    table = practice.long_runs(session([(44, 1, [80.0] * 12), (16, 1, [81.0] * 12), (63, 1, [90.0] * 8)]))
    assert {d for d, _ in green(table)} == {44, 16}


def test_a_lap_the_position_feed_lost_doesnt_count():
    table = practice.long_runs(session([(44, 1, [80.0] * 10), (16, 1, [80.0] * 10)], stuck={(44, 5), (44, 6)}))
    assert green(table) == {(16, n) for n in range(2, 10)} | {(44, n) for n in (2, 3, 4, 7, 8, 9)}


def test_a_lap_without_telemetry_doesnt_count():
    table = practice.long_runs(session([(44, 1, [80.0] * 10), (16, 1, [80.0] * 10)], silent={(44, 5), (44, 6)}))
    assert green(table) == {(16, n) for n in range(2, 10)} | {(44, n) for n in (2, 3, 4, 7, 8, 9)}


def test_a_weekends_sessions_are_read_as_one(monkeypatch):
    later = START + pd.Timedelta(days=1)
    stored = {1: session([(44, 1, [80.0] * 6)]), 2: session([(44, 1, [80.0] * 3)], later),
              3: session([(44, 1, [80.0] * 7)], later)}
    monkeypatch.setattr(practice, "Session", stored.__getitem__)
    weekend, table = practice.weekend((1, 2, 3))
    first, third = {(44, n) for n in range(2, 6)}, {(44, 100 + n) for n in range(2, 7)}  # the second has no long run
    assert green(table) == first | third
    assert len(weekend.car_data) == len(weekend.location) == 13 * 200 and len(weekend.weather) == 2
    assert weekend.meta == {"circuit_key": 15} and weekend.circuit == "Barcelona"
    # `models.driving` matches the feed's own laps to the table's by driver and number.
    both = weekend.laps.merge(table, on=["driver_number", "lap_number"], suffixes=("", "_table"))
    assert len(both) == len(table) == 13 and (both.date_start == both.date_start_table).all()


def test_a_weekend_without_long_runs_is_refused(monkeypatch):
    monkeypatch.setattr(practice, "Session", {1: session([(44, 1, [80.0] * 3)])}.__getitem__)
    with pytest.raises(ValueError, match="no long runs"):
        practice.weekend((1,))


def test_a_push_lap_is_close_to_the_drivers_own_best():
    slow_car = [100.0, 84.0, 99.0, 84.9, 98.0, 86.0, 97.0]
    table = practice.push_laps(session([(44, 1, [96.0, 80.0, 95.0, 80.9, 94.0, 82.0, 93.0]), (11, 1, slow_car)]))
    assert green(table) == {(44, 2), (44, 4), (11, 2), (11, 4)}


@pytest.mark.parametrize("lost", ["stuck", "silent"])
def test_a_push_lap_the_feed_lost_doesnt_count(lost):
    sets = [(d, 1, [96.0, 80.0, 95.0, 80.5, 94.0]) for d in (44, 11, 16)]
    assert (44, 4) not in green(practice.push_laps(session(sets, **{lost: [(44, 4)]})))


def test_a_weekends_push_laps_are_read_as_one_session(monkeypatch):
    held = {1: session([(44, 1, [96.0, 80.0, 95.0, 80.5])]), 2: session([(44, 1, [96.0, 79.0, 95.0, 88.0])])}
    monkeypatch.setattr(practice, "Session", held.get)
    pooled, table = practice.weekend((1, 2), practice.push_laps)
    assert green(table) == {(44, 2), (44, 4), (44, 102)}
    assert set(pooled.laps.lap_number) == {1, 2, 3, 4, 101, 102, 103, 104}


@pytest.mark.parametrize("first", [1.0, np.nan])
def test_qualifying_has_a_best_lap_in_each_part(first):
    """The track gains two seconds between the first part and the second. The first part's best is still a push lap.
    Until June the feed left the first part without a number."""
    one = session([(44, 1, [96.0, 82.0, 95.0, 84.0, 94.0, 80.0, 95.0])])
    one.race_control = pd.DataFrame({"date": START + pd.to_timedelta([0, 100, 550, 700], unit="s"),
                                     "qualifying_phase": [first, first, 2, 2], "message": "SESSION STARTED"})
    table = practice.push_laps(one)
    assert table.part.tolist() == [1, 1, 1, 1, 1, 2, 2]  # laps start every 100 s, the first at 100
    assert green(table) == {(44, 2), (44, 6)}


def test_other_sessions_have_one_part():
    assert set(practice.push_laps(session([(44, 1, [96.0, 80.0, 95.0])])).part) == {1}
