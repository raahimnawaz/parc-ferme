import numpy as np
import pandas as pd
import pytest

from parc_ferme.models.corner_phases import phase_window, stint_change


def corner(offset=0.):
    # Exact symmetric braking/acceleration about the apex, sampled at 4 Hz across the timing line.
    t = np.arange(-2., 2., .25) + offset
    v = 30. + 8.*abs(t)
    s = 985. + 30.*t + 4.*t*abs(t)
    return pd.DataFrame({"t": t, "v": np.rint(3.6*v)/3.6, "s": s % 1000., "throttle": 0.})


def test_corner_split_recovers_reference_across_clock_offsets_and_track_wrap():
    truth = (np.sqrt(30.**2 + 16.*50.) - 30.) / 8.
    for offset in np.linspace(0, .24, 25):
        row = phase_window(corner(offset), 985., 1000., 50., 50.)
        assert row["status"] == "measured"
        assert abs(row["apex_kph"] - 108.) <= 4.
        assert abs(row["entry_to_apex_s"] - truth) < .15
        assert abs(row["apex_to_exit_s"] - truth) < .15
        assert row["corner_time_s"] == pytest.approx(2*truth, abs=.005)


def test_corner_gaps_reject_timing_and_monotone_speed_keeps_gate_measurement():
    samples = corner()
    samples.loc[samples.t == 0., "s"] = np.nan
    assert phase_window(samples, 985., 1000., 50., 50.)["status"] == "unsupported_telemetry"
    gap = corner().loc[lambda d: abs(d.t) >= .5]
    assert phase_window(gap, 985., 1000., 50., 50.)["status"] == "unsupported_telemetry"
    samples = corner()
    samples["v"] = 25.+samples.t
    row = phase_window(samples, 985., 1000., 50., 50.)
    assert row["status"] == "no_unique_interior_minimum" and row["corner_time_s"] > 0
    assert "apex_kph" not in row
    samples["throttle"] = 100.
    assert phase_window(samples, 985., 1000., 50., 50.)["status"] == "flat_out"


def test_stint_comparison_counts_support_in_fixed_groups():
    rows = pd.DataFrame({"lap_number": np.arange(9), "corner": 1, "corner_time_s": np.arange(9, dtype=float),
                         "apex_kph": np.arange(9, dtype=float), "entry_to_apex_s": 2., "apex_to_exit_s": 1.})
    rows.loc[0, ["apex_kph", "entry_to_apex_s", "apex_to_exit_s"]] = np.nan
    out = stint_change(rows).iloc[0]
    assert out.early_split == 2 and out.late_split == 3
    assert out.change_corner_time_s == 6 and np.isnan(out.change_apex_kph)
    short = stint_change(rows.head(2)).iloc[0]
    assert short.laps_per_group == 0 and np.isnan(short.change_corner_time_s)


def test_field_passages_keep_drivers_on_the_same_lap_separate():
    from types import SimpleNamespace

    from parc_ferme.models.corner_phases import passages

    ref = SimpleNamespace(length=1000.)
    # Place two neighbouring markers 100 m away so the target corner retains the tested 50 m gates.
    markers = pd.Series({1: 985., 2: 85., 3: 885.})
    selected = pd.DataFrame({"driver": ["A", "B", "C"], "driver_number": [1, 2, 3], "lap_number": 7,
                             "stint_number": 1, "compound": "HARD", "tyre_age": 6})
    trace = corner()
    samples = pd.concat([trace.assign(driver_number=i, lap_number=7, v=trace.v+i) for i in [1, 2]])
    traffic = pd.DataFrame({"driver_number": [1, 2], "lap_number": 7, "corner": 1, "corner_gap": [1., 5.]})
    out = passages(selected, ref, markers, samples, traffic)
    apex = out.loc[out.corner.eq(1)].set_index("driver")
    assert apex.at["B", "apex_kph"] - apex.at["A", "apex_kph"] == pytest.approx(3.6)
    assert apex.at["B", "corner_gap"] == 5.
    assert apex.at["C", "status"] == "missing_lap_telemetry"
