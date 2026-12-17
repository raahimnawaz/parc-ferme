from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import pace as pace_bench
from parc_ferme.bench.phase_stints import interval_scores
from parc_ferme.bench.tyres import generate
from parc_ferme.core.track import FEED_UNITS_PER_M
from parc_ferme.models.track_traffic import corner_gaps
from parc_ferme.sim.stint import HORIZON, Response, change_scores, forecast, pace_change, prepare, traffic_check
from parc_ferme.sim.stint_comparison import compare, pace_prediction, pooled_change


def test_gap_uses_previous_physical_passage_for_leader():
    # A lapped car crosses 0.6 s ahead of the race leader; a gap in its trace at the next corner is unsupported.
    t0 = pd.Timestamp("2026-06-14T14:00Z")
    s = np.arange(1000.)
    xy = np.column_stack((s, 1+s*0))
    reference = SimpleNamespace(x=xy[:, 0], y=xy[:, 1], s=s, length=1000., lap_distance=lambda v: v)
    samples = []
    for car, delay in ((99, 0.), (44, .6)):
        for t in np.arange(0., 10., .25):
            if car == 99 and 5. < t < 8.:
                continue
            samples.append((car, t0+pd.Timedelta(seconds=t+delay), 40*t*FEED_UNITS_PER_M, FEED_UNITS_PER_M))
    loc = pd.DataFrame(samples, columns=["driver_number", "date", "x", "y"])
    laps = pd.DataFrame({"driver_number": [44], "date_start": [t0], "lap_time": [12.], "lap_number": [42]})
    gaps = corner_gaps(loc, laps, reference, {1: .102, 2: .26})
    assert gaps.corner.tolist() == [1]
    assert gaps.corner_gap.iloc[0] == pytest.approx(.6)


def test_forecast_uses_training_only_and_charges_traffic_once():
    t = pace_bench.race(seed=10)
    t["pit_in"] = False
    w = pd.Series([.16, .24, .36, .48, .57], index=range(5))
    rng = np.random.default_rng(241)
    for corner in w.index:
        t[f"gap_c{corner}"] = t.gap_ahead + rng.uniform(0, 2, len(t))
    start = t[(t.driver == "AAA") & (t.stint_number == 3)].iloc[0]
    future = pd.DataFrame({"driver": start.driver, "compound": start.compound, "stint_number": 3,
                           "lap_number": start.lap_number + np.arange(HORIZON), "tyre_age": np.arange(HORIZON)})
    r = Response(-35., -12., .028, .98, 803.)
    obs, dirty, rates, _, traffic, _ = generate(t[t.lap_number < start.lap_number], future, r, w, 118)
    predicted, wear, total = forecast(obs, future, r, dirty)
    assert abs(wear.wear_rates()["HARD"] - rates["HARD"]) < .002
    np.testing.assert_allclose(total, traffic, atol=.21)
    altered = future.assign(gap_ahead=0., s1=300., s2=200., s3=400., grip=-.4)
    np.testing.assert_array_equal(forecast(obs, altered, r, dirty)[0], predicted)
    assert (start.driver, 3) not in wear.stints
    assert wear.sd[-1] > 0


