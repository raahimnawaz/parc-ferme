from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import energy_split
from parc_ferme.bench.grip import rounded_rectangle
from parc_ferme.sim.barcelona import BarcelonaCalibration, BarcelonaPath, fuel

CONDITIONS = dict(air_temperature=30., pressure=1000., humidity=40., gap_t1=.3, gap_t2=.5)


def race_setup():
    line, _ = rounded_rectangle()
    line = replace(line, z=np.zeros(len(line.s)))
    path = BarcelonaPath([line.length], [line.length], [0., line.length/2], [0., 0.], 1.)
    cal = BarcelonaCalibration(1.55, 3.7, 1.15, {}, 6., .002, .9, path, .02, [.2, .2])
    return cal, line, np.abs(line.kappa) < 1e-3


def test_straights_only_replays_deploy_inside_the_zones_and_spend_their_budget():
    cal, line, zones = race_setup()
    lap = SimpleNamespace(team="field", tyre_age=6., lap_number=40)
    anywhere = energy_split.replay(cal, line, zones, lap, CONDITIONS)
    backtest = cal.lap(line, zones, "field", 6., fuel(40), revision="race", conditions=CONDITIONS)
    pd.testing.assert_frame_equal(anywhere.trace, backtest.trace)
    moved = energy_split.replay(cal, line, zones, lap, CONDITIONS, straights_only=True, budget_mj=anywhere.deploy_mj)
    own = energy_split.replay(cal, line, zones, lap, CONDITIONS, straights_only=True)
    inside = zones[np.searchsorted(line.s, moved.trace.s.to_numpy())]
    assert (anywhere.trace.deploy_kw.to_numpy()[~inside] > 0).any()
    for confined in (moved, own):
        assert (confined.trace.deploy_kw.to_numpy()[~inside] == 0).all()
    assert moved.deploy_mj == pytest.approx(anywhere.deploy_mj, abs=1e-6)
    assert own.deploy_mj == pytest.approx(own.harvest_mj, abs=1e-6)


def test_traction_replays_drive_through_the_rear_axle_and_spend_their_budget():
    cal, line, zones = race_setup()
    lap = SimpleNamespace(team="field", tyre_age=6., lap_number=40)
    anywhere = energy_split.replay(cal, line, zones, lap, CONDITIONS)
    capped = energy_split.replay(cal, line, zones, lap, CONDITIONS, traction=True)
    same = energy_split.replay(cal, line, zones, lap, CONDITIONS, traction=True, budget_mj=anywhere.deploy_mj)
    assert capped.deploy_mj == pytest.approx(capped.harvest_mj, abs=1e-6)
    assert same.deploy_mj == pytest.approx(anywhere.deploy_mj, abs=1e-6)
    part = (capped.trace.throttle < 95) & (capped.trace.wheel_brake_kw == 0)
    assert part.sum() > ((anywhere.trace.throttle < 95) & (anywhere.trace.wheel_brake_kw == 0)).sum()


def test_section_totals_close_on_the_lap_and_the_line_speed_wraps():
    cal, line, zones = race_setup()
    lap = energy_split.replay(cal, line, zones, SimpleNamespace(team="field", tyre_age=6., lap_number=40), CONDITIONS)
    cut = [0., line.length * .3, line.length * .7, line.length]
    gates = pd.DataFrame({"section": ["a", "b", "c"], "start": cut[:-1], "end": cut[1:]})
    sections = energy_split.sections(lap, line.length, gates)
    assert sections.time_s.sum() == pytest.approx(lap.lap_time, rel=1e-12)
    assert sections.deploy_mj.sum() == pytest.approx(lap.deploy_mj, rel=1e-12)
    assert sections.regen_mj.sum() == pytest.approx(lap.harvest_mj, rel=1e-12)
    full = (lap.trace.t_step * (lap.trace.throttle >= 95)).sum()
    assert 0 < sections.full_throttle_s.sum() == pytest.approx(full, rel=1e-12)
    tr = lap.trace
    first, last = tr.iloc[0], tr.iloc[-1]
    expected = last.v_kph + (first.v_kph - last.v_kph) * (line.length - last.distance) / (
        line.length - last.distance + first.distance)
    assert energy_split.line_speed(lap, line.length) == pytest.approx(expected)


def test_section_errors_are_averaged_over_each_sections_own_timed_laps():
    sections = pd.DataFrame({"driver_number": [1, 1, 2, 2], "lap_number": [5, 5, 5, 5], "policy": "anywhere",
                             "section": ["a", "b", "a", "b"], "time_s": [10., 20., 11., 21.],
                             "deploy_mj": [.1, .2, .3, .4], "regen_mj": 0., "full_throttle_s": [5., 10., 11., 0.]})
    observed = pd.DataFrame({"driver_number": [1, 1, 2, 2], "lap_number": [5, 5, 5, 5], "section": ["a", "b", "a", "b"],
                             "observed_s": [9., np.nan, 10.5, 20.], "split": "driver",
                             "full_throttle_pct": [40., 50., np.nan, 30.]})
    table = energy_split.section_errors(sections, observed).set_index("section")
    assert table.loc["a", "error_s"] == pytest.approx(.75) and table.loc["a", "timed"] == 2
    assert table.loc["b", "error_s"] == pytest.approx(1.) and table.loc["b", "timed"] == 1
    assert table.loc["b", "deploy_mj"] == pytest.approx(.4)
    assert table.loc["a", "full_throttle_pct"] == pytest.approx(75.) and table.loc["b", "full_throttle_pct"] == 0.
    assert table.loc["a", "observed_full_throttle_pct"] == pytest.approx(40.)
