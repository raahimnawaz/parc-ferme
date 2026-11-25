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
