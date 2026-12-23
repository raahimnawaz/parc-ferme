from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from scipy.integrate import solve_ivp
from scipy.interpolate import CubicSpline

from parc_ferme.bench.fake import GEARING, render
from parc_ferme.core import track as T
from parc_ferme.core.car import RHO_AIR, Car, G, Gearing, rules
from parc_ferme.sim import lapsim
from parc_ferme.sim.lapsim import (
    VMAX,
    RaceLoads,
    RearAxle,
    deploy_threshold,
    fia_to_lap,
    kernel_args,
    qss_speed,
    rear_drive_limit,
    simulate,
    wing_closing,
    zone_mask,
)
from parc_ferme.telemetry import lap_trace


def circle(radius=150.0, n=1500):
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return T.build("circle", radius * np.cos(a), radius * np.sin(a), ds=2.0)


def stadium(straight=1200.0, radius=120.0, ds=2.0):
    a = np.linspace(-np.pi / 2, np.pi / 2, 400)
    right = np.c_[straight / 2 + radius * np.cos(a), radius * np.sin(a)]
    left = np.c_[-straight / 2 - radius * np.cos(a), -radius * np.sin(a)]
    top = np.c_[np.linspace(straight / 2, -straight / 2, 600), np.full(600, radius)]
    bottom = np.c_[np.linspace(-straight / 2, straight / 2, 600), np.full(600, -radius)]
    p = np.r_[right, top[1:-1], left, bottom[1:-1]]
    return T.build("stadium", p[:, 0], p[:, 1], ds=ds)


def test_s_is_the_arc_length_of_the_smoothed_points():
    """A measured outline is noisy, so its polyline is longer than the smoothed path the track's points describe.
    s runs along those points, evenly spaced, so the lap length is the length of the geometry the curvature is
    taken from."""
    rng = np.random.default_rng(3)
    a = np.linspace(0, 2 * np.pi, 3000, endpoint=False)
    r = 500.0 + rng.normal(0.0, 0.15, len(a))
    tr = T.build("noisy circle", r * np.cos(a), r * np.sin(a), ds=2.0, smooth_m=40.0)
    seg = np.hypot(np.diff(np.r_[tr.x, tr.x[0]]), np.diff(np.r_[tr.y, tr.y[0]]))
    assert tr.length == pytest.approx(seg.sum(), rel=1e-3)
    assert np.abs(seg / tr.ds - 1).max() < 1e-3


def test_even_points_lie_on_the_periodic_spline_through_the_points():
    rng = np.random.default_rng(5)
    a = np.sort(rng.uniform(0, 2 * np.pi, 400))
    x, y = 100 * np.cos(a) + rng.normal(0.0, 0.05, len(a)), 60 * np.sin(a)
    step, xe, ye, index = T.resample_smooth(x, y, 300, np.arange(len(a), dtype=float))
    u = np.r_[0.0, np.cumsum(np.hypot(np.diff(np.r_[x, x[0]]), np.diff(np.r_[y, y[0]])))]
    spline = CubicSpline(u, np.c_[np.r_[x, x[0]], np.r_[y, y[0]]], bc_type="periodic")
    assert step == pytest.approx(u[-1] / 300, rel=1e-15)
    assert np.allclose(np.c_[xe, ye], spline(np.arange(300) * step), rtol=0, atol=1e-9)
    assert np.allclose(index, np.interp(np.arange(300) * step, u, np.r_[np.arange(len(a)), 0.0]), rtol=0, atol=1e-12)


def test_circle_speed_matches_friction_circle():
    r = 40.0
    tr, car = circle(radius=r, n=400), Car()
    lap = simulate(tr, car, np.zeros(len(tr.s), bool))
    m = car.mass
    v = np.sqrt(car.mu * m * G / (m / r - car.mu * 0.5 * RHO_AIR * car.cla_corner))
    assert lap.trace.v_kph.median() / 3.6 == pytest.approx(v, rel=0.01)


def test_lap_is_energy_neutral_and_within_caps():
    tr = stadium()
    car = Car()
    lap = simulate(tr, car, np.zeros(len(tr.s), bool))
    assert lap.deploy_mj <= lap.harvest_mj + 0.05
    assert lap.harvest_mj <= car.rules["power_unit"]["harvest_per_lap_mj"] + 1e-9
    assert lap.trace.regen_kw.max() <= car.rules["power_unit"]["mgu_k_kw"] + 1e-6


