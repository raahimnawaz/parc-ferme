from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.core.car import rules
from parc_ferme.core.track import FEED_UNITS_PER_M
from parc_ferme.models.overtake import DETECTION_GAP_S, GAP_MARGIN_S, overtake_lines, overtake_possible, race_tracks
from parc_ferme.sim.lapsim import fia_to_lap

LENGTH, SPEED = 4600.0, 50.0
FIA = rules()["fia_map"]["15"]
LINES = DETECTION, ACTIVATION = fia_to_lap([FIA["detection_m"], FIA["activation_m"]], LENGTH, 15)


def cars(gap_s):
    """Car 1 at a steady speed for four laps, and car 2 `gap_s` ahead of it. `gap_s` may change with the distance."""
    distance = np.linspace(-1000.0, 4 * LENGTH, 40001)
    clock = distance / SPEED
    return {1: (clock, distance), 2: (clock - gap_s * np.ones(len(clock)), distance)}


def at(distance):
    return np.atleast_1d(distance) / SPEED


@pytest.mark.parametrize("gap_s, allowed", [
    (DETECTION_GAP_S - 0.2, True), (DETECTION_GAP_S + GAP_MARGIN_S - 0.02, True),
    (DETECTION_GAP_S + GAP_MARGIN_S + 0.02, False), (5.0, False)])
def test_only_a_gap_well_over_the_detection_gap_rules_overtake_out(gap_s, allowed):
    assert overtake_possible(cars(gap_s), 1, at(2 * LENGTH + 300.0), LENGTH, LINES) == [allowed]


def test_a_car_alongside_counts_whichever_the_feed_puts_ahead():
    assert overtake_possible(cars(-0.1), 1, at(2 * LENGTH + 300.0), LENGTH, LINES) == [True]


def test_overtake_runs_from_one_activation_line_to_the_next():
    distance = np.linspace(-1000.0, 4 * LENGTH, 40001)
    # Half a second behind at the end of one lap, five seconds behind at every other Detection Line.
    away = np.clip((np.abs(distance - (LENGTH + DETECTION)) - 500.0) / 1000.0, 0.0, 1.0)
    tracks = cars(0.5 + 4.5 * away)
    on, off, line = LENGTH + ACTIVATION, 2 * LENGTH + ACTIVATION, 2 * LENGTH
    asked = np.array([on - 50.0, on + 50.0, line - 10.0, line + 10.0, off - 50.0, off + 50.0])
    assert overtake_possible(tracks, 1, at(asked), LENGTH, LINES).tolist() == [False, True, True, True, True, False]


def test_what_the_feed_cannot_rule_out_is_allowed():
    far = cars(5.0)
    before_any_line = at(ACTIVATION - LENGTH - 10.0)
    assert overtake_possible(far, 1, before_any_line, LENGTH, LINES) == [True]
    later = at(2 * LENGTH + 300.0)
    assert overtake_possible(far, 1, later, LENGTH, LINES) == [False]
    assert overtake_possible(far, 1, later, LENGTH, None) == [True]


def circle():
    """A round lap, and the function that gives a point's position on it."""
    angle = np.linspace(0, 2 * np.pi, 1001)[:-1]
    radius = LENGTH / (2 * np.pi)
    ref = SimpleNamespace(x=radius * np.cos(angle), y=radius * np.sin(angle), s=angle * radius, length=LENGTH)
    ref.normals = lambda: (-np.cos(angle), -np.sin(angle))
    return ref, lambda s: (radius * np.cos(np.asarray(s) / radius), radius * np.sin(np.asarray(s) / radius))


def test_a_races_lines_are_measured_from_its_corners():
    """Shanghai's Detection Line is at the entry to T16 and its Activation Line 106 m past the corner's marker."""
    ref, place = circle()
    x, y = place([300.0, 4100.0])
    corners = pd.DataFrame(dict(number=[1, 16], x_m=x, y_m=y))

    def lines(key, name="Race"):
        return overtake_lines(SimpleNamespace(meta=dict(circuit_key=key, session_name=name),
                                              circuit=SimpleNamespace(corners=corners)), ref)

    assert lines(49) == pytest.approx([4100.0 - 9, 4100.0 + 106], abs=0.1)
    assert lines(49, "Sprint") == lines(49)
    assert lines(15) == pytest.approx(LINES)  # Barcelona's are distances on the FIA's map
    # In practice and qualifying Overtake is always on (B7.2.3 b), and 63 isn't a circuit of 2026.
    assert lines(49, "Qualifying") is None and lines(63) is None


def test_a_track_runs_on_when_a_lap_starts_just_before_the_line():
    ref, place = circle()
    # 0.27 s apart, the feed puts a fix a few metres before the line at the start of most laps.
    seconds = np.arange(0, 3.4 * LENGTH / SPEED, 0.27)
    s = SPEED * seconds + LENGTH - 8.0
    start = pd.Timestamp("2026-06-14 13:00", tz="UTC")
    x, y = place(s)
    location = pd.DataFrame(dict(driver_number=7, date=start + pd.to_timedelta(seconds, unit="s"),
                                 x=x * FEED_UNITS_PER_M, y=y * FEED_UNITS_PER_M))
    clock, distance = race_tracks(location, ref, start)[7]
    np.testing.assert_allclose(clock, seconds, atol=1e-6)
    np.testing.assert_allclose(distance - distance[0], SPEED * seconds, atol=0.5)