def test_prepare_freezes_stints_laps_and_traffic_at_stop():
    t0 = pd.Timestamp("2026-06-14T13:00Z")
    data = pace_bench.race(seed=30)
    data["date_start"] = t0 + pd.to_timedelta(90*data.lap_number, unit="s")
    data["lap_duration"] = data[["s1", "s2", "s3"]].sum(axis=1)
    data["is_pit_out_lap"] = data.tyre_age.eq(1) & data.lap_number.gt(1)
    data = data.rename(columns={f"s{i}": f"duration_sector_{i}" for i in range(1, 4)})
    data[["st_speed", "i1_speed", "i2_speed"]] = 0.
    starts = data.groupby(["driver_number", "stint_number", "compound"]).lap_number.agg(["min", "max"]).reset_index()
    stints = starts.rename(columns={"min": "lap_start", "max": "lap_end"}).assign(tyre_age_at_start=0)
    pit = data[data.is_pit_out_lap][["driver_number", "lap_number", "date_start"]].copy()
    pit = pit.rename(columns={"date_start": "date"})
    pit["lap_number"] -= 1
    iv = data.rename(columns={"date_start": "date", "gap_ahead": "interval"})
    session = SimpleNamespace(laps=data, pit=pit, stints=stints, intervals=iv,
                              race_control=pd.DataFrame({"date": pd.Series([], dtype="datetime64[ns, UTC]")}),
                              acronyms=dict(zip(data.driver_number, data.driver, strict=True)),
                              teams=dict(zip(data.driver_number, data.team, strict=True)))
    train, future, actual, cutoff, starts = prepare(session, "AAA", 3)
    session.intervals.loc[session.intervals.date > cutoff, "interval"] = 0.
    session.laps.loc[session.laps.date_start >= cutoff, "duration_sector_1"] += 2.
    again, future_again, actual_again, _, starts_again = prepare(session, "AAA", 3)
    assert len(actual) > 0 and (actual_again.s1 > actual.s1).all()
    pd.testing.assert_frame_equal(train, again)
    pd.testing.assert_frame_equal(future, future_again)
    pd.testing.assert_frame_equal(starts, starts_again)
    assert (train.date_start + pd.to_timedelta(train.lap_time, unit="s") <= cutoff).all()

    # An earlier visit on the same tyres cannot become the timestamp for stint 3 or expose its compound.
    number = train.loc[train.driver == "AAA", "driver_number"].iloc[0]
    first_lap = int(future.lap_number.iloc[0])
    visit = pit[(pit.driver_number == number) & (pit.lap_number == first_lap-1)].copy()
    visit["lap_number"] -= 3
    visit["date"] -= pd.Timedelta(seconds=270)
    session.pit = pd.concat([pit, visit], ignore_index=True)
    history, f, _, origin, _ = prepare(session, "AAA", 3)
    pd.testing.assert_frame_equal(future, f)
    assert origin == cutoff and history.loc[history.driver == "AAA", "stint_number"].max() < 3
    assert not history.loc[history.driver == "AAA", "lap_number"].between(first_lap-4, first_lap-1).any()

    # An unlogged tyre transition cannot borrow the timestamp of that unrelated visit.
    session.pit = session.pit[~((session.pit.driver_number == number) & (session.pit.date == cutoff))]
    with pytest.raises(ValueError, match="no unique pit visit"):
        prepare(session, "AAA", 3)


def test_forecast_change_is_frozen_and_short_observations_only_measure_their_own_span():
    offset = np.arange(HORIZON)
    pred = pd.DataFrame({"lap_number": 30 + offset, "model": 80 + .01*offset**2, "actual_s": 80 + .2*offset})
    full, _, _ = change_scores(pred, ["model"])
    pred.loc[~pred.index.isin([1, 2, 3]), "actual_s"] = np.nan
    short, observed, span = change_scores(pred, ["model"])
    assert short["model"] == full["model"] == pytest.approx(3.61)
    assert short["actual_s"] is None and span == 2
    assert observed == pytest.approx({"actual_s": .4, "model": .08})
    pred.loc[3, "actual_s"] = np.nan
    assert change_scores(pred, ["model"])[1] == {"actual_s": None, "model": None}


def test_held_traffic_comparison_requires_a_clear_reference():
    sample = pd.DataFrame({"lap_number": [1, 2, 3], "observed_gap_s": [.4, 1.2, np.nan], "actual_s": [80, 82, 83]})
    assert traffic_check(sample) == {"under_1s": 1, "1_to_2s": 1, "clear": 0, "missing": 1, "cost_s": [None, None]}


