import numpy as np
import pandas as pd
import pytest

from parc_ferme.core.car import Car, G
from parc_ferme.sim.driver_replay import calibration, replay_inputs, wheel_estimates
from parc_ferme.sim.lapsim import BRAKE_FORCE_G
from parc_ferme.sim.turn2_mpcc import horizon


def test_sparse_braking_with_variable_mass():
    # A periodic straight permits a mix of short brake, drive and free segments.
    ds = np.arange(0.0, 61.0, 5.0)
    grid = pd.DataFrame(
        dict(
            distance=ds,
            qss_ms=40.0,
            kappa=0.0,
            left=4.0,
            right=4.0,
            grade=0.0,
            deploy_ms=60.0,
            mass_kg=np.linspace(805.0, 803.0, len(ds)),
            electric_budget_kj=20.0,
        )
    )
    pedal = np.array([0.0, np.nan, 100.0, 100.0, np.nan, 0.0] * 2)
    for dynamic in (True, False):
        g = grid if dynamic else grid.drop(columns="mass_kg")
        _, u, dt = horizon(
            g,
            Car(),
            None,
            False,
            pedal=pedal,
            pace=np.array([np.full(len(ds), 40.0), np.ones(len(ds)), np.zeros(len(ds))]),
        )
        mass = grid.mass_kg.to_numpy()[:-1] if dynamic else Car().mass
        delta = u[2] + mass * G * BRAKE_FORCE_G / 1000.0
        assert max(delta[pedal == 100]) <= 1.0e-6
        assert min(delta[pedal == 0]) >= -1.0e-6
        assert np.all(dt > 0)


def test_replay_admits_only_controls_and_uses_gear():
    grid = pd.DataFrame(dict(distance=[0.0, 10.0, 20.0]))
    ctrl = pd.DataFrame(dict(gear=3.0, throttle=0.7, brake=0.0, stable_brake=[0.0, np.nan, np.nan]))
    prior = np.array([[40.0, 40.0, 40.0], [1.0, 1.0, 1.0], [0.0, 0.0, 0.0]])
    train = [ctrl.assign(speed_ms=35.0, force_kn=5.0), ctrl.assign(gear=5.0, speed_ms=50.0, force_kn=3.0)]
    lo, p = replay_inputs(grid, ctrl, train, prior)
    hi, q = replay_inputs(grid, ctrl.assign(gear=5.0), train, prior)
    assert lo.target_kn.iloc[0] > hi.target_kn.iloc[0]
    assert p[0, 0] < q[0, 0]
    with pytest.raises(ValueError, match="registered"):
        replay_inputs(grid, ctrl.assign(speed=234.0), train, prior)
    missing = ctrl.assign(gear=np.nan, throttle=np.nan, brake=np.nan, stable_brake=np.nan)
    sparse, pace = replay_inputs(grid, missing, train, prior)
    np.testing.assert_allclose(pace, prior)
    assert sparse.effort_weight.sum() == 0


def test_stint_adjustment_never_uses_current_error_and_resets_at_gaps():
    from parc_ferme.bench.replay_stints import streaks

    laps = pd.DataFrame(
        dict(
            driver="NOR",
            mode="replay",
            lap=[1, 2, 3, 5, 6],
            stint_number=[1, 1, 1, 1, 2],
            error_s=[1.5, 0.5, -1.0, 1.0, -1.0],
        )
    )
    r = streaks(laps)
    assert r.step.tolist() == [1, 2, 3, 1, 1]
    np.testing.assert_allclose(r.total_s, [1.5, 2.0, 1.0, 1.0, -1.0])
    np.testing.assert_allclose(r.adjusted_s, [1.5, 0.0, -1.5, 1.0, -1.0])
    assert r.after_gap.tolist() == [False, False, False, True, False]


def test_hidden_position_is_evaluation_only():
    from parc_ferme.bench.replay_positions import hidden_fixes

    t = np.arange(5.0) * 0.2
    x = hidden_fixes(t, np.array([0, 3, 8, 12, 16]), np.ones(4, bool), t, np.full(5, 20.0))
    np.testing.assert_allclose(x.linear_m, [1.0, 0.0], atol=1.0e-10)
    np.testing.assert_allclose(x.speed_m, [1.0, 0.0], atol=1.0e-10)


def test_invalid_104_pedal_code_is_not_a_braking_command(monkeypatch):
    from types import SimpleNamespace

    from parc_ferme.bench.driver_replay import Registration, register

    start = pd.Timestamp("2026-06-12")
    dates = pd.date_range(start, periods=8, freq="200ms")
    d = np.arange(8) * 10.0
    loc = pd.DataFrame(dict(date=dates, x=d, y=0.0))
    samples = pd.DataFrame(dict(date=dates, throttle=100.0, brake=[0.0, 0.0, 104.0, 0.0, 0.0, 0.0, 0.0, 0.0], n_gear=4))
    monkeypatch.setattr(Registration, "project", lambda self, ref, x, y, feed: (x.to_numpy(), y))
    ref = SimpleNamespace(lap_distance=lambda s: s, length=200.0)
    out, _ = register(ref, pd.DataFrame(dict(ref_m=d)), start, loc, samples)
    assert np.isnan(out.brake.iloc[2]) and np.isnan(out.stable_brake.iloc[2])
    assert out.brake.iloc[5] == 0.0 and out.stable_brake.iloc[5] == 0.0


def test_calibration_and_wheel_units():
    ctrl = pd.DataFrame(dict(gear=5.0, throttle=0.2, brake=1.0, stable_brake=[100.0, np.nan]))
    trace = pd.DataFrame(
        dict(speed_ms=[50.0, 49.0], road_kn=1.0, mass_kg=800.0, dt_s=[0.2, 0.0], net_kn=[-3.0, np.nan])
    )
    fit = calibration(ctrl, trace.speed_ms, trace)
    assert fit.force_kn.iloc[0] == pytest.approx(-3.0)
    grid = ctrl.assign(replay_brake=ctrl.stable_brake, target_kn=-3.0, effort_weight=0.1)
    z = wheel_estimates(trace, grid, ctrl)
    assert z.braking_force_kn.iloc[0] == 3.0
    assert z.wheel_torque_nm.iloc[0] == pytest.approx(-1050.0)
    with pytest.raises(ValueError, match="wheel force"):
        wheel_estimates(trace.assign(net_kn=1.0), grid, ctrl)
