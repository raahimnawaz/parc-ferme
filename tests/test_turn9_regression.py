import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import turn9_regression as t9
from parc_ferme.sim.barcelona import load_setup
from parc_ferme.sim.barcelona_sections import segment_sums

SETUP = Path(__file__).parent/"fixtures/barcelona-race.npz"


def test_frozen_driver_panel():
    real, control = t9.archive()
    scores = t9.compare(real, control, control.iloc[::-1])
    groups = scores.groupby("group").first()
    assert groups.laps.to_dict() == {"all": 55, "traffic": 20, "clear": 35, "brake": 38, "lift": 17}
    assert groups.loc["all", "drivers"] == 17
    assert (scores[["low", "high", "change", "improved"]] == 0).all().all()
    np.testing.assert_allclose(scores[scores.group == "all"].control,
                               [5.05530, 5.07989, 103.82298, 900.18651], rtol=0., atol=1.e-5)
    np.testing.assert_allclose(scores[scores.metric == "bin77_kph"].control,
                               [5.07989, 6.33812, 4.36090, 5.47461, 4.19756], rtol=0., atol=1.e-5)


def test_incomplete_forecasts_fail():
    real, control = t9.archive()
    for row in (control.iloc[1:], pd.concat([control, control.iloc[:1]]), control.assign(kph_077=np.nan)):
        with pytest.raises(ValueError):
            t9.errors(real, row)


def test_regression_check_rejects_lift_loss(tmp_path, monkeypatch):
    real, trial = t9.archive()
    lift = real.phase == "lift"
    trial.loc[lift, "kph_077"] = real.loc[lift, "kph_077"]+30.
    trial.to_csv(tmp_path/"trial.csv")
    args = ["t9", "--predictions", str(tmp_path/"trial.csv"), "--check", "--out", str(tmp_path)]
    monkeypatch.setattr(sys, "argv", args)
    with pytest.raises(SystemExit, match="deterioration"):
        t9.main()
    bins = pd.read_csv(tmp_path/"bins.csv")
    assert len(bins) == 100 and bins.loc[bins.mae_kph.idxmax(), "bin"] == 77


def test_partial_trace_rejected(tmp_path):
    frame = pd.DataFrame(dict(ref_m=[0., 3000.], distance=[0., 2900.], speed_ms=[60., 60.], dt_s=[48., 0.]))
    frame.to_parquet(tmp_path/"1-19-trial.parquet")
    with pytest.raises(ValueError, match="invalid lap"):
        t9.from_traces(tmp_path, "trial", [(1, 19)])


@pytest.mark.parametrize("team,kg,age,gap,expected", [
    ("McLaren", 35., 8., 5., (199.81993, 4.318547, 81.656916)),
    ("Ferrari", 60., 4., .7, (197.77976, 4.355091, 82.173407)),
])
def test_current_race_simulator_t9(team, kg, age, gap, expected):
    """Exercise today's QSS code separately from the frozen Friday driver predictions."""
    cal, line, zones = load_setup(SETUP)
    weather = dict(air_temperature=26., pressure=1000., humidity=50., **{f"gap_t{i}": gap for i in range(1, 15)})
    lap = cal.lap(line, zones, team, age, kg, revision="race", conditions=weather)
    start, end = cal.path.section_ends_m[5:7]
    tr = lap.trace
    speed = np.interp(start+.765*(end-start), tr.distance, tr.v_kph, period=line.length)
    corner = segment_sums(tr, line.length, tr.t_step, [start], [end])[0]
    assert speed == pytest.approx(expected[0], abs=.01)
    np.testing.assert_allclose([corner, lap.lap_time], expected[1:], atol=.001, rtol=0.)
    assert abs(lap.deploy_mj-lap.harvest_mj) < 1.e-5
