from dataclasses import replace

import numpy as np

from parc_ferme.core.car import Car, G
from parc_ferme.debrief.barcelona import front_heat_summary
from parc_ferme.models import discs, loads
from parc_ferme.sim.lapsim import RaceLoads, simulate


def test_loads_grip_and_transfer_signs():
    car = loads.Chassis()
    v, m, rho, cla = 55., 800., 1.2, 2.4
    weight, aero = m*G, .5*rho*cla*v**2
    still = loads.wheel_loads(0., 0., v, m, rho, cla, car)
    assert np.isclose(still.sum(), weight+aero)
    assert np.isclose(still[0], .5*(.46*weight+.45*aero))
    moving = loads.wheel_loads(-10000., -12000., v, m, rho, cla, car)
    assert moving[0] > moving[1] and moving[2] > moving[3]
    assert moving[:2].sum() > still[:2].sum() and np.isclose(moving.sum(), still.sum())
    assert np.isclose(loads.grip_used(0., 1.7*(weight+aero), v, m, rho, 1.7, cla), 1.)


def test_band_contains_interior_draws_and_lift():
    rng = np.random.default_rng(505)
    v = np.array([85., 235., 300.])
    k = np.array([1/22, -.006, .0007])
    zone = np.array([False, True, True])
    a = np.array([0., -1.5, .3])
    aero = loads.Aero((1.5, 2.4, 3.4), 2.)
    args = v, a, np.full(3, .15), k, np.zeros(3), zone, 800., 1.2
    lo, hi = loads.load_band(*args, aero, .012)
    lower, upper = loads.grip_band(*args, 1.5, aero, .012)
    assert lo[0, 0] < 0 < hi[0, 0] and upper[0] > 1
    for _ in range(200):
        chassis = replace(loads.Chassis(), **{key: rng.uniform(*r) for key, r in loads.CHASSIS_RANGES.items()})
        straight = zone & (rng.random(3) < .5)
        speed = (v+rng.uniform(-.5, .5, 3))/3.6
        fx, fy = loads.tyre_forces(speed, a+rng.uniform(-.15, .15, 3), k, 0., 800., 1.2,
                                   rng.uniform(.9, 1.3, 3)-straight*.30, .012)
        w = loads.wheel_loads(fx, fy, speed, 800., 1.2, np.where(straight, 2., rng.uniform(1.5, 3.4)), chassis)
        g = loads.grip_used(fx, fy, speed, 800., 1.2, 1.5, np.where(straight, 2., 2.4))
        assert ((w >= lo-1.e-6) & (w <= hi+1.e-6)).all()
        assert ((g >= lower-1.e-6) & (g <= upper+1.e-6)).all()


def test_disc_dropouts_and_scaling():
    v = np.full(5, 50.)
    fx = np.full(5, -9000.)
    args = v, np.array([0, 1, 1, 0, 0], bool), np.full(5, .2), np.full(5, 10.)
    assert (discs.front_heat(fx, v, np.zeros(5, bool), *args[2:]) == 0.).all()
    heat = discs.front_heat(fx, *args)
    fx[0] = np.nan
    np.testing.assert_allclose(discs.front_heat(fx, *args, front_share=.60), heat*.60/.55)
    fx[1] = np.nan
    assert np.isnan(discs.front_heat(fx, *args)).all()


def test_disc_carry_matches_replay(bench_session):
    car = Car(fuel_kg=20., mu=1.5, cla_corner=3.6, rho=1.15)
    track = bench_session.track
    tr = simulate(track, car, bench_session.model.zones, loads=RaceLoads(np.full(len(track.s), car.mass))).trace
    for start in (None, 1.3):
        _, peak, end = discs.carry(tr.front_heat_mj.to_numpy(), tr.driven_distance_m.to_numpy(),
                                   tr.path_step_m.sum(), start)
        np.testing.assert_allclose((peak, end), front_heat_summary(tr, start))


def test_brake_intervals_conserve_energy_and_ignore_unflagged_coast():
    v = np.array([70., 68., 66., 58., 50., 49., 40.])
    brake = np.array([0., 0., 20., 100., 20., 0., 0.])
    dt = np.array([.11, .13, .14, .17, .2, .21, .25])
    speed, slope, active = discs.braking_inputs(v, np.zeros_like(v), brake, dt)
    np.testing.assert_array_equal(active, [False, True, True, True, True, False, False])
    power = discs.wheel_brake_kw(800*G*slope, speed, active)
    assert np.isclose(power @ dt * 1000, .5*800*(68**2-49**2))
    assert power[0] == power[-2] == power[-1] == 0
    assert not discs.wheel_brake_kw(np.full_like(speed, 500.), speed, active).any()


def test_slowing_counts_as_braking_where_the_brake_reading_is_lost():
    v = np.array([70., 70., 62., 55., 50., 50., 50.])
    brake = np.array([0., 0., np.nan, np.nan, np.nan, 0., 0.])
    dt = np.full(7, .2)
    speed, slope, active = discs.braking_inputs(v, np.zeros_like(v), brake, dt)
    power = discs.wheel_brake_kw(800*G*slope, speed, active)
    assert np.isclose(power @ dt * 1000, .5*800*(70**2-50**2))
    assert power[0] == power[4] == power[5] == 0


def test_energy_never_bridges_a_missing_brake_or_wraps_the_finish():
    v = np.array([65., 60., 45., 40.])
    dt = np.full(4, .2)
    for ax, brake in [([0, np.nan, 0, 0], [0, 100, 0, 0]), ([0]*4, [0, 0, 0, 100])]:
        speed, slope, active = discs.braking_inputs(v, np.array(ax), np.array(brake), dt)
        assert np.isnan(discs.front_heat(slope*800*G, speed, active, dt, 10.)).all()
