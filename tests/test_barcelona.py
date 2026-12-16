from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.grip import rounded_rectangle
from parc_ferme.sim import barcelona_backtest as backtest
from parc_ferme.sim.barcelona import VARIANTS, BarcelonaCalibration, load_setup, save_setup
from parc_ferme.sim.lapsim import BrakingModel, simulate


def test_test_pace_cannot_change_training_selection(monkeypatch):
    rows = pd.DataFrame([{"driver_number": driver, "lap_number": lap, "stint_number": 1 + (lap > 4),
                          "compound": "HARD", "tyre_age": lap % 4, "pit_in": False, "pit_out": False,
                          "neutralised": False, "lap_time": 85.} for driver in range(10) for lap in range(2, 8)])
    monkeypatch.setattr(backtest, "reconcile_stints", lambda *args: (None, {}))
    monkeypatch.setattr(backtest, "tyre_transitions", lambda *args: None)
    monkeypatch.setattr(backtest, "confirmed_laps", lambda *args: rows)
    names = {n: f"A{n}" for n in range(10)}
    session = SimpleNamespace(acronyms=names, teams=names, stints=None, pit=None, laps=None, race_control=None)
    original = backtest.split_laps(session)
    fit = original[original.split.eq("train")]
    held = original[original.split.eq("driver")]
    assert len(held.driver.unique()) == 6 and set(held.driver).isdisjoint(fit.driver)
    later = original[original.split.eq("stint")]
    assert set(later.driver) == set(fit.driver) and (later.stint_number == 2).all()
    test_keys = original[~original.split.eq("train")].set_index(backtest.LAP).index
    rows.loc[rows.set_index(backtest.LAP).index.isin(test_keys), "lap_time"] *= 2
    again = backtest.split_laps(session)
    pd.testing.assert_frame_equal(fit.reset_index(drop=True), again.reset_index(drop=True))


def test_naive_clock_is_the_stint_mean_so_far():
    laps = pd.DataFrame({"driver_number": [1, 1, 1, 1, 1, 2, 2], "lap_number": [2, 3, 4, 5, 6, 2, 3],
                         "stint_number": [1, 1, 2, 2, 2, 1, 1],
                         "lap_time": [90., 92., 80., 82., 84., 70., 71.]}).sample(frac=1, random_state=0)
    clock = backtest.naive_clock(laps)
    expected = pd.Series([np.nan, 90., 91., 80., 81., np.nan, 70.], index=[0, 1, 2, 3, 4, 5, 6])
    pd.testing.assert_series_equal(clock.sort_index(), expected, check_names=False)


def test_previous_release_is_scored_only_on_the_laps_it_forecast():
    one = {name: [81.] for name in VARIANTS}
    laps = pd.DataFrame({"split": "stint", "lap_time": 80., "nominal": 81.,
                         **{name: [81., 81., 81., 83.] for name in VARIANTS}, "pace": [80.5, 80.5, 80.5, 82.],
                         "published_physics": [82., 82., 82., np.nan], "published_pace": [80.2, 80.2, 80.2, np.nan]})
    phases = pd.DataFrame({"split": ["stint"], "corner": [10], "time_s": [80.], **one})
    windows = pd.DataFrame({"split": ["stint"], "corner": [10], "low_mj": [0.], "high_mj": [90.], **one})
    changes = pd.DataFrame({"split": "stint", "metric": "lap", "measured": .5,
                            **{name: [.6, .9] for name in VARIANTS}, "pace": [.6, .9],
                            "published_physics": [.7, np.nan], "published_pace": [.4, np.nan]})
    scored = backtest.scores(laps, phases, windows, changes).set_index(["metric", "model"])
    assert scored.loc[("lap_s", "calibrated"), "n"] == 4 and scored.loc[("lap_s", "published_physics"), "n"] == 3
    assert scored.loc[("lap_s", "calibrated"), "mae"] == pytest.approx(1.5)
    assert scored.loc[("lap_s", "calibrated_same_laps"), "mae"] == pytest.approx(1.)
    assert scored.loc[("lap_s", "published_physics"), "mae"] == pytest.approx(2.)
    assert scored.loc[("lap_s", "pace_same_laps"), "mae"] == pytest.approx(.5)
    assert scored.loc[("lap_change_s", "pace"), "mae"] == pytest.approx(.25)
    assert scored.loc[("lap_change_s", "pace_same_laps"), "mae"] == pytest.approx(.1)


