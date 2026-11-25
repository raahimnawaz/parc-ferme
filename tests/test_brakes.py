from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from scipy.integrate import trapezoid

from parc_ferme.core.car import Car, G
from parc_ferme.models.brakes import brake_off_interval, windows


def test_sampled_brake_bounds_contain_known_work_with_grade_drag_and_regeneration():
    rng = np.random.default_rng(3940)
    car = Car(fuel_kg=24., rho=1.14)
    for _ in range(100):
        t = np.r_[0., np.cumsum(rng.uniform(.18, .42, 9))]
        fine = np.linspace(0., t[-1], 3001)
        entry, decel = rng.uniform(58., 84.), rng.uniform(6., 13.)
        grade, area = rng.uniform(-.04, .04), rng.uniform(.9, 1.3)
        true_v = entry - decel*fine
        road_force = .5*car.rho*area*true_v**2 + car.mass*G*(car.crr + grade)
        power = (car.mass*decel - road_force)*true_v
        recovery = rng.uniform() * np.minimum(car.mguk_w/car.regen_eff, power)
        wheel_mj = trapezoid(power, fine)/1e6
        friction_mj = trapezoid(power-recovery, fine)/1e6
        dist = entry*t - decel*t**2/2
        ref = SimpleNamespace(s=np.arange(400.), z=grade*np.arange(400.), length=400.)
        samples = pd.DataFrame({"t": t, "v": np.rint((entry-decel*t)*3.6)/3.6, "s": dist,
                                "throttle": 0., "brake": 100})
        r = windows(samples, ref, pd.Series({1: dist[-1]}), car).iloc[0]
        assert r.brake_work_low_mj <= wheel_mj <= r.brake_work_high_mj
        assert r.conditional_friction_low_mj <= friction_mj <= r.conditional_friction_high_mj


def test_coast_is_separate_and_invalid_samples_and_dropouts_end_a_window():
    t = np.array([0., .3, .6, .9, 1.2, 2.3, 2.6, 2.9, 3.2, 3.5, 3.8, 4.1])
    samples = pd.DataFrame({"t": t, "s": 100+50*t, "v": 85.-11*t, "throttle": 0.,
                            "brake": [0, 0, 100, 100, 100, 100, 100, 104, 100, 100, 100, 100]})
    samples.loc[9, "s"] = np.nan
    ref = SimpleNamespace(s=np.arange(1000.), z=np.zeros(1000), length=1000.)
    rows = windows(samples, ref, pd.Series({1: 160., 2: 230., 3: 300.}), Car())
    assert rows.brake_samples.tolist() == [3, 2, 2]
    np.testing.assert_allclose(rows.lift_s, [0., 2.3, 3.8])
    assert rows.iloc[0].brake_start_s == pytest.approx(.6)
    assert rows.iloc[0].lift_to_brake_end_low_mj > rows.iloc[0].brake_work_low_mj
    assert rows.gap_after.all() and rows.brake_off_to_next_low_s.isna().all()


def test_brake_release_and_reapplication_times_are_bracketed_by_actual_samples():
    t = np.arange(8.)*.3
    brake = [100, 100, 100, 0, 0, 0, 100, 100]
    connected = np.array([False, *([True]*7)])
    assert brake_off_interval(t, brake, connected, 1) == pytest.approx((.6, 1.2))
    connected[5] = False
    assert brake_off_interval(t, brake, connected, 1) == (None, None)
