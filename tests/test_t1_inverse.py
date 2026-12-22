from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.s9_circuit import GROUPS, limits
from parc_ferme.bench.s9_profiles import supported
from parc_ferme.bench.t1_actions import sample_actions
from parc_ferme.bench.t1_dynamic import planner, replace_window
from parc_ferme.bench.t1_exit import closing
from parc_ferme.bench.t1_inverse import diagnosis, pedal_cases, work
from parc_ferme.bench.t1_response import inputs, neutral
from parc_ferme.sim.barcelona import load_setup
from parc_ferme.sim.roll import Roll

SETUP = Path(__file__).parent/"fixtures/barcelona-race.npz"


def test_inverse_work_and_clock_signs():
    # Same net speed change. Reducing speed where the car is slowest still costs more time.
    v = np.repeat([90., 45.], 50)
    model = v+np.repeat([2., -2.], 50)
    ds = np.full(100, 2.)
    record = diagnosis(model, v, ds, ds, (ds/model).sum(), (ds/v).sum(), 800., 0., 0.)
    assert record["b1_100_kph"] == pytest.approx(0.)
    assert record["t1_ms"] > 0. and record["t1_ms"] == pytest.approx(record["b1_100_ms"])
    ke, net = work(v, 800., 0., 1000., ds, 10, 90)
    assert ke == pytest.approx(.4*(90.**2-45.**2))
    assert net == pytest.approx(ke-160.)


def test_pedal_duration_is_bracketed_without_using_speed_loss():
    points = np.array([[605., 0., 90., 100., 0.], [625., .25, 90., 10., 0.], [645., .50, 90., 0., 100.],
                       [665., .75, 90., 0., 100.], [680., 1., 90., 0., 0.]])
    labels = sample_actions(points, 800., np.linspace(651., 840., 100))
    assert "decel_ms2" not in labels
    assert [labels[k] for k in ("duration_lo", "duration_s", "duration_hi")] == [.25, .5, .75]
    pred = np.array([-175., -160., 2.8, 18.])
    obs = np.array([-180., -155., 2.7, 30.])
    trials = {mode: action for mode, _, action in pedal_cases(pred, obs)}
    np.testing.assert_allclose(trials["observed"], [-180., -155., 2.7, 18.])
    np.testing.assert_allclose(trials["duration"], [-175., -160., 2.7, 18.])
    np.testing.assert_allclose(trials["forecast"], pred)


def test_circuit_masks_and_gaps():
    assert [i for group in GROUPS for i in group] == list(range(1, 12))
    masks = list(limits(np.arange(800., 4301., 260.), 4550.))
    assert len(masks) == len(GROUPS) and masks[0] == (350., 800.) and masks[-1][1] == 4550.
    assert all(0. < a < b for a, b in masks)
    points = np.array([[0., 0., 50., 0., 100.], [10., .2, 50., 0., 100.], [20., 1.2, 50., 100., 0.],
                       [30., 1.4, 50., 100., 0.], [25., 1.6, 50., 100., 0.], [32., 1.8, 50., 100., 0.]])
    obs = supported(points, np.array([5., 15., 24., 28.]))
    np.testing.assert_allclose(obs[[0, 2]], [[180., 0., 1.], [180., 1., 0.]])
    assert np.isnan(obs[[1, 3]]).all()


def test_dynamic_window_changes_interior_and_rejoins():
    cal, line, zones = load_setup(SETUP)
    wc = dict(pressure=1000., air_temperature=29., humidity=40., **{f"gap_t{i}": 3. for i in range(1, 15)})
    path, car, brakes, steps, loads = cal.setup(line, "McLaren", 8., 35., revision="race", conditions=wc)
    setup = inputs(path, car, zones, brakes, steps, loads, np.ones_like(line.s))
    s, apex = setup[0], cal.path.corner_m[0]
    action = np.array([-175., -155., 2.8, 18.5])
    shape = np.linspace(1.6, .4, 10)
    trace, audit = neutral(setup, apex, action, shape, 0, None)
    mesh = planner((np.searchsorted(s, apex+90.)-np.searchsorted(s, apex-340.))//5)
    for mode in ("mpcc", "joint", "flexible"):
        diagnostics = {}
        if mode == "flexible":
            mesh = planner((np.searchsorted(s, apex+90.)-np.searchsorted(s, apex-340.))//5, flexible=True)
        road, state, dt, delta, swing, imbalance = replace_window(
            mesh, path, car, setup, trace, audit[0], apex, action, shape, mode, diagnostics=diagnostics)
        assert diagnostics["spent_kj"] <= diagnostics["budget_kj"]+.01
        qss = np.interp(road, s, trace[0])
        np.testing.assert_allclose(state[0, [0, -1]], qss[[0, -1]], atol=1.e-6)
        assert abs(state[0]-qss).max() > .1 and abs(state[3]).max() <= .14001
        assert (dt > 0.).all() and np.isfinite(delta) and swing < 4. and imbalance < 1.e-5
    phi, rate, moment = Roll().step(0., 0., 1000., .02)
    assert float(phi) > 0. and float(rate) > 0. and 0. < float(moment) < 1000.


def test_closing_speed_requires_same_leader():
    data = pd.DataFrame(dict(driver_number=11, lap_number=[1, 1, 2, 2, 3, 3], corner=[0, 1]*3,
                             ts=[0., 2., 80., 82., 160., 162.], leader=[4, 4, 4, 6, 6, 6],
                             corner_gap=[1., .8, 1., .8, .8, 1.]))
    speeds = closing(data, 150.)
    assert speeds.loc[(11, 1)] == pytest.approx(540*(1/2-1/2.2))
    assert np.isnan(speeds.loc[(11, 2)])
    assert speeds.loc[(11, 3)] < 0.