def test_partial_simulated_segments_wrap_through_timing_line():
    frame = pd.DataFrame({"distance": [1., 3., 5., 7.]})
    np.testing.assert_allclose(backtest.segment_sums(frame, 8., [1., 2., 3., 4.], [2., 8.], [4., 2.]),
                               [1.5, 2.5])


def test_calibrated_trace_preserves_brake_work_and_roundtrips(tmp_path):
    line, _ = rounded_rectangle()
    line = replace(line, z=np.zeros(len(line.s)))
    zones = np.zeros(len(line.s), dtype=bool)
    cal = BarcelonaCalibration(1.55, 3.7, 1.15, {"A": (1., -2.)}, 10., .003, .7)
    setup = tmp_path / "setup.npz"
    save_setup(setup, cal, line, zones)
    restored, saved_line, saved_zones = load_setup(setup)
    car = restored.car("A", 10, 25.)
    assert restored.car("unknown", 20, 25.).mu == pytest.approx(1.55*np.exp(-.03))
    assert car.mu == pytest.approx(1.55*np.exp(.01))
    baseline = restored.car("A", 10, 25., tyres=False)
    slow = simulate(saved_line, car, saved_zones, v_star=60., braking_model=BrakingModel(.7, dc_cap=True))
    fast = simulate(line, baseline, zones, v_star=60.)
    assert slow.lap_time > fast.lap_time
    limit = car.mguk_w / 1000
    np.testing.assert_allclose(slow.trace.regen_kw, np.minimum(car.regen_eff * slow.trace.wheel_brake_kw, limit))
    np.testing.assert_allclose(fast.trace.regen_kw, car.regen_eff * np.minimum(fast.trace.wheel_brake_kw, limit))


def test_simulated_phase_requires_a_unique_interior_minimum():
    model = SimpleNamespace(line=SimpleNamespace(length=12.))
    trace = pd.DataFrame({"distance": np.arange(12.), "t_step": .5,
                          "v_kph": [120, 130, 140, 150, 140, 130, 120, 100, 80, 80, 100, 110]})
    assert backtest.entry_to_minimum(model, trace, 6., 1.) == pytest.approx(1.25)
    trace.loc[9, "v_kph"] = 100
    trace.loc[10, "v_kph"] = 80
    assert np.isnan(backtest.entry_to_minimum(model, trace, 6., 1.))
    with pytest.raises(ValueError, match="utilisation"):
        BrakingModel(1.5)


def test_measured_path_closes_across_timing_line_and_steps_drive_the_clock():
    from parc_ferme.sim.barcelona import BarcelonaPath

    line, _ = rounded_rectangle()
    line = replace(line, start_s=.5*line.ds)
    half = line.length/2
    path = BarcelonaPath([half, line.length], [half*.98, half*1.07], [0., half], [0., 0.], .5)
    cal = BarcelonaCalibration(1.6, 3.7, 1.15, {}, 8, .003, .9, path)
    _, ds = path.apply(line)
    assert np.all(ds > 0.) and ds.sum() == pytest.approx(half*2.05)
    assert ds[0] == pytest.approx(line.ds*(.98+1.07)/2)
    lap = cal.lap(line, np.zeros(len(ds), bool), None, 8, 30)
    speeds = lap.trace.v_kph.to_numpy()/3.6
    np.testing.assert_allclose(lap.trace.path_step_m, lap.trace.t_step*(speeds+np.roll(speeds, -1))/2)
    assert lap.trace.path_step_m.sum() == pytest.approx(ds.sum())


def test_gate_clock_rejects_gaps_and_keeps_official_lap_time():
    from parc_ferme.sim.barcelona_sections import crossing_times

    times = crossing_times(np.array([0., .5, 2., 2.5]), np.array([0., 30., 90., 120.]),
                           np.array([0., 15., 75., 120.]), 2.5)
    np.testing.assert_allclose(times, [0., .25, np.nan, 2.5])


