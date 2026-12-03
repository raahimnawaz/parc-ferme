import os
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import stint_field as field


def test_position_history_uses_only_the_rank_known_at_the_stop():
    t0 = pd.Timestamp("2026-06-14T13:00Z")
    times = t0 + pd.to_timedelta([0, 10, 20, 31], unit="s")
    updates = pd.DataFrame({"driver_number": 44, "date": times, "position": [2, 1, 1, 2]})
    panel = pd.DataFrame({"driver_number": 44, "driver": "HAM", "date_start": times[:3],
                          "gap_ahead": [.4, 3.5, .8]})
    cutoff = t0 + pd.Timedelta(seconds=30)
    rank, history, source = field.expected_traffic(panel, updates, "HAM", 44, cutoff)
    assert rank == 1 and source == "driver in rank group"
    assert history.gap_ahead.tolist() == [3.5, .8]
    assert pd.isna(field.position_at(updates, 44, [t0 - pd.Timedelta(seconds=1)])[0])
    updates.loc[3, "position"] = 10
    pd.testing.assert_frame_equal(field.expected_traffic(panel, updates, "HAM", 44, cutoff)[1], history)


def test_unknown_driver_rank_and_first_lead_use_pre_stop_fallbacks():
    t0 = pd.Timestamp("2026-06-14T13:00Z")
    cut = t0 + pd.Timedelta(seconds=20)
    updates = pd.DataFrame({"driver_number": [44, 63, 44], "date": [t0, t0, cut], "position": [2, 1, 1]})
    panel = pd.DataFrame({"driver": ["HAM", "RUS"], "driver_number": [44, 63], "date_start": [t0, t0]})
    rank, history, source = field.expected_traffic(panel, updates, "HAM", 44, cut)
    assert (rank, source, list(history.driver)) == (1, "field in rank group", ["RUS"])
    rank, history, source = field.expected_traffic(panel, updates, "HAM", 44, t0 - pd.Timedelta(seconds=1))
    assert np.isnan(rank) and source == "driver across ranks" and list(history.driver) == ["HAM"]


def test_physical_traffic_can_reach_a_leader_and_in_lap_rank_changes_are_not_clean_leads(monkeypatch):
    t0 = pd.Timestamp("2026-06-14T13:00Z")
    updates = pd.DataFrame({"driver_number": 44, "date": t0 + pd.to_timedelta([0, 11, 12], unit="s"),
                            "position": [1, 2, 1]})
    laps = pd.DataFrame({"driver_number": 44, "lap_number": [7, 8], "date_start": [t0, t0+pd.Timedelta(seconds=10)],
                         "lap_time": [9, 9]})
    gaps = pd.DataFrame({"driver_number": 44, "lap_number": [7, 8], "corner": 1, "corner_gap": [.7, 4.]})
    monkeypatch.setattr(field.track_traffic, "corner_gaps", lambda *args: gaps)
    got = field.observed_traffic(SimpleNamespace(position=updates, location=None), laps, None, {1: .44})
    assert got.led_whole_lap.tolist() == [True, False]
    assert got.observed_gap_s.tolist() == [.7, 4.]


def test_short_stint_is_scored_over_its_observed_span(tmp_path):
    pred = pd.DataFrame({"driver": "LEC", "stint_number": 3, "lap_number": np.arange(40, 60),
                         "actual_s": np.r_[np.nan, [80.]*5, [np.nan]*14]})
    for model in field.MODELS:
        pred[model] = 80. + .1*(pred.lap_number - 40)
    stops, scored = field.write_scores([{"driver": "LEC", "stint_number": 3, "status": "scored"}], [pred],
                                       tmp_path / "field")
    assert len(scored) == 5 and stops.iloc[0].s6_change_error_s == pytest.approx(.4)
    assert not stops.iloc[0].reached_lap20 and "s6_20lap_error_s" not in stops


