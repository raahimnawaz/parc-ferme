import numpy as np
import pandas as pd

from parc_ferme.bench.barcelona_fp2 import gate_crossings, pedal_intervals
from parc_ferme.bench.fp2_stint_scores import METRICS, paired_laps, score_group


def test_pedal_replay_leaves_transition_and_unsupported_intervals_free():
    t = np.array([0., .2, .4, .6, 1.6, 1.8, 2.])
    d = np.array([0., 10., 20., 30., 40., 50., 60.])
    pedal = np.array([0, 0, 100, 100, 100, 0, 0])
    replay = pedal_intervals(d, t, t, pedal, d, 55.)
    np.testing.assert_equal(replay, [0., np.nan, 100., np.nan, np.nan, np.nan])
    # An unsupported brake sample also leaves the inferred wheel force unconstrained.
    pedal[2] = 104
    assert np.isnan(pedal_intervals(d, t, t, pedal, d, 60.)[2])


def test_gate_crossing_rejects_clock_gaps_and_implausible_position_jumps():
    t = np.array([0., .2, .4, .6, 1.6, 1.8, 2.])
    d = np.array([0., 15., 0., 80., 0., 6., 15.])
    np.testing.assert_allclose(gate_crossings(t, d, 10.), [2/15, 1.8+.2*4/9])

def test_stint_scores_pair_draws_and_keep_ambiguous_headways_out_of_traffic_groups():
    rows = []
    for seed in (0, 1):
        for lap in (1, 2, 3, 4):
            gap = {1: 1.5, 2: 3., 3: 1.+seed, 4: 3.}[lap]
            row = dict(seed=seed, driver_number=6, lap_number=lap, primary=False, input_kph=310.,
                       feed_status="solved", gap_0_s=gap, gap_1_s=5., gap_2_s=6.)
            for k in METRICS:
                row[k], row["qss_feed_"+k], row["feed_"+k] = 20., 18., 21.
            rows.append(row)
    rows[-1]["feed_status"] = "infeasible"
    paired = paired_laps(pd.DataFrame(rows), (0, 1))
    assert paired.groupby("lap_number").traffic.first().to_dict() == {
        1: "nearby", 2: "no nearby observed", 3: "uncertain"}
    score = score_group(paired)
    assert score["laps"] == 3 and score["passes"] and score["draws_passing"] == 2
    # A single worse speed MAE vetoes a faster clock, even with offsetting signed speed errors.
    paired.loc[paired.seed == 0, "feed_apex_kph"] = 16.
    score = score_group(paired)
    assert score["time_closer"] and not score["passes"] and score["draws_passing"] == 1