def test_threshold_spends_exactly_what_the_lap_harvests():
    tr, car = stadium(), Car()
    lap = simulate(tr, car, np.zeros(len(tr.s), bool))
    assert lap.deploy_mj == pytest.approx(min(lap.harvest_mj, car.rules["power_unit"]["harvest_per_lap_mj"]), abs=1e-6)


def test_threshold_can_spend_a_given_budget_instead_of_the_harvest():
    tr, car = stadium(), Car()
    zones = np.zeros(len(tr.s), bool)
    neutral = simulate(tr, car, zones)
    lap = simulate(tr, car, zones, budget_mj=neutral.deploy_mj + .2)
    assert lap.deploy_mj == pytest.approx(neutral.deploy_mj + .2, abs=1e-6)
    assert lap.deploy_below_kph > neutral.deploy_below_kph and lap.lap_time < neutral.lap_time


def test_lap_time_moves_continuously_with_the_deploy_threshold():
    """Deployment ends where the speed crosses v*, not at the end of the segment it crosses in, so a 0.1 mm/s
    change to v* moves lap time by microseconds (a segment switching whole would move it by milliseconds)."""
    tr, car = stadium(), Car()
    zones = np.zeros(len(tr.s), bool)
    v0 = deploy_threshold(tr, car, zones)
    laps = np.array([simulate(tr, car, zones, v0 + k * 1e-4).lap_time for k in range(-100, 101)])
    assert np.abs(np.diff(laps)).max() < 1e-5
    assert laps[0] > laps[-1]


def test_a_deployment_map_of_ones_changes_nothing():
    tr, car = stadium(), Car()
    zones = np.abs(tr.kappa) < 1e-3
    loads = RaceLoads(np.full(len(tr.s), car.mass))
    plain = simulate(tr, car, zones, loads=loads)
    mapped = simulate(tr, car, zones, loads=replace(loads, deploy_map=np.ones(len(tr.s))))
    pd.testing.assert_frame_equal(plain.trace, mapped.trace)


def test_the_mgu_k_deploys_only_where_the_map_allows_and_spends_what_the_lap_harvests():
    tr, car = stadium(), Car()
    straights = np.abs(tr.kappa) < 1e-3
    lap = simulate(tr, car, straights, loads=RaceLoads(np.full(len(tr.s), car.mass), deploy_map=straights * 1.0))
    allowed = straights[np.searchsorted(tr.s, lap.trace.s.to_numpy())]
    assert (lap.trace.deploy_kw.to_numpy()[~allowed] == 0).all()
    assert (lap.trace.deploy_kw.to_numpy()[allowed] > 0).any()
    assert lap.deploy_mj == pytest.approx(lap.harvest_mj, abs=1e-6)


def test_rear_drive_limit_closes_the_rear_friction_circle_with_its_own_load_transfer():
    car, axle = Car(), RearAxle()
    m, half_rho = car.mass, .5 * car.rho
    weight, aero, pitch = axle.kernel(car)
    assert pitch == pytest.approx(axle.cg_height_m / car.rules["dimensions"]["wheelbase_m"])
    for v, k in ((15., 0.), (30., 1 / 120), (55., 1 / 400)):
        f = rear_drive_limit(v, m, k, car.cla_corner, car.mu, half_rho, weight, aero, pitch)
        load = weight * m * G + aero * half_rho * car.cla_corner * v * v + f * pitch
        assert f > 0 and np.hypot(f, weight * m * v * v * k) == pytest.approx(car.mu * load, rel=1e-12)
    flat = rear_drive_limit(20., m, 0., car.cla_corner, car.mu, half_rho, weight, aero, 0.)
    assert flat == pytest.approx(car.mu * (weight * m * G + aero * half_rho * car.cla_corner * 400))


