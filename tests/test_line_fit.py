from dataclasses import replace

import numpy as np
import pandas as pd

from parc_ferme.bench import grip as gb
from parc_ferme.bench import line_fit as LF
from parc_ferme.bench.circuit import bench_circuit
from parc_ferme.core.car import Car
from parc_ferme.models.grip import FUEL_AVG_KG
from parc_ferme.sim.lapsim import BrakingModel, deploy_threshold, simulate


def field_car(**kw):
    return Car(fuel_kg=FUEL_AVG_KG, mu=gb.FIELD_MU, cla_corner=gb.FIELD_CLA, rho=gb.RHO, **kw)


def a_line(seed=0):
    return np.random.default_rng(seed).normal(0, LF.LINE_SD, 13)


def test_the_envelope_is_the_sims_speed_wherever_it_brakes_after_the_first_point():
    """Where the lap sim brakes, its speed is the backward pass from the corners ahead, which `envelope` computes
    without the forward pass. The first point of each braking run is where the two passes cross, so it can sit a
    little below; the feed's selection drops it."""
    c = bench_circuit()
    kappa = LF.line_kappa(c, a_line())
    car = field_car()
    zones = np.zeros(len(c.track.s), bool)
    v_star = deploy_threshold(c.track, car, zones)
    for u in (1.0, 0.9):
        trace = simulate(replace(c.track, kappa=kappa), car, zones, v_star,
                         braking_model=BrakingModel(utilisation=u)).trace.sort_values("s")
        brake = trace.brake.to_numpy() == 100
        after_first = brake & np.roll(brake, 1)
        assert after_first.sum() > 300
        gap = LF.envelope(c.track, kappa, car, u)[after_first] - trace.v_kph.to_numpy()[after_first] / 3.6
        assert np.abs(gap).max() * 3.6 < 1e-6


def test_a_tighter_line_and_more_grip_brake_the_same_at_a_lower_utilisation():
    """(mu k, kappa k, u / k) gives the same speed everywhere the car brakes or sits at its grip limit: the reason
    the line's scale is only as well known as the braking utilisation."""
    c = bench_circuit()
    kappa = LF.line_kappa(c, a_line())
    car = field_car()
    base = LF.envelope(c.track, kappa, car, 0.9)
    for k in (0.93, 1.05):
        scaled = LF.envelope(c.track, kappa * k, replace(car, mu=car.mu * k), 0.9 / k)
        assert np.abs(scaled - base).max() * 3.6 < 1e-6


def test_the_feed_selection_drops_each_braking_runs_ends_and_fast_samples():
    s = pd.DataFrame({"driver_number": 1, "lap_number": 2, "t": np.arange(9.0),
                      "brake": [0, 100, 100, 100, 100, 0, 100, 100, 0],
                      "v": np.array([300, 280, 260, 240, 220, 200, 200, 190, 180]) / 3.6})
    keep = LF.braking_rows(s)
    assert list(s.t[keep]) == [3.0]  # the first run's inside points are t = 2 and 3, and only t = 3 is below 250 km/h
    assert not keep[6] and not keep[7]  # a run of two has no inside point


def test_the_fit_recovers_line_and_grip_from_exact_braking_speeds():
    """Noise-free braking speeds and corner minima from the envelope itself, several teams and fuel loads, u known:
    the fit has to return the line and every team's grip, to rounding."""
    c = bench_circuit()
    line = a_line(1)
    teams = 4
    rng = np.random.default_rng(2)
    log_mu = np.log(gb.FIELD_MU) + rng.normal(0, 0.025, teams)
    log_cla = np.log(gb.FIELD_CLA) + rng.normal(0, 0.04, teams)
    obs = LF.exact_observations(c, line, log_mu, log_cla, fuel_kg=np.array([20.0, 45.0, 70.0]), u=0.9)
    fit = LF.fit(obs, u=0.9)
    assert np.abs(fit.line - line).max() < 1e-5
    assert np.abs(fit.log_mu - log_mu).max() < 1e-5
    assert np.abs(fit.log_cla - log_cla).max() < 1e-5


def test_the_line_and_grip_fit_cannot_place_the_scale_without_the_utilisation():
    """Freeing u as well leaves one direction the braking speeds barely see: every corner tighter, every team's grip
    higher and u lower by the same factor. It would be exactly blind if the whole lap's curvature scaled; the corner
    factors leave the 0.13% of it outside the corner windows fixed, so the direction is a few hundred times weaker
    than any other instead."""
    c = bench_circuit()
    teams = 3
    obs = LF.exact_observations(c, a_line(3), np.log(gb.FIELD_MU) + np.zeros(teams),
                                np.log(gb.FIELD_CLA) + np.zeros(teams), fuel_kg=np.array([30.0, 60.0]), u=0.9,
                                minima=False)
    theta = np.r_[a_line(3), np.full(teams, np.log(gb.FIELD_MU)), np.full(teams, np.log(gb.FIELD_CLA))]
    _, sv, vt = np.linalg.svd(LF.jacobian(theta, obs, u=0.9, free_u=True), full_matrices=False)
    scale = np.r_[-np.ones(13), np.ones(teams), np.zeros(teams), -1.0]
    assert abs(vt[-1] @ scale) / np.linalg.norm(scale) > 0.9999
    assert sv[-1] / sv[-2] < 0.01