def test_blend_is_selected_by_stint_change_and_refuses_test_rows():
    from parc_ferme.sim.barcelona_fit import fit_path, wear_blend

    rows = pd.DataFrame({"driver_number": 1, "stint_number": 2, "lap_number": np.arange(12),
                         "lap_time": 83. + .06*np.arange(12), "constant": 80., "full": 80. + .1*np.arange(12)})
    weight, _ = wear_blend(rows)
    assert weight == pytest.approx(.6)
    with pytest.raises(ValueError, match="training stints only"):
        fit_path(None, None, None, rows.assign(split="driver"))


def test_debrief_replay_uses_driven_distance_and_existing_channel_units():
    from parc_ferme.debrief.barcelona import replay_trace

    trace = pd.DataFrame(dict(driven_distance_m=[0, 20, 60], path_step_m=[20, 40, 20],
                              t=[0, 1, 5], v_kph=[100, 120, 60], throttle=[0, 50, 100], brake=[100, 0, 0],
                              straight_mode=[False, True, False], deploy_kw=[0, 350, 0], regen_kw=[100, 0, 50],
                              soc_mj=[.5, 1.5, 0]))
    ch = replay_trace(SimpleNamespace(trace=trace, lap_time=6.), 40., 5.)
    assert {len(v) for v in ch.values()} == {8}
    assert ch["t"] == [0, 500, 1000, 2000, 3000, 4000, 5000, 5500]
    assert ch["v"][2] == 120 and ch["soc"][2] == 150 and ch["reg"][0] == 100


def test_race_replay_partitions_wheel_work_and_closes_disc_energy():
    from parc_ferme.sim.barcelona import BarcelonaPath

    line, _ = rounded_rectangle()
    line = replace(line, z=np.zeros(len(line.s)))
    path = BarcelonaPath([line.length], [line.length], [0., line.length/2], [0., 0.], 1.)
    cal = BarcelonaCalibration(1.55, 3.7, 1.15, {}, 6., .002, .9, path, .02, [.2, .2])
    conditions = dict(air_temperature=30., pressure=1000., humidity=40., gap_t1=.3, gap_t2=.5)
    args = (line, np.zeros(len(line.s), bool), "field", 6., 18.)
    lap = cal.lap(*args, revision="race", conditions=conditions)
    clear = cal.lap(*args, revision="race", conditions=conditions | dict(gap_t1=5., gap_t2=5.))
    thin_air = cal.lap(*args, revision="race", conditions=conditions | dict(pressure=940.))
    assert clear.lap_time < lap.lap_time and thin_air.lap_time != lap.lap_time
    tr = lap.trace
    assert 17.024 < tr.fuel_kg.iloc[-1] < tr.fuel_kg.iloc[0] < 18. and tr.fuel_kg.is_monotonic_decreasing
    assert tr.regen_kw.max() <= 350 and tr.deploy_kw.max() <= 350
    assert lap.soc_swing_mj <= 4 and lap.harvest_mj <= 8.5
    np.testing.assert_allclose(tr.front_brake_kw+tr.rear_friction_kw+tr.regen_kw/.85, tr.wheel_brake_kw, atol=1e-10)
    np.testing.assert_allclose((tr.front_cooling_kw*tr.t_step).sum(), (tr.front_brake_kw*tr.t_step).sum())
    assert tr.front_heat_mj.min() > 0 and tr.front_cooling_kw.min() >= 0


def test_traffic_response_uses_within_set_changes_and_only_training_rows():
    from parc_ferme.sim.race_conditions import exposure, fit_traffic

    records = [dict(driver_number=1, lap_number=n+1, corner=1, corner_gap=g, tyre_age=n, stint_number=1)
               for n, g in enumerate([.1, 2.3, .4, 1.5, 2.9, .8, 2.2, 1.8, .9, 1.2, 2.8, .6])]
    rows = pd.DataFrame(records)
    rows["v"] = np.exp(4 - .03*exposure(rows.corner_gap) - .001*rows.tyre_age + .00001*np.sin(rows.tyre_age))
    loss, ref = fit_traffic(rows, rows[["driver_number", "lap_number", "corner", "corner_gap"]],
                            rows.assign(split="train"), [1, 2])
    assert loss == pytest.approx(.03, abs=.0001) and np.isnan(ref[1])
    with pytest.raises(ValueError, match="training"):
        fit_traffic(rows, rows, rows.assign(split="driver"), [1])


