from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.fake import GEARING
from parc_ferme.core import track as T
from parc_ferme.core.car import Car
from parc_ferme.models import pedal as pedal_model
from parc_ferme.models.pedal import exits, law
from parc_ferme.sim.drivetrain import Drivetrain
from parc_ferme.sim.lapsim import VMAX, simulate
from parc_ferme.sim.pedal import GAINING, Pedal, press

TRAIN = Drivetrain.of(GEARING)
GRIPPY = replace(Car(), mu=2.2)  # the tyres allow full power sooner than these drivers ask for it
SLOW_FOOT = Pedal(start=0.05, per_ms=0.005, per_s=0.30)


def hairpins(length=250.0, straight=1200.0, ds=2.0):
    """Two half turns joined by straights. Each turn tightens to its middle and opens again over `length` metres."""
    s = np.arange(0, straight + length, ds / 4)
    bend = np.where(s < straight, 0.0, np.pi / length * (1 - np.cos(2 * np.pi * (s - straight) / length)))
    heading = np.cumsum(np.r_[bend, bend]) * ds / 4
    x, y = np.cumsum(np.cos(heading)) * ds / 4, np.cumsum(np.sin(heading)) * ds / 4
    return T.build("hairpins", x[::4], y[::4], ds=ds)


@pytest.fixture(scope="module")
def track():
    return hairpins()


def drive(track, pedal=None, train=None, zones=None):
    zones = np.zeros(len(track.s), bool) if zones is None else zones
    return simulate(track, GRIPPY, zones, VMAX, train=train, pedal=pedal)


def slowest_points(lap):
    v = lap.trace.v_kph.to_numpy()
    before, after = np.roll(v, 1), np.roll(v, -1)
    return np.flatnonzero((v <= before) & (v < after) & (np.roll(v, 60) > v + 30))


@pytest.mark.parametrize("train", [None, TRAIN], ids=["default car", "drivetrain"])
def test_a_driver_who_is_flat_out_at_once_drives_the_same_lap(track, train):
    plain, instant = drive(track, train=train), drive(track, Pedal(1.0, 0.0, 0.0), train)
    assert np.array_equal(plain.trace.v_kph, instant.trace.v_kph)


@pytest.mark.parametrize("train", [None, TRAIN], ids=["default car", "drivetrain"])
def test_the_pedal_comes_in_at_the_drivers_rate_from_the_slowest_point(track, train):
    lap = drive(track, SLOW_FOOT, train)
    corners = slowest_points(lap)
    assert len(corners) == 2
    for i in corners:
        out = lap.trace.iloc[i:i + 90]
        since = (out.t - out.t.iloc[0]).to_numpy()
        allowed = SLOW_FOOT.start + SLOW_FOOT.per_ms * out.v_kph.iloc[0] / 3.6 + SLOW_FOOT.per_s * since
        pressed = out.throttle.to_numpy() / 100
        steady = np.gradient(pressed) < 0.05  # an upshift's lost drive shows as a one-sample spike
        assert (pressed <= np.minimum(allowed, 1) + 0.015)[steady].all()
        foot_limits = steady & (since > 1.2) & (allowed < 1)  # before that the tyres allow less than the foot asks for
        begins = since[np.argmax(np.gradient(out.v_kph / 3.6, since) > GAINING)]  # when the full rate has set in
        assert (pressed > allowed - SLOW_FOOT.per_s * begins - 0.015)[foot_limits].all()
        assert np.polyfit(since[foot_limits], pressed[foot_limits], 1)[0] == pytest.approx(SLOW_FOOT.per_s, abs=0.01)


def test_a_slower_foot_costs_time_but_no_corner_speed(track):
    laps = [drive(track, pedal, TRAIN) for pedal in (None, SLOW_FOOT, SLOW_FOOT._replace(per_s=0.15))]
    times = [lap.lap_time for lap in laps]
    assert times[0] + 0.05 < times[1] < times[2] - 0.05
    assert np.ptp([lap.trace.v_kph.min() for lap in laps]) < 1e-6


