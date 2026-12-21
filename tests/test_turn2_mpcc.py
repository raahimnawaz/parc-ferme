import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.turn2 import score
from parc_ferme.core.car import Car
from parc_ferme.sim.turn2_mpcc import drive, entry_state, horizon


def straight():
    s = np.arange(0., 43., 2.)
    return s, pd.DataFrame({"distance": s, "qss_ms": 40., "kappa": 0., "left": 4.,
                            "right": 4., "grade": 0., "deploy_ms": 60.})


def test_straight_reference_clock_and_free_progress():
    """Free mode may gain speed inside the gates, but must return to the same exit speed."""
    s, grid = straight()
    match = drive(grid, Car(), track_speed=True)
    free = drive(grid, Car(), track_speed=False)
    assert match.dt_s.sum() == pytest.approx(s[-1]/40., rel=.01)
    assert free.dt_s.sum() < match.dt_s.sum()
    for trace in [match, free]:
        np.testing.assert_allclose(trace.speed_ms.iloc[[0, -1]], [40., 40.], atol=1e-6)
        np.testing.assert_allclose(trace.distance, s)
        assert trace.offset_m.abs().max() < 1e-5
        assert trace.solve.max() >= 2
        assert trace.dt_s.iloc[:-1].min() > 0


def test_a_replan_survives_rounding_in_its_warm_start():
    """IPOPT's path through the 20 m replan is chaotic: CI's Linux Python 3.12 ends it in
    Infeasible_Problem_Detected, and so does macOS arm64 after a 1e-14 change to the warm start (draw 97 of
    seed 7). The plan must not change."""
    _, grid = straight()
    car = Car()
    x, u, _ = horizon(grid, car, entry_state(grid.iloc[0], car), False)
    local, start = grid.iloc[10:], (x[:, 10:], u[:, 10:])
    plan = horizon(local, car, x[:, 10], False, start)
    rng = np.random.default_rng(7)
    for _ in range(97):
        nudged = tuple(p*(1 + 1e-14*rng.standard_normal(p.shape)) for p in start)
    replan = horizon(local, car, x[:, 10], False, nudged)
    assert replan[2].sum() == pytest.approx(plan[2].sum(), abs=1e-6)
    assert replan[0][0, -1] == pytest.approx(40., abs=1e-6)


def test_paired_scores_use_the_same_supported_laps():
    observed = pd.DataFrame({"split": "driver", "observed_s": [3., 7., np.nan], "min_kph": [120., np.nan, 160.],
                             "observed_s2_min_kph": [119., 180., 150.], "entry_kph": 150., "exit_kph": 160.})
    estimates = pd.DataFrame({"model": ["qss", "mpcc"], "corner_s": [2., 2.5], "gate_min_kph": [130., 128.],
                              "s2_min_kph": [129., 127.]})
    results = score(observed, estimates)
    assert results.assigned.tolist() == [3, 3]
    assert results.paired.tolist() == [1, 1]
    assert results.corner_mae_s.tolist() == [1., .5]
    assert results.gate_min_mae_kph.tolist() == [10., 8.]


def test_common_draw_scores_require_the_same_lap_on_every_line():
    from parc_ferme.bench.barcelona_draw_scores import KEYS, common_keys

    a = pd.DataFrame([("driver", 1, 3), ("driver", 1, 4), ("stint", 2, 3)], columns=KEYS)
    b = pd.DataFrame([("driver", 1, 3), ("stint", 2, 4)], columns=KEYS)
    assert common_keys([a, b], KEYS).to_dict("records") == [dict(zip(KEYS, ("driver", 1, 3), strict=True))]