def test_straight_replay_keeps_brake_entry_exit_work_and_battery_budget():
    from parc_ferme.sim.barcelona import BarcelonaPath
    from parc_ferme.sim.barcelona_conditions import fit_race_model

    line, _ = rounded_rectangle()
    path = BarcelonaPath([line.length], [line.length], [0., line.length/2], [0., 0.], 1.)
    cal = BarcelonaCalibration(1.55, 3.7, 1.15, {}, 6., .002, .9, path, .02, [.2, .2], .6)
    weather = dict(air_temperature=30., pressure=1000., humidity=40., gap_t1=5., gap_t2=.8)
    args = (line, np.ones(len(line.s), bool), "field", 6., 28.)
    raw = cal.lap(*args, revision="race", conditions=weather)
    new = cal.lap(*args, revision="calibrated", conditions=weather)
    assert new.lap_time < raw.lap_time
    stops = raw.trace.wheel_brake_kw.to_numpy() > 0
    assert stops.any()
    np.testing.assert_allclose(new.trace.v_kph[stops | np.roll(stops, 1)], raw.trace.v_kph[stops | np.roll(stops, 1)])
    np.testing.assert_allclose(new.trace.t_step*new.trace.wheel_brake_kw, raw.trace.t_step*raw.trace.wheel_brake_kw)
    assert new.harvest_mj <= raw.harvest_mj + 1e-9
    assert new.harvest_mj-new.deploy_mj == pytest.approx(raw.harvest_mj-raw.deploy_mj, abs=1e-6)
    assert new.trace.t.iloc[-1]+new.trace.t_step.iloc[-1] == pytest.approx(new.lap_time)
    fixed = cal.lap(*args, revision="fixed")
    for factors in (set(), {"cool_discs"}):
        single = cal.lap(*args, revision="race", conditions=weather, factors=factors)
        assert single.lap_time == pytest.approx(fixed.lap_time, abs=1e-10)
    with pytest.raises(ValueError, match="training stints"):
        fit_race_model(None, None, pd.DataFrame({"split": ["driver"]}), None)


def test_revised_path_recovers_only_from_the_rear_axle():
    from parc_ferme.sim.barcelona import BarcelonaPath
    from parc_ferme.sim.lapsim import RaceLoads

    line, _ = rounded_rectangle()
    path = BarcelonaPath([line.length], [line.length], [0., line.length/2], [0., 0.], 1.)
    cal = BarcelonaCalibration(1.55, 3.7, 1.15, {}, 6., .002, .9, path)
    args = (line, np.abs(line.kappa) < 1e-3, "field", 6., 28.)
    car = cal.car("field", 6., 28.)
    for revision in ("distance", "fixed"):
        tr = cal.lap(*args, revision=revision).trace
        assert (tr.regen_kw > 0).any()
        assert (tr.regen_kw <= car.regen_eff*(1-RaceLoads.front_share)*tr.wheel_brake_kw + 1e-9).all()
    assert cal.lap(*args, revision="original").harvest_mj > cal.lap(*args, revision="distance").harvest_mj


def test_stint_pace_uses_training_support_and_transfers_to_unseen_drivers(tmp_path):
    from parc_ferme.sim.barcelona_pace import PaceModel, fit

    age = np.arange(1, 15)
    train = pd.DataFrame(dict(driver="A", compound="HARD", lap_number=30+age, stint_number=2, tyre_age=age,
                              lap_time=81.+.05*age, calibrated=81., split="train"))
    with pytest.raises(ValueError, match="training"):
        fit(train.assign(split="stint"))
    fit(train).save(tmp_path / "pace.json")
    model = PaceModel.load(tmp_path / "pace.json")
    scenario = train.tail(1).drop(columns=["calibrated", "lap_time", "split"])
    pred = model.seconds(scenario.assign(driver="unseen"))
    assert np.isfinite(pred).all()
    np.testing.assert_allclose(pred, model.seconds(scenario.assign(driver="other", tyre_age=40, lap_number=99)))
    assert model.seconds(scenario)[0] > model.seconds(scenario.assign(tyre_age=1))[0]


