import json

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import s9_power_audit, s9_step2
from parc_ferme.bench.s9_rule import OPTIMAL_RACE, QUALI_ALL, QUALI_MODEL, field_costs, layout, observed_fits
from parc_ferme.bench.s9_sessions import RACE_KEYS, VARIANTS


def windows(spec, session):
    """Window rows from (driver, team, lap, split or unseen flag, windows)."""
    rows = []
    for driver, team, lap, tag, count in spec:
        for k in range(count):
            rows.append(dict(driver=driver, team=team, lap=lap, zone=k % 2 + 1, phase="full throttle",
                             entry_m=50.*k, **{"split" if session == "race" else "unseen": tag}))
    return pd.DataFrame(rows)


@pytest.fixture
def field():
    rng = np.random.default_rng(7)
    race = windows([("AAA", "A", 1, "train", 3), ("AAA", "A", 2, "train", 3), ("AAA", "A", 3, "stint", 3),
                    ("AAB", "A", 1, "driver", 3), ("BBB", "B", 1, "train", 2), ("BBB", "B", 2, "train", 2),
                    ("BBB", "B", 3, "train", 2)], "race")
    quali = windows([("AAA", "A", 1, False, 3), ("AAB", "A", 1, True, 3), ("BBB", "B", 1, False, 2),
                     ("BBB", "B", 2, False, 2)], "qualifying")
    race["exit_kph"], quali["exit_kph"] = rng.integers(290, 320, len(race)), rng.integers(290, 320, len(quali))
    predictions = (rng.normal(305., 8., (len(race), len(RACE_KEYS))), rng.normal(0., .1, (len(race), len(RACE_KEYS))),
                   rng.normal(305., 8., (len(quali), len(QUALI_ALL))), rng.normal(0., .1, (len(quali), len(QUALI_ALL))))
    return dict(race_rows=race, quali_rows=quali, predictions=predictions)


def test_laps_used_counts_the_designs_race_laps_and_seen_qualifying_laps(field):
    where = layout(field["race_rows"], field["quali_rows"])
    assert s9_step2.laps_used(where) == 5 + 3   # training race laps, then seen drivers' qualifying laps
    assert s9_step2.laps_used(where, "secondary") == 6 + 3


def test_residuals_rebuild_each_variants_cost_and_the_zone_shares_sum_to_the_gap(field):
    where, costs, fits = s9_step2.real_field(field)
    for v in range(len(VARIANTS)):
        res = s9_step2.residuals(fits, costs, where, field, v)
        assert len(res) == 2*3 + 3*2 + 3 + 2*2   # every training race and seen qualifying window, once
        assert np.isclose(s9_step2.contributions(res).sum(), fits["cost"][v])
    cost = fits["cost"]
    best_optimal = int(np.flatnonzero(OPTIMAL_RACE)[cost[OPTIMAL_RACE].argmin()])
    best_not = int(np.flatnonzero(~OPTIMAL_RACE)[cost[~OPTIMAL_RACE].argmin()])
    zones = s9_step2.zone_table(*(s9_step2.residuals(fits, costs, where, field, v) for v in (best_optimal, best_not)))
    assert np.isclose(zones.gap_kph.sum(), cost[best_optimal] - cost[best_not])


def test_real_field_fits_the_observed_speeds_with_the_owners_qualifying_model(field):
    where, costs, fits = s9_step2.real_field(field)
    y_r, y_q = field["race_rows"].exit_kph.to_numpy(float), field["quali_rows"].exit_kph.to_numpy(float)
    same = observed_fits(field_costs(y_r, y_q, where, field["predictions"]))[s9_step2.DESIGN, QUALI_MODEL]
    assert np.array_equal(fits["cost"], same["cost"])
    assert s9_step2.error_per_lap(fits, 8) == pytest.approx(fits["cost"].min()/8)


