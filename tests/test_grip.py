from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import grip as bench
from parc_ferme.core import track as T
from parc_ferme.core.car import Car, air_density
from parc_ferme.models import grip
from parc_ferme.sim.raceline import min_time_line


@pytest.fixture(scope="module")
def run():
    b = bench.run()
    assert grip.grip_limited(b.minima).corner.nunique() == len(bench.RADII)
    return b


def test_air_density_matches_the_standard_atmosphere():
    assert air_density(1013.25, 15.0, 0.0) == pytest.approx(1.225, abs=0.001)
    assert air_density(1000.5, 30.5, 29.0) == pytest.approx(1.142, abs=0.002)


def test_fit_car_recovers_mu_and_downforce_on_the_true_line(run):
    a_mu, a_cla = bench.TEAMS["A"]
    target = run.minima[run.minima.team == "A"].groupby("corner").v.median()
    fits = [grip.fit_car(run.track, np.zeros(len(run.track.s), bool),
                         Car(fuel_kg=grip.FUEL_AVG_KG, rho=bench.RHO, mu=mu, cla_corner=cla), run.corner_fraction,
                         target) for mu, cla in [(1.75, 3.8), (1.2, 7.0)]]
    fit = fits[0]
    assert fit.car.mu == pytest.approx(a_mu, rel=0.02)
    assert fit.car.cla_corner == pytest.approx(a_cla, rel=0.04)
    assert fit.rms_kph < 1.0
    assert (fits[1].car.mu, fits[1].car.cla_corner) == (fit.car.mu, fit.car.cla_corner)


def test_field_car_fit_is_the_same_from_any_start():
    """Given the laps' own line the fit finds the car that drove them. The field car is fitted on the line searched
    for the first fit's car, which differs from the laps' own line wherever the search stops elsewhere for that car,
    so it isn't exact; from any start it is the same car on the same line."""
    track, corner_fraction = bench.rounded_rectangle(width=400.0, height=240.0, radii=(15.0, 50.0, 30.0, 70.0))

    def model(line):
        return SimpleNamespace(line=line, zones=np.zeros(len(line.s), bool), corner_fraction=corner_fraction,
                               driven=lambda car: {})

    def search(car):
        return model(min_time_line(track, car, np.zeros(len(track.s), bool), 1.9, spacings_m=(80.0, 40.0)).line)

    truth = Car(fuel_kg=grip.FUEL_AVG_KG, mu=1.40, cla_corner=5.0)
    driven = search(truth)
    v_ref = grip.sim_corner_minima(driven.line, truth, driven.zones, corner_fraction)
    starts = [Car(fuel_kg=grip.FUEL_AVG_KG, mu=mu, cla_corner=cla) for mu, cla in [(1.75, 3.8), (1.2, 7.0)]]
    own_line = grip.fit_car(driven.line, driven.zones, starts[0], corner_fraction, v_ref).car
    assert own_line.mu == pytest.approx(truth.mu, rel=1e-3)
    assert own_line.cla_corner == pytest.approx(truth.cla_corner, rel=1e-3)
    fixed = model(T.racing_line(track, 1.9))
    (model_a, fit_a), (model_b, fit_b) = [grip.fit_field_car(fixed, search, car, v_ref) for car in starts]
    assert (fit_b.car.mu, fit_b.car.cla_corner) == (fit_a.car.mu, fit_a.car.cla_corner)
    assert np.array_equal(model_b.line.x, model_a.line.x) and np.array_equal(model_b.line.y, model_a.line.y)


def test_relative_grip_recovers_each_team(run):
    r = bench.recovery(run)
    assert np.all(np.abs(r.mech_err) <= bench.TOLERANCE_PCT["mech"])
    assert np.all(np.abs(r.downforce_err) <= bench.TOLERANCE_PCT["downforce"])


def by_team(run, cla=4.9, cla_error=0.1):
    """`team_grip` for a field car whose ln ClA is known to `cla_error`."""
    car = Car(fuel_kg=grip.FUEL_AVG_KG, mu=1.5, cla_corner=cla, rho=bench.RHO)
    v_ref = run.minima.groupby("corner").v.median()
    field = grip.FieldFit(car, pd.DataFrame(), (0.05, cla_error))
    return grip.team_grip(run.minima, v_ref, field, bench.RHO)[1].set_index("team").sort_index()