def test_driving_controls_use_supported_time_and_reject_unknown_pedals():
    from parc_ferme.sim.barcelona_sections import driving_controls

    tc = np.array([0., .25, .5])
    v = np.array([150., 130., 140.])
    thr, brake = np.array([100, 0, 0]), np.array([0, 100, 100])
    np.testing.assert_allclose(driving_controls(tc, v, thr, brake, .1, .4), [142., 130., 136., 100/12, 1100/12])
    speeds = driving_controls(tc, v, thr, np.array([0, 104, 0]), .1, .4)
    assert speeds[1] == 130. and np.isnan(speeds[3:]).all()
    assert np.isnan(driving_controls(tc*10, v, thr, brake, .1, .4)).all()
    assert np.isnan(driving_controls(tc, v, thr, brake, -.1, .4)).all()


def test_straight_correction_is_continuous_across_timing_line_and_keeps_acceleration():
    from parc_ferme.sim.powered_straights import _speeds

    n = 100
    idx = (np.arange(1, 81)+60) % n
    active = np.zeros(n, dtype=bool)
    active[idx] = True
    v = np.full(n, 70.)
    v[idx] += .1*np.arange(len(idx))
    v[(idx[-1]+1) % n] = 78.
    ds, mass = np.full(n, 8.), np.full(n, 800.)
    mid = (v+np.roll(v, -1))/2
    reference = (mass*(np.roll(v, -1)**2-v**2)/(2*ds) + .25*mid**2)*mid
    power = reference + .12*mid**3
    new = _speeds(v, active, ds, mass, np.zeros(n), .25, np.zeros(n), 2., 1.5,
                  power, reference, np.zeros(n), 1e6, 0., 1.)
    drive = (mass*(np.roll(new, -1)**2-new**2)/(2*ds) + .25*((new+np.roll(new,-1))/2)**2)*(new+np.roll(new,-1))/2
    assert new[0] > v[0]
    np.testing.assert_equal(new[~active], v[~active])
    assert np.all(np.roll(new, -1)[idx] >= new[idx])
    assert np.min(drive[idx]/power[idx]) > .5
    assert np.max(np.abs(np.diff(drive[idx]/power[idx]))) < .05


def test_stint_heat_carries_over_green_laps_and_restarts_after_gaps():
    from parc_ferme.debrief.barcelona import stint_trends
    from parc_ferme.sim.lapsim import RaceLoads, disc_heat

    half = RaceLoads.cooling_half_distance_m
    ds, dt = np.array([100., 200.]), np.array([1., 3.])
    fronts = {1: np.array([200., 20.]), 2: np.array([20., 10.]), 4: np.array([50., 30.])}
    fit = BarcelonaCalibration(1.6, 3.7, 1.15, {}, 8, .003, .9)

    def replay(line, zones, team, age, kg, *, revision, conditions):
        watts = fronts[conditions.number]
        heat, _ = disc_heat(watts, dt, ds, half)
        return SimpleNamespace(trace=pd.DataFrame(dict(front_heat_mj=heat, path_step_m=ds,
                                                       driven_distance_m=[0., ds[0]])))

    cal = SimpleNamespace(path=SimpleNamespace(age_weight=.5), car=fit.car, lap=replay)
    rows = [{"lap": n, "age": 4+n, "stint": 1, "green": n != 3} for n in range(1, 5)]
    selected = pd.DataFrame([dict(driver="HAM", team="A", driver_number=44, lap_number=n, tyre_age=n+4)
                             for n in range(1, 5)])
    weather = selected.assign(number=selected.lap_number).set_index(["driver_number", "lap_number"])
    points = stint_trends({"HAM": rows}, selected, (cal, None, None), weather)["HAM"]
    assert points[1]["grip_loss_pct"] == pytest.approx(100*(1-np.exp(-.5*.003*5)), abs=1e-5)
    assert set(points[3]) == {"grip_loss_pct"}
    initial = disc_heat(fronts[1], dt, ds, half)[0][0]
    retain = np.exp2(-ds/half)
    deposited = fronts[2] * dt/1000 * (1-retain)/(np.log(2)*ds/half)
    mid = initial*retain[0] + deposited[0]
    end = mid*retain[1] + deposited[1]
    assert points[2]["peak_mj"] == pytest.approx(max(initial, mid, end), abs=1e-5)
    assert points[2]["finish_mj"] == pytest.approx(end, abs=1e-5)
    restarted, _ = disc_heat(fronts[4], dt, ds, half)
    assert points[4]["finish_mj"] == pytest.approx(restarted[0], abs=1e-5)


