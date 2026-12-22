from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.t1_deployment import balanced_lap, checks, duty_map, summarise
from parc_ferme.sim.barcelona import load_setup


def test_transferred_duty_respects_positive_power_and_zone_limits():
    line = SimpleNamespace(s=np.arange(4.), ds=1., length=4., lap_distance=lambda s: (s+1.) % 4.)
    trace = pd.DataFrame(dict(entry_kph=100., exit_kph=105., zone_limit_kw=[350., 250., 350., 350.],
                              electric_kw=[175., 350., -100., 0.], line_m=np.arange(4.)))
    np.testing.assert_allclose(duty_map(trace, line, 350.), [250/350, 0., 0., .5])
    with pytest.raises(ValueError, match="mesh"):
        duty_map(trace.iloc[::-1], line, 350.)


def test_charge_neutral_replay():
    cal, line, zones = load_setup(Path(__file__).parent/"fixtures/barcelona-race.npz")
    weather = dict(air_temperature=26., pressure=1000., humidity=50., **{f"gap_t{i}": 5. for i in range(1, 15)})
    path, car, brakes, steps, loads = cal.setup(line, "McLaren", 8., 35., revision="race", conditions=weather)
    lap, scale = balanced_lap(path, car, zones, brakes, steps, loads, np.ones_like(line.s))
    assert 0. < scale < 1.
    assert 0. < lap.deploy_mj <= car.rules["power_unit"]["harvest_per_lap_mj"]
    assert lap.deploy_mj == pytest.approx(lap.harvest_mj, abs=1.e-5)
    with pytest.raises(ValueError, match="fractions"):
        balanced_lap(path, car, zones, brakes, steps, loads, np.full_like(line.s, 1.1))


def test_section_deterioration_blocks_a_faster_lap():
    summary = pd.DataFrame(dict(split="driver", mode=["map", "speed"], line_kph=[300., 280.],
                                actual_line=301., section_sum_s=[1.5, 1.666]))
    parts = pd.DataFrame(dict(split="driver", section="T1–T3", draw=[0, 0, 1, 1],
                              mode=["map", "speed"]*2, bias_s=[-.4, .1, -.35, .12]))
    table, verdict = checks(summary, parts)
    assert verdict == {"closer_at_line": True, "below_reference": True, "within_ranges": False}
    assert table.allowed_s.iloc[0] == pytest.approx(.02)


def test_unpaired_holdout_rejected():
    lap = pd.DataFrame(dict(driver_number=[1], lap_number=[20], draw="backtest", mode="map", split="stint"))
    with pytest.raises(ValueError, match="unpaired"):
        summarise(lap, lap.assign(section="T1–T3"))