def test_full_solver_runs_at_each_forecast_age_without_observed_times(monkeypatch):
    from parc_ferme.core.car import Car
    from parc_ferme.sim import stint

    history = pd.DataFrame({"driver": ["AAA"]*3, "tyre_age": [2, 4, 6], "air_under": [.1]*3, "air_near": [.2]*3})
    future = pd.DataFrame({"driver": "AAA", "tyre_age": np.arange(HORIZON), "lap_number": np.arange(42, 62)})
    wear = SimpleNamespace(predict=lambda laps, **kwargs: -.003*laps.tyre_age.to_numpy())
    model = SimpleNamespace(line=None, zones=None)
    cars = []

    def solve(line, car, zones):
        cars.append(car)
        return SimpleNamespace(lap_time=100 - 30*car.mu + .03*car.mass)

    monkeypatch.setattr(stint, "simulate", solve)
    times = stint.simulate_stint(model, Car(), Response(-40., -13., .03, 1., 803.), wear, history, future,
                                 np.array([-.03, -.01]), 81.)
    assert len(cars) == HORIZON and times[0] == 81.
    assert cars[-1].fuel_kg == cars[0].fuel_kg - (HORIZON-1)
    assert cars[-1].mu / cars[0].mu == pytest.approx(np.exp(-.003*(HORIZON-1)))
    assert np.all(np.diff(times) > 0)


def test_a_synthetic_race_the_forecast_cannot_fit_counts_as_an_unbounded_error(monkeypatch):
    from parc_ferme.bench import tyres as bench

    t = pace_bench.race(seed=10)
    t["pit_in"] = False
    w = pd.Series([.16, .24, .36, .48, .57], index=range(5))
    rng = np.random.default_rng(241)
    for corner in w.index:
        t[f"gap_c{corner}"] = t.gap_ahead + rng.uniform(0, 2, len(t))
    start = t[(t.driver == "AAA") & (t.stint_number == 3)].iloc[0]
    future = pd.DataFrame({"driver": start.driver, "compound": start.compound, "stint_number": 3,
                           "lap_number": start.lap_number + np.arange(HORIZON), "tyre_age": np.arange(HORIZON)})
    template = t[t.lap_number < start.lap_number]
    starts = template.sort_values("lap_number").drop_duplicates(["driver", "stint_number"])
    monkeypatch.setattr(bench, "simulate_stint", lambda *args: args[-1] + .07*np.arange(HORIZON))
    races, real, calls, unfitted = 20, bench.forecast, [], []

    def forecast(*args, piecewise=True, **kwargs):
        calls.append(piecewise)
        if len(calls) == 2:  # the first calibration race's two-slope fit at the observed stops
            raise ValueError("stint wear fit did not converge: ABNORMAL")
        try:
            return real(*args, piecewise=piecewise, **kwargs)
        except ValueError:
            # Rounding differs between machines, so a borderline synthetic race can also fail its own fit.
            unfitted.append(("clustered" if len(calls) <= 4*races else "staggered", piecewise))
            raise

    monkeypatch.setattr(bench, "forecast", forecast)
    response = Response(-35., -12., .028, .98, 803.)
    checks = bench.audit(template, future, starts, response, w, None, None, races)["checks"]
    assert len(unfitted) < .05*len(calls)
    # With 20 calibration races the 95% radius is the largest error, so one unforecastable race leaves it unbounded.
    failed = checks["clustered"]["two_slope"]["simulated_change_s"]
    assert failed["radius95"] == np.inf and failed["failed"] == 1 + unfitted.count(("clustered", True))
    assert checks["clustered"]["linear"]["pace_change_s"]["failed"] == unfitted.count(("clustered", False))
    assert checks["staggered"]["two_slope"]["simulated_change_s"]["failed"] == unfitted.count(("staggered", True))