def test_a_reading_of_a_stopped_car_changes_no_teams_grip(run):
    """Five races of 2026 have a 0 km/h reading at a corner, and its logarithm is minus infinity."""
    stopped = run.minima.iloc[[0]].assign(v=0.0)
    w = pd.Series(0.3, index=sorted(run.minima.corner.unique()))
    with_it = grip.relative_grip(pd.concat([stopped, run.minima], ignore_index=True), w)
    pd.testing.assert_frame_equal(with_it, grip.relative_grip(run.minima, w))


def test_readings_that_fit_nothing_are_an_error_not_equal_teams():
    x, y = np.ones((4, 2)), np.array([0.1, 0.2, -np.inf, 0.1])
    with pytest.raises(ValueError, match="no corner speeds"):
        grip._fit(x, y, 1)


@pytest.mark.parametrize("cla, cla_error", [(4.9, 3.6), (4.9, 5.8e6), (2.3e-10, 5.8e6)])
def test_downforce_the_corners_cannot_tell_widens_the_ranges(run, cla, cla_error):
    """At Madring, Baku and Montreal nearly any downforce fits, and the error of its logarithm is in the millions. It is
    carried as far as the cars the fit looks at, not to cars that are all downforce."""
    known, loose, endless = by_team(run), by_team(run, cla, cla_error), by_team(run, cla, 40.0)
    assert np.isfinite(loose.select_dtypes(float)).all(axis=None)
    assert (loose.downforce_se > 2 * known.downforce_se).all()
    pd.testing.assert_series_equal(loose.downforce_se, endless.downforce_se)


def test_corner_windows_sit_on_each_corners_own_apex():
    f = np.arange(20000) / 20000
    v = 50 + 20 * f - 30 * np.exp(-((f - 0.3) * 5000 / 25) ** 2)
    samples = pd.DataFrame({"f": np.tile(f, 3), "v": np.tile(v, 3)})
    # Turn 1's apex is 30 m past its marker, Turn 2 shares it from 50 m away, Turn 3 has no slowest point of its own.
    assert grip.apex_offsets(samples, {1: 0.294, 2: 0.31, 3: 0.6}, 5000.0) == {1: 30.0}


def test_a_lap_the_feed_lost_in_a_corner_doesnt_count_there():
    """The feed repeats the car's last speed until it has a new one, so the lap would look fast at the apex."""
    f = np.arange(2000) / 2000
    v = 60 - 40 * np.exp(-((f - 0.3) * 100) ** 2) - 40 * np.exp(-((f - 0.7) * 100) ** 2)
    lost = np.abs(f - 0.3) < 0.008
    lap = pd.DataFrame({"driver_number": 1, "lap_number": 1, "f": f, "v": v, "throttle": 50, "lost": False})
    held = lap.assign(lap_number=2, v=np.where(lost, 50.0, v), lost=lost)
    samples = pd.concat([lap, held], ignore_index=True)
    found = grip.corner_minima(samples, {1: 0.3, 2: 0.7})
    assert list(zip(found.corner, found.lap_number, strict=True)) == [(1, 1), (2, 1), (2, 2)]
    assert found.v.to_numpy() == pytest.approx(20, abs=0.1) and "lost" not in found


def test_speeds_the_feed_held_dont_move_an_apex():
    f = np.arange(20000) / 20000
    v = 60 - 30 * np.exp(-((f - 0.3) * 5000 / 25) ** 2)
    lap = pd.DataFrame({"f": f, "v": v, "lost": False})
    late = np.abs(f - 0.306) < 0.002  # 20 to 40 m after the apex, at a speed from before the corner
    held = lap.assign(v=np.where(late, 10.0, v), lost=late)
    assert grip.apex_offsets(pd.concat([lap, held, held]), {1: 0.3}, 5000.0) == {1: 0.0}
