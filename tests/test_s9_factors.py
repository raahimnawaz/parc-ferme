from dataclasses import replace
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.s9_recovery import CAPS, FAMILIES, FINE, infer, permission
from parc_ferme.bench.t1_deployment import balance_recovery
from parc_ferme.bench.t1_factors import DRAWS, MODES, paired, validate, variant
from parc_ferme.core.car import Car
from parc_ferme.sim.barcelona import load_setup
from parc_ferme.sim.optimal_energy import EnergyLap

SETUP = Path(__file__).parent/"fixtures/barcelona-race.npz"


def test_power_drag_and_cut_are_independent():
    car = Car()
    assert len(MODES) == 8
    for mode in MODES:
        changed = variant(car, mode)
        assert changed.ice_w == (380000. if "power" in mode else 400000.)
        assert changed.cda_straight == pytest.approx(.85 if "drag" in mode else .8)
        assert (changed.cda_corner, changed.mguk_w) == (car.cda_corner, car.mguk_w)
    assert car.ice_w == Car().ice_w == 400000.
    np.testing.assert_array_equal(permission(np.array([349., 350., 799., 800.]), 800.), [True, False, False, True])
    with pytest.raises(ValueError):
        permission(np.array([1.]), 100.)


def test_cut_inhibits_only_positive_discharge():
    cal, line, zones = load_setup(SETUP)
    model = EnergyLap(cal, line, zones, 35., 8.)
    mask = permission(model.mid, cal.path.corner_m[0])
    with pytest.raises(ValueError, match="permission"):
        model.solve(.85, deploy_allowed=mask[1:])
    stats, trace = model.solve(.85, deploy_allowed=mask)
    assert trace.electric_kw[~mask].max() < .001
    assert trace.electric_kw[~mask].min() < -1.
    assert stats["deploy_mj"] == pytest.approx(stats["recover_mj"], abs=1.e-5)


def test_synthetic_policy_selection_uses_observations_only():
    labels = pd.DataFrame(product(sorted(FAMILIES), FINE, CAPS), columns=["family", "drag", "cap"])
    prediction = np.random.default_rng(52).normal(300., 5., (32, len(labels)))
    j = labels.query("family == 'speed rule' and drag == .85 and cap == 4.").index[0]
    slope = np.ones_like(prediction)*.03
    fits = infer(prediction, slope, labels, np.repeat(np.arange(8), 4), prediction[:, j])
    methods = {name: k for name, k, _ in fits}
    assert methods["joint"] == j and methods["original"] != j


def test_recovery_spill_preserves_brake_work_and_charge():
    cal, line, zones = load_setup(SETUP)
    car = cal.car("Ferrari", 8., 35.)
    lap = cal.lap(line, zones, "Ferrari", 8., 35.)
    tr = lap.trace.copy()
    tr["regen_kw"] *= (lap.deploy_mj+.001)/lap.harvest_mj
    tr["rear_friction_kw"] -= (tr.regen_kw-lap.trace.regen_kw)/car.regen_eff
    adjusted = balance_recovery(replace(lap, trace=tr, harvest_mj=lap.deploy_mj+.001), car)
    new = adjusted.trace
    np.testing.assert_allclose(new.rear_friction_kw+new.regen_kw/car.regen_eff,
                               tr.rear_friction_kw+tr.regen_kw/car.regen_eff)
    np.testing.assert_allclose(new.soc_mj+(new.regen_kw-new.deploy_kw)*new.t_step/1000,
                               np.roll(new.soc_mj, -1), atol=1.e-12)
    assert adjusted.harvest_mj == pytest.approx(adjusted.deploy_mj)
    assert new.unused_recovery_kw@new.t_step == pytest.approx(1.)
    with pytest.raises(ValueError, match="recovery"):
        balance_recovery(replace(lap, harvest_mj=lap.deploy_mj+.03), car)


def test_paired_comparison_and_missing_arm():
    rows = [(name, n, 3, mode, n+int(mode == "map")) for name, n, mode in product(DRAWS, [1, 2], MODES)]
    frame = pd.DataFrame(rows, columns=["draw", "driver_number", "lap_number", "mode", "lap_s"])
    scores = paired(frame, ["lap_s"], draws=100)
    cut = scores[scores["mode"] == "cut"].iloc[0]
    assert cut.change == cut.low == cut.high == -1. and cut.better_draws == 8
    with pytest.raises(ValueError, match="draws"):
        validate(frame.assign(split="driver"), ["lap_s"])