def test_field_test_records_unavailable_stops_and_excludes_reference_driver(tmp_path):
    t0 = pd.Timestamp("2026-06-14T13:00Z")
    update = pd.DataFrame({"date": [t0]*3, "driver_number": [1, 16, 44], "position": [3, 2, 1]})
    pits = update.assign(lap_number=20, date=t0 + pd.Timedelta(seconds=100))
    sets = pits[["driver_number"]].assign(lap_start=21, stint_number=2)
    sets = pd.concat([sets, pd.DataFrame({"driver_number": [16], "lap_start": [45], "stint_number": [3]})])
    # Include an extra visit before the tyre change and two conflicting timestamps at the later transition.
    extra = pits[pits.driver_number == 16].assign(lap_number=[12])
    conflict = pd.concat([extra, extra]).assign(lap_number=44, date=[t0, t0 + pd.Timedelta(seconds=1)])
    pits = pd.concat([pits, extra, conflict])
    session = SimpleNamespace(acronyms={1: "NOR", 16: "LEC", 44: "HAM"}, position=update, pit=pits, stints=sets)

    def evaluate(session, driver, number):
        if driver == "NOR":
            raise ValueError("insufficient pre-stop laps")
        assert (driver, number) == ("LEC", 2)
        pred = pd.DataFrame({"driver": driver, "stint_number": number, "lap_number": np.arange(21, 41),
                             "actual_s": 80 + .1*np.arange(20)})
        for model in field.MODELS:
            pred[model] = pred.actual_s + .01
        return pred, {}

    stops, scored = field.field_test(session, "HAM", tmp_path, evaluate=evaluate)
    assert set(stops.driver) == {"LEC", "NOR"} and len(scored) == 20
    rejected = stops.loc[(stops.driver == "LEC") & (stops.stint_number == 3)].iloc[0]
    assert rejected.status == "unavailable" and pd.isna(rejected.cutoff)
    assert stops.set_index("driver").loc["NOR", "reason"] == "insufficient pre-stop laps"
    summary = pd.read_csv(tmp_path / "s6_field_without_HAM_summary.csv")
    assert (summary.full_horizon_stints == 1).all() and (summary.full_stints_closer_on_change_than_pace == 0).all()


def test_interval_issued_at_the_stop_is_scored_only_on_full_horizon_stints(tmp_path):
    preds = []
    for driver, number, actual in (("NOR", 2, np.r_[np.nan, 80 + .2*np.arange(1, 20)]),
                                   ("LEC", 3, np.r_[np.nan, 80 + .2*np.arange(1, 20)]),
                                   ("PIA", 2, np.r_[np.nan, [80.]*5, [np.nan]*14])):
        pred = pd.DataFrame({"driver": driver, "stint_number": number, "lap_number": np.arange(21, 41),
                             "actual_s": actual})
        for model in field.MODELS:
            pred[model] = 80 + .1*np.arange(20)
        preds.append(pred)
    stops = [{"driver": "NOR", "stint_number": 2, "status": "scored", "s6_radius95_s": 1.5},
             {"driver": "LEC", "stint_number": 3, "status": "scored", "s6_radius95_s": 2.0},
             {"driver": "PIA", "stint_number": 2, "status": "scored", "s6_radius95_s": 2.0}]
    stints, _ = field.write_scores(stops, preds, tmp_path / "field")
    got = stints.set_index("driver")
    # Forecast 0.1 s/lap and observed 0.2 s/lap, each over 19 lap intervals.
    assert got.loc["NOR", "s6_20lap_change_s"] == pytest.approx(1.9)
    assert got.loc["NOR", "actual_20lap_change_s"] == pytest.approx(3.8)
    assert got.loc["NOR", ["s6_20lap_low_s", "s6_20lap_high_s"]].tolist() == pytest.approx([.4, 3.4])
    assert got.loc["LEC", ["s6_20lap_low_s", "s6_20lap_high_s"]].tolist() == pytest.approx([-.1, 3.9])
    assert got.loc["NOR", "s6_interval_covers"] is False and got.loc["LEC", "s6_interval_covers"] is True
    assert pd.isna(got.loc["PIA", "s6_interval_covers"]) and pd.isna(got.loc["PIA", "actual_20lap_change_s"])