def test_a_rear_drive_car_never_asks_its_rear_axle_for_more_than_its_grip():
    """Hairpins put the exits where the rear axle, not the power, limits the drive. Deploying everywhere (v* above
    any speed) leaves no threshold crossing inside a segment, so each forward step's force reads back exactly."""
    tr = stadium(radius=30.)
    k, ds, flat = np.abs(tr.kappa), np.full(len(tr.s), tr.ds), np.zeros(len(tr.s))
    zones = np.zeros(len(tr.s), bool)

    car = Car()

    def drive_and_limit(axle):
        args = kernel_args(car, zones, axle=axle)
        v = qss_speed(k, flat, ds, *args, VMAX)
        force = car.mass * (np.roll(v, -1) ** 2 - v ** 2) / (2 * ds) + args[3] * .5 * car.rho * v ** 2 + args[6]
        limit = np.array([rear_drive_limit(x, car.mass, c, car.cla_corner, car.mu, .5 * car.rho,
                                           *RearAxle().kernel(car)) for x, c in zip(v, k, strict=True)])
        return force, limit

    force, limit = drive_and_limit(RearAxle())
    assert (force <= limit * (1 + 1e-9)).all()
    assert np.isclose(force, limit, rtol=1e-9).sum() > 10
    force, limit = drive_and_limit(None)
    assert (force > 1.2 * limit).any()


def test_the_traction_limit_costs_time_at_one_threshold_and_the_lap_still_spends_what_it_harvests():
    """At one deployment threshold the limit costs time. Speed by speed it need not: where the free car rides its
    corner limit, the explicit steps leave a car just below that limit more grip to drive with (the traction bench
    counts those points). Under the energy-neutral rule, energy the limit keeps from the exits is spent elsewhere."""
    tr = stadium(radius=30.)
    zones = np.zeros(len(tr.s), bool)
    free, capped = (simulate(tr, Car(), zones, VMAX, axle=axle) for axle in (None, RearAxle()))
    assert capped.lap_time > free.lap_time + .1
    lap = simulate(tr, Car(), zones, axle=RearAxle())
    assert lap.deploy_mj == pytest.approx(min(lap.harvest_mj, 8.5), abs=1e-6)


def test_wings_close_linearly_in_time_from_where_the_car_leaves_straight_mode():
    """How far open the wings still are at each point: 1 where the car leaves straight mode, at a zone's end or by
    braking inside it, falling linearly with time to 0 at the closing time, or until the car is back in straight
    mode, where they open at once. Each point takes its own time, where the kernel reads its aero. Elsewhere the
    instant switch holds."""
    n, ds = 60, np.full(60, 2.)
    zones = np.zeros(n, bool)
    zones[:30] = True
    v = np.full(n, 80.)  # 0.025 s a segment
    opened = wing_closing(zones, v, ds, .4)
    assert (opened[:30] == 0).all() and opened[30:46] == pytest.approx(1 - np.arange(16) / 16)
    assert opened[46:] == pytest.approx(0, abs=1e-12)
    assert not wing_closing(zones, v, ds, 0.).any()
    braking = v.copy()
    braking[20:] = np.sqrt(80. ** 2 - 2 * 40. * 2. * np.arange(n - 20))
    t = np.r_[0., np.cumsum((2 * ds / (braking + np.roll(braking, -1)))[20:-1])]
    opened = wing_closing(zones, braking, ds, .4)
    assert (opened[:20] == 0).all() and opened[20:] == pytest.approx(np.clip(1 - t / .4, 0, None))
    zones[40:50] = True
    opened = wing_closing(zones, v, ds, .4)
    assert opened[30:40] == pytest.approx(1 - np.arange(10) / 16) and (opened[40:50] == 0).all()
    assert opened[50:] == pytest.approx(1 - np.arange(10) / 16)


