from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.s9_sessions import (
    CAPS,
    ENGINE_KW,
    FINE,
    VARIANTS,
    before_braking,
    field_fit,
    lap_costs,
    straight_ends,
    verdict,
)
from parc_ferme.sim.barcelona import load_setup
from parc_ferme.sim.optimal_energy import EnergyLap

SETUP = Path(__file__).parent/"fixtures/barcelona-race.npz"


@pytest.fixture(scope="module")
def setup():
    return load_setup(SETUP)


def race_lap(setup):
    calibration, line, zones = setup
    return EnergyLap(calibration, line, zones, 35., 8.)


def test_neutral_options_leave_the_periodic_solve_as_it_was(setup):
    stats, trace = race_lap(setup).solve(.8, 6.)
    same_stats, same = race_lap(setup).solve(.8, 6., start_soc_mj=None, harvest_floor_kw=np.zeros(len(trace)))
    pd.testing.assert_frame_equal(trace, same)
    assert stats == same_stats
    assert trace.soc_start_mj.iloc[0] == pytest.approx(trace.soc_end_mj.iloc[-1], abs=1e-6)
    assert stats["deploy_mj"] == pytest.approx(stats["recover_mj"], abs=1e-5)


def test_charged_start_fixes_the_line_and_frees_the_end(setup):
    model = race_lap(setup)
    periodic, _ = model.solve(.8, 4.)
    stats, trace = model.solve(.8, 4., start_soc_mj=model.store)
    end = trace.soc_end_mj.iloc[-1]
    assert trace.soc_start_mj.iloc[0] == pytest.approx(model.store, abs=1e-6)
    assert end < model.store - 1.
    assert stats["deploy_mj"] - stats["recover_mj"] == pytest.approx(model.store - end, abs=1e-5)
    # At 4 MJ the race lap is energy-limited; spending the store makes the lap faster.
    assert stats["lap_s"] < periodic["lap_s"]


def test_harvest_floor_recovers_on_throttle_and_bans_deployment_there(setup):
    model = race_lap(setup)
    plain, _ = model.solve(.8, 6.)
    mask = before_braking(model, 150.)
    stats, trace = model.solve(.8, 6., harvest_floor_kw=100.*mask)
    assert mask.sum() > 0
    assert (trace.electric_kw[mask] <= -100. + 1e-3).all()
    assert stats["lap_s"] > plain["lap_s"]
    assert stats["deploy_mj"] == pytest.approx(stats["recover_mj"], abs=1e-5)


def test_solve_rejects_options_outside_the_hardware(setup):
    model = race_lap(setup)
    n = len(model.mid)
    with pytest.raises(ValueError, match="energy store"):
        model.solve(.8, 6., start_soc_mj=model.store + .1)
    with pytest.raises(ValueError, match="harvest floor"):
        model.solve(.8, 6., harvest_floor_kw=np.zeros(n - 1))
    with pytest.raises(ValueError, match="harvest floor"):
        model.solve(.8, 6., harvest_floor_kw=np.full(n, 400.))


def test_long_straight_stretches_end_at_their_braking_points(setup):
    model = race_lap(setup)
    ends = straight_ends(model)
    assert len(ends) == 3
    for end in ends:
        i = np.flatnonzero(model.line_knots == end)[0]
        assert model.active[i - 1] and not model.active[i % len(model.active)]
    mask = before_braking(model, 200.)
    ahead = ends[None, :] - model.mid[mask, None]
    assert ((ahead > 0) & (ahead <= 200.)).any(axis=1).all()


def exact_costs(rng, label, engine, n_policies, laps=3, per_lap=4):
    """Random candidate exits, observed exactly as the labelled candidate at the given engine offset."""
    base = rng.uniform(150., 330., (laps*per_lap, n_policies*len(FINE)*len(CAPS)))
    slope = rng.uniform(.01, .05, base.shape)
    observed = base[:, label] + ENGINE_KW[engine]*slope[:, label]
    return lap_costs(base, slope, np.repeat(np.arange(laps), per_lap), observed, n_policies)


def test_noiseless_field_recovers_policy_drag_engine_and_cap():
    rng = np.random.default_rng(4)
    policy, caps = 6, len(CAPS)
    truth = {"A": (3, 2, 1), "B": (9, 0, 3)}   # drag, cap and engine indices
    race = {team: exact_costs(rng, (policy*len(FINE) + d)*caps + c, e, len(VARIANTS))
            for team, (d, c, e) in truth.items()}
    quali = {"A": exact_costs(rng, 3*caps + 3, 1, 1), "C": exact_costs(rng, 12*caps + 1, 6, 1)}
    chosen, fits = field_fit(race, quali, len(VARIANTS))
    assert chosen == policy
    assert fits["A"] == (3, 1, 2, policy) and fits["B"] == (9, 3, 0, policy)
    assert fits["C"][:3] == (12, 6, None)   # qualifying only: no race cap
    race_only, fitted = field_fit(race, {}, len(VARIANTS))
    assert race_only == policy and "C" not in fitted


def rows(case, method, error, correct):
    return [dict(case=case, design="primary", method=method, hidden=True, sensitivity=False, team=team,
                 error_m2=error, correct=correct) for team in ("A", "B")]


def test_verdict_needs_every_criterion():
    trials = pd.DataFrame([row for case in range(5) for row in
                           rows(case, "joint", .02, 1.) + rows(case, "race only", .08, float(case < 3))])
    other = trials.assign(design="secondary")
    result = verdict(pd.concat([trials, other]))["primary"]
    assert result["passed"] and result["identified"] == 1. and result["race_only_identified"] == .6
    # A tie on identification is not a win, and a median above 0.05 m² fails whatever race-only does.
    assert not verdict(pd.concat([trials.assign(correct=1.), other]))["primary"]["passed"]
    worse = trials.assign(error_m2=np.where(trials.method == "joint", .06, .08))
    assert not verdict(pd.concat([worse, other]))["primary"]["passed"]