def test_power_audit_reproduces_fit_and_never_filters_evaluation(field):
    _, _, baseline = s9_step2.real_field(field)
    where, costs, fits = s9_power_audit.fit_subset(field)
    for key in ("cost", "heldout"):
        np.testing.assert_array_equal(fits[key], baseline[key])
    restricted = s9_power_audit.fit_subset(field, omit=(2,), zero=True)
    row = s9_power_audit.profile("fixed", *restricted, 0)
    assert row["scored"] == row["final_windows"] == 3
    assert row["floor"] == row["ceiling"] == row["median_kw"] == 0
    field["race_rows"].loc[field["race_rows"].split != "train", "exit_kph"] += 100.
    _, _, changed = s9_power_audit.fit_subset(field)
    np.testing.assert_array_equal(changed["cost"], fits["cost"])
    assert (changed["final_mae"] > fits["final_mae"]).all()
    assert (changed["heldout"] > fits["heldout"]).all()


def test_power_audit_bound_ties_and_separate_sessions(field):
    field["predictions"][1][:] = 0.
    field["predictions"][3][:] = 0.
    for options, laps in ((dict(qualifying=False), 5), (dict(race=False), 3)):
        result = s9_power_audit.fit_subset(field, **options)
        row = s9_power_audit.profile("ties", *result, 0)
        assert row["laps"] == laps
        assert row["floor"] == row["teams"] and row["strict_floor"] == 0


def test_power_audit_scales_only_positive_motor_on_selected_windows(field, monkeypatch):
    trace = pd.DataFrame({"electric_kw": [-70., 0., 160.]})
    field.update(traces={RACE_KEYS[0]: trace, QUALI_ALL[0]: trace}, setup=None)

    def fake_predict(rows, setup, traces, keys):
        np.testing.assert_array_equal(traces[keys[0]].electric_kw, [-70., 0., 80.])
        assert (rows.zone == 2).all()
        return np.zeros((len(rows), 1)), np.zeros((len(rows), 1))

    monkeypatch.setattr(s9_power_audit, "predict", fake_predict)
    adjusted = s9_power_audit.motor_test(field, (2,), .5)
    np.testing.assert_array_equal(trace.electric_kw, [-70., 0., 160.])
    for j, x in enumerate(adjusted):
        original = field["predictions"][j]
        mask = field["race_rows" if j < 2 else "quali_rows"].zone == 2
        np.testing.assert_array_equal(x[~mask], original[~mask])
        np.testing.assert_array_equal(x[:, 1:], original[:, 1:])
        assert not x[mask, 0].any()


def test_match_noise_finds_the_scale_on_a_known_curve():
    assert s9_step2.match_noise(.5 + 1.2*5.3, lambda s: .5 + 1.2*s) == pytest.approx(5.3, abs=.02)
    assert s9_step2.match_noise(.5 + 1.2*1.4, lambda s: .5 + 1.2*s) == pytest.approx(1.4, abs=.01)
    with pytest.raises(RuntimeError):
        s9_step2.match_noise(5., lambda s: 1.)


def test_stages_refuse_to_run_out_of_order(tmp_path):
    assert s9_step2.stage_inputs("check", tmp_path) == {}
    for stage in ("recalibrate", "verdict"):
        with pytest.raises(SystemExit):
            s9_step2.stage_inputs(stage, tmp_path)
    (tmp_path/"step2_check.json").write_text(json.dumps(dict(error_per_lap_kph=2., recalibrate=False)))
    assert s9_step2.stage_inputs("verdict", tmp_path)["error_per_lap_kph"] == 2.
    with pytest.raises(SystemExit):
        s9_step2.stage_inputs("recalibrate", tmp_path)
    (tmp_path/"step2_check.json").write_text(json.dumps(dict(error_per_lap_kph=5., recalibrate=True)))
    with pytest.raises(SystemExit):
        s9_step2.stage_inputs("verdict", tmp_path)
    assert s9_step2.stage_inputs("recalibrate", tmp_path)["recalibrate"]
    (tmp_path/"step2_bands.json").write_text("{}")
    assert s9_step2.stage_inputs("verdict", tmp_path)["recalibrate"]