def test_wings_that_take_time_to_close_make_braking_out_of_straight_mode_longer(monkeypatch):
    """Braking out of a zone starts with the wings still partly open, so with less downforce and less drag the car
    must brake earlier. Speeds and wings settle within the solver's passes. As the closing time goes to zero the lap
    returns to the instant switch, and the energy-neutral rule still holds."""
    tr = stadium(radius=60.)
    zones = np.abs(tr.kappa) < 1e-3
    car = Car()
    instant, slow = (simulate(tr, car, zones, VMAX, wing_close_s=s) for s in (0., .4))
    assert slow.lap_time > instant.lap_time
    with monkeypatch.context() as patch:
        patch.setattr(lapsim, "WING_PASSES", 16)
        assert simulate(tr, car, zones, VMAX, wing_close_s=.4).lap_time == pytest.approx(slow.lap_time, abs=1e-5)
    assert (slow.trace.brake == 100).sum() > (instant.trace.brake == 100).sum()
    assert simulate(tr, car, zones, VMAX, wing_close_s=1e-6).lap_time == pytest.approx(instant.lap_time, abs=1e-4)
    assert simulate(tr, car, zones, VMAX).lap_time == instant.lap_time
    lap = simulate(tr, car, zones, wing_close_s=.4)
    assert lap.deploy_mj == pytest.approx(min(lap.harvest_mj, car.rules["power_unit"]["harvest_per_lap_mj"]),
                                          abs=1e-6)


def test_the_cost_of_closing_wings_matches_the_braking_integrated_in_time():
    """Braking from top speed into a slow corner, what the closing wings cost the lap sim matches integrating the
    same braking in time from the same onset speed: more braking time, less distance at the onset speed. The lap
    sim's explicit steps leave it about 5% low at 0.5 m steps."""
    tr = stadium(radius=60., ds=.5)
    zones = np.abs(tr.kappa) < 1e-3
    car = Car()
    instant, slow = (simulate(tr, car, zones, VMAX, wing_close_s=s) for s in (0., .4))
    m, hr, rolling = car.mass, .5 * car.rho, car.crr * car.mass * G

    def braking(v0, v1, close_s):
        def rates(t, y):
            w = max(1 - t / close_s, 0.) if close_s else 0.
            cla = (1 - w) * car.cla_corner + w * car.cla_straight
            cda = (1 - w) * car.cda_corner + w * car.cda_straight
            return [-(car.mu * (m * G + hr * cla * y[0] ** 2) + hr * cda * y[0] ** 2 + rolling) / m, y[0]]

        def stop(t, y):
            return y[0] - v1
        stop.terminal = True
        r = solve_ivp(rates, (0., 10.), [v0, 0.], events=stop, rtol=1e-10, atol=1e-10, max_step=1e-3)
        return r.t_events[0][0], r.y_events[0][0][1]

    x = instant.trace
    onsets = np.flatnonzero(np.diff((x.brake == 100).astype(int)) == 1) + 1
    expected = 0.
    for i in onsets[zones[onsets]]:
        v0, v1 = x.v_kph.iloc[i] / 3.6, x.v_kph.min() / 3.6
        (t0, s0), (t1, s1) = braking(v0, v1, 0.), braking(v0, v1, .4)
        expected += t1 - t0 - (s1 - s0) / v0
    assert len(onsets[zones[onsets]]) == 2
    assert slow.lap_time - instant.lap_time == pytest.approx(expected, rel=.1)


def test_a_segment_partly_in_straight_mode_mixes_the_two_modes():
    car = Car()
    share = np.array([0.0, 1.0, 0.25])
    cla_c, cda_c, cla_z, cda_z = kernel_args(car, share)[:4]
    assert np.array_equal(kernel_args(car, share > 0.5)[:4][2], np.r_[car.cla_corner, car.cla_straight, car.cla_corner])
    assert np.array_equal(cda_z[:2], [car.cda_corner, car.cda_straight])
    assert cda_z[2] == pytest.approx(0.75 * car.cda_corner + 0.25 * car.cda_straight)
    assert np.array_equal(cla_c, np.full(3, car.cla_corner))


def test_top_speed_never_exceeds_power_drag_balance():
    tr, car = stadium(straight=3000.0), Car()
    lap = simulate(tr, car, np.zeros(len(tr.s), bool))
    p = car.driveline_eff * (car.ice_w + car.mguk_w)
    v_terminal = np.roots([0.5 * RHO_AIR * car.cda_corner, 0, car.crr * car.mass * G, -p]).real.max()
    assert lap.trace.v_kph.max() / 3.6 <= v_terminal + 0.5


def test_straight_mode_raises_top_speed():
    tr, car = stadium(straight=3000.0), Car()
    none = simulate(tr, car, np.zeros(len(tr.s), bool))
    straights = np.abs(tr.kappa) < 1e-3
    zoned = simulate(tr, car, straights)
    assert zoned.trace.v_kph.max() > none.trace.v_kph.max() + 5
    assert zoned.lap_time < none.lap_time