def stop_at_lap_20(session, driver, number):
    """Module level, so a worker process can import it."""
    if driver == "NOR":
        raise ValueError("insufficient pre-stop laps")
    pred = pd.DataFrame({"driver": driver, "stint_number": number, "lap_number": np.arange(21, 41),
                         "actual_s": 80 + .1*np.arange(20)})
    for model in field.MODELS:
        pred[model] = pred.actual_s + .01*number
    return pred, {"training_laps": 100 + number, "pid": os.getpid()}


def test_worker_processes_return_the_same_stops_in_the_same_order(tmp_path):
    t0 = pd.Timestamp("2026-06-14T13:00Z")
    numbers = [1, 16, 44, 63]
    update = pd.DataFrame({"date": [t0]*4, "driver_number": numbers, "position": [3, 2, 1, 4]})
    pits = update.assign(lap_number=20, date=t0 + pd.to_timedelta([100, 101, 102, 103], unit="s"))
    sets = pits[["driver_number"]].assign(lap_start=21, stint_number=2)
    session = SimpleNamespace(acronyms={1: "NOR", 16: "LEC", 44: "HAM", 63: "RUS"}, position=update, pit=pits,
                              stints=sets)
    serial, serial_laps = field.field_test(session, None, tmp_path / "serial", evaluate=stop_at_lap_20)
    parallel, parallel_laps = field.field_test(session, None, tmp_path / "parallel", evaluate=stop_at_lap_20,
                                               workers=2)
    assert (serial.pid.dropna() == os.getpid()).all() and not (parallel.pid.dropna() == os.getpid()).any()
    assert serial.driver.tolist() == ["NOR", "LEC", "HAM", "RUS"]
    assert serial.set_index("driver").loc["NOR", "reason"] == "insufficient pre-stop laps"
    pd.testing.assert_frame_equal(serial.drop(columns="pid"), parallel.drop(columns="pid"))
    pd.testing.assert_frame_equal(serial_laps, parallel_laps)


def test_backtest_interval_is_the_full_solver_radius_at_the_observed_stops():
    bench = {"races_per_split": 100, "checks": {
        "clustered": {"two_slope": {"pace_change_s": {"radius95": 9., "covered": 1},
                                    "simulated_change_s": {"radius95": 1.8, "covered": 98}},
                      "linear": {"pace_change_s": {"radius95": 7., "covered": 2}}},
        "staggered": {"two_slope": {"pace_change_s": {"radius95": 6., "covered": 3},
                                    "simulated_change_s": {"radius95": 5., "covered": 4}}}}}
    assert field.interval_stats(bench) == {"s6_radius95_s": 1.8, "s6_bench_covered": 98, "bench_races": 100}


def test_too_few_bench_races_are_refused_before_any_stop_is_prepared(capsys):
    from parc_ferme import cli

    # The session is not ingested in CI. Refusing first means the command never reaches it.
    assert cli.main(["tyre-backtest", "11307", "--bench-races", "5"]) == 1
    assert "at least 20" in capsys.readouterr().err


def test_a_calibration_that_fails_leaves_the_stop_scored_without_an_interval(monkeypatch):
    monkeypatch.setattr(field.stint, "prepare", lambda *args: (None,)*5)
    monkeypatch.setattr(field.stint, "prepare_panel", lambda *args: (None,)*7)
    monkeypatch.setattr(field, "compare", lambda *args: ("forecast", {"training_laps": 9}))

    def fails(*args, **kwargs):
        raise ValueError("stint wear fit did not converge: ABNORMAL")
    monkeypatch.setattr(field, "audit", fails)
    pred, stats = field.fit_stop(None, "VER", 2, bench_races=100)
    assert pred == "forecast"
    assert stats == {"training_laps": 9, "interval_unavailable": "stint wear fit did not converge: ABNORMAL"}
