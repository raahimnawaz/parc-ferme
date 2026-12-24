"""Cars whose drag is known, stepped through time and sampled like the feed, to check `bench/straight_drag.py`."""

import json
from itertools import product
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import straight_drag
from parc_ferme.bench.straight_drag import DRAGS, best, follow_gap, powers, readable, samples, season, shares
from parc_ferme.core.car import G, air_density
from parc_ferme.core.ers import LIMIT_KW, deploy_fraction_array
from parc_ferme.sim.barcelona import RACE
from parc_ferme.sim.drivetrain import Drivetrain, gear_at
from parc_ferme.sim.lapsim import RearAxle

CARS, LAPS, STEP_S = 12, 20, 0.01
AIR = dict(pressure=1000.0, air_temperature=25.0, humidity=50.0)
START = pd.Timestamp("2026-06-14T13:00:00Z")


def field(drag, engine_kw=400.0, seed=0):
    """A race whose cars only drive down one straight. The battery gives all the FIA allows, fades from some point on,
    and then stays off, or in a quarter of the passes at some power of its own."""
    rng, n = np.random.default_rng(seed), CARS * LAPS
    train, rear, rho = Drivetrain.team("McLaren", "2026-06-14"), RearAxle(), air_density(*AIR.values())
    car, lap = np.tile(np.arange(CARS), LAPS), np.repeat(np.arange(LAPS), CARS)
    mass = 768 + 70 - 65 * lap / LAPS + rng.normal(0, 4, n)
    fades, rate = rng.uniform(200, 900, n), rng.uniform(80, 200, n)
    after = np.where(rng.random(n) < 0.25, rng.uniform(-150, 200, n), 0.0)
    v, x, a, since, track = rng.uniform(58, 74, n), np.full(n, -500.0), np.zeros(n), np.zeros(n), []
    for _ in range(1500):
        limit = LIMIT_KW * deploy_fraction_array(v)
        since += STEP_S * (x > fades - 500)
        battery = np.where(since > 0, np.maximum(limit - rate * since, np.minimum(after, limit)), limit)
        turn = train.rad_per_m[[gear_at(q, train) for q in v]]
        air, moving = rho / 2 * v * v, mass + train.front_kg
        load = mass * G + 2.0 * air
        resist = drag * air + train.rolling * load
        push = 1e3 * train.gearbox * (engine_kw + train.motor * battery) / v
        slip = (moving * a + resist) ** 2 / (train.slip * (rear.weight * mass * G + rear.aero * 2.0 * air))
        a = (push - slip - resist) / (moving + train.rear_kg + train.engine_kgm2 * turn ** 2)
        v, x = v + STEP_S * a, x + STEP_S * v
        track.append((x, v))
    x, v = np.moveaxis(track, 1, 0)
    clock, starts, feeds = STEP_S * np.arange(len(x)), 90.0 * lap + 7.0 * car, {"car_data": [], "location": []}
    for i, (name, rows) in product(range(n), feeds.items()):
        t = np.cumsum(rng.choice([0.20, 0.24, 0.28, 0.32], 60))
        t = t[(t < clock[-1]) & (np.interp(t, clock, x[:, i]) < 500)]
        along = 10 * np.interp(t, clock, x[:, i])  # the feed's tenths of a metre
        date = [(START + pd.Timedelta(starts[i] + q, "s")).isoformat() for q in t]
        rows.append(pd.DataFrame({"date": date, "driver_number": car[i] + 1} | (
            {"speed": np.rint(3.6 * np.interp(t, clock, v[:, i])), "throttle": 100, "brake": 0} if name == "car_data"
            else {"x": 300 + 0.8 * along, "y": 0.6 * along - 900, "z": 50})))
    feeds = {name: pd.concat(rows, ignore_index=True) for name, rows in feeds.items()}
    laps = pd.DataFrame({"driver_number": car + 1, "lap_number": lap + 1,
                         "date_start": START + pd.to_timedelta(starts - 5, unit="s")})
    return SimpleNamespace(key=1, table=feeds.get, laps=laps, teams=dict.fromkeys(range(1, CARS + 1), "McLaren"),
                           weather=pd.DataFrame({"date": [START, START + pd.Timedelta(hours=1)], **AIR}),
                           meta={"session_name": "Race", "date_start": START.isoformat()})


def reading(p, **losses):
    off, full, held = shares(powers(p, overtake=False, **losses))
    return best((off | full).sum(0)[None])[0], len(held)


@pytest.mark.parametrize("drag", [0.65, 0.80, 0.98])
def test_the_drag_the_cars_were_given_is_read_back(drag):
    p = samples(field(drag))
    assert p.gap.min() > 3 and p.driver_number.nunique() == CARS
    found, held = reading(p)
    assert held > 1000 and found == pytest.approx(drag, abs=0.011)


def test_the_answer_is_only_as_good_as_the_engine_power_it_is_given():
    p = samples(field(0.98, engine_kw=430.0))
    assert reading(p, engine_kw=430.0)[0] == pytest.approx(0.98, abs=0.011)
    assert reading(p)[0] == pytest.approx(0.91, abs=0.021)


def test_gap_is_the_time_since_another_car_was_at_the_same_place():
    t = np.arange(0, 10, 0.25)
    first = pd.DataFrame({"driver_number": 1, "run": 1, "clock": t, "s": 80 * t})
    second = pd.DataFrame({"driver_number": 2, "run": 2, "clock": t + 1.7, "s": 80 * t})
    gap = follow_gap(pd.concat([first, second], ignore_index=True))
    assert np.isinf(gap[:len(t)]).all() and np.allclose(gap[len(t):], 1.7)


def test_barcelona_gives_only_the_laps_the_backtests_train_on(monkeypatch):
    split = pd.DataFrame({"driver_number": [1, 1, 2], "lap_number": [2, 3, 2], "driver": ["AAA", "AAA", "BBB"],
                          "split": ["train", "stint", "driver"]})
    monkeypatch.setattr(straight_drag, "Session", lambda key: None)
    monkeypatch.setattr(straight_drag, "split_laps", lambda session: split)
    laps = split[["driver_number", "lap_number"]]
    names = {1: "AAA", 2: "BBB"}
    race = readable(SimpleNamespace(key=RACE, acronyms=names), laps)
    qualifying = readable(SimpleNamespace(key=straight_drag.QUALIFYING, acronyms=names), laps)
    assert race.to_numpy().tolist() == [[1, 2]] and qualifying.to_numpy().tolist() == [[1, 2], [1, 3]]
    assert readable(SimpleNamespace(key=1), laps) is laps


def test_spielberg_is_left_unread(monkeypatch, tmp_path):
    for key, circuit, name in ((1, 15, "Race"), (2, straight_drag.SPIELBERG, "Race"), (3, 15, "Practice 1")):
        (tmp_path / "sessions" / str(key)).mkdir(parents=True)
        meta = {"year": 2026, "session_name": name, "circuit_key": circuit}
        (tmp_path / "sessions" / str(key) / "meta.json").write_text(json.dumps(meta))
    monkeypatch.setattr(straight_drag, "DATA", tmp_path)
    assert [p.name for p in season()] == ["1"]
    assert DRAGS[0] < 0.65 and DRAGS[-1] > 1.2
