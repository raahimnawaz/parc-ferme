from dataclasses import replace

import numpy as np
import pytest

from parc_ferme.core import track as T
from parc_ferme.core.car import Car, G, Gearing
from parc_ferme.sim.drivetrain import Drivetrain, engine_w, gear_at, upshift_energy
from parc_ferme.sim.lapsim import VMAX, kernel_args, qss_speed, simulate

GEARS = Gearing((9.0, 11.7, 14.3, 17.0, 19.8, 22.4, 25.8, 29.0), 11900.0)
CAR = Car(crr=0.0)  # the drivetrain brings its own rolling resistance


def lossless(**changes):
    """Neither spin nor losses, an engine at full power at any speed, and the default car's 95% to the wheels."""
    free = dict(lost_s=0.0, engine_kgm2=0.0, front_kg=0.0, rear_kg=0.0, rolling=0.0, gearbox=0.95, motor=1.0,
                slip=np.inf, corner=np.inf)
    return Drivetrain.of(changes.pop("gears", Gearing((0.5,), 11900.0)), **(free | changes))


def stadium(straight=1200.0, radius=60.0, ds=2.0):
    a = np.linspace(-np.pi / 2, np.pi / 2, 400)
    right = np.c_[straight / 2 + radius * np.cos(a), radius * np.sin(a)]
    left = np.c_[-straight / 2 - radius * np.cos(a), -radius * np.sin(a)]
    top = np.c_[np.linspace(straight / 2, -straight / 2, 600), np.full(600, radius)]
    bottom = np.c_[np.linspace(-straight / 2, straight / 2, 600), np.full(600, -radius)]
    p = np.r_[right, top[1:-1], left, bottom[1:-1]]
    return T.build("stadium", p[:, 0], p[:, 1], ds=ds)


@pytest.fixture(scope="module")
def track():
    return stadium()


@pytest.fixture(scope="module")
def bend():
    """A full-throttle bend: a circle the car takes at about 1.5 g, short of its grip."""
    a = np.linspace(0, 2 * np.pi, 3000, endpoint=False)
    return T.build("bend", 550 * np.cos(a), 550 * np.sin(a), ds=2.0)


def sprint(train, v0, n=12, ds=2.0):
    """Speeds [m/s] over a straight, flat road from v0 at full power."""
    zero, zones = np.zeros(n), np.zeros(n, bool)
    return qss_speed(zero, zero, np.full(n, ds), *kernel_args(CAR, zones, train=train), VMAX, boundaries=(v0, VMAX),
                     train=train)


def run(track, train=None, v_star=VMAX, car=CAR, **options):
    return simulate(track, car, np.zeros(len(track.s), bool), v_star, train=train, **options)


def test_a_drivetrain_without_spin_or_losses_gives_the_default_cars_lap(track):
    plain, geared = run(track), run(track, lossless())
    for column in ("v_kph", "deploy_kw", "wheel_brake_kw", "regen_kw", "throttle"):
        assert np.allclose(geared.trace[column], plain.trace[column], rtol=1e-9, atol=1e-6), column
    assert geared.lap_time == pytest.approx(plain.lap_time, rel=1e-12)


def test_gears_change_at_the_upshift_speed_and_the_top_gear_has_none():
    train = lossless(gears=GEARS)
    upshift = np.array(GEARS.kph_per_krpm[:-1]) * GEARS.upshift_rpm / 3600
    assert np.allclose(train.upshift_ms[:-1], upshift) and train.upshift_ms[-1] == np.inf
    assert [gear_at(v, train) for v in (5.0, upshift[2] - 0.01, upshift[2], 110.0)] == [0, 2, 3, 7]
    # A car already in the higher gear keeps it through a small loss of speed and changes down after a real one.
    assert gear_at(0.99 * upshift[2], train, 3) == 3
    assert gear_at(0.90 * upshift[2], train, 3) == 2
    assert train.rad_per_m[3] * 170 / 3.6 == pytest.approx(10000 * np.pi / 30)  # 17 km/h per 1000 rpm


