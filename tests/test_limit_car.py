"""The season car at its limit: each circuit's own drag, the laps it is fitted to, and the grip used at race pace."""

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import limit_car as bench
from parc_ferme.core.car import Car, G
from parc_ferme.models import season
from parc_ferme.sim.drivetrain import DRAG

RHO = 1.17


def readings(*rows):
    """Drag readings: circuit, session, traffic, area [m^2] and half its 95% range."""
    return pd.DataFrame([{"circuit": c, "session": s, "case": case, "drag_m2": m2, "low": m2 - w, "high": m2 + w}
                         for c, s, case, m2, w in rows])


def clear(circuit, area, half_range, session="Qualifying"):
    return circuit, session, "clear air", area, half_range


def test_a_sure_drag_reading_is_kept_and_a_loose_one_goes_to_the_middle():
    found = bench.drag_areas(readings(clear("A", 0.90, 0.01), clear("B", 1.10, 0.01), clear("C", 0.95, 0.01),
                                      clear("D", 1.05, 0.01), clear("E", 1.20, 1.00)))
    assert found["A"] == pytest.approx(0.90, abs=0.005) and found["B"] == pytest.approx(1.10, abs=0.005)
    assert found["E"] == pytest.approx(1.0, abs=0.02) and found["typical"] == pytest.approx(1.0, abs=0.005)


def test_sessions_that_disagree_make_every_reading_looser():
    """Two sessions at A differ by far more than their own ranges allow, so B's narrow range can't be trusted either."""
    apart = [clear("A", 0.90, 0.01), clear("A", 1.00, 0.01, "Sprint"), clear("C", 0.95, 0.01), clear("D", 1.05, 0.01)]
    agree = [clear("A", 0.95, 0.01), clear("A", 0.95, 0.01, "Sprint"), clear("C", 0.95, 0.01), clear("D", 1.05, 0.01)]
    pulled, kept = (bench.drag_areas(readings(clear("B", 1.15, 0.01), *rows)) for rows in (apart, agree))
    assert kept["B"] == pytest.approx(1.15, abs=0.005) and pulled["B"] < 1.12


def test_drag_is_never_read_from_the_race():
    rows = [clear("A", 0.95, 0.02), clear("B", 1.05, 0.02)]
    late = [clear("A", 0.60, 0.001, "Race"), ("A", "Qualifying", "any traffic", 0.60, 0.001)]
    pd.testing.assert_series_equal(bench.drag_areas(readings(*rows)), bench.drag_areas(readings(*rows, *late)))


def test_a_car_gets_its_circuits_drag_and_keeps_the_wings_gap():
    areas = pd.Series({"Monza": 0.90, "Austin": 1.05, "typical": 0.97})
    car = bench.dragged(Car(**DRAG), "Monza", areas)
    assert car.cda_straight == 0.90 and car.cda_corner - car.cda_straight == pytest.approx(0.30)
    assert bench.dragged(Car(**DRAG), "Nowhere", areas).cda_straight == 0.97


def corner_speed(mu, radius, kg, area=3.4):
    return np.sqrt(mu * kg * G / (kg / radius - 0.5 * RHO * area * mu))


def test_the_share_of_the_grip_used_is_found_whatever_the_corner_and_the_fuel():
    radius = np.array([15.0, 40.0, 90.0, 150.0])
    limit, held = corner_speed(1.9, radius, 776.0), corner_speed(0.9 * 1.9, radius, 803.0)
    share = season.grip_used(held, 803.0, 3.4, RHO) / season.grip_used(limit, 776.0, 3.4, RHO)
    assert share == pytest.approx(0.9)


def test_a_speed_is_read_back_from_the_grip_it_uses():
    v = np.array([20.0, 45.0, 70.0])
    assert season.speed_using(season.grip_used(v, 803.0, 3.4, RHO), 803.0, 3.4, RHO) == pytest.approx(v)


def test_only_each_drivers_fastest_push_lap_is_kept():
    laps = pd.DataFrame({"driver_number": [1, 1, 1, 4, 4], "lap_time": [80.2, 80.0, 79.0, 81.0, 80.9],
                         "green": [True, True, False, True, True]})
    assert bench.fastest(laps).green.tolist() == [False, True, False, False, True]


def seen(kph, kg, rho=RHO):
    """What `bench.rehearse` saves of one kind of lap: the middle driver's lowest speeds, and the car's fuel and air."""
    return {"lowest": pd.Series(kph, range(1, len(kph) + 1)), "car": Car(fuel_kg=kg - Car(fuel_kg=0).mass, rho=rho)}


def test_a_wet_qualifying_is_replaced_by_practice_raised_to_the_limit():
    """Push laps in practice use 0.96 of the limit here. Raised by that, their speeds are the limit's."""
    radius = np.array([20.0, 60.0, 120.0])
    limit, pushed = (3.6 * corner_speed(mu, radius, 776.0) for mu in (1.9, 0.96 * 1.9))
    found = bench.limit_speeds({"push": seen(pushed, 776.0)}, 3.4, 0.96)
    assert found.to_numpy() == pytest.approx(limit)
    dry = {"push": seen(pushed, 776.0), "quali": seen(limit + 1, 776.0)}
    assert bench.limit_speeds(dry, 3.4, 0.96).to_numpy() == pytest.approx(limit + 1)
    assert bench.share(dry | {"quali": seen(limit, 776.0)}, "push", 3.4) == pytest.approx(0.96)


def rehearsed(radius, area, limit=1.9, push=0.97, long=0.90):
    """What `bench.rehearse` saves of a circuit of simple turns with this downforce `area` [m^2]: the field uses these
    shares of the grip `limit` on push laps and long runs, and speeds level off towards 330 km/h."""
    def kph(mu, wing, kg):
        spare = np.maximum(kg / radius - 0.5 * mu * RHO * wing, 0)
        return 3.6 * ((spare / (mu * kg * G)) ** 3 + (330 / 3.6) ** -6) ** (-1 / 6)

    kinds = {}
    for kind, part, kg in (("quali", 1.0, 776.0), ("push", push, 776.0), ("long", long, 803.0)):
        cars = np.array([[kph(mu, wing, kg) for wing in season.WINGS] for mu in season.GRIPS])
        kinds[kind] = seen(kph(part * limit, area, kg), kg) | {"table": cars}
    return {"kinds": kinds}


def field():
    rng = np.random.default_rng(4)
    return {f"c{k}": rehearsed(np.exp(rng.uniform(np.log(18), np.log(110), 9)), 3.4 * np.exp(0.12 * rng.normal()))
            for k in range(12)}


def test_the_car_before_a_qualifying_never_reads_it():
    saved = field()
    known = bench.car_before(saved, "c3")
    saved["c3"]["kinds"]["quali"]["lowest"] += 25
    assert bench.car_before(saved, "c3") == known
    saved["c4"]["kinds"]["quali"]["lowest"] += 25
    assert bench.car_before(saved, "c3") != known


def test_the_car_before_a_qualifying_is_the_limits_and_not_the_push_laps():
    """The push laps there use 0.97 of the limit, as at the other circuits, so their speeds are raised by that."""
    saved = field()
    known = bench.car_before(saved, "c3")
    assert known.mu == pytest.approx(1.9, rel=0.01)
    assert bench.miss(saved["c3"]["kinds"]["quali"], known.mu, known.cla_corner) < 1.0
