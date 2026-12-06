from types import SimpleNamespace

import numpy as np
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
    fit = grip.fit_car(run.track, np.zeros(len(run.track.s), bool),
                       Car(fuel_kg=grip.FUEL_AVG_KG, rho=bench.RHO), run.corner_fraction, target)
    assert fit.car.mu == pytest.approx(a_mu, rel=0.02)
    assert fit.car.cla_corner == pytest.approx(a_cla, rel=0.04)
    assert fit.rms_kph < 1.0


def test_field_car_recovers_the_car_that_drove_the_laps_from_any_start():
    """For this car and these sections the line search holds still; for other cars on the same track it jumps
    (test_line_search_moves_continuously_with_the_car)."""
    track, corner_fraction = bench.rounded_rectangle(width=400.0, height=240.0, radii=(15.0, 50.0, 30.0, 70.0))

    def model(line):
        return SimpleNamespace(line=line, zones=np.zeros(len(line.s), bool), corner_fraction=corner_fraction)

    def search(car):
        return model(min_time_line(track, car, np.zeros(len(track.s), bool), 1.9, spacings_m=(80.0, 40.0)).line)

    truth = Car(fuel_kg=grip.FUEL_AVG_KG, mu=1.40, cla_corner=5.0)
    driven = search(truth)
    v_ref = grip.sim_corner_minima(driven.line, truth, driven.zones, corner_fraction)
    fixed = model(T.racing_line(track, 1.9))
    for mu, cla in [(1.75, 3.8), (1.2, 7.0)]:
        car = grip.fit_field_car(fixed, search, Car(fuel_kg=grip.FUEL_AVG_KG, mu=mu, cla_corner=cla), v_ref)[1].car
        assert car.mu == pytest.approx(truth.mu, rel=1e-3)
        assert car.cla_corner == pytest.approx(truth.cla_corner, rel=1e-3)


def test_relative_grip_recovers_each_team(run):
    r = bench.recovery(run)
    assert np.all(np.abs(r.mech_err) <= bench.TOLERANCE_PCT["mech"])
    assert np.all(np.abs(r.downforce_err) <= bench.TOLERANCE_PCT["downforce"])