def test_the_engine_gives_full_power_above_10500_rpm_and_follows_the_fuel_limit_below():
    train = lossless(gears=GEARS)
    fourth = 17.0 / 3600  # m/s per rpm
    assert engine_w(10500 * fourth, 3, 400e3, train) == pytest.approx(400e3)
    assert engine_w(11800 * fourth, 3, 400e3, train) == pytest.approx(400e3)
    assert engine_w(9000 * fourth, 3, 400e3, train) == pytest.approx(400e3 * (0.27 * 9000 + 165) / 3000)


@pytest.mark.parametrize("effect", [
    dict(gears=GEARS), dict(rolling=0.03), dict(gearbox=0.90), dict(motor=0.90), dict(slip=39.0), dict(front_kg=20.0),
    dict(rear_kg=20.0), dict(gears=GEARS, lost_s=0.02),
], ids=lambda e: "+".join(e))
def test_every_loss_costs_time(track, effect):
    """The engine's own spin is not in the list: revved up on the way into a corner, it pushes the car out of it."""
    without = lossless(gears=GEARS) if "lost_s" in effect else lossless()
    assert run(track, lossless(**effect)).lap_time > run(track, without).lap_time + 0.003


def test_cornering_tyres_hold_a_car_back_in_a_full_throttle_bend(bend):
    assert run(bend, lossless(corner=29.7)).lap_time > run(bend, lossless()).lap_time + 0.05


def test_spin_and_tyre_losses_change_neither_cornering_nor_braking_speeds(track):
    """At the grip limit the tyres' losses are already inside the friction circle and the brakes stop the wheels, so
    the slowest corner speed and the speeds of the braking zone stay where they were."""
    plain = run(track, lossless())
    heavy = run(track, lossless(front_kg=20.0, rear_kg=25.0, rolling=0.03, corner=29.7))
    assert heavy.trace.v_kph.min() == pytest.approx(plain.trace.v_kph.min(), rel=1e-3)
    both = ((plain.trace.brake > 0) & (heavy.trace.brake > 0)).to_numpy()
    both = both & np.roll(both, 1)  # a braking zone's first segment starts at the speed the straight ended with
    assert both.sum() > 40
    assert np.allclose(heavy.trace.v_kph[both], plain.trace.v_kph[both], rtol=1e-6)


def test_an_upshift_hands_over_the_engines_spin_energy_less_the_drive_lost():
    train = lossless(gears=GEARS, engine_kgm2=0.06, lost_s=0.010, gearbox=0.96)
    turn = 120 * np.pi / np.array(GEARS.kph_per_krpm)
    speed = GEARS.kph_per_krpm[4] * GEARS.upshift_rpm / 3600
    spin = 0.5 * 0.06 * (turn[4] ** 2 - turn[5] ** 2) * speed ** 2
    assert upshift_energy(4, 700e3, train) == pytest.approx(spin - 0.010 * 0.96 * 700e3)


@pytest.mark.parametrize("change", [dict(lost_s=0.020), dict(lost_s=0.005, engine_kgm2=0.06)], ids=["loses", "gains"])
def test_one_upshift_changes_the_cars_energy_by_what_it_hands_over(change):
    """From just below an upshift to just past it. The car changes gear once and never sticks at the upshift speed."""
    plain, geared = lossless(gears=GEARS), lossless(gears=GEARS, **change)
    v0 = plain.upshift_ms[4] - 0.3
    free, shifted = sprint(plain, v0), sprint(geared, v0)
    turn = geared.rad_per_m
    crank = 400e3 + 350e3
    given = upshift_energy(4, crank, geared)
    first, last = (CAR.mass + geared.engine_kgm2 * turn[g] ** 2 for g in (4, 5))
    # The engine's spin is part of the moving energy, counted in the gear the car is in at each end.
    gained = 0.5 * last * shifted[-1] ** 2 - 0.5 * first * v0 ** 2
    lost = 0.95 * crank * geared.lost_s
    assert gained == pytest.approx(0.5 * CAR.mass * (free[-1] ** 2 - v0 ** 2) - lost, rel=0.03)
    assert np.sign(given) == (1 if geared.engine_kgm2 else -1)
    assert (np.diff(shifted) > 0).sum() >= len(shifted) - 2


