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


def test_field_car_recovers_the_car_that_drove_the_laps_from_any_start():
    track, corner_fraction = bench.rounded_rectangle(width=400.0, height=240.0, radii=(15.0, 50.0, 30.0, 70.0))

    def model(line):
        return SimpleNamespace(line=line, zones=np.zeros(len(line.s), bool), corner_fraction=corner_fraction)

    def search(car):
        return model(min_time_line(track, car, np.zeros(len(track.s), bool), 1.9, spacings_m=(80.0, 40.0)).line)

    truth = Car(fuel_kg=grip.FUEL_AVG_KG, mu=1.40, cla_corner=5.0)
    driven = search(truth)
    v_ref = grip.sim_corner_minima(driven.line, truth, driven.zones, corner_fraction)
    fixed = model(T.racing_line(track, 1.9))
    fits = [grip.fit_field_car(fixed, search, Car(fuel_kg=grip.FUEL_AVG_KG, mu=mu, cla_corner=cla), v_ref)
            for mu, cla in [(1.75, 3.8), (1.2, 7.0)]]
    (model_a, fit_a), (model_b, fit_b) = fits
    assert fit_a.car.mu == pytest.approx(truth.mu, rel=1e-3)
    assert fit_a.car.cla_corner == pytest.approx(truth.cla_corner, rel=1e-3)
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