def test_compound_grip_response_recovers_offset_and_age_slope():
    from parc_ferme.sim.compound_grip import fit_response

    response = np.tile([-1., -5., -3.], 15)
    age = np.repeat(np.arange(1, 16), 3)
    design = np.column_stack([response, response*(age - 8)/10])
    target = design @ np.array([.02, -.035])
    np.testing.assert_allclose(fit_response(design, target), [.02, -.035], atol=1e-7)
    with pytest.raises(ValueError, match="age variation"):
        fit_response(design[age == 8], target[age == 8])


def test_late_start_clock_uses_only_predictions_and_the_first_supported_anchor():
    from parc_ferme.sim.compound_pace import blend_late_starts

    # The first set starts within support, the second beyond it. Inputs deliberately interleave.
    laps = pd.DataFrame({"lap_number": [44, 12, 41, 10], "compound": "MEDIUM", "driver_number": [2, 1, 2, 1],
                         "stint_number": 2, "shared": [83., 80., 81., 78.]}, index=[4, 2, 3, 1])
    raw = pd.Series([81., 83., 80., 81.], index=laps.index)
    result = blend_late_starts(laps, raw, {"MEDIUM": 36})
    assert result.to_dict() == {4: 81.5, 2: 83., 3: 80., 1: 81.}
    first = blend_late_starts(laps.loc[[3]], raw.loc[[3]], {"MEDIUM": 36})
    assert first.loc[3] == result.loc[3]


def test_stint_level_uses_only_model_disagreement_up_to_each_lap():
    from parc_ferme.sim.compound_pace import correct_stint_level

    laps = pd.DataFrame({"lap_number": [44, 12, 41, 10], "compound": "MEDIUM",
                         "driver_number": [2, 1, 2, 1], "stint_number": 2}, index=[4, 2, 3, 1])
    blended = pd.Series([85., 83., 82., 81.], index=laps.index)
    shared = pd.Series([81., 75., 80., 75.], index=laps.index)
    result = correct_stint_level(laps, blended, shared, {"MEDIUM": 36})
    assert result.to_dict() == {4: 82., 2: 83., 3: 80., 1: 81.}
    assert correct_stint_level(laps.loc[[3]], blended.loc[[3]], shared.loc[[3]], {"MEDIUM": 36}).at[3] == 80.


def test_late_set_offset_is_constant_and_independent_of_held_times_and_future_laps():
    from parc_ferme.sim.compound_pace import compare_clocks

    train = pd.DataFrame([dict(driver=f"D{d}", driver_number=d, stint_number=2, compound="HARD", split="train",
                               tyre_age=n, lap_number=n+d, exposure=.1, shared=80.+n*.05,
                               compound_s=80.+n*.1, lap_time=80.+n*.07+d*.03)
                          for d in range(3) for n in range(1, 9)])
    held = train.iloc[:6].assign(driver="NEW", driver_number=4, lap_number=lambda g:g.tyre_age+40,
                                 split="driver", lap_time=np.nan)
    full, _ = compare_clocks(train, held)
    short, _ = compare_clocks(train, held.iloc[:2].assign(lap_time=1000.))
    assert full.supported.all() and full.level_s.nunique() == 1
    np.testing.assert_allclose(full.level_s.iloc[:2], short.level_s)
    np.testing.assert_allclose(full.previous.iloc[:2], short.previous)
    sparse, _ = compare_clocks(train[train.driver.eq("D0")], held)
    assert not sparse.supported.any() and (sparse.level_s == 0).all()
