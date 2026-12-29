from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import braking_split, energy_split, speed_profiles
from parc_ferme.bench.fake import GEARING, render
from parc_ferme.bench.grip import rounded_rectangle
from parc_ferme.core.car import Car
from parc_ferme.models.state import MAX_GAP_S
from parc_ferme.sim.barcelona import RACE_FACTORS, BarcelonaCalibration, BarcelonaPath
from parc_ferme.sim.lapsim import simulate
from parc_ferme.telemetry import placed_samples

INTERVALS = np.array([0.20, 0.22, 0.24, 0.26, 0.28, 0.30])
START = pd.Timestamp("2026-05-31 13:00", tz="UTC")
GRID = np.arange(300., 1500., 5.)
CONDITIONS = dict(air_temperature=30., pressure=1000., humidity=40., gap_t1=.3, gap_t2=.5)
LAP = SimpleNamespace(team="field", tyre_age=6., lap_number=40)


def driven_lap(cut=None, feed="car_data", lost=None):
    """One simulated lap on the bench track and its feed, placed on the line as for a session. `cut` removes one
    feed's samples inside a window of the lap [s]. In the window `lost` the feed has nothing new from the car, so it
    repeats the last row, and after two of those writes 104 for the pedals."""
    line, _ = rounded_rectangle()
    lap = simulate(line, Car(fuel_kg=20.0, mu=1.5, cla_corner=3.6, rho=1.15), np.zeros(len(line.s), bool))
    feeds = dict(zip(("car_data", "location"), render(lap, GEARING, START, 1, INTERVALS, np.random.default_rng(3)),
                     strict=True))
    if cut is not None:
        t = (feeds[feed].date - START).dt.total_seconds()
        feeds[feed] = feeds[feed][~t.between(*cut)]
    if lost is not None:
        car, gone = feeds["car_data"], (feeds["car_data"].date - START).dt.total_seconds().between(*lost)
        car = car.assign(**car[["speed", "rpm", "n_gear", "throttle", "brake"]].mask(gone).ffill())
        car.loc[gone & gone.shift(2, fill_value=False), ["throttle", "brake"]] = 104
        feeds["car_data"] = car
    laps = pd.DataFrame({"driver_number": [1], "lap_number": [1], "date_start": [START], "lap_time": [lap.lap_time]})
    return line, lap, placed_samples(feeds["car_data"], feeds["location"], laps, line, max_location_gap_s=MAX_GAP_S)


def test_the_drivers_speed_on_the_grid_is_the_speed_they_drove_there():
    """Through braking and the corner, the placed feed reads the lap's speed at each grid point: an offset of a few
    metres along the line would show as several km/h where the car brakes."""
    line, lap, samples = driven_lap()
    got = speed_profiles.drivers_on_grid(samples, line, GRID)
    assert got[speed_profiles.LAP].drop_duplicates().values.tolist() == [[1, 1]]
    np.testing.assert_array_equal(got.x, GRID)
    truth = np.interp(GRID, lap.trace.distance, lap.trace.v_kph)
    assert truth.max() - truth.min() > 100
    error = got.v_kph.to_numpy() - truth
    assert np.abs(error).mean() < 1.5 and abs(error.mean()) < .5


@pytest.mark.parametrize("feed", ["car_data", "location"])
def test_a_lap_with_a_gap_in_either_feed_is_left_off_the_grid_there(feed):
    line, lap, _ = driven_lap()
    when = float(np.interp(900., lap.trace.distance, lap.trace.t))
    line, _, samples = driven_lap(cut=(when - .6 * MAX_GAP_S, when + .6 * MAX_GAP_S), feed=feed)
    assert speed_profiles.drivers_on_grid(samples, line, GRID).empty
    assert len(speed_profiles.drivers_on_grid(samples, line, np.arange(1700., 2500., 5.))) == 160


def test_samples_say_where_the_feed_lost_the_car():
    _, _, samples = driven_lap(lost=(20.0, 22.0))
    assert samples.lost.tolist() == samples.t.between(20.0, 22.0).tolist() and 5 < samples.lost.sum() < 12


def test_a_lap_is_read_however_far_past_the_grid_its_bracketing_samples_fall():
    """At 80 m/s, samples 0.6 s apart are 48 m apart: within the feed's limit, though the last one before the grid
    and the first one after it fall 40 m outside it."""
    line, _ = rounded_rectangle()
    t = np.arange(0., 20., .6)
    samples = pd.DataFrame({"driver_number": 1, "lap_number": 1, "t": t, "s": line.start_s + 960. + 80. * t,
                            "v": 80., "throttle": 100.})
    grid = np.arange(1000., 1500., 5.)
    got = speed_profiles.drivers_on_grid(samples, line, grid)
    assert len(got) == len(grid) and np.allclose(got.v_kph, 288.)
    late = samples[samples.t.gt(1.)]
    assert speed_profiles.drivers_on_grid(late, line, grid).empty


def test_time_gained_integrates_the_pace_difference_along_the_line():
    grid = np.arange(0., 101., 5.)
    steady = speed_profiles.time_gained(grid, np.full(len(grid), 200.), np.full(len(grid), 180.))
    assert steady[0] == 0 and steady[-1] == pytest.approx(100 * 3.6 * (1 / 200 - 1 / 180), rel=1e-12)
    np.testing.assert_allclose(np.diff(steady), steady[-1] / 20, rtol=1e-12)
    fine = np.linspace(0., 100., 2001)
    accelerating = (50. + .2 * fine) * 3.6
    gained = speed_profiles.time_gained(fine, accelerating, np.full(len(fine), 60. * 3.6))
    assert gained[-1] == pytest.approx(np.log(70. / 50.) / .2 - 100. / 60., rel=1e-5)


