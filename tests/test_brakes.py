from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from scipy.integrate import trapezoid

from parc_ferme.core.car import Car, G
from parc_ferme.models.brakes import (
    brake_off_interval,
    closure_scenario,
    disc_cooling_interval,
    drag_work_difference,
    windows,
)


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


def test_drag_difference_integrates_the_whole_transition_between_two_speed_samples():
    car = Car()
    t = np.array([.0, .8])
    speed = np.full(2, 80.)
    power = .5 * car.rho * (car.cda_corner - car.cda_straight) * 80**3
    # Open for 0.1 s, then closing for 0.4 s at half the mean drag difference.
    assert drag_work_difference(t, speed, car, .1) == pytest.approx(.3 * power)
    assert drag_work_difference(t, speed, car, -.2) == pytest.approx(.05 * power)
    assert drag_work_difference(t, speed, car, -.4) == 0.


def test_earlier_brake_touch_triggers_closure_even_before_full_lift():
    t = np.arange(5) * .2
    throttle = np.array([100, 80, 100, 0, 0])
    brake = np.array([0, 100, 0, 100, 100])
    connected = np.array([False, True, True, True, True])
    eligible = np.array([True, True, False, False, False])
    assert closure_scenario(t, throttle, brake, connected, 3, 3, eligible) == ("eligible_approach", t[1])


@pytest.mark.parametrize("coast_samples", [0, 1, 2])
def test_wing_closure_overlap_respects_the_lift_and_zone(coast_samples):
    t = np.arange(10)*.25
    ref = SimpleNamespace(s=np.arange(1000.), z=np.zeros(1000), length=1000.)
    v = 85.-12*t
    s = 240.+85*t-6*t**2
    corners = pd.Series({9: 10., 10: s[6]+85.})
    brake = np.zeros(len(t))
    brake[2+coast_samples:7] = 100
    brake[-1] = 100
    samples = pd.DataFrame({"t": t, "v": v, "s": s, "throttle": [100, 100, *([0]*8)], "brake": brake})
    zones = [([9, 10], 70., corners[10]-150.)]
    fixed = windows(samples, ref, corners, Car()).iloc[0]
    late = windows(samples, ref, corners, Car(), zones, disc_half_distance_m=500.).iloc[0]
    assert fixed.aero_approach == "outside_configured_approach"
    assert fixed.brake_work_high_mj == fixed.fixed_corner_brake_high_mj
    assert late.aero_approach == "eligible_approach"
    assert late.late_close_start_s == t[2]
    assert late.late_close_end_s == pytest.approx(.9)
    assert late.fixed_corner_brake_high_mj == fixed.brake_work_high_mj
    assert late.brake_work_low_mj == fixed.brake_work_low_mj
    assert late.late_close_lift_high_mj > fixed.lift_to_brake_end_high_mj
    if coast_samples == 2:
        assert late.brake_work_high_mj == fixed.brake_work_high_mj
    else:
        assert late.brake_work_high_mj > fixed.brake_work_high_mj
    uncalibrated = windows(samples, ref, corners, Car(), zones).iloc[0]
    assert uncalibrated.brake_work_high_mj == late.brake_work_high_mj
    assert pd.isna(uncalibrated.disc_heat_retained_low)
    assert 0. < late.disc_heat_retained_low < late.disc_heat_retained_high < 1.
    samples.loc[1, "s"] = np.nan
    assert windows(samples, ref, corners, Car(), zones).iloc[0].aero_approach == "approach_unconfirmed"


def test_disc_cooling_uses_brake_edges_and_withholds_distance_when_speed_is_missing():
    t, v = np.arange(8.)*.3, np.full(8, 50.)
    result = disc_cooling_interval(t, v, (3, 6), 500.)
    assert result["brake_off_distance_low_m"] == pytest.approx(.6*(50.-.5/3.6))
    assert result["brake_off_distance_high_m"] == pytest.approx(1.2*(50.+.5/3.6))
    assert result["disc_heat_retained_low"] == pytest.approx(2**(-result["brake_off_distance_high_m"]/500.))
    assert result["disc_heat_retained_high"] == pytest.approx(2**(-result["brake_off_distance_low_m"]/500.))
    v[5] = np.nan
    missing = disc_cooling_interval(t, v, (3, 6), 500.)
    assert missing["brake_off_to_next_high_s"] == pytest.approx(1.2)
    assert missing["brake_off_distance_high_m"] is None and missing["disc_heat_retained_low"] is None
    assert all(value is None for value in disc_cooling_interval(t, v, None, 500.).values())


def test_two_braking_bursts_with_a_light_middle_section_bound_friction_separately():
    from parc_ferme.models.brakes import friction_lower_bound

    car = Car(rho=0., crr=0.)
    t = np.arange(13) * .4
    power = np.repeat([950e3, 120e3, 950e3], 4)
    speed = np.sqrt(100.**2 - 2*np.r_[0., np.cumsum(power*np.diff(t))] / car.mass)
    wheel_cap = car.mguk_w / car.regen_eff
    true_friction = np.sum(np.maximum(0., power - wheel_cap)*np.diff(t)) / 1e6
    measured = np.rint(speed*3.6)/3.6
    low = friction_lower_bound(t, measured, np.zeros_like(t), car)
    whole = max(0., (.5*car.mass*((measured[0]-.5/3.6)**2 - (measured[-1]+.5/3.6)**2)
                     - wheel_cap*(t[-1]-t[0])) / 1e6)
    assert whole + .4 < low <= true_friction
    assert true_friction - low < .1
