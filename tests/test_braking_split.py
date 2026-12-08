from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import braking_split
from parc_ferme.bench.grip import rounded_rectangle
from parc_ferme.sim.barcelona import RACE_FACTORS, BarcelonaCalibration, BarcelonaPath, fuel
from parc_ferme.sim.lapsim import BrakingModel, simulate

CONDITIONS = dict(air_temperature=30., pressure=1000., humidity=40., gap_t1=.3, gap_t2=.5)
LAP = SimpleNamespace(team="field", tyre_age=6., lap_number=40)


def race_setup():
    line, _ = rounded_rectangle()
    line = replace(line, z=np.zeros(len(line.s)))
    path = BarcelonaPath([line.length], [line.length], [0., line.length/2], [0., 0.], 1.)
    cal = BarcelonaCalibration(1.55, 3.7, 1.15, {}, 6., .002, .9, path, .02, [.2, .2])
    return cal, line, np.abs(line.kappa) < 1e-3


def test_each_variant_changes_one_thing_on_the_backtests_revised_lap():
    """The revised replay is the backtest's revised lap. A utilisation variant swaps only the braking model's
    utilisation, a wing variant only the wings' closing time, and a factor variant is the race replay with that
    factor alone."""
    cal, line, zones = race_setup()
    revised = braking_split.replay(cal, line, zones, LAP, CONDITIONS)
    backtest = cal.lap(line, zones, LAP.team, LAP.tyre_age, fuel(LAP.lap_number))
    pd.testing.assert_frame_equal(revised.trace, backtest.trace)
    path, car, brakes, steps, loads = cal.setup(line, LAP.team, LAP.tyre_age, fuel(LAP.lap_number))
    assert brakes == BrakingModel(.9, dc_cap=True)
    low = braking_split.replay(cal, line, zones, LAP, CONDITIONS, utilisation=.8)
    expected = simulate(path, car, zones, braking_model=BrakingModel(.8, dc_cap=True), step_m=steps, loads=loads)
    pd.testing.assert_frame_equal(low.trace, expected.trace)
    wings = braking_split.replay(cal, line, zones, LAP, CONDITIONS, wing_close_s=.4)
    expected = simulate(path, car, zones, braking_model=brakes, step_m=steps, loads=loads, wing_close_s=.4)
    pd.testing.assert_frame_equal(wings.trace, expected.trace)
    assert wings.lap_time != revised.lap_time
    held = braking_split.replay(cal, line, zones, LAP, CONDITIONS, wing_close_s=.4, budget_mj=revised.deploy_mj)
    assert held.deploy_mj == pytest.approx(revised.deploy_mj, abs=1e-6) and wings.deploy_mj > revised.deploy_mj
    for factor in RACE_FACTORS:
        alone = braking_split.replay(cal, line, zones, LAP, CONDITIONS, factors=frozenset({factor}))
        race = cal.lap(line, zones, LAP.team, LAP.tyre_age, fuel(LAP.lap_number), revision="race",
                       conditions=CONDITIONS, factors=frozenset({factor}))
        pd.testing.assert_frame_equal(alone.trace, race.trace)


def test_section_braking_time_closes_on_the_lap():
    cal, line, zones = race_setup()
    lap = braking_split.replay(cal, line, zones, LAP, CONDITIONS)
    cut = [0., line.length * .3, line.length * .7, line.length]
    gates = pd.DataFrame({"section": ["a", "b", "c"], "start": cut[:-1], "end": cut[1:]})
    table = braking_split.sections(lap, line.length, gates)
    braking = (lap.trace.t_step * (lap.trace.brake == 100)).sum()
    assert 0 < table.brake_s.sum() == pytest.approx(braking, rel=1e-12)
    assert table.time_s.sum() == pytest.approx(lap.lap_time, rel=1e-12)


def test_apex_parts_cut_each_heavy_braking_section_at_the_apexes_inside_it():
    gates = pd.DataFrame({"section": ["Start to T1 braking", "T1–T3", "T4", "T5–T6"],
                          "start": [0., 100., 900., 1200.], "end": [100., 900., 1200., 1900.]})
    corners = pd.DataFrame({"corner": [1, 2, 3, 4, 5, 6], "line_m": [250., 330., 700., 1050., 1500., 1700.]})
    parts = braking_split.apex_parts(gates, corners)
    assert parts.section.tolist() == ["into T1", "into T2", "into T3", "out of T3", "into T4", "out of T4",
                                      "into T5", "into T6", "out of T6"]
    for heavy, cut in parts.groupby("heavy", sort=False):
        gate = gates.set_index("section").loc[heavy]
        assert cut.start.iloc[0] == gate.start and cut.end.iloc[-1] == gate.end
        assert (cut.start.to_numpy()[1:] == cut.end.to_numpy()[:-1]).all()
    assert parts.set_index("section").loc["into T5", "start"] == 1200.