def test_a_sections_error_splits_exactly_into_its_length_and_its_mean_speed():
    sections = pd.DataFrame({"driver_number": [1, 1, 2, 2], "lap_number": [5, 5, 7, 7],
                             "section": ["a", "b", "a", "b"], "observed_s": [10., 4., 10.5, np.nan],
                             "driven_m": [600., 250., 603., np.nan], "race": [9.8, 4.1, 10.2, 4.]})
    geometry = pd.DataFrame({"section": ["a", "b"], "fitted_m": [600., 252.]})
    split = speed_profiles.length_split(sections, geometry, "race")
    assert len(split) == 3
    np.testing.assert_allclose(split.length_s + split.speed_s, split.error_s, rtol=0, atol=1e-12)
    same_length, longer, shorter = (split.iloc[i] for i in range(3))
    assert same_length.length_s == 0 and same_length.speed_s == pytest.approx(-.2, rel=1e-12)
    assert longer.length_s == pytest.approx(2 / (250 / 4.), rel=1e-12)
    assert shorter.extra_m == pytest.approx(3., rel=1e-12) and shorter.length_s < 0


def test_a_corners_minimum_is_its_slowest_point_near_the_apex_and_where_that_sits():
    grid = np.arange(0., 400., 5.)
    v = 100. + (grid - 230.) ** 2 / 100.
    v[grid < 90.] = 50.
    assert speed_profiles.minimum(grid, v, 200.) == (100., 30.)


def test_where_the_line_turns_tightest_near_an_apex_whichever_way_it_turns():
    s = np.arange(0., 400., 2.)
    kappa = -np.exp(-((s - 236.) / 20.) ** 2) / 100.
    kappa[s < 90.] = .1
    line = SimpleNamespace(s=s, kappa=kappa, lap_distance=lambda x: x)
    assert speed_profiles.tightest(line, 200.) == 36.


def test_where_a_zone_opens_past_an_apex_and_how_the_speed_dips_there():
    line, _ = rounded_rectangle()
    d = line.lap_distance(line.s)
    zones = ((d > 400.) & (d < 900.)) | ((d > 2050.) & (d < 2500.))
    opens = speed_profiles.zone_openings(line, zones, {3: 350., 9: 2000., 10: 2600.})
    assert opens == {3: d[d > 400.].min(), 9: d[d > 2050.].min()}
    x = np.arange(0., 1000., 2.)
    v = 200. + .2 * x
    v[x == 410.] -= 1.
    fall, gain = speed_profiles.dip(SimpleNamespace(trace=pd.DataFrame({"distance": x, "v_kph": v})), 400.)
    assert fall == pytest.approx(.6, abs=1e-9) and gain == pytest.approx(16., abs=1e-9)


def bench_setup(scales=(.1, .2)):
    line, _ = rounded_rectangle()
    line = replace(line, z=np.zeros(len(line.s)))
    path = BarcelonaPath([line.length], [line.length], [0., line.length / 2], list(scales), 1.)
    cal = BarcelonaCalibration(1.55, 3.7, 1.15, {}, 6., .002, .9, path, .02, [.2, .2])
    return cal, line, np.abs(line.kappa) < 1e-3


def test_unscaled_sets_one_corners_fitted_curvature_back_to_the_lines_own():
    cal, line, _ = bench_setup()
    back = speed_profiles.unscaled(cal, line.length / 2 + .4)
    assert back.path.log_curvature_scale == [.1, 0.] and cal.path.log_curvature_scale == [.1, .2]
    assert replace(back, path=cal.path) == cal
    with pytest.raises(ValueError):
        speed_profiles.unscaled(cal, line.length / 4)


def test_each_replay_is_the_one_its_name_says():
    """The revised and race replays are step 4's, the straights and traction replays step 2's and step 3's, the
    straights one holding the race replay's energy, and an unscaled replay is the race replay on the line's own
    curvature at that corner."""
    cal, line, zones = bench_setup()
    laps = speed_profiles.replays(cal, line, zones, LAP, CONDITIONS, {"T2": line.length / 2})
    assert list(laps) == ["revised", "race", "straights", "traction", "race, T2 unscaled"]
    race = braking_split.replay(cal, line, zones, LAP, CONDITIONS, factors=RACE_FACTORS)
    pd.testing.assert_frame_equal(laps["race"].trace, race.trace)
    pd.testing.assert_frame_equal(laps["revised"].trace, braking_split.replay(cal, line, zones, LAP, CONDITIONS).trace)
    assert laps["straights"].deploy_mj == pytest.approx(race.deploy_mj, abs=1e-6)
    assert (laps["straights"].trace.deploy_kw[~zones] == 0).all() and (race.trace.deploy_kw[~zones] > 0).any()
    traction = energy_split.replay(cal, line, zones, LAP, CONDITIONS, traction=True)
    pd.testing.assert_frame_equal(laps["traction"].trace, traction.trace)
    back = braking_split.replay(speed_profiles.unscaled(cal, line.length / 2), line, zones, LAP, CONDITIONS,
                                factors=RACE_FACTORS)
    pd.testing.assert_frame_equal(laps["race, T2 unscaled"].trace, back.trace)
    assert laps["race, T2 unscaled"].lap_time != race.lap_time
