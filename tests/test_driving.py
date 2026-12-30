from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.core import track as T
from parc_ferme.core.car import Car, G, air_density
from parc_ferme.models import grip
from parc_ferme.models.driving import BIN_M, MIN_SAMPLES, Driving, battery_kw, battery_map, measure
from parc_ferme.sim.drivetrain import Drivetrain, gear_at
from parc_ferme.sim.lapsim import VMAX, RearAxle, _drive_accel, road_press, simulate
from parc_ferme.sim.model import CircuitModel, circuit_model
from parc_ferme.sim.pedal import Pedal
from parc_ferme.sim.raceline import OffsetLapTime, min_time_line, station_measure

CAR, TRAIN = Car(fuel_kg=35.0), Drivetrain.team("McLaren", "2026-06-14")
AT = (np.arange(40) + 0.5) / 40
DRIVING = Driving(TRAIN, Pedal(-0.08, 0.013, 0.2), AT, 0.5 + 0.4 * np.sin(6 * np.pi * AT))


@pytest.fixture(scope="module")
def road():
    """An oval with crests, dips and banking, and straight mode along its two flatter sides."""
    a = np.linspace(0, 2 * np.pi, 1600, endpoint=False)
    t = T.build("oval", 450 * np.cos(a), 160 * np.sin(a), ds=2.0)
    f = 2 * np.pi * t.s / t.length
    wide = np.full(len(t.s), 6.0)
    t = replace(t, z=3 * np.sin(3 * f), bank=0.03 + 0.01 * np.sin(f), dips=True, width_left=wide, width_right=wide)
    return t, np.abs(t.kappa) < 1 / 800


def on(line, ref, zones):
    return np.interp(line.s / line.length, ref.s / ref.length, zones.astype(float), period=1) > 0.5


@pytest.mark.parametrize("wings", [False, True])
@pytest.mark.parametrize("share", [0.0, 0.4, 1.0])
def test_battery_power_is_read_back_from_the_acceleration_it_gave(share, wings):
    v, k, grade, rise = np.array([45.0, 55.0, 65.0]), 1 / 600, 0.01, 0.0004
    cda, cla = (float(x) for x in CAR.aero(wings))
    a = [_drive_accel(x, True, CAR.mass, k, grade, cla + road_press(CAR.mass, rise, CAR.rho), cda, 3.0, 0.0, 0.0,
                      CAR.ice_w, share * CAR.mguk_w, CAR.rho / 2, False, RearAxle().kernel(CAR), None, TRAIN,
                      gear_at(x, TRAIN)) for x in v]
    same = np.ones(3)
    found = battery_kw(v, a, k * same, grade * same, rise * same, [wings] * 3, CAR, TRAIN)
    assert found == pytest.approx(350 * share, abs=0.1)


def test_banking_takes_cornering_drag_off_the_tyres():
    """Zandvoort's 0.32. Left out, the drag it saves passes for battery power."""
    v, k, bank = np.array([45.0, 55.0]), 1 / 150, 0.32
    cda, cla = (float(x) for x in CAR.aero(False))
    a = [_drive_accel(x, True, CAR.mass, k, 0.0, cla + road_press(CAR.mass, k * bank, CAR.rho), cda, 3.0, 0.0, 0.0,
                      CAR.ice_w, 0.4 * CAR.mguk_w, CAR.rho / 2, False, RearAxle().kernel(CAR), None, TRAIN,
                      gear_at(x, TRAIN), lean=G * bank) for x in v]
    flat = np.zeros(2)
    for turn in (1, -1):  # a left turn and a right one, both banked inwards
        found = battery_kw(v, a, turn * k + flat, flat, flat, [False] * 2, CAR, TRAIN, turn * bank + flat)
        assert found == pytest.approx(140, abs=0.1)