def test_section_table_sets_the_drivers_brake_on_time_beside_the_sims():
    """Each section is averaged over its own timed laps; the drivers' brake-on time only where their brake trace
    covers the section."""
    sections = pd.DataFrame({"driver_number": [1, 1, 2, 2], "lap_number": 5, "variant": "revised",
                             "section": ["a", "b", "a", "b"], "time_s": [10., 20., 11., 21.],
                             "brake_s": [2., 1., 3., 1.], "full_throttle_s": [5., 10., 6., 12.],
                             "deploy_mj": [.1, .2, .3, .4], "regen_mj": [.05, 0., .07, 0.]})
    observed = pd.DataFrame({"driver_number": [1, 1, 2, 2], "lap_number": 5, "section": ["a", "b", "a", "b"],
                             "observed_s": [9., np.nan, 10., 20.], "brake_on_pct": [30., 10., np.nan, 5.],
                             "full_throttle_pct": [40., 50., 60., 30.]})
    table = braking_split.section_table(sections, observed).set_index("section")
    assert table.loc["a", "timed"] == 2 and table.loc["a", "error_s"] == pytest.approx(1.)
    assert table.loc["a", "brake_s"] == pytest.approx(2.5) and table.loc["a", "drivers_brake_s"] == pytest.approx(2.7)
    assert table.loc["b", "timed"] == 1 and table.loc["b", "drivers_brake_s"] == pytest.approx(1.)
    assert table.loc["a", "drivers_full_throttle_s"] == pytest.approx((3.6 + 6.) / 2)


def test_score_checks_the_replays_and_scores_each_split_on_its_own_laps(tmp_path):
    pd.DataFrame({"driver_number": [1, 2], "lap_number": 5, "split": ["driver", "stint"], "lap_time": [80., 81.],
                  "fixed": [79.5, 80.4], "race": [79.9, 81.25]}).to_csv(tmp_path / "lap_predictions.csv", index=False)
    pd.DataFrame({"driver_number": [1, 2], "lap_number": 5, "section": "a", "observed_s": [10., 11.],
                  "brake_on_pct": 20., "full_throttle_pct": 50.}).to_csv(tmp_path / "section_predictions.csv",
                                                                       index=False)
    laps = pd.DataFrame({"driver_number": [1, 1, 2, 2], "lap_number": 5, "variant": ["revised", "race"] * 2,
                         "sim_s": [79.5, 79.9, 80.4, 81.2], "deploy_mj": 6., "harvest_mj": 6., "utilisation": .9})
    sections = pd.DataFrame({"driver_number": [1, 1, 2, 2], "lap_number": 5, "variant": ["revised", "race"] * 2,
                             "section": "a", "time_s": [9.5, 10.5, 11.5, 12.], "brake_s": 1., "full_throttle_s": 5.,
                             "deploy_mj": .1, "regen_mj": .1})
    parts = pd.DataFrame({"driver_number": [1, 1, 2, 2], "lap_number": 5, "variant": ["revised", "race"] * 2,
                          "heavy": "a", "section": "into T1", "time_s": [4., 5., 6., 8.], "brake_s": 1.})
    check, table, cuts = braking_split.score(tmp_path, laps, sections, parts)
    assert check["revised"] == 0. and check["race"] == pytest.approx(.05)
    whole = table[table.section.eq("Whole lap")].set_index(["split", "variant"]).error_s
    assert whole[("driver", "revised")] == pytest.approx(-.5) and whole[("stint", "race")] == pytest.approx(.2)
    a = table[table.section.eq("a")].set_index(["split", "variant"]).error_s
    assert a[("driver", "race")] == pytest.approx(.5) and a[("stint", "revised")] == pytest.approx(.5)
    assert (table.utilisation == .9).all()
    cut = cuts.set_index(["split", "variant"])
    assert cut.loc[("driver", "race"), "time_s"] == 5. and cut.loc[("stint", "race"), "time_s"] == 8.
    assert (cuts.laps == 1).all()
