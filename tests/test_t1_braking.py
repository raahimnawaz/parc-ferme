import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.t1_braking import braking_metrics, measured
from parc_ferme.core.car import Car
from parc_ferme.sim.ggv import TwoTrack
from parc_ferme.sim.lapsim import kernel_args, qss_speed


def test_brake_onset_bracket_and_deceleration_use_different_channels():
    t = np.arange(7) / 2
    speed = np.array([310., 300., 280., 230., 180., 150., 120.]) / 3.6
    dist = np.r_[0, np.cumsum(.25 * (speed[:-1] + speed[1:]))]
    pedal = np.array([0, 0, 1, 1, 1, 1, 0])
    result = braking_metrics(dist, speed, t, pedal, 2., dist[-1], telemetry=True)
    assert result["brake_m"] == pytest.approx((dist[1]+dist[2])/2)
    assert result["decel_ms2"] == pytest.approx(100/3.6)
    assert result["apex_kph"] == pytest.approx(120.)
    assert result["at_180_m"] == pytest.approx(dist[4])
    assert braking_metrics(dist, speed, t, pedal, 2., dist[-1], telemetry=False)["brake_m"] == dist[2]


def test_unobserved_braking_interval_preserves_approach_speed(monkeypatch):
    from types import SimpleNamespace

    from parc_ferme.bench import t1_braking

    held = pd.DataFrame({"driver_number": [1, 2], "lap_number": 3, "split": "driver"})
    data = pd.DataFrame({"driver_number": 1, "lap_number": 3, "s": [495., 515., 535., 720., 740.],
                         "t": [5., 5.25, 5.5, 9., 9.25], "v": [80., 80., 70., 55., 40.],
                         "brake": [0, 0, 100, 100, 100]})
    monkeypatch.setattr(t1_braking, "placed_samples", lambda *a, **kw: data.copy())
    model = SimpleNamespace(line=SimpleNamespace(lap_distance=np.asarray))
    session = SimpleNamespace(car_data=None, location=None)
    result = measured(session, model, held, 505., 730.)
    assert result.input_kph.iloc[0] == pytest.approx(288.)
    assert np.isnan(result.input_kph.iloc[1])
    assert result.brake_m.isna().all()


def test_open_speed_boundary_cannot_be_reset_by_downstream_pass():
    car = Car()
    n = 70
    k = np.r_[np.zeros(40), np.full(30, .025)]
    v = qss_speed(k, np.zeros(n), np.full(n, 3.), *kernel_args(car, np.zeros(n, bool)), 65.,
                  two_track=TwoTrack(), boundaries=(81., 24.))
    assert v[0] == 81.
    assert v[-1] <= 24.
    assert max(v[1:40]) > v[-1]
