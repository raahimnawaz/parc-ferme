from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd

from parc_ferme.core.car import G, rules
from parc_ferme.core.track import FEED_UNITS_PER_M, build
from parc_ferme.models import drag_bound
from parc_ferme.models.drag_bound import LIMITS, bound
from parc_ferme.models.overtake import road_gaps
from parc_ferme.sim.lapsim import fia_to_lap

RHO = 1.14


def drive(cda, power_w, eta, mass, crr, wind, v0, rng, duration=1.6, step_kph=None):
    """Integrate a straight-line run finely, then sample it like the car-data feed (about 3.7 Hz, whole km/h)."""
    dt, t, v = 0.002, [0.0], [v0]
    while t[-1] < duration:
        u = v[-1]
        a = (eta * power_w / u - RHO / 2 * cda * (u - wind) ** 2 - mass * G * crr) / mass
        v.append(u + a * dt)
        t.append(t[-1] + dt)
    t, v = np.array(t), np.array(v)
    ticks = np.cumsum(np.r_[0.0, rng.uniform(0.22, 0.32, 8)])
    ticks = ticks[ticks <= duration]
    speed = np.interp(ticks, t, v)
    if step_kph:
        speed = np.round(speed * 3.6 / step_kph) * step_kph / 3.6
    return ticks, speed


def test_bound_holds_whatever_the_car_does():
    rng = np.random.default_rng(3)
    margins = []
    for _ in range(300):
        cda = rng.uniform(0.4, 1.0)
        power = 1e3 * (LIMITS["ice_kw"] * rng.uniform(0.85, 1.0) - rng.uniform(0, 150))  # part load and harvest
        t, v = drive(cda, power, rng.uniform(0.90, 0.97), 768 + rng.uniform(0, 70), rng.uniform(0.008, 0.015),
                     rng.uniform(-5, 5), rng.uniform(345.5, 352) / 3.6, rng, step_kph=1.0)
        margins.append(bound(t, v, np.zeros(len(t)), 5.0, RHO) / cda)
    assert min(margins) >= 1.0


def test_bound_is_tight_when_every_unknown_sits_at_its_limit():
    rng = np.random.default_rng(4)
    exact = dict(LIMITS, speed_step_kph=0.0)
    for cda in (0.5, 0.7, 0.9):
        t, v = drive(cda, 1e3 * LIMITS["ice_kw"], LIMITS["driveline_eff"], LIMITS["mass_kg"][0], LIMITS["crr"], 4.0,
                     348 / 3.6, rng)
        assert bound(t, v, np.zeros(len(t)), 4.0, RHO, limits=exact) / cda < 1.02


def test_overtake_allows_more_power_so_a_looser_bound():
    t = np.arange(6) * 0.27
    v = np.linspace(346, 350, 6) / 3.6
    assert bound(t, v, np.zeros(6), 0.0, RHO, overtake=True) > bound(t, v, np.zeros(6), 0.0, RHO)


def test_road_gap_is_the_time_since_the_car_ahead_passed_whatever_its_lap():
    length, speed = 1000.0, 50.0
    clock = np.linspace(0, 100, 2001)
    tracks = {1: (clock, speed * clock), 2: (clock, speed * clock + 100.0), 3: (clock, speed * clock + length + 300)}
    t = np.array([20.0, 40.0])
    s = np.mod(speed * t, length)
    assert np.allclose(road_gaps(tracks, 1, t, s, length), 100.0 / speed)
    assert np.allclose(road_gaps({1: tracks[1], 3: tracks[3]}, 1, t, s, length), 300.0 / speed)


def race(monkeypatch, near_m, timed=True):
    """The check's runs for car A, at a steady 347 km/h around a circle for four laps. Car B is 0.5 s ahead of it
    around `near_m` of each lap and 5 s ahead elsewhere. `timed` says whether B's laps have times."""
    length, speed = 4600.0, 347 / 3.6
    angle = np.linspace(0, 2 * np.pi, 4601)[:-1]
    radius = length / (2 * np.pi)
    ref = build("circle", radius * np.cos(angle), radius * np.sin(angle))
    ref = replace(ref, z=np.zeros(len(ref.s)))
    start = pd.Timestamp("2026-06-14 13:00", tz="UTC")
    along = np.linspace(0, 5 * length, 50001)
    off = np.abs((along - near_m + length / 2) % length - length / 2)
    gap = 0.5 + 4.5 * np.clip((off - 300) / 1000, 0, 1)
    clock = np.arange(0.1, 4 * length / speed, 0.27)
    car_data, location, laps = [], [], []
    for number, name, at in ((1, "A", speed * clock), (2, "B", np.interp(clock, along / speed - gap, along))):
        date = start + pd.to_timedelta(clock, unit="s")
        car_data.append(pd.DataFrame(dict(driver_number=number, date=date, speed=347, rpm=11000, n_gear=8, throttle=100,
                                          brake=0)))
        location.append(pd.DataFrame(dict(driver_number=number, date=date, z=0.0,
                                          x=radius * np.cos(at / radius) * FEED_UNITS_PER_M,
                                          y=radius * np.sin(at / radius) * FEED_UNITS_PER_M)))
        begins = start + pd.to_timedelta(np.arange(4) * length / speed, unit="s")
        laps.append(pd.DataFrame(dict(driver_number=number, driver=name, team=name, lap_number=range(1, 5), green=True,
                                      date_start=begins, lap_time=length / speed if number == 1 or timed else np.nan)))
    weather = pd.DataFrame(dict(date=[start], pressure=1000.5, air_temperature=30.5, humidity=29.0, wind_speed=0.0))
    monkeypatch.setattr(drag_bound.warmup, "laps", lambda session: pd.concat(laps, ignore_index=True))
    monkeypatch.setattr(drag_bound, "driven_line", lambda *args: (ref, {}))
    table = drag_bound.runs(SimpleNamespace(
        car_data=pd.concat(car_data, ignore_index=True), location=pd.concat(location, ignore_index=True),
        weather=weather, circuit=SimpleNamespace(name="circle"), meta=dict(circuit_key=15, session_name="Race"),
        laps=pd.DataFrame(dict(date_start=[start]))))
    return table if table.empty else table[(table.driver == "A") & (table.lap > 1)]


def test_only_the_gap_at_the_detection_line_allows_overtake(monkeypatch):
    fia = rules()["fia_map"]["15"]
    detection = fia_to_lap(fia["detection_m"], 4600.0, 15)
    behind = race(monkeypatch, near_m=detection)
    elsewhere = race(monkeypatch, near_m=2000.0)
    assert len(behind) and behind.overtake_possible.all()
    assert len(elsewhere) and not elsewhere.overtake_possible.any()
    assert behind.bound_m2.min() > elsewhere.bound_m2.max() + 0.2


def test_a_car_ahead_gives_a_tow_even_if_its_lap_has_no_time(monkeypatch):
    # Within 3 s of the car ahead for about a third of each lap, whether or not that car's laps are timed.
    timed, untimed = (race(monkeypatch, near_m=2000.0, timed=t) for t in (True, False))
    pd.testing.assert_frame_equal(timed, untimed)
