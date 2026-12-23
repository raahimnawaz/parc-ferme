import numpy as np
import pytest

from parc_ferme.bench.exits import battery_kw, options
from parc_ferme.core.car import Car
from parc_ferme.sim.drivetrain import Drivetrain, gear_at
from parc_ferme.sim.lapsim import RearAxle, _drive_accel, road_press

CAR, TRAIN = Car(fuel_kg=35.0), Drivetrain.team("McLaren", "2026-06-14")


@pytest.mark.parametrize("wings", [False, True])
@pytest.mark.parametrize("share", [0.0, 0.4, 1.0])
def test_battery_power_is_read_back_from_the_acceleration_it_gave(share, wings):
    v, k, grade, rise = np.array([45.0, 55.0, 65.0]), 1 / 600, 0.01, 0.0004
    cda, cla = (float(x) for x in CAR.aero(wings))
    a = [_drive_accel(x, True, CAR.mass, k, grade, cla + road_press(CAR.mass, rise, CAR.rho), cda, 3.0, 0.0, 0.0,
                      CAR.ice_w, share * CAR.mguk_w, CAR.rho / 2, False, RearAxle().kernel(CAR), None, TRAIN,
                      gear_at(x, TRAIN)) for x in v]
    same = np.ones(3)
    # The axle's load for tyre slip leaves the dip's share out, which is worth a kilowatt or two.
    found = battery_kw(v, a, k * same, grade * same, rise * same, [wings] * 3, CAR, TRAIN)
    assert found == pytest.approx(350 * share, abs=4)


def test_the_model_now_needs_no_options():
    assert options((), None, CAR, None, None, None, TRAIN) == {}
