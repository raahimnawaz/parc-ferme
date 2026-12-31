"""A profile for each car: its grip, downforce and drag against the middle of the field, from many sessions."""

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.profiles import imagined
from parc_ferme.core.car import Car
from parc_ferme.models import profile
from parc_ferme.models.profile import PARTS, Profile, Spreads

KNOWN = Spreads(team=(0.015, 0.05, 0.06), driver=(0.01, 0.02, 0.01), weekend=(0.004, 0.01, 0.01),
                session={"qualifying": (0.004, 0.01, 0.01)}, noise={"corner": 0.02, "straight": 0.015, "lap": 0.003},
                half_life=8.0)
# What 1% more grip, 1% more downforce and 1 m^2 more drag do to ln(reading): slow and fast corners, straights, a lap
POINTS = pd.DataFrame([("corner", 1, 0.55, 0.05, 0.0), ("corner", 2, 0.60, 0.10, 0.0), ("corner", 3, 0.65, 0.18, 0.0),
                       ("corner", 4, 0.75, 0.28, 0.0), ("corner", 5, 0.95, 0.45, 0.0), ("corner", 6, 0.62, 0.12, 0.0),
                       ("straight", 1, 0.03, 0.01, -0.16), ("straight", 2, 0.08, 0.03, -0.11),
                       ("straight", 3, 0.05, 0.02, -0.13), ("lap", 0, -0.32, -0.11, 0.06)],
                      columns=["kind", "point", *PARTS])


def season(seed, rounds=16, teams=6, spreads=KNOWN, **more):
    """A made-up season (`bench.profiles.imagined`) at circuits that all have these POINTS."""
    return imagined([POINTS] * rounds, spreads, seed, teams, **more)


def test_a_level_or_a_quicker_track_changes_no_gap():
    readings, _ = season(1)
    faster = readings.assign(log=readings.log + 0.3 * readings.point + 0.02 * readings.part * readings.grip)
    gaps = profile.gaps(readings, KNOWN)
    assert profile.gaps(faster, KNOWN).to_numpy() == pytest.approx(gaps.to_numpy(), abs=1e-9)


def test_only_the_quick_cars_running_at_the_end_doesnt_hide_their_gap():
    """The later part has the quicker half alone, so comparing each part with its own middle would halve their lead."""
    readings, truth = season(2, evolution=0.02, quiet=True)
    gap = profile.gaps(readings, KNOWN)
    lap = readings.kind.eq("lap") & readings["round"].eq(3)
    first, last = (gap[lap & readings.part.eq(part)].set_axis(readings.driver[lap & readings.part.eq(part)])
                   for part in (0, 1))
    assert last.to_numpy() == pytest.approx(first[last.index].to_numpy(), abs=4e-4)


def test_every_part_of_a_profile_is_found_without_noise():
    still = Spreads(**(vars(KNOWN) | {"weekend": (1e-6,) * 3, "session": {"qualifying": (1e-6,) * 3},
                                      "noise": dict.fromkeys(KNOWN.noise, 1e-4), "half_life": 1e6}))
    readings, truth = season(3, spreads=still, quiet=True)
    found = profile.profiles(readings, still, at=5)
    known = pd.DataFrame({driver: q[5] for (_, driver), q in truth.items()}, PARTS).T
    said = pd.DataFrame({driver: found[team, driver].mean for team, driver in truth}, PARTS).T
    known, said = known - known.mean(), said - said.mean()
    assert said.grip.to_numpy() == pytest.approx(known.grip.to_numpy(), abs=0.002)
    assert said.downforce.to_numpy() == pytest.approx(known.downforce.to_numpy(), abs=0.01)
    assert said.drag.to_numpy() == pytest.approx(known.drag.to_numpy(), abs=0.01)


def test_the_ranges_hold_the_true_profiles_as_often_as_they_say():
    held = []
    for seed in range(8):
        readings, truth = season(seed, teams=11)
        found = profile.profiles(readings[readings["round"] != 9], KNOWN, at=9)
        middle = np.mean([q[9] for q in truth.values()], axis=0)
        for who, q in truth.items():
            off = found[who].mean - (q[9] - middle)
            held.append(np.abs(off) < 1.2816 * np.sqrt(np.diag(found[who].cov)))
    held = np.mean(held, axis=0)
    assert ((held > 0.72) & (held < 0.88)).all(), held  # 80% ranges


def test_the_spreads_are_found():
    readings, _ = season(5, rounds=20, teams=11)
    found = profile.learn(readings)
    assert found.noise["corner"] == pytest.approx(0.02, rel=0.1)
    assert found.noise["straight"] == pytest.approx(0.015, rel=0.1)
    assert np.hypot(found.team[0], found.driver[0]) == pytest.approx(np.hypot(0.015, 0.01), rel=0.4)
    assert np.hypot(found.team[2], found.driver[2]) == pytest.approx(np.hypot(0.06, 0.01), rel=0.4)


def test_a_driver_with_no_laps_gets_the_teams_car_and_a_new_team_the_middle():
    readings, _ = season(6)
    found = profile.profiles(readings[readings.driver != "2b"], KNOWN, at=5, entries=[("T2", "2b"), ("new", "x")])
    assert found["T2", "2b"].mean == pytest.approx(found["T2"].mean)
    assert np.diag(found["T2", "2b"].cov) == pytest.approx(np.diag(found["T2"].cov) + np.square(KNOWN.driver))
    assert found["new", "x"].mean == pytest.approx(np.zeros(3))


def test_a_driver_who_changes_team_has_a_profile_in_each_car():
    readings, _ = season(8)
    late = readings["round"] >= 8
    readings = readings[~(readings.driver.eq("0a") & late) & ~(readings.driver.eq("1a") & ~late)]
    moved = readings.assign(driver=readings.driver.replace("1a", "0a"))
    two, one = profile.profiles(moved, KNOWN, at=5), profile.profiles(readings, KNOWN, at=5)
    assert two["T0", "0a"].mean == pytest.approx(one["T0", "0a"].mean)
    assert two["T1", "0a"].mean == pytest.approx(one["T1", "1a"].mean)


def test_a_car_that_got_quicker_is_judged_by_its_nearest_races():
    readings, _ = season(7)
    better = readings.driver.isin(["1a", "1b"]) & (readings["round"] >= 8)
    readings["log"] += 0.03 * readings.grip * better
    early, late = (profile.profiles(readings, KNOWN, at=k)["T1", "1a"].mean[0] for k in (1, 14))
    before, after = (profile.profiles(readings.assign(log=readings.log - 0.03 * readings.grip * better), KNOWN,
                                      at=k)["T1", "1a"].mean[0] for k in (1, 14))
    assert late - after > 0.018 and early - before < 0.010


def test_a_profile_changes_a_car():
    car = Car(mu=1.9, cla_corner=3.4, cda_corner=1.28, cda_straight=0.98)
    own = Profile(np.array([0.02, -0.05, 0.03]), np.zeros((3, 3))).of(car)
    assert own.mu == pytest.approx(1.9 * np.exp(0.02)) and own.cla_corner == pytest.approx(3.4 * np.exp(-0.05))
    assert own.cda_corner == pytest.approx(1.31) and own.cda_straight == pytest.approx(1.01)


def test_a_profile_says_what_each_reading_should_be():
    own = Profile(np.array([0.02, -0.05, 0.03]), np.zeros((3, 3)))
    assert own.gaps(POINTS).to_numpy() == pytest.approx(POINTS[PARTS].to_numpy() @ own.mean)