def edges(track, mask):
    """Where a mask along the track switches on, and where it switches off [m]."""
    before = np.roll(mask, 1)
    return track.s[mask & ~before], track.s[~mask & before]


def test_wings_are_half_open_past_the_fia_lines_at_barcelona():
    """The FIA lets the flaps open 1,378, 2,263, 3,011 and 4,463 m past the control line. Our laps start 40 m past
    it, so on a lap of 4,623 m that is 1,328, 2,206, 2,949 and 4,390 m, and at the race field's 241, 183, 215 and
    232 km/h the flaps are half open 0.45 s later. Each zone still ends 150 m before the next corner."""
    lap = circle(radius=4623 / (2 * np.pi), n=4000)
    corners = {1: 804.0, 3: 1137.0, 4: 1704.0, 5: 2141.0, 7: 2495.0, 9: 2854.0, 10: 3450.0, 14: 4292.0}
    opens, closes = edges(lap, zone_mask(lap, corners, 15))
    assert opens == pytest.approx([1358.0, 2229.4, 2975.9, 4419.4], abs=2.0)
    assert closes == pytest.approx([654.0, 1554.0, 2345.0, 3300.0], abs=2.0)
    # A track whose points start elsewhere on the lap has the same zones.
    moved = replace(lap, start_s=1000.0)
    shifted = {n: (s + 1000.0) % lap.length for n, s in corners.items()}
    assert (zone_mask(moved, shifted, 15) == np.roll(zone_mask(lap, corners, 15), round(1000 / lap.ds))).mean() > 0.998


def test_fia_distances_land_where_the_car_feed_reads_the_timing_loops():
    """The feed shows the two sector loops' own speeds 1,564 and 3,320 m along our path (medians of the clean race
    laps). The FIA has the loops at 1,619 and 3,384 m, and its drawn control line lands 40 m before our zero."""
    assert fia_to_lap((1619.0, 3384.0), 4623.0, 15) == pytest.approx([1564.0, 3320.0], abs=5.0)
    assert fia_to_lap(0.0, 4623.0, 15) == pytest.approx(4583.0, abs=5.0)


def test_a_circuit_without_the_fia_lines_opens_the_wings_past_each_corner():
    """Spielberg's lines aren't in the rules. Its first zone runs from the last corner through the lap's start."""
    lap = circle(radius=4300 / (2 * np.pi), n=4000)
    corners = {1: 400.0, 3: 1400.0, 4: 2100.0, 8: 3000.0, 9: 3600.0, 10: 3900.0}
    opens, closes = edges(lap, zone_mask(lap, corners, 19))
    assert opens == pytest.approx([460.0, 1460.0, 3060.0, 3960.0], abs=2.0)
    assert closes == pytest.approx([250.0, 1250.0, 1950.0, 3450.0], abs=2.0)
    with pytest.raises(KeyError):  # callers used to pass the zones themselves, which carry no FIA lines
        zone_mask(lap, corners, rules()["active_aero"]["zones"]["19"])


@pytest.mark.parametrize("mirror", [False, True])
def test_registration_recovers_a_rigid_transform(mirror):
    tr = stadium()
    theta = np.radians(37.0)
    r = np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
    if mirror:
        r = r @ np.diag([1.0, -1.0])
    p = (np.c_[tr.x, tr.y] - [40.0, -25.0]) @ r * T.FEED_UNITS_PER_M
    reg = T.register(tr, p[::3, 0], p[::3, 1])
    x, y = reg.to_track(p[:, 0], p[:, 1])
    assert reg.rms_m < 0.2
    assert np.abs(x - tr.x).max() < 0.5 and np.abs(y - tr.y).max() < 0.5


def test_bench_cars_rev_like_2026_cars():
    """Flat out they run between about 9,000 and 12,000 rpm. Ratios four times too tall kept every bench car in
    first gear below 8,750."""
    v = np.linspace(110.0, 330.0, 300)
    gear = GEARING.gear(v)
    assert GEARING.rpm(v, gear).min() > 8500 and GEARING.rpm(v, gear).max() < 12500
    assert gear[0] <= 3 and gear[-1] == 8


