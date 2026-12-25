"""The line the field drove, from position feeds with few laps, stuck positions and lap starts that are off."""

import numpy as np
import pandas as pd
import pytest

from parc_ferme.core import track as T

START = pd.Timestamp("2026-06-12 11:30", tz="UTC")
KPH, EVERY_S = 216.0, 0.27  # the speed, and the time between two positions


@pytest.fixture(scope="module")
def road():
    """An oval of 3.8 km, starting halfway down a straight."""
    s = np.linspace(0, 1, 4000, endpoint=False) * (4 * 750 + 2 * np.pi * 120)
    round_, straight = np.pi * 120, 1500
    parts = [(s < 750), (s < 750 + round_), (s < 750 + round_ + straight), (s < 750 + 2 * round_ + straight)]
    a, b = (s - 750) / 120, (s - 750 - round_ - straight) / 120
    x = np.select(parts, [s, 750 + 120 * np.sin(a), 750 - (s - 750 - round_), -750 - 120 * np.sin(b)],
                  s - 2 * round_ - 2 * straight)
    y = np.select(parts, [0 * s, 120 - 120 * np.cos(a), 0 * s + 240, 120 + 120 * np.cos(b)], 0.0)
    return T.build("oval", x, y)


def driven(road, laps, seed=0, clock_s=0.2):
    """A feed of one car lapping the road, in feed units, and its laps with starts a little off."""
    lap_s, rng = road.length / (KPH / 3.6), np.random.default_rng(seed)
    t = np.arange(-5, laps * lap_s + 5, EVERY_S) + rng.uniform(0, EVERY_S)
    s = (KPH / 3.6 * t) % road.length
    x, y = (np.interp(s, road.s, v, period=road.length) * T.FEED_UNITS_PER_M for v in (road.x, road.y))
    location = pd.DataFrame({"driver_number": 44, "date": START + pd.to_timedelta(t, unit="s"), "x": x, "y": y, "z": 0})
    starts = np.arange(laps) * lap_s + clock_s * rng.normal(size=laps)
    return location, pd.DataFrame({"driver_number": 44, "date_start": START + pd.to_timedelta(starts, unit="s"),
                                   "lap_time": lap_s})


def off_the_road(line, road):
    """The furthest [m] the line gets from the road's."""
    s, off = T.Registration.identity().project(road, line.x, line.y)
    return np.abs(off).max()


def during(location, laps, k, share=(0.0, 1.0)):
    """The positions of lap `k`, or of a share of it."""
    t = (location.date - laps.date_start[k]).dt.total_seconds() / laps.lap_time[k]
    return t.between(*share)


def test_sixty_laps_draw_the_line(road):
    line, stats = T.driven_line("oval", *driven(road, 60))
    assert stats["laps"] == 60
    assert line.length == pytest.approx(road.length, rel=2e-3) and off_the_road(line, road) < 1


def test_a_lap_with_a_stuck_feed_has_no_line(road):
    location, laps = driven(road, 60)
    stuck = during(location, laps, 7, (-0.05, 1.05))
    location.loc[stuck, ["x", "y"]] = 5000.0, 1200.0  # in the middle of the oval
    line, stats = T.driven_line("oval", location, laps)
    assert stats["laps"] == 59 and off_the_road(line, road) < 1


def test_whole_laps_run_from_line_to_line(road):
    location, laps = driven(road, 60)
    location.loc[during(location, laps, 7, (-0.05, 1.05)), ["x", "y"]] = 5000.0, 1200.0  # and the ends of 6 and 8
    part = during(location, laps, 20, (0.2, 0.6))  # stuck for part of the lap, and right at both ends of it
    location.loc[part, ["x", "y"]] = location.loc[part, ["x", "y"]].iloc[0].to_numpy()
    laps.loc[30, "date_start"] += pd.Timedelta(seconds=1.5)
    laps.loc[40, "driver_number"] = 16  # a car without positions
    whole = T.whole_laps(location, laps)
    assert whole.index.equals(laps.index) and set(whole.index[~whole]) == {6, 7, 8, 20, 30, 40}
    assert T.whole_laps(location, laps[:0]).empty
