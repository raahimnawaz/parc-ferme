from collections import defaultdict

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import s9_sessions
from parc_ferme.bench.s9_rule import (
    OPTIMUM_LEVEL,
    QUALI_MODEL,
    QUALI_VARIANTS,
    calibrate,
    choose,
    field_fits,
    quali_truths,
    verdicts,
)
from parc_ferme.bench.s9_sessions import (
    CAPS,
    ENGINE_KW,
    FINE,
    NOISE_KPH,
    QUALI_CAP,
    QUALI_CLIP,
    TRUTHS,
    VARIANTS,
    lap_costs,
)

N_CAPS = len(CAPS["race"])   # as many as in qualifying


def exact(rng, variant, drag, cap, engine, n_variants, laps=3, per_lap=4):
    """Random candidate exits, observed exactly as one candidate at one engine offset."""
    base = rng.uniform(150., 330., (laps*per_lap, n_variants*len(FINE)*N_CAPS))
    slope = rng.uniform(.01, .05, base.shape)
    j = (variant*len(FINE) + drag)*N_CAPS + cap
    observed = base[:, j] + ENGINE_KW[engine]*slope[:, j]
    return base, slope, observed, lap_costs(base, slope, np.repeat(np.arange(laps), per_lap), observed, n_variants)


def test_field_fits_pair_the_sessions_and_score_unseen_drivers():
    rng = np.random.default_rng(7)
    race_v, quali_v = 3, 4   # cut 200 m in the race, super clipping in qualifying
    truth = {"A": (3, 1, 2), "B": (9, 0, 5)}   # drag, race cap and engine indices, shared by both sessions
    race = {t: exact(rng, race_v, d, c, e, len(VARIANTS))[3] for t, (d, c, e) in truth.items()}
    quali = {t: exact(rng, quali_v, d, 3, e, len(QUALI_VARIANTS))[3] for t, (d, _, e) in truth.items()}
    quali["C"] = exact(rng, quali_v, 10, 2, 4, len(QUALI_VARIANTS))[3]
    base, slope, observed, _ = exact(rng, race_v, 3, 1, 2, len(VARIANTS), laps=1, per_lap=5)
    fits = field_fits(race, quali, {"A": (base, slope, observed), "C": (base, slope, observed)})
    assert fits["cost"].argmin() == race_v and fits["paired"][race_v] == quali_v
    assert all(fits["quali_choice"][t][race_v] == quali_v for t in "ABC")
    assert [tuple(fits["fitted"][t][race_v]) for t in "AB"] == [(3, 2), (9, 5)]
    assert fits["race_drag"]["B"][race_v] == FINE[9] and "C" not in fits["race_drag"]
    assert fits["quali_variant"] == quali_v and fits["quali_drag"]["C"] == FINE[10]
    assert fits["heldout"][race_v] == pytest.approx(0.) and fits["heldout"].argmin() == race_v


def test_each_team_picks_the_optimum_or_the_fields_clip_in_qualifying():
    rng = np.random.default_rng(11)
    truth = {"A": (0, 5, 2), "B": (4, 8, 4), "C": (4, 10, 5)}   # qualifying variant, drag and engine indices
    race = {t: exact(rng, 0, d, 1, e, len(VARIANTS))[3] for t, (_, d, e) in truth.items()}
    quali = {t: exact(rng, q, d, 3, e, len(QUALI_VARIANTS))[3] for t, (q, d, e) in truth.items()}
    quali["D"] = exact(rng, 0, 7, 3, 3, len(QUALI_VARIANTS))[3]   # qualifying laps only
    fits = field_fits(race, quali, {})
    assert fits["cost"].argmin() == 0 and fits["paired"][0] == 4
    assert [fits["quali_choice"][t][0] for t in "ABCD"] == [0, 4, 4, 0]
    assert [tuple(fits["fitted"][t][0]) for t in "ABC"] == [(5, 2), (8, 4), (10, 5)]
    assert fits["quali_variant"] == 4 and [fits["quali_drag"][t] for t in "AD"] == [FINE[5], FINE[7]]
    plan = field_fits(race, {t: c[:, :1] for t, c in quali.items()}, {})   # the model as first written
    assert plan["paired"][0] == 0 and all(plan["quali_choice"][t][0] == 0 for t in "ABCD")


def field(win, rival, outside, heldout=(1., 2.), teams=8, rival_cost=10.):
    """The winner's race drag matches qualifying for every team; the rival's misses by 0.3 m² for `outside` teams."""
    cost, errors = np.full(len(VARIANTS), 50.), np.full(len(VARIANTS), 5.)
    cost[win], cost[rival] = 0., rival_cost
    errors[win], errors[rival] = heldout
    race = {}
    for i in range(teams):
        race[f"T{i}"] = np.full(len(VARIANTS), .5)
        race[f"T{i}"][rival] += .3*(i < outside)
    return dict(cost=cost, heldout=errors, race_drag=race, quali_drag={t: .5 for t in race})


BAND = dict(team=defaultdict(lambda: .1), weights=defaultdict(lambda: 1.), pooled=.1, gap_not=5., gap_optimal=5.,
            gap_not_optimum=8.)