def test_gearing_picks_the_lowest_gear_under_the_shift_point():
    g = Gearing((10.0, 15.0, 20.0), upshift_rpm=12000)
    assert list(g.gear(np.array([100.0, 150.0, 200.0, 260.0]))) == [1, 2, 3, 3]


def test_fake_telemetry_integrates_to_the_simulated_distance():
    tr, car = stadium(), Car()
    lap = simulate(tr, car, np.zeros(len(tr.s), bool))
    t0 = pd.Timestamp("2026-06-14T13:00:00Z")
    rng = np.random.default_rng(1)
    cd, loc = render(lap, Gearing((8.0, 12, 15, 18, 21, 24, 27, 30.0), 11500), t0, 0,
                     np.array([0.2, 0.24, 0.28]), rng)
    dt = cd.date.diff().dt.total_seconds().dropna()
    assert 0.2 <= dt.median() <= 0.28
    traced = lap_trace(cd, t0, lap.lap_time)
    assert traced.distance.iloc[-1] == pytest.approx(tr.length, rel=0.01)
    assert set(cd.brake.unique()) <= {0, 100} and cd.n_gear.between(1, 8).all()


def test_four_wheel_envelope_recovers_point_mass_when_limits_match():
    from parc_ferme.sim.ggv import TwoTrack, longitudinal

    car = Car()
    matched = TwoTrack(cg_height=0., front_aero=.46, rear_drive=False)
    for v in (25., 55., 85.):
        aero = .5*car.rho*car.cla_corner
        peak = car.mu*(car.mass*G + aero*v*v)
        for fraction in (0., .5, .97):
            kappa = fraction*peak/(car.mass*v*v)
            for drive in (False, True):
                force = longitudinal(v, kappa, car.mass, aero, car.mu, matched, drive)
                assert force == pytest.approx(peak*np.sqrt(1-fraction**2), rel=1e-8)
    line = stadium()
    zones = line.s < .2*line.length
    original = simulate(line, car, zones)
    result = simulate(line, car, zones, two_track=matched)
    np.testing.assert_allclose(result.trace.v_kph, original.trace.v_kph, rtol=0, atol=1e-5)
    assert abs(result.lap_time-original.lap_time) < 1e-6


def test_transfer_and_rear_drive_change_the_force_limits():
    from parc_ferme.sim.ggv import TwoTrack, available, envelope_table

    car = Car()
    tire = TwoTrack()
    all_wheel = tire._replace(rear_drive=False)
    assert 0 < available(0., 0., car.mass, 0., car.mu, tire, True) < available(
        0., 0., car.mass, 0., car.mu, all_wheel, True)
    balanced = all_wheel._replace(cg_height=0., front_aero=tire.front_weight)
    lateral = car.mass*G
    assert available(0., lateral, car.mass, 0., car.mu, all_wheel, False) < available(
        0., lateral, car.mass, 0., car.mu, balanced, False)
    limits = envelope_table(car, tire)
    assert np.isfinite(limits).all().all()
    assert limits.drive_tyre_g.ge(0).all() and limits.brake_tyre_g.le(0).all()


def test_zero_transfer_rear_drive_matches_analytic_axle_limits():
    from parc_ferme.sim.ggv import TwoTrack, longitudinal

    car = Car()
    geometry = TwoTrack(cg_height=0.)
    aero = .5*car.rho*car.cla_corner
    for speed in (25., 55., 85.):
        front = car.mu*(geometry.front_weight*car.mass*G + geometry.front_aero*aero*speed**2)
        rear = car.mu*(car.mass*G + aero*speed**2) - front
        lat_max = min(front/geometry.front_weight, rear/(1-geometry.front_weight))
        for fraction in (0., .5, .97):
            lateral = fraction*lat_max
            curvature = lateral/(car.mass*speed**2)
            front_x = np.sqrt(front**2 - (geometry.front_weight*lateral)**2)
            rear_x = np.sqrt(rear**2 - ((1-geometry.front_weight)*lateral)**2)
            for drive, expected in ((True, rear_x), (False, front_x+rear_x)):
                result = longitudinal(speed, curvature, car.mass, aero, car.mu, geometry, drive)
                assert result == pytest.approx(expected, rel=1e-8)