@pytest.mark.parametrize("resolve_air", [True, False])
def test_phase_forecast_can_issue_before_the_knot_on_an_unseen_compound(resolve_air):
    template = pace_bench.race(seed=10).query("lap_number < 12").assign(pit_in=False, compound="MEDIUM")
    template.compound = template.compound.astype("string[pyarrow]")
    template.driver = template.driver.astype("string[pyarrow]")
    shares = pd.Series([.16, .24, .36, .48, .57] if resolve_air else np.linspace(.23, .25, 5))
    rng = np.random.default_rng(241)
    for corner in shares.index:
        template[f"gap_c{corner}"] = template.gap_ahead + rng.uniform(0, 2, len(template))
    future = pd.DataFrame({"driver": "AAA", "compound": "HARD", "stint_number": 2,
                           "lap_number": 12 + np.arange(HORIZON), "tyre_age": np.arange(HORIZON)})
    response = Response(-35., -12., .028, .98, 803.)
    panel, dirty, *_, phases = generate(template, future, response, shares, 118, with_phases=True,
                                        allow_unresolved_air=not resolve_air)
    assert (dirty is not None) == resolve_air
    preds, reasons, measured = compare(panel, future, response, dirty, shares, phases, None, None)
    assert set(preds) == {"pace", "pooled", "phases"} and set(reasons) == {"s6"}
    assert measured and not np.allclose(preds["phases"], preds["pooled"])
    assert all(len(pred) == HORIZON and np.isfinite(pred).all() for pred in preds.values())
    altered = future.assign(gap_ahead=0., s1=300., s2=200., s3=400.)
    again, _, _ = compare(panel, altered, response, dirty, shares, phases, None, None)
    np.testing.assert_array_equal(again["phases"], preds["phases"])
    unsupported, _, measured = compare(panel, future, response, dirty, shares, phases.iloc[:0], None, None)
    assert measured == 0
    np.testing.assert_array_equal(unsupported["phases"], preds["pooled"])


@pytest.mark.parametrize("levels_off", [True, False])
def test_tyre_age_term_flattens_wear_that_levels_off_without_flattening_straight_wear(levels_off):
    loss = (lambda age: .2*np.minimum(age, 8)) if levels_off else (lambda age: .1*age)
    rng = np.random.default_rng(3)
    rows = []
    for i, driver in enumerate(["AAA", "BBB", "CCC", "DDD", "EEE", "FFF"]):
        for lap in range(2, 15):
            time = 80 + .3*i + loss(lap - 1) + rng.normal(0, .05)
            rows.append({"driver": driver, "team": "ABC"[i//2], "driver_number": i + 1, "compound": "MEDIUM",
                         "lap_number": lap, "tyre_age": lap - 1, "s1": .3*time, "s2": .4*time, "s3": .3*time,
                         "gap_c1": 5., "gap_c2": 5., "grip": -loss(lap - 1)/45 + rng.normal(0, .001)})
    panel = pd.DataFrame(rows)
    future = pd.DataFrame({"driver": "AAA", "compound": "MEDIUM", "lap_number": 15 + np.arange(HORIZON),
                           "tyre_age": np.arange(HORIZON)})
    truth = pace_change(future.lap_number, loss(future.tyre_age))
    forecasts = (pace_prediction(panel, future, pd.Series([.2, .5], index=[1, 2])),
                 pooled_change(panel, future, Response(-45., -12., 0., 1., 800.), panel.grip))
    for forecast_laps in forecasts:
        change = pace_change(future.lap_number, forecast_laps)
        # A straight line through these laps reads the levelling wear 0.4-0.5 s high. Straight wear is read
        # low, by 0.6-0.8 s here (the measured cost of the break), but not flattened.
        assert abs(change - truth) < .3 if levels_off else change > .5*truth


def test_phase_audit_keeps_unbounded_fits_in_the_calibration_and_audit_counts():
    checks = interval_scores([1.] * 19 + [np.inf] + [1.] * 18 + [np.inf] * 2, 20)
    assert checks == {"radius95_s": np.inf, "calibration_failures": 1, "audit_failures": 2,
                      "audit_median_error_s": 1., "audit_covered": 0}