def test_a_foot_too_slow_to_hold_the_speed_never_strands_the_car(track):
    plain, lap = drive(track, train=TRAIN), drive(track, Pedal(0.0, 0.0, 0.1), TRAIN)
    assert lap.trace.v_kph.min() == pytest.approx(plain.trace.v_kph.min(), abs=1e-6)
    assert lap.lap_time < 1.5 * plain.lap_time


def test_running_out_of_power_on_a_straight_is_not_a_lift():
    """The wings close halfway down a long straight, so the car slows at full power with its driver still flat out."""
    track = hairpins(straight=3000.0)
    lap_m = track.s % (track.length / 2)
    plain, lap = (drive(track, pedal, TRAIN, zones=lap_m < 1700) for pedal in (None, SLOW_FOOT))
    v = plain.trace.v_kph.to_numpy()
    fading = (np.roll(v, -1) < v) & (plain.trace.throttle > 99).to_numpy()
    assert fading.sum() > 50
    assert lap.trace.throttle[fading].min() > 99


@pytest.mark.parametrize("opens", [0.99, 0.97, 0.95])
def test_a_ripple_too_small_to_feel_hardly_changes_the_lap(opens):
    """Long corners that open by a few percent, with ripples in their radius worth a few tenths of a km/h. A line
    search compares lines that differ by such ripples, so none may set the driver back to the start of the exit."""
    s = np.arange(0, 3000, 0.5)
    bend = np.interp(s % 1500, [0, 1000, 1050, 1250, 1300], [0, 0, 1, opens, 0])
    heading = np.cumsum(bend * np.pi / (bend.sum() / 4)) * 0.5
    smooth = T.build("long corners", np.cumsum(np.cos(heading)) * 0.5, np.cumsum(np.sin(heading)) * 0.5, ds=2.0)
    foot = Pedal(start=-0.08, per_ms=0.013, per_s=0.2)
    for wave_m in (30, 60):
        times = [drive(replace(smooth, kappa=smooth.kappa * (1 + size * np.sin(2 * np.pi * smooth.s / wave_m))), foot,
                       TRAIN).lap_time for size in (0.0, 0.00025, 0.0005, 0.001, 0.002)]
        assert np.ptp(times) < 0.03


def test_a_foot_held_by_a_corner_settles_and_a_freed_one_feeds_in():
    foot, v = Pedal(start=0.1, per_ms=0.01, per_s=0.2), 50.0  # an exit from 50 m/s starts at 0.6
    held = freed = 0.9
    for _ in range(10):
        held, freed = press(held, v, 0.0, 5.0, 0.05, foot), press(freed, v, 3.0, 5.0, 0.05, foot)
    assert held == pytest.approx(0.6, abs=0.01) and freed == pytest.approx(1.0)
    assert press(0.7, v, 0.1, 0.1, 0.05, foot) == pytest.approx(0.71)  # nothing holds it: the pedal asks for no more
    assert press(1.0, v, -1.0, -1.0, 0.05, foot) == 1.0  # out of power, not held


FOOT = Pedal(start=0.02, per_ms=0.010, per_s=0.30)
LAP_S = 60.0