def flat_out():
    """A ring, and the samples of laps round it at full pedal with 0.6 of the MGU-K's limit, half slow and half fast."""
    round_ = np.linspace(0, 2 * np.pi, 800, endpoint=False)
    ring = T.build("ring", 600 * np.cos(round_), 600 * np.sin(round_), ds=5.0)
    cda, cla = (float(x) for x in CAR.aero(False))
    n, laps = round(ring.length / BIN_M), MIN_SAMPLES + 5
    slow, fast = 60.0, 88.0  # 216 and 317 km/h
    a = {v: _drive_accel(v, True, CAR.mass, 1 / 600, 0.0, cla, cda, 3.0, 0.0, 0.0, CAR.ice_w, 0.6 * CAR.mguk_w,
                         CAR.rho / 2, False, RearAxle().kernel(CAR), None, TRAIN, gear_at(v, TRAIN))
         for v in (slow, fast)}
    lap = pd.DataFrame({"f": (np.arange(n) + 0.5) / n, "v": np.where(np.arange(n) < n // 2, slow, fast)})
    lap = lap.assign(a=lap.v.map(a), throttle=100, driver_number=1)
    return ring, pd.concat([lap.assign(lap_number=i) for i in range(laps)], ignore_index=True)


def test_battery_use_is_a_share_of_the_limit_at_the_speed_it_was_read_at():
    """The FIA's limit falls above 290 km/h, and the lap applies it again to the share it is given."""
    ring, samples = flat_out()
    at, share = battery_map(samples, ring, np.zeros(len(ring.s), bool), CAR, TRAIN)
    assert len(at) == round(ring.length / BIN_M) and share == pytest.approx(0.6, abs=0.02)


def test_a_pedal_the_feed_lost_isnt_full_pedal():
    """The feed writes 104 there. Twice as many cars are slowing with a lost pedal as are flat out."""
    ring, samples = flat_out()
    lost = [samples.assign(lap_number=samples.lap_number + k, a=samples.a - 5, throttle=104) for k in (1000, 2000)]
    samples = pd.concat([samples, *lost], ignore_index=True)
    _, share = battery_map(samples, ring, np.zeros(len(ring.s), bool), CAR, TRAIN)
    assert share == pytest.approx(0.6, abs=0.02)


def test_a_speed_the_feed_held_isnt_a_steady_one():
    """Before it writes 104 the feed repeats the last row, here at full pedal, as if the car had stopped gaining."""
    ring, samples = flat_out()
    held = [samples.assign(lap_number=samples.lap_number + k, a=0.0, lost=True) for k in (1000, 2000)]
    samples = pd.concat([samples.assign(lost=False), *held], ignore_index=True)
    _, share = battery_map(samples, ring, np.zeros(len(ring.s), bool), CAR, TRAIN)
    assert share == pytest.approx(0.6, abs=0.02)


def test_battery_use_is_worked_out_with_the_car_it_is_given(monkeypatch):
    """The feed shows how fast a car gains speed. Against 0.2 m² more drag the same gain takes more battery."""
    ring, samples = flat_out()
    model = SimpleNamespace(reference=ring, line=ring, zones=np.zeros(len(ring.s), bool))
    monkeypatch.setattr("parc_ferme.sim.model.circuit_model", lambda *_, **__: model)
    monkeypatch.setattr("parc_ferme.models.driving.placed_samples", lambda *_, **__: samples)
    foot = SimpleNamespace(exits=lambda *_: None, law=lambda _: DRIVING.pedal)
    monkeypatch.setattr("parc_ferme.models.driving.pedal", foot)
    weather = pd.DataFrame({"pressure": [1013.0], "air_temperature": [20.0], "humidity": [50.0]})
    lap = pd.DataFrame({"driver_number": [1], "lap_number": [1]})
    session = SimpleNamespace(meta={"circuit_key": 15, "date_start": "2026-06-14"}, weather=weather, laps=lap,
                              car_data=None, location=None)
    less, more = (measure(session, lap, car=replace(CAR, cda_corner=area)) for area in (1.1, 1.3))
    slow = (less.at > 0.05) & (less.at < 0.45)
    extra = 0.5 * air_density(1013.0, 20.0, 50.0) * 0.2 * 60.0 ** 3 / (TRAIN.gearbox * TRAIN.motor)
    gained = (more.share - less.share)[slow] * CAR.mguk_w / extra
    assert ((gained > 1.0) & (gained < 1.08)).all()  # the drag's own power, and a little lost to more wheel slip


def test_the_battery_share_wraps_at_the_timing_line(road):
    ref, _ = road
    drive = replace(DRIVING, at=np.array([0.1, 0.9]), share=np.array([0.2, 0.6]))
    assert drive.shares(ref, np.array([0.0, 0.05, 0.95]) * ref.length) == pytest.approx([0.4, 0.3, 0.5])


def test_battery_use_is_read_off_the_right_road_where_a_lap_crosses_itself(eight):
    """The first pass over the crossing uses 0.9 of the limit, the second 0.1."""
    drive = replace(DRIVING, share=0.5 + 0.4 * np.sin(2 * np.pi * AT))
    line = T.line_from_offsets(eight, np.full(len(eight.s), 1.5), "line")
    found = drive.on(line, eight, CAR)["loads"].deploy_map
    np.testing.assert_allclose(found, drive.shares(eight, line.s * eight.length / line.length), atol=0.05)


def test_spielbergs_battery_use_stays_unread():
    with pytest.raises(ValueError, match="Spielberg"):
        measure(SimpleNamespace(meta={"circuit_key": 19}), None)


def test_the_search_times_the_lap_that_is_driven(road):
    ref, zones = road
    a = 2.0 * np.sin(4 * np.pi * ref.s / ref.length)
    line = T.line_from_offsets(ref, a, "line")
    mask = on(line, ref, zones)
    driven = simulate(line, CAR, mask, **DRIVING.on(line, ref, CAR)).lap_time
    assert driven > simulate(line, CAR, mask).lap_time + 0.2
    assert OffsetLapTime(ref, CAR, zones, VMAX, a, driving=DRIVING)(a) == pytest.approx(driven, abs=3e-3)
    assert station_measure(ref, CAR, zones, [0.25], DRIVING)(a)[0] == pytest.approx(driven, abs=2e-2)


def test_a_line_searched_for_this_driving_is_the_quicker_one_to_drive_this_way(road):
    ref, zones = road
    times = []
    for driving in (DRIVING, None):
        line = min_time_line(ref, CAR, zones, 1.9, spacings_m=(80.0, 40.0), driving=driving).line
        times.append(simulate(line, CAR, on(line, ref, zones), **DRIVING.on(line, ref, CAR)).lap_time)
    assert times[0] < times[1]


def test_the_grip_fit_drives_the_way_the_laps_were_driven(road):
    ref, zones = road
    model = CircuitModel(ref, ref, ref, {}, {1: 0.0, 2: 0.13, 3: 0.5, 4: 0.63}, zones, {}, DRIVING)
    truth = replace(CAR, mu=1.5, cla_corner=3.2)
    target = grip.sim_corner_minima(ref, truth, zones, model.corner_fraction, driven=model.driven(truth))
    found, _ = grip.fit_field_car(model, lambda car: model, CAR, target)[1].car, None
    assert (found.mu, found.cla_corner) == pytest.approx((1.5, 3.2), rel=1e-3)


def test_a_replay_of_measured_battery_use_may_outrun_the_store(road):
    ref, zones = road
    options = DRIVING.on(ref, ref, CAR)
    charging = replace(options["loads"], deploy_map=np.zeros(len(ref.s)))
    small = replace(CAR, rules=CAR.rules | {"power_unit": CAR.rules["power_unit"] | {"energy_store_mj": 0.1}})
    simulate(ref, small, zones, **options | {"loads": charging})
    with pytest.raises(ValueError, match="battery window"):
        simulate(ref, small, zones, **options | {"loads": replace(charging, hold_store=True)})


def test_the_global_search_refuses_measured_driving():
    with pytest.raises(ValueError, match="no measured driving"):
        circuit_model(None, CAR, method="global", driving=DRIVING)
