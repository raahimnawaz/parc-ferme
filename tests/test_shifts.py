import tomllib

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.shifts import RATIOS, simulated_runs
from parc_ferme.models.shifts import cars, full_throttle, gear_ratios, jumps, mean_push, split, to_toml
from parc_ferme.sim.drivetrain import Drivetrain

CASES = {"no spin, no loss": (0.0, 0.0), "gains": (0.065, 0.011), "loses": (0.030, 0.030)}


def measured(engine_kgm2, lost_s, seed=3):
    samples, given = simulated_runs(engine_kgm2, lost_s, seed)
    ratios = gear_ratios(samples)
    changes = jumps(samples, ratios).join(given, on=["run", "gear"])
    return changes, jumps(samples, ratios, shift=False)


@pytest.fixture(scope="module")
def bench():
    return {name: measured(*case) for name, case in CASES.items()}


@pytest.mark.parametrize("case", CASES)
def test_the_jump_at_a_change_up_is_the_energy_it_hands_over(bench, case):
    changes, control = bench[case]
    truth = np.average(changes.given_kj, weights=1 / changes.push_se ** 2)
    assert mean_push(changes)[0] - mean_push(control)[0] == pytest.approx(truth, abs=0.9)


def test_a_window_without_a_change_shows_no_jump(bench):
    for _, control in bench.values():
        assert abs(mean_push(control)[0]) < 0.6


@pytest.mark.parametrize("case", CASES)
def test_the_split_recovers_the_inertia_and_the_drive_lost(bench, case):
    engine_kgm2, lost_s = CASES[case]
    changes, control = bench[case]
    found = split(changes, mean_push(control)[0])
    assert found["engine_kgm2"] == pytest.approx(engine_kgm2, abs=0.02)
    assert found["lost_s"] == pytest.approx(lost_s, abs=0.008)


def test_gear_ratios_come_back_from_rounded_speeds_and_revs():
    samples, _ = simulated_runs(0.065, 0.011, seed=5)
    found = gear_ratios(samples).loc["Bench"]
    assert np.allclose(found[[4, 5, 6, 7, 8]], RATIOS[3:], rtol=0.004)


def test_a_team_whose_gear_channel_is_dead_is_left_out():
    """McLaren's read 0 all through Miami's sprint qualifying."""
    samples, _ = simulated_runs(0.065, 0.011, seed=5, drivers=2, laps=8)
    samples.loc[samples.driver_number == 2, ["team", "n_gear"]] = ["Dead", 0]
    ratios = gear_ratios(samples)
    assert list(ratios.index) == ["Bench"]
    assert set(jumps(samples, ratios).team) == {"Bench"}


def feed(speed, *, throttle=100, gap_after=None, driver=1, start="2026-06-14 13:00:00"):
    t = 0.25 * np.arange(len(speed), dtype=float)
    if gap_after is not None:
        t[gap_after + 1:] += 2.0
    return pd.DataFrame({"date": pd.Timestamp(start, tz="UTC") + pd.to_timedelta(t, unit="s"), "driver_number": driver,
                         "speed": speed, "rpm": 11000, "n_gear": 6, "throttle": throttle, "brake": 0})


def runs(car_data):
    laps = pd.DataFrame({"driver_number": [1, 1, 2], "lap_number": [4, 5, 9],
                         "date_start": pd.to_datetime(["2026-06-14 12:59:59", "2026-06-14 13:00:05",
                                                       "2026-06-14 12:59:58"], utc=True)})
    return full_throttle(car_data, laps)


def test_a_run_ends_at_a_lift_a_gap_in_the_feed_and_the_next_driver():
    speed = np.linspace(200, 260, 12)
    lifted = np.where(np.arange(12) == 5, 40, 100)
    assert runs(feed(speed)).run.nunique() == 1
    assert runs(feed(speed, throttle=lifted)).groupby("run").size().tolist() == [5, 6]
    assert runs(feed(speed, gap_after=5)).groupby("run").size().tolist() == [6, 6]
    both = pd.concat([feed(speed), feed(speed, driver=2)])
    assert runs(both).groupby("run").driver_number.unique().map(len).tolist() == [1, 1]


def test_a_run_shorter_than_four_samples_is_left_out():
    assert runs(feed(np.linspace(200, 210, 3))).empty


def test_each_sample_knows_its_lap_and_how_far_into_it_the_run_began():
    speed = np.full(40, 180.0)  # 50 m/s, so 12.5 m a sample; lap 5 starts on sample 20
    found = runs(feed(speed, throttle=np.where(np.arange(40) == 28, 0, 100)))
    assert found.lap.tolist() == [4] * 20 + [5] * 19
    assert found.groupby("run").start_m.first().tolist() == pytest.approx([0.0, 9 * 12.5])


def test_a_team_gets_a_second_entry_from_the_day_its_ratios_change():
    """Two teams over ten race weekends. `Bench` shortens every gear by 4% for the seventh."""
    dates = pd.date_range("2026-03-06", periods=10, freq="14D").strftime("%Y-%m-%d")
    rows, found = [], []
    changes, control = measured(0.065, 0.011)
    for n, date in enumerate(dates):
        for team, factor in (("Bench", 0.96 if n >= 6 else 1.0), ("Other", 1.0)):
            rows.append({"team": team, "date": date} | dict(zip(range(1, 9), factor * RATIOS, strict=True)))
            for d, change in ((changes, True), (control, False)):
                found.append(d.assign(team=team, date=date, session_key=n, change=change))
    found = cars(pd.DataFrame(rows), pd.concat(found))
    assert [(c["team"], c["since"]) for c in found] == [("Bench", dates[0]), ("Bench", dates[6]), ("Other", dates[0])]
    assert np.allclose(found[1]["kph_per_krpm"], 0.96 * RATIOS, atol=0.01)
    assert np.allclose(found[2]["upshift_rpm"], 11900, atol=100)
    assert found[2]["lost_ms"] == pytest.approx(11, abs=4)
    read = tomllib.loads(to_toml(found))["car"]
    assert [c["since"].isoformat() for c in read] == [c["since"] for c in found]
    assert read[1]["kph_per_krpm"] == found[1]["kph_per_krpm"]


def test_every_2026_team_has_a_measured_drivetrain():
    for team in ("Alpine", "Aston Martin", "Audi", "Cadillac", "Ferrari", "Haas F1 Team", "McLaren", "Mercedes",
                 "Racing Bulls", "Red Bull Racing", "Williams"):
        train = Drivetrain.team(team, "2026-06-14")
        assert len(train.rad_per_m) == 8 and (np.diff(train.rad_per_m) < 0).all(), team
        assert (np.diff(train.upshift_ms[:-1]) > 0).all() and train.upshift_ms[-1] == np.inf, team
        assert 80 < 3.6 * train.upshift_ms[0] < 125 and 275 < 3.6 * train.upshift_ms[-2] < 345, team
        assert 0 <= train.lost_s < 0.03, team


def test_a_change_of_ratios_applies_from_the_race_it_was_made_for():
    before, after = Drivetrain.team("Audi", "2026-08-23"), Drivetrain.team("Audi", "2026-09-06")
    assert after.rad_per_m[7] / before.rad_per_m[7] == pytest.approx(1.05, abs=0.02)
    assert np.array_equal(Drivetrain.team("Ferrari", "2026-08-23").rad_per_m,
                          Drivetrain.team("Ferrari", "2026-09-06").rad_per_m)
