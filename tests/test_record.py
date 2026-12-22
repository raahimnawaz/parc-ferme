from dataclasses import replace

import numpy as np
import pytest

from parc_ferme.core.car import air_density
from parc_ferme.core.record import CarRecord
from parc_ferme.sim.barcelona import BURN_KG_PER_LAP, BarcelonaCalibration, BarcelonaPath

WEATHER = {"pressure": 1000.5, "air_temperature": 30.5, "humidity": 29.}
PATH = BarcelonaPath([500., 1000.], [505., 495.], [250., 750.], [0., 0.], .5)
CAL = BarcelonaCalibration(1.55, 3.7, 1.15, {"A": (1., -2.)}, 6., .002, .9, PATH, .02, [.2, .2], .6)


def test_a_record_gives_the_solver_its_car():
    record = CarRecord(field_mu=1.5, cla_corner=3.5, rho=1.14, fuel_kg=20., team_grip=.01, tyre_grip=-.03)
    car = record.car
    assert car.mu == pytest.approx(1.5*np.exp(-.02))
    assert (car.cla_corner, car.rho, car.fuel_kg) == (3.5, 1.14, 20.)


@pytest.mark.parametrize("bad", [{"fuel_kg": -1.}, {"fuel_kg": np.nan}, {"tyre_age": -1.}, {"burn_kg": -.1}])
def test_a_record_refuses_impossible_loads_and_ages(bad):
    good = CarRecord(field_mu=1.5, cla_corner=3.5, rho=1.14, fuel_kg=20.)
    with pytest.raises(ValueError, match="nonnegative"):
        replace(good, **bad)


def test_the_race_replay_puts_every_lap_condition_in_the_record():
    record = CAL.record("A", 16., 25., revision="calibrated", conditions=WEATHER)
    assert record.team_grip == .01
    assert record.tyre_grip == pytest.approx(-.5*.002*10)
    assert record.rho == air_density(1000.5, 30.5, 29.)
    assert record.burn_kg == BURN_KG_PER_LAP
    assert record.limit_deploy
    assert record.straight_drag_m2 == .6


def test_the_revised_path_alone_leaves_race_conditions_out():
    record = CAL.record("A", 16., 25., revision="fixed")
    assert (record.rho, record.burn_kg, record.limit_deploy, record.straight_drag_m2) == (1.15, 0., False, None)


def test_only_the_calibrated_replay_uses_the_fitted_drag():
    assert CAL.record("A", 6., 25., revision="race", conditions=WEATHER).straight_drag_m2 is None


def test_an_unknown_team_and_worn_tyres_switched_off_give_the_field_car():
    record = CAL.record("unknown", 30., 25., tyres=False)
    assert record.car.mu == 1.55
    assert record.car.cla_corner == 3.7