def driven(samples=9000):
    """Laps of three corners by a driver with FOOT, flat out in between, sampled and rounded as the feed does it."""
    rng, begins = np.random.default_rng(4), pd.Timestamp("2026-06-14 13:00", tz="UTC")
    corners = {15.0: 80.0, 35.0: 140.0, 52.0: 220.0}  # when each corner is slowest, and its speed [km/h]
    t = np.cumsum(rng.choice([0.2, 0.24, 0.28, 0.3], samples))
    speed, pedal = np.full(len(t), 310.0), np.ones(len(t))
    for at, slowest in corners.items():
        since = t % LAP_S - at
        near = np.abs(since) < 7
        speed[near] = np.minimum(speed, slowest + np.where(since < 0, -100 * since, 35 * since))[near]
        pedal[(since > -3) & (since < 0)] = 0
        pressed = FOOT.start + FOOT.per_ms * slowest / 3.6 + FOOT.per_s * since + rng.normal(0, 0.05, len(t))
        pedal[(since >= 0) & near] = np.clip(pressed, 0, 1)[(since >= 0) & near]
    n = int(t[-1] // LAP_S)
    car_data = pd.DataFrame({"driver_number": 1, "date": begins + pd.to_timedelta(t, unit="s"),
                             "speed": np.rint(speed).astype(int), "throttle": np.rint(100 * pedal).astype(int),
                             "rpm": np.rint(30 * speed + 10 * (t % 1)).astype(int), "n_gear": 5, "brake": 0})
    laps = pd.DataFrame({"driver_number": 1, "date_start": begins + pd.to_timedelta(LAP_S * np.arange(n), unit="s"),
                         "lap_duration": LAP_S})
    return car_data, laps


def test_the_law_is_read_back_from_a_driver_with_a_known_foot():
    car_data, laps = driven()
    found = exits(car_data, laps)
    assert found.exit.nunique() > 2.5 * len(laps)
    read = law(found)
    for kph in (80, 140, 220):
        assert read.start + read.per_ms * kph / 3.6 == pytest.approx(FOOT.start + FOOT.per_ms * kph / 3.6, abs=0.04)
    assert read.per_s == pytest.approx(FOOT.per_s, abs=0.02)


def test_a_corner_the_feed_lost_has_no_exit():
    """It repeats the car's last row there, so the first speed after that would pass for the corner's slowest."""
    car_data, laps = driven()
    into = (car_data.date - laps.date_start[0]).dt.total_seconds() % LAP_S
    gone = into.between(34, 36)  # one second either side of the second corner's slowest point
    lost = car_data.assign(**car_data[["speed", "rpm", "throttle"]].mask(gone).ffill())
    lost.loc[gone & gone.shift(1, fill_value=False), ["throttle", "brake"]] = 104
    found = exits(lost, laps)
    assert not into.iloc[found.exit.unique()].between(30, 42).any() and found.exit.nunique() > 1.7 * len(laps)


def test_samples_without_a_pedal_are_left_out():
    """The feed writes 104 where it has none."""
    car_data, laps = driven()
    every, lost = exits(car_data, laps), np.arange(len(car_data)) % 3 == 0
    found = exits(car_data.assign(throttle=car_data.throttle.where(~lost, 104)), laps)
    assert len(found) == pytest.approx(2 / 3 * len(every), rel=0.02)
    np.testing.assert_allclose(law(found), law(every), atol=0.01)


@pytest.mark.parametrize("kind, rain, used", [("Race", 0, True), ("Race", 1, False), ("Practice 1", 0, False)])
def test_only_push_laps_of_dry_races_and_qualifying_are_measured(monkeypatch, kind, rain, used):
    car_data, laps = driven(1500)
    laps.loc[2, "lap_duration"] = 1.1 * LAP_S  # an in-lap, say
    session = SimpleNamespace(meta={"session_name": kind, "circuit_short_name": "Somewhere"}, car_data=car_data,
                              laps=laps, weather=pd.DataFrame({"rainfall": [0, rain]}))
    monkeypatch.setattr(pedal_model, "Session", lambda key: session)
    found = pedal_model.measure(1)
    if not used:
        assert found.empty
        return
    into = (car_data.date.iloc[found.exit.unique()] - laps.date_start[0]).dt.total_seconds() // LAP_S
    assert 2 not in set(into) and {1, 3} <= set(into)
    table = pedal_model.by_circuit(found)
    assert list(table.index) == [("Race", "Somewhere")]
    assert table.per_s.iloc[0] == law(found).per_s and table.exits.iloc[0] == found.exit.nunique()
