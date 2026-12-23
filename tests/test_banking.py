from dataclasses import replace

import numpy as np
import pytest

from parc_ferme.core import track as T
from parc_ferme.core.banking import survey, with_banking
from parc_ferme.core.car import Car, G
from parc_ferme.sim.drivetrain import Drivetrain
from parc_ferme.sim.ggv import TwoTrack
from parc_ferme.sim.lapsim import simulate

CAR = Car(mu=1.6, cla_corner=2.5)
R = 60.0


def circle(turn=1.0):
    a = turn * np.linspace(0, 2 * np.pi, 400, endpoint=False)
    return T.build("circle", R * np.cos(a), R * np.sin(a), ds=2.0)


def oval(bank=None):
    a = np.linspace(0, 2 * np.pi, 1200, endpoint=False)
    t = T.build("oval", 400 * np.cos(a), 150 * np.sin(a), ds=3.0)
    return t if bank is None else replace(t, bank=np.full(len(t.s), bank))


def lap(track, **kw):
    return simulate(track, CAR, np.zeros(len(track.s), bool), **kw)


@pytest.mark.parametrize("turn", [1.0, -1.0])
@pytest.mark.parametrize("inward", [0.05, -0.03])
def test_corner_speed_matches_the_banked_turn_by_hand(turn, inward):
    t = circle(turn)
    t = replace(t, bank=np.full(len(t.s), turn * inward))
    k = np.abs(t.kappa).mean()
    q = 0.5 * CAR.rho * CAR.cla_corner / CAR.mass
    # v^2 k - g b = mu (g + q v^2 + v^2 k b)
    v = np.sqrt(G * (CAR.mu + inward) / (k - CAR.mu * (q + k * inward)))
    assert lap(t).trace.v_kph.median() / 3.6 == pytest.approx(v, rel=2e-3)


def test_a_level_survey_changes_nothing():
    flat, level = lap(oval()), lap(oval(0.0))
    np.testing.assert_allclose(level.trace.v_kph, flat.trace.v_kph, rtol=1e-12)


def test_banking_into_the_turn_is_faster_and_away_is_slower():
    assert lap(oval(0.04)).lap_time < lap(oval()).lap_time < lap(oval(-0.04)).lap_time


def test_a_drivetrain_drives_the_banked_road():
    train = Drivetrain.team("Mercedes", "2026-06-14")
    assert lap(oval(0.04), train=train).lap_time < lap(oval(), train=train).lap_time


def test_the_two_track_car_refuses_banking():
    with pytest.raises(ValueError, match="two-track"):
        lap(oval(0.04), two_track=TwoTrack())


def test_a_line_carries_the_banking_of_its_track():
    t = oval()
    t = replace(t, bank=0.03 + 0.02 * np.sin(2 * np.pi * t.s / t.length))
    line = T.line_from_offsets(t, np.full(len(t.s), 2.0), "inside")
    np.testing.assert_allclose(line.bank, np.interp(line.s / line.length, t.s / t.length, t.bank, period=1.0))
    assert T.line_from_offsets(oval(), np.zeros(len(t.s)), "flat").bank is None


def test_barcelonas_survey_leans_into_its_corners():
    p = survey(15)
    t = with_banking(T.build("Barcelona", p.x_m, p.y_m, ds=2.0, smooth_m=60.0), 15)
    tight = np.abs(t.kappa) > 1 / 120
    assert np.mean(t.bank[tight] * np.sign(t.kappa[tight]) > 0) > 0.95
    assert 0.03 < np.mean(np.abs(t.bank[tight])) < 0.05
    with pytest.raises(ValueError, match="from the surveyed"):
        with_banking(replace(t, x=t.x + 500), 15)
    with pytest.raises(ValueError, match="no banking survey"):
        survey(19)
