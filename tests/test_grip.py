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


def test_corner_windows_sit_on_each_corners_own_apex():
    f = np.arange(20000) / 20000
    v = 50 + 20 * f - 30 * np.exp(-((f - 0.3) * 5000 / 25) ** 2)
    samples = pd.DataFrame({"f": np.tile(f, 3), "v": np.tile(v, 3)})
    # Turn 1's apex is 30 m past its marker, Turn 2 shares it from 50 m away, Turn 3 has no slowest point of its own.
    assert grip.apex_offsets(samples, {1: 0.294, 2: 0.31, 3: 0.6}, 5000.0) == {1: 30.0}
