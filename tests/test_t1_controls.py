from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.t1_actions import ACTIONS, BINS, PROFILE, centres, forecasts, sample_actions
from parc_ferme.bench.t1_controls import MECHANISMS, TIMING, check_pairs, variants
from parc_ferme.bench.t1_deployment import balanced_lap
from parc_ferme.bench.t1_response import inputs, neutral
from parc_ferme.sim.barcelona import load_setup

SETUP = Path(__file__).parent/"fixtures/barcelona-race.npz"


def test_switch_brackets_and_gap_rejection():
    grid = centres(800., 840.)
    assert len(grid) == 100 and grid[0] == pytest.approx(650.95) and grid[-1] == pytest.approx(839.05)
    points = np.array([[605., 0., 90., 100., 0.], [625., .25, 90., 10., 0.], [645., .5, 86., 0., 100.],
                       [665., .75, 80., 0., 100.], [680., 1., 75., 0., 0.]])
    record = sample_actions(points, 800., grid)
    assert record["release_m"] == -185. and record["onset_m"] == -165.
    assert record["bracket_m"] == 20. and record["duration_s"] == pytest.approx(.5)
    assert record["decel_ms2"] == pytest.approx(21.)
    assert sum(record[k] for k in PROFILE) == pytest.approx(10.)
    assert BINS[0] in record and BINS[-1] not in record
    points[2, 0] = np.nan
    missing = sample_actions(points, 800., grid)
    assert "onset_m" not in missing and BINS[0] not in missing


def test_driver_fit_never_uses_test_controls():
    n = 50
    rows = pd.DataFrame(dict(split=["train"]*40+["driver"]*10, driver=["A"]*40+["B"]*10,
                             team="one", compound="MEDIUM", lap_number=np.arange(n)+2,
                             tyre_age=np.arange(n)%15, gap_t14=np.linspace(.5, 4., n)))
    rows[PROFILE] = 1.
    for name in ACTIONS:
        rows[name] = np.linspace(1., 2., n)
    forecast, typical, shape = forecasts(rows)
    rows.loc[rows.split != "train", ACTIONS+PROFILE] = 1.e5
    alternate, alt_typical, alt_shape = forecasts(rows)
    pd.testing.assert_frame_equal(forecast, alternate)
    pd.testing.assert_series_equal(typical, alt_typical)
    np.testing.assert_allclose(shape, alt_shape)


def test_all_mechanism_and_pulse_combinations():
    pred = np.array([-170., -150., 3., 19.])
    field = np.array([-175., -159., 2.9, 18.])
    arms = {name: (mask, a) for name, mask, a in variants(pred, field)}
    assert len(arms) == 15 and set(arms) == set(MECHANISMS+TIMING)
    assert {arms[x][0] for x in MECHANISMS} == set(range(8))
    for name in TIMING:
        mask, a = arms[name]
        assert mask == 7 and a[0] == pred[0]
        for j, trait in enumerate(["onset", "duration", "intensity"], start=1):
            assert a[j] == (pred[j] if trait in name or name == "all" else field[j])
    with pytest.raises(ValueError, match="incomplete"):
        check_pairs(pd.DataFrame({"mode": ["all"]}))


def test_t1_energy_and_control_clocks():
    cal, line, zones = load_setup(SETUP)
    wc = dict(pressure=1000., air_temperature=29., humidity=40., **{f"gap_t{i}": 3. for i in range(1, 15)})
    path, car, brakes, steps, loads = cal.setup(line, "McLaren", 8., 35., revision="race", conditions=wc)
    duty = np.ones_like(line.s)
    base, scale = balanced_lap(path, car, zones, brakes, steps, loads, duty)
    setup = inputs(path, car, zones, brakes, steps, loads, duty)
    action = np.array([-185., -165., 2.9, 18.])
    shape = np.linspace(1.6, .4, 10)
    for mask in range(8):
        trace, audit = neutral(setup, cal.path.corner_m[0], action, shape, mask, scale)
        speed, dt, drive, regen, friction = trace
        assert audit[1] < 1.e-5 and audit[2] < 4.
        assert not np.any((regen > 0.) & (drive > 0.))
        assert regen.max() <= car.mguk_w and friction.min() >= 0.
        assert (speed > 0.).all() and (dt > 0.).all()
        if mask == 0:
            np.testing.assert_allclose(speed*3.6, base.trace.v_kph, atol=1.e-7)
            assert dt.sum() == pytest.approx(base.lap_time, abs=1.e-7)
            assert regen@dt/1.e6 == pytest.approx(base.harvest_mj, abs=1.e-7)
