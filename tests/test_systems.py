from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import brake_blend, heat_recovery, replay_acceleration
from parc_ferme.bench import systems as bench
from parc_ferme.core.car import Car, G
from parc_ferme.debrief import barcelona, channels, systems
from parc_ferme.models import state
from parc_ferme.sim.lapsim import RaceLoads, simulate

PHASES = {"acceleration": {"radius_g": .08}, "deceleration": {"radius_g": .31}}
ROW = dict(team="A", mech_pct=0., mech_se=4., mech_field_se=3.,
           downforce_pct=0., downforce_se=5., downforce_field_se=4.)


@pytest.fixture
def inputs(bench_session):
    s = bench_session
    model = SimpleNamespace(**vars(s.model), stats={"speed_integrated_lap_m": s.track.length})
    field = SimpleNamespace(car=Car(fuel_kg=20., mu=1.5, cla_corner=3.6, rho=1.15),
                            se=(.11, .37), corners=pd.DataFrame({"corner": list(model.corner_fraction)}))
    zones = [[s.track.length-250, 250]]
    course = systems.course(s.track, zones, s.track.length)
    return model, field, zones, course


def test_course_intervals_dropouts_and_apexes(inputs):
    model, field, _, course = inputs
    assert course.in_zone[0] and course.in_zone[-1] and not course.in_zone[len(course.x)//2]
    assert np.allclose(course.grade, 0.)
    car = systems.team_car(field, ROW, 1.15, PHASES)
    assert car.mu[2] == pytest.approx(1.5*np.exp(.11+np.sqrt(7)/100))
    assert car.aero.cla_corner[0] == pytest.approx(3.6*np.exp(-.4))
    v = 150-1e4*abs(course.kappa)
    apexes = systems.apexes(v, model.corner_fraction, course)
    assert set(apexes) == set(model.corner_fraction)
    first = min(apexes)
    v[apexes[first]+1:apexes[first]+4] = np.nan  # the car may have gone slower where the feed lost it
    assert set(systems.apexes(v, model.corner_fraction, course)) == set(model.corner_fraction)-{first}
    a = systems.accel_on_grid(np.arange(5.), {"ms": [1000, 2000, 3000], "cg": [10, None, -100]})
    np.testing.assert_allclose(a, [np.nan, .1, np.nan, -1., np.nan])


def test_green_carry_and_views(inputs, bench_session):
    model, field, zones, track = inputs
    grids = channels.lap_grid(bench_session.car_data, bench_session.laps, track.length_m)
    traces, rows = [], []
    for n in range(1, 4):
        traces.append({"lap": n, "trace": {"ms": [0, 1000000], "cg": [-190, -190]}})
        rows.append(dict(lap=n, stint=1 if n < 3 else 2, green=True))
    d = dict(cars={"AAA": {"team": "A"}}, timeline={"drivers": {"AAA": rows}}, telemetry={"zones": zones},
             grip={"teams": [ROW]}, state_fit={"audit": {"phases": PHASES}, "drivers": {"AAA": traces}},
             barcelona={"replays": {"AAA": {"fastest": {"lap": 2}, "typical": {"lap": 3}}}})
    args = grids, d, model, field, 1.15, pd.DataFrame()
    driver = systems.study(*args)["drivers"]["AAA"]
    assert [r["carry"] for r in driver["stint"]] == [False, True, False]
    view = driver["laps"]["fastest"]
    assert view["lap"] == 2 and len(view["load"]["lo"]) == 4 and len(view["ax"]) == len(track.x)
    assert max(view["heat"][0]) <= driver["stint"][1]["heat"][0]
    traces[0]["trace"]["cg"][0] = None
    traces[1]["trace"]["cg"][0] = None
    driver = systems.study(*args)["drivers"]["AAA"]
    assert driver["stint"][0]["heat"] is None and not driver["stint"][1]["carry"]
    assert all(x is None for x in driver["laps"]["fastest"]["heat"][1])
    assert driver["laps"]["fastest"]["load"]["lo"][0][0] is None
    sim = {("AAA", n): np.full_like(track.x, -2., dtype=float) for n in (2, 3)}
    compared = systems.study(*args, acceleration=sim)["drivers"]["AAA"]
    for view in compared["laps"].values():
        motion = view.pop("simMotion")
        assert set(motion) == {"ax", "load", "grip"}
        assert motion["ax"] == [-2*systems.SCALE["g"]]*len(track.x)
        assert motion["load"]["lo"][0][0] is not None
        assert motion["grip"] != view["grip"]
    assert compared == driver
    del grids["AAA", 3]
    assert systems.study(*args) is None


@pytest.mark.parametrize("lost_s,heat_known", [(1.5, True), (2.6, False)])
def test_a_gap_in_the_speed_blanks_the_car_but_a_short_one_keeps_its_brake_heat(inputs, bench_session, lost_s,
                                                                                heat_known):
    """The heat needs only the speed lost across the gap. S5 has no acceleration there."""
    model, field, _, track = inputs
    lap = channels.lap_grid(bench_session.car_data, bench_session.laps, track.length_m)["AAA", 2]
    car, accel = systems.team_car(field, ROW, 1.15, PHASES), np.full_like(lap["v"], -1.9)
    whole = systems.derive(lap, accel, 790., track, car)
    gone = abs(lap["t"]-lap["t"][whole["brake_kw"].argmax()]) < lost_s/2
    cut = systems.derive(lap | {k: np.where(gone, np.nan, lap[k]) for k in channels.CHANNELS},
                         np.where(gone, np.nan, accel), 790., track, car)
    away = abs(lap["t"][:, None]-lap["t"][gone]).min(axis=1)
    for k in ("ax", "ay", "load_lo", "load_hi", "grip_lo", "grip_hi", "ring_x", "ring_lo", "ring_hi"):
        lost = np.isnan(cut[k]) if cut[k].ndim == 1 else np.isnan(cut[k]).all(axis=1)
        assert lost[gone].all() and not lost[away > 1.].any()
    for k in ("heat_lo", "heat_hi"):
        if heat_known:
            np.testing.assert_allclose(cut[k].max(), whole[k].max(), rtol=.1)
        else:
            assert np.isnan(cut[k]).all()


def test_no_shown_acceleration_comes_from_a_repeated_speed(inputs, bench_session):
    """The feed repeats its last row in a gap. A fit to those speeds would bend the acceleration beside the gap."""
    model, field, _, track = inputs
    number, start, duration = bench_session.laps.loc[1, ["driver_number", "date_start", "lap_time"]]
    whole = bench_session.car_data.query("driver_number == @number").sort_values("date", ignore_index=True)
    t = (whole.date-start).dt.total_seconds().to_numpy()
    within = (t > 2) & (t < duration-2)
    accel = state.smooth(t, whole.speed.to_numpy(float))[1]
    gone = np.flatnonzero(abs(t-t[np.nanargmin(np.where(within, accel, np.nan))]) < .75)
    frozen = whole.copy()
    held = ["speed", "rpm", "n_gear", "throttle", "brake"]
    frozen.loc[gone, held] = whole.loc[gone[0]-1, held].to_numpy()
    frozen.loc[gone[2:], ["throttle", "brake"]] = 104
    lap = channels.lap_grid(frozen, bench_session.laps, track.length_m)["AAA", 2]
    bent = np.interp(lap["t"], t, state.smooth(t, frozen.speed.to_numpy(float))[1])
    shown = systems.derive(lap, bent, 790., track, systems.team_car(field, ROW, 1.15, PHASES))["ax"]
    seen = np.isfinite(shown)
    assert seen.mean() > .9
    np.testing.assert_allclose(shown[seen], np.interp(lap["t"], t, accel)[seen], atol=.1)


def test_replay_acceleration_uses_unrounded_solver_steps_and_wraps():
    lap = SimpleNamespace(trace=pd.DataFrame(dict(
        driven_distance_m=[0., 10., 30.], path_step_m=[10., 20., 10.],
        v_kph=[160.031, 163.123, 147.836], t_step=[.2, .5, .3])))
    expected = np.array([3.092/.2, -15.287/.5, 12.195/.3, 3.092/.2]) / (3.6*G)
    np.testing.assert_allclose(barcelona.longitudinal_g(lap, [0, .25, .75, 1]), expected)


def test_masked_speed_cannot_affect_clock_or_acceleration(inputs):
    model, field, _, _ = inputs
    lap = simulate(model.line, field.car, model.zones)
    t = np.arange(60)*.25
    v = 220-4*t
    brake = np.ones_like(t)*100
    a = replay_acceleration.sample_errors(t, v, brake, 15., lap)
    assert len(a) and a.braking.all()
    np.testing.assert_allclose(a[["telemetry", "linear"]], 0, atol=1e-8)
    v[a["sample"].to_numpy()] += 25
    b = replay_acceleration.sample_errors(t, v, brake, 15., lap)
    cols = ["linear", "telemetry", "sim", "constrained"]
    np.testing.assert_allclose(a[cols]-b[cols], 25)
    t[4:] += 1.
    assert 3 not in replay_acceleration.sample_errors(t, v, brake, 16., lap)["sample"].values


def test_constrained_shape_preserves_speed_loss_and_rejects_gaps(inputs):
    model, field, _, _ = inputs
    lap = simulate(model.line, field.car, model.zones)
    clock = np.array([.1, .31, .72, 1.7, 2., 2.3])
    speed = np.array([206., 178., 163., 160., 171., 180.])
    motion = replay_acceleration.constrained_motion
    v, _, dv, _ = motion(clock, speed, clock, 2.5, lap)
    np.testing.assert_allclose(v+dv, speed)
    mid = clock[:-1, None]+np.diff(clock)[:, None]*(np.arange(16)+.5)/16
    _, slope, _, shape = motion(clock, speed, mid.ravel(), 2.5, lap)
    change = (slope+shape).reshape(-1, 16).mean(axis=1)*np.diff(clock)*3.6*G
    assert np.isnan(change[2])
    np.testing.assert_allclose(change[[0, 1, 3, 4]], np.diff(speed)[[0, 1, 3, 4]])
    with pytest.raises(ValueError):
        motion(clock[::-1], speed, clock, 2.5, lap)


def test_blend_fit_and_equal_support(inputs):
    training = pd.DataFrame(dict(split=["train"]*3, braking=[True, True, False],
                                 linear=[-1., -2., 50.], constrained=[3., 1., -500.]))
    assert replay_acceleration.fit_weight(training) == .25
    with pytest.raises(ValueError):
        replay_acceleration.fit_weight(training.assign(split="stint"))
    model, field, _, track = inputs
    teams = {"A": systems.team_car(field, ROW, 1.15, PHASES)}
    report = brake_blend.compare(model, field, track, teams, .25, seeds=[12001, 12002])
    assert report["feeds"] == 2
    arms = report["errors"]
    for metric in arms["linear"]:
        assert len({(r[metric]["n"], r[metric]["missing"]) for r in arms.values()}) == 1
    assert arms["current"]["peak_pct"] == arms["linear"]["peak_pct"]


def test_bench_and_replay(inputs):
    model, field, _, track = inputs
    report = bench.sim_check(model, field, [ROW], track, 1.15, PHASES)
    for result in report["strata"].values():
        assert result["n"] and np.isfinite(result["median"]) and result["tolerance"]
    assert report["strata"]["cornering"]["passed"]
    car = field.car
    lap = simulate(model.line, car, model.zones, loads=RaceLoads(np.full(len(model.line.s), car.mass)))
    replay = {"ch": barcelona.replay_trace(lap, track.length_m, track.dx), "time": lap.lap_time, "fuel_kg": 20.}
    cars = {"AAA": systems.team_car(field, ROW, 1.15, PHASES)}
    report = bench.replay_check({"AAA": dict.fromkeys(systems.MODES, replay)}, track, cars, 1.15)
    heat = report["strata"]["mean_heat"]
    assert heat["n"] == 2 and heat["tolerance"] == {"max": 5}
    assert np.isfinite(heat["max"]) and heat["passed"] == (heat["max"] <= 5)
    if not heat["passed"]:
        assert not report["passed"]


def test_heat_audit_pairs_identical_samples_and_keeps_the_gap_gate(inputs):
    model, field, _, track = inputs
    car = systems.team_car(field, ROW, 1.15, PHASES)
    report = heat_recovery.fresh_samples(model, field, track, {"A": car}, seeds=[11309, 11310])
    fresh = report["fresh"]
    for name in ("deposit_pct", "peak_pct", "wheel_pct"):
        assert fresh["original_"+name]["n"] == fresh["both_"+name]["n"]
    assert fresh["exact_ax_braking_pp"]["n"] == fresh["estimated_braking_pp"]["n"] > 0
    assert report["mask"]["total"] == 2


def test_coverage_requires_every_braking_gap_to_be_eligible():
    trace = dict(ms=[0, 250, 1350, 1600, 1900, 3300, 3700], cg=[-1, None, None, -1, None, None, -1],
                 bridges=[[0, 3, -1.]])
    d = {"state_fit": {"drivers": {"A": [dict(lap=1, trace=trace)]}},
         "systems": {"drivers": {"A": {"laps": {"fastest": {"lap": 1}}}}, "dx": 10}}
    grid = dict(t=np.array([.3, 1., 1.6, 3.]), brk=np.array([100., 100., 0., 100.]))
    report = heat_recovery.gaps(d, {("A", 1): grid})
    assert report["totals"]["missing_points"] == 3 and report["totals"]["gaps"] == 2
    assert report["totals"]["eligible_laps"] == 0
    grid["brk"][-1] = 0.
    assert heat_recovery.gaps(d, {("A", 1): grid})["totals"]["eligible_laps"] == 1


def test_shared_gap_requires_full_overlap_in_wall_time():
    start = pd.Timestamp("2026-06-14T13:00:00Z")
    session = SimpleNamespace(
        laps=pd.DataFrame([dict(driver_number=1, lap_number=1, date_start=start)]),
        car_data=pd.DataFrame(dict(driver_number=[1, 1, 2, 2, 3, 3],
                                   date=start+pd.to_timedelta([1, 2, .9, 2.1, 1.1, 2.1], unit="s"))))
    d = {"cars": {"A": {"number": 1}}, "systems": {"dx": 10, "drivers": {
        "A": {"laps": {"fastest": {"ch": {"t": [1500]}}}}}}}
    row = dict(driver="A", mode="fastest", lap=1, gaps=[dict(first_m=0, last_m=0, raw_ms=1000)])
    events = heat_recovery.shared_gaps(session, d, {"missing": [row]})
    assert events[0]["cars"] == 2


def test_missing_observations_cannot_pass_recovery():
    report = bench._report({"cornering": [np.nan], "mean_heat": [12.15, np.nan]}, ("cornering", "mean_heat"))
    assert not report["passed"] and not report["strata"]["cornering"]["passed"]
    assert report["strata"]["cornering"]["median"] is None
    heat = report["strata"]["mean_heat"]
    assert not heat["passed"] and heat["missing"] == 1 and heat["n"] == 1
    assert heat["max"] == 12.15


def test_zone_clock_and_unresolved_friction():
    rows = [dict(corner=np.nan, brake_start_s=.5, brake_end_s=1.8, brake_work_low_mj=.25,
                 brake_work_high_mj=1.2, conditional_friction_low_mj=None, conditional_friction_high_mj=np.nan)]
    zones = systems._zones(rows, {"t": [0, 1, 2]}, SimpleNamespace(x=[0, 30, 55]))
    assert zones == [dict(corner=None, x0=15, x1=50, work=[.25, 1.2], friction=[None, None])]
