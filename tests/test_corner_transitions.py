import casadi as ca
import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.pedal_state import event_position, features, switches, train, transitions
from parc_ferme.bench.transition_scores import ARMS, lap_panel, matched, timing_panel


def test_switches_separate_lift_and_reapplication():
    pts = np.array([[-110., 0., 70., 100., 0.], [-90., .3, 68., 0., 100.],
                    [-60., .75, 58., 0., 100.], [-25., 1.4, 42., 0., 100.],
                    [-6., 1.9, 36., 4., 0.], [6., 2.2, 35., 8., 0.], [18., 2.55, 36., 25., 0.]])
    labels = switches(pts, 0.)
    assert labels == dict(off=-15.5, off_width=19., gas=12., gas_width=12.)
    pts[-1, 1] += .6
    assert "gas" not in switches(pts, 0.) and switches(pts, 0.)["off"] == -15.5
    assert np.isnan(event_position(np.arange(3), np.array([.1, .2, .3])))
    assert event_position(np.arange(3), np.array([.1, .3, .7])) == pytest.approx(1.5)


def test_models_ignore_held_out_speeds_and_switches():
    n = 32
    rows = pd.DataFrame(dict(driver_number=np.arange(n), lap_number=4, split=["train"]*30+["driver", "stint"],
                             off=np.linspace(-8., 6., n), gas=np.linspace(4., 20., n)))
    d = np.linspace(-80., 80., 25)
    samples = pd.concat([pd.DataFrame(dict(driver_number=i, lap_number=4, d=d, v=35.+abs(d)/4.+i/30.,
                                            throttle=np.clip(1.3*d, 0., 100.))) for i in range(n)])
    args = (0., d, .015+.004*np.cos(d/20.), {(i, 4): (.8, .0015, 1.8) for i in range(30)})
    model = train(rows, samples, *args)
    rows.loc[rows.split != "train", ["off", "gas"]] = 1.e5
    samples.loc[samples.driver_number >= 30, ["v", "throttle"]] = 0.
    np.testing.assert_allclose(model, train(rows, samples, *args))
    assert model.shape == (3, 7) and np.isfinite(model).all()


@pytest.mark.parametrize("timing_only", [False, True])
def test_feedback_uses_live_speed_and_independent_flags(timing_only):
    opt = ca.Opti()
    v = opt.variable(1, 3)
    one = ca.DM.ones(1, 3)
    cost, bind, probs = transitions(opt, ca, v, one*.015, one*.8, one*.0015, 1.8, one*8.,
                                   one*2., one*(-5.), one, timing_only)
    model = np.zeros((3, 7))
    model[:, 1:3] = [[2., -1.], [4., -2.], [0., 1.]]
    speed = np.array([32., 38., 45.])
    opt.set_initial(v, speed.reshape(1, -1))
    geometry = np.array([[0.]*3, [.014]*3, [-5.]*3])
    costs = []
    for mask in range(4):
        bind((model, geometry, mask))
        costs.append(opt.debug.value(cost, opt.initial()))
    expected = model@np.stack(features(0., speed, .015, .014, .8, .0015, 1.8))
    actual = opt.debug.value(probs, opt.initial())
    np.testing.assert_allclose(actual, 1./(1.+np.exp(-expected)))
    assert actual[0, 0] > actual[0, 2] and actual[1, 0] > actual[1, 2]
    assert np.all(costs[0] != costs[1]) and np.all(costs[0] != costs[2])
    np.testing.assert_allclose(costs[3], costs[1]+costs[2]-costs[0])
    if timing_only:
        np.testing.assert_allclose(costs[2]-costs[0], (1.-actual[1])*4./36.)


def test_combined_lap_uses_signed_changes_and_excludes_failed_pairs():
    records = []
    for lap in (1, 2):
        for turn in (1, 7):
            for mode in ARMS:
                change = (70. if turn == 1 else -90.) if mode == "both" else 0.
                records.append(dict(split="driver", driver_number=44, lap_number=lap, turn=turn,
                                    mode=mode, lap_ms=15.+change, delta_ms=change, swing=1., imbalance=0.,
                                    corner_ms=5., speed_kph=4., entry_kph=3., exit_kph=2., budget_kj=50.,
                                    spent_kj=49.))
    rows = pd.DataFrame(records)
    rows.loc[rows.index[-1], "failure"] = "infeasible"
    paired = matched(rows)
    assert paired.lap_number.unique().tolist() == [1]
    assert lap_panel(paired).set_index("mode").at["both", "lap_ms"] == -5.
    with pytest.raises(ValueError, match="combined energy"):
        matched(rows.assign(swing=2.1))
    with pytest.raises(ValueError, match="incomplete"):
        matched(rows.iloc[1:])
    replacement = rows[~rows["mode"].isin(["mpcc", "release"])]
    assert len(timing_panel(rows, replacement)) == len(rows)
    with pytest.raises(AssertionError):
        timing_panel(rows, replacement.assign(lap_ms=999.))