def test_a_car_that_loses_drive_at_every_upshift_still_reaches_top_gear(track):
    free, losing = run(track, lossless(gears=GEARS)), run(track, lossless(gears=GEARS, lost_s=0.020))
    assert losing.trace.v_kph.max() > free.trace.v_kph.max() - 3.0
    assert losing.lap_time > free.lap_time + 0.03


def test_the_power_read_back_from_a_lap_is_the_power_put_in():
    """Full throttle below the MGU-K's taper: the lap's own accounts must return its 350 kW, whatever spins, rolls and
    slips in between and through every upshift. Steps of half a metre, because the explicit step alone reads high, by
    up to 6 kW at 2 m, with or without a drivetrain."""
    fine = stadium(ds=0.5)
    for train in (lossless(), Drivetrain.of(GEARS)):
        tr = run(fine, train).trace
        mid = 0.5 * (tr.v_kph + np.roll(tr.v_kph, -1))
        full = ((tr.throttle > 99.0) & (mid > 180) & (mid < 285)).to_numpy()
        assert full.sum() > 600
        assert np.allclose(tr.deploy_kw[full], 350.0, atol=2.0)


def test_the_lap_still_spends_what_it_harvests(track):
    lap = run(track, Drivetrain.of(GEARS), v_star=None)
    assert lap.deploy_mj == pytest.approx(lap.harvest_mj, abs=0.02)
    assert lap.deploy_mj > 0.5


def test_the_brakes_also_stop_the_wheels(track):
    plain, heavy = run(track, lossless()), run(track, lossless(front_kg=20.0, rear_kg=24.0))
    a, b = plain.trace, heavy.trace
    same = np.isclose(a.v_kph, b.v_kph, rtol=1e-9)
    both = ((a.brake > 0) & (b.brake > 0)).to_numpy() & same & np.roll(same, -1)
    v, after = a.v_kph.to_numpy() / 3.6, np.roll(a.v_kph.to_numpy(), -1) / 3.6
    extra = ((b.wheel_brake_kw - a.wheel_brake_kw) * a.t_step).to_numpy() * 1000
    assert both.sum() > 40
    assert np.allclose(extra[both], 0.5 * 44.0 * (v ** 2 - after ** 2)[both], rtol=1e-6)


def test_a_dip_presses_the_car_into_the_road_and_a_crest_lifts_it():
    """Road that curves up at rate c adds m v^2 c to the load, so the tyres' grip and the corner speed rise with it."""
    n, c = 50, 1 / 2000
    zones = np.zeros(n, bool)
    flat, dip, crest = (kernel_args(CAR, zones, rise=np.full(n, r))[0] for r in (0.0, c, -c))
    v = 60.0
    load = [CAR.mass * G + 0.5 * CAR.rho * a[0] * v ** 2 for a in (flat, dip, crest)]
    assert load[1] - load[0] == pytest.approx(CAR.mass * v ** 2 * c)
    assert load[2] - load[0] == pytest.approx(-CAR.mass * v ** 2 * c)
    assert np.array_equal(flat, kernel_args(CAR, zones)[0])


def test_rise_is_the_second_derivative_of_height():
    tr = stadium()
    phase = 2 * np.pi * 3 * tr.s / tr.length
    hilly = replace(tr, z=5.0 * np.sin(phase))
    expected = -5.0 * (2 * np.pi * 3 / tr.length) ** 2 * np.sin(phase)
    assert np.allclose(hilly.rise(smooth_m=0.0), expected, atol=2e-3 * np.abs(expected).max())
    assert np.array_equal(tr.rise(), np.zeros(len(tr.s)))


def test_hills_change_the_lap_only_when_asked_for(track):
    hilly = replace(track, z=6.0 * np.sin(2 * np.pi * 5 * track.s / track.length))
    level = run(hilly)
    assert run(hilly, hills=True).lap_time != pytest.approx(level.lap_time, abs=1e-3)
    assert run(track, hills=True).lap_time == pytest.approx(run(track).lap_time, rel=1e-12)
