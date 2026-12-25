from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import exits, road
from parc_ferme.core import track as T
from parc_ferme.core.car import Car
from parc_ferme.models.driving import Driving
from parc_ferme.sim.pedal import Pedal

CAR = Car(fuel_kg=35.0)


def test_the_model_now_needs_no_options():
    assert exits.options((), None, None, None, CAR) == {}


def test_each_cause_switches_on_only_its_own_options(monkeypatch):
    monkeypatch.setattr(Driving, "on", lambda self, line, ref, car: self.options(car, np.ones(3)))
    driving = Driving("losses", Pedal(0.0, 0.0, 1.0), None, None)
    causes = {"losses": {"train"}, "pedal": {"pedal"}, "axle": {"axle"},
              "battery": {"v_star", "braking_model", "loads"}}
    assert {part: set(exits.options((part,), driving, None, None, CAR)) for part in causes} == causes


def test_exit_speeds_are_read_100_m_past_the_apex_across_the_timing_line():
    s = np.arange(0, 1000.0, 2.0)
    reference = SimpleNamespace(s=s, length=1000.0, lap_distance=lambda x: np.asarray(x) % 1000)
    model = np.where(s < 300, 100 + s, 400.0)  # 150 km/h at 50 m
    seen = pd.DataFrame({"f": [0.043, 0.050, 0.057, 0.070, 0.950], "v": [40.0, 41.0, 42.0, 90.0, 90.0],
                         "split": "driver"})
    found = road.exit_speeds(model, seen, {7: 0.95}, reference).iloc[0]
    assert (found.corner, found.split) == (7, "driver")
    assert found.exit_kph == pytest.approx(150) and found.exit_observed_kph == pytest.approx(3.6 * 41)


def test_the_models_speed_is_read_off_the_right_road_where_a_lap_crosses_itself(eight):
    """At Suzuka the back straight crosses the exit of T9, where cars are 100 km/h slower."""
    line = T.line_from_offsets(eight, np.full(len(eight.s), 1.5), "line")
    model = SimpleNamespace(line=line, zones=np.zeros(len(line.s), bool), driven=lambda car: {})
    lap, kph = road.model_lap(SimpleNamespace(model=model), CAR, eight)
    crossing = np.hypot(eight.x, eight.y) < 10
    own = np.interp(eight.s / eight.length, np.r_[lap.trace.s, line.length] / line.length,
                    np.r_[lap.trace.v_kph, lap.trace.v_kph.iloc[0]])
    assert crossing.sum() == 20 and np.ptp(own[crossing]) > 15
    np.testing.assert_allclose(kph[crossing], own[crossing], atol=3)


def test_a_case_must_win_both_holdouts_on_average_and_in_six_draws():
    index = pd.MultiIndex.from_product([["driver", "stint", "train"], range(8)], names=["split", "seed"])
    table = pd.DataFrame({"now": 8.0}, index=index)
    table["better"] = 7.0
    table["on_five_draws"] = np.where(index.get_level_values("seed") < 5, 5.0, 8.5)
    table["on_one_holdout"] = np.where(index.get_level_values("split") == "stint", 9.0, 5.0)
    assert road.verdict(table).to_dict() == {"now": False, "better": True, "on_five_draws": False,
                                             "on_one_holdout": False}