def test_each_rule_needs_its_own_evidence_and_the_unseen_drivers():
    verdict, detail = verdicts(field(3, 0, 7), BAND)   # cut 200 m wins; the optimum misses for 7 teams
    assert set(verdict.values()) == {"not optimal"}
    assert detail["teams_inside"] == 7 and detail["pooled_rival_m2"] == pytest.approx(.3*7/8)
    verdict, _ = verdicts(field(3, 0, 6), BAND)   # 6 of 11 teams is not enough as written; pooled, 0.225 m² is
    assert verdict["as written"] == "can't tell" and verdict["pooled band"] == "not optimal"
    verdict, _ = verdicts(field(3, 0, 7, rival_cost=6.), BAND)   # a gap of 6 clears 5 but not the optimum's 8
    assert (verdict["cost gap"], verdict["cost gap, optimum threshold"]) == ("not optimal", "can't tell")
    verdict, _ = verdicts(field(3, 0, 7, heldout=(2., 1.)), BAND)
    assert set(verdict.values()) == {"can't tell"}
    verdict, _ = verdicts(field(0, 3, 7), BAND)   # the optimum wins and cut 200 m misses
    assert set(verdict.values()) == {"optimal"}


def test_calibration_takes_bands_from_truth_and_gaps_by_class():
    def record(policy, quali_drag, shift, gap):
        cost = np.full(len(VARIANTS), 20.)
        cost[0], cost[3] = 10., 10. - gap   # cut 200 m fits better than the optimum by `gap`
        race = np.full(len(VARIANTS), quali_drag)
        race[VARIANTS.index(policy) if policy in VARIANTS else 0] += shift
        return dict(design="primary", candidates="plan", policy=policy, truth={"A": (.5, 5., 0., 1.)},
                    fits=dict(cost=cost, quali_drag={"A": quali_drag}, race_drag={"A": race}))
    band = calibrate([record(VARIANTS[0], .55, .1, -2.), record(VARIANTS[0], .45, -.1, 1.),
                      record(("clip", 150., 75.), .5, 0., 4.), record(("cut", 150., 0.), .5, 0., 3.)])
    band = band["primary", "plan"]
    assert band["team"]["A"] == pytest.approx(.05)
    assert band["weights"]["A"] == pytest.approx(100.)   # announced truths only: shifts of +-0.1 m²
    assert band["pooled"] == pytest.approx(.1)
    assert band["gap_not"] == pytest.approx(np.quantile([-2., 1., 4.], .95))
    assert band["gap_not_optimum"] == pytest.approx(np.quantile([-2., 1.], OPTIMUM_LEVEL))   # the optimum's own
    assert band["gap_optimal"] == 0.   # the cut field favours cut: no threshold below zero


def test_choice_takes_the_owners_qualifying_model_every_false_rate_then_the_most_correct():
    rates = pd.DataFrame([("primary", QUALI_MODEL, "as written", 0., 0., 0., .2),
                          ("primary", QUALI_MODEL, "cost gap", .04, .03, .05, .6),
                          ("secondary", QUALI_MODEL, "pooled band", .08, 0., 0., .9),
                          ("secondary", QUALI_MODEL, "pooled band", .01, .05, .02, .6),
                          ("primary", QUALI_MODEL, "cost gap, optimum threshold", .02, .02, .14, .95),
                          ("primary", "plan", "cost gap", .01, .01, .01, .99)],   # not the owner's model
                         columns=["design", "candidates", "rule", "false_not_optimal", "false_optimal",
                                  "false_not_on_optimum", "correct"])
    choice = choose(rates)
    assert (choice["rule"], choice["design"]) == ("pooled band", "secondary")   # tie on correct: the simpler rule
    assert choose(rates.assign(false_optimal=.2)) is None


def test_draw_field_keeps_step_one_random_stream(monkeypatch):
    rules = []

    def exits(rows, trace, setup, drag, ice_offset_kw, aero_factor, session):
        rules.append(session)
        return np.full(len(rows), 200. + 100.*drag + ice_offset_kw)
    monkeypatch.setattr(s9_sessions, "exit_speeds", exits)
    sessions = dict(race="race rules", qualifying="qualifying rules")
    tables = pd.DataFrame(index=range(3)), pd.DataFrame(index=range(2))
    own = {"A": np.array([0, 1]), "B": np.array([2])}, {"A": np.array([1]), "B": np.array([0])}
    laps = np.array(["a:1", "a:2", "b:1"]), np.array(["b:5", "a:5"])
    windows = tuple(zip(tables, own, laps, strict=True))
    policy = "optimum", 0., 0.
    truth, actual, observed = s9_sessions.draw_field(np.random.default_rng(3), 1, policy, policy, True, ["A", "B"],
                                                     windows, defaultdict(type(None)), None, sessions)
    assert rules == ["race rules", "qualifying rules"]*2   # each team's laps, each under its own session

    class Keys(dict):
        def __missing__(self, key):
            return self.setdefault(key, None)
    keys = Keys()
    same = s9_sessions.draw_field(np.random.default_rng(3), 1, policy, quali_truths("mixed", ["A", "B"]), True,
                                  ["A", "B"], windows, keys, None, sessions)
    assert ("qualifying", *QUALI_CLIP, TRUTHS[2][0], QUALI_CAP) in keys   # B clips, A runs the optimum
    assert ("qualifying", *policy, TRUTHS[1][0], QUALI_CAP) in keys
    for a, b in zip((actual, observed), same[1:], strict=True):   # the draws don't depend on the policy
        np.testing.assert_array_equal(np.concatenate(a), np.concatenate(b))
    rng = np.random.default_rng(3)
    for team, point in zip("AB", TRUTHS[1:], strict=True):
        assert truth[team] == (*point, rng.uniform(-20., 30.), rng.uniform(.85, 1.15))
    assert actual[0][2] == 200. + 100.*TRUTHS[2][0] + truth["B"][2]
    for (_, _, labels), values, seen in zip(windows, actual, observed, strict=True):
        group = np.unique(labels, return_inverse=True)[1]
        bias = rng.normal(0., NOISE_KPH, group.max() + 1)[group]
        np.testing.assert_array_equal(seen, np.rint(values + bias + rng.normal(0., NOISE_KPH, len(values))))
