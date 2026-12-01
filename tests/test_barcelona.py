from dataclasses import replace

import numpy as np
import pytest

from parc_ferme.bench.grip import rounded_rectangle
from parc_ferme.sim.barcelona import BarcelonaCalibration, load_setup, save_setup
from parc_ferme.sim.lapsim import BrakingModel, simulate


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
