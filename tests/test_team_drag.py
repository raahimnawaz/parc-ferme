"""Cars of known drag, and seasons of known team differences, to check `bench/team_drag.py`."""

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import straight_drag, team_drag
from parc_ferme.bench.team_drag import (
    ENGINES,
    Evidence,
    Habit,
    fit,
    level,
    power_share,
    readings,
    season_drag,
    simulated,
    spread_test,
    verdict,
)

USUAL = Habit(fade_m=500.0, own=0.2, own_kw=30.0, short_kw=0.0, trickle_kw=0.0, near=0.3)
TEAMS = sorted(ENGINES)
RIVALS = [t for t in TEAMS if ENGINES[t] not in ("Honda", "Audi")]  # teams with another on the same engine


def race(seed, drag, habit=None, **changes):
    habits = {t: USUAL for t in drag} | (habit or {})
    p = simulated(np.random.default_rng(seed), drag, habits, laps=30, **changes)
    return readings(p, overtake=False).assign(session=seed, circuit=seed)


def within_engine(values):
    s = pd.Series(values)
    return s - s.groupby(s.index.map(ENGINES)).transform("mean")


def test_teams_differ_by_what_they_were_given():
    given = pd.Series(np.linspace(-0.05, 0.05, len(TEAMS)), np.random.default_rng(1).permutation(TEAMS)) + 0.98
    t = pd.concat([race(k, given.to_dict()) for k in range(3)])
    same_engine, field = (season_drag(fit(t, engines)[0], "team").drag for engines in (True, False))
    assert np.allclose(same_engine, within_engine(given)[same_engine.index], atol=0.012)
    assert np.allclose(field, (given - given.mean())[field.index], atol=0.012)


def test_the_tow_is_taken_out():
    """A team that spends most of its races close behind others reads slipperier until the tow is taken out."""
    habit = {t: USUAL._replace(near=0.8 if t == "Williams" else 0.2) for t in TEAMS}
    t = pd.concat([race(k, dict.fromkeys(TEAMS, 0.98), habit) for k in range(3)])
    followed = t.team == "Williams"
    assert t.drag[~followed].mean() - t.drag[followed].mean() > 0.03
    evidence, tow = fit(t)
    assert season_drag(evidence, "team").drag["Williams"] == pytest.approx(0, abs=0.012)
    assert tow[0] < -0.04 and tow[0] < tow[3] < tow[-1] == 0


def test_an_engine_that_gives_more_doesnt_read_as_drag_between_teams_that_share_it():
    power = dict(zip(sorted(set(ENGINES.values())), (380.0, 390.0, 400.0, 410.0, 420.0), strict=True))
    t = race(3, dict.fromkeys(TEAMS, 0.98), engine_kw={team: power[maker] for team, maker in ENGINES.items()})
    assert season_drag(fit(t)[0], "team").drag.abs().max() < 0.012
    assert season_drag(fit(t, engines=False)[0], "team").drag.abs().max() > 0.03


def test_an_engine_that_fades_at_high_revs_is_not_drag():
    """McLaren's top gear is the shortest of the Mercedes-engined cars', so its engine turns fastest at any speed."""
    t = pd.concat([race(k, dict.fromkeys(TEAMS, 0.98), fade_kw=20.0) for k in range(3)], ignore_index=True)
    at_11000, kw = level(t)
    raw, left = (season_drag(fit(q)[0], "team").drag["McLaren"] for q in (t, at_11000))
    assert raw > 0.015 and abs(left) < raw / 2
    assert kw[team_drag.REVS.index(11000)] == 0 and kw[team_drag.REVS.index(11500)] == pytest.approx(-10, abs=3)


def test_a_gap_in_engine_power_shows_as_one():
    """The same three races, their wind and all, with the teams' gaps in drag and then in power."""
    gap = pd.Series(np.linspace(-0.05, 0.05, len(TEAMS)), np.random.default_rng(1).permutation(TEAMS))
    drag, kw = (0.98 + gap).to_dict(), (400 - team_drag.KW_PER_M2 * gap).to_dict()
    in_drag = power_share(pd.concat([race(k, drag) for k in range(3)]))[0]
    in_power = power_share(pd.concat([race(k, dict.fromkeys(TEAMS, 0.98), engine_kw=kw) for k in range(3)]))[0]
    assert in_drag < 0.5 < in_power and in_power - in_drag == pytest.approx(1, abs=0.25)


def test_cars_seen_in_different_battery_states_are_not_compared():
    """Racing Bulls always have the battery off and Red Bull never do. On a slope the bench doesn't know about, the two
    states read differently, so the difference between them is not a difference between the cars."""
    habit = {t: USUAL._replace(own=0.0) for t in TEAMS}
    habit |= {"Racing Bulls": USUAL._replace(fade_m=-400.0, own=0.0), "Red Bull Racing": USUAL._replace(fade_m=4000.0)}
    t = race(5, dict.fromkeys(TEAMS, 0.98), habit)
    off = (t.state == "off").groupby(t.team).mean()
    assert off["Racing Bulls"] == 1 and off["Red Bull Racing"] < 0.02  # a stray reading, too far off to count
    (evidence,), _ = fit(t)
    a, b = (np.isin(evidence.team, name).astype(float) for name in ("Racing Bulls", "Red Bull Racing"))
    each = evidence.info.diagonal().max()
    assert (a - b) @ evidence.info @ (a - b) < 0.01 * each  # next to nothing is known about the pair
    pair = np.zeros(len(a))
    pair[np.flatnonzero(a)] = 1, -1
    assert pair @ evidence.info @ pair > 0.1 * each  # but its two cars are compared


def season(rng, teams, wing=0.0, noise=0.0, circuits=20, missing=0.0):
    """What a season of sessions says about cars with known team differences: `wing` is a team's own choice at each
    circuit and `noise` a car's error there."""
    out = []
    for k in range(circuits):
        cars = [(t, j) for t in TEAMS for j in (1, 2) if rng.random() >= missing]
        team = np.array([t for t, _ in cars])
        swing = dict(zip(TEAMS, wing * rng.normal(size=len(TEAMS)), strict=True))
        y = np.array([teams[t] + swing[t] for t in team]) + noise * rng.normal(size=len(team))
        maker = np.array([ENGINES[t] for t in team])
        n, same = np.full(len(team), 200.0), maker[:, None] == maker
        info = np.diag(n) - same * np.outer(n, n) / (same @ n)[:, None]
        out.append(Evidence(k, k, team, np.array([f"{t} {j}" for t, j in cars]), info, info @ y))
    return out


def test_team_differences_are_exact_even_when_cars_miss_circuits():
    rng = np.random.default_rng(2)
    teams = dict(zip(TEAMS, rng.normal(0, 0.03, len(TEAMS)), strict=True))
    found = season_drag(season(rng, teams, missing=0.3), "team")
    assert np.allclose(found.drag, within_engine(teams)[found.index], atol=1e-9)


def test_ranges_hold_the_true_difference():
    rng, held = np.random.default_rng(3), []
    for _ in range(40):
        teams = dict(zip(TEAMS, rng.normal(0, 0.02, len(TEAMS)), strict=True))
        found = season_drag(season(rng, teams, wing=0.02, noise=0.02), "team").loc[RIVALS]
        true = within_engine(teams)[RIVALS]
        held.extend((found.low <= true) & (true <= found.high))
    assert 0.92 < np.mean(held) < 1


def test_equal_teams_are_told_apart_no_more_often_than_chance():
    rng = np.random.default_rng(4)
    p = pd.DataFrame([spread_test(season(rng, dict.fromkeys(TEAMS, 0.0), noise=0.02), shuffles=200)
                      for _ in range(80)])
    assert ((p.p_shuffled < 0.05).mean() < 0.12) and ((p.p_teammates < 0.05).mean() < 0.12)
    assert p.p_shuffled.median() > 0.3 and p.p_teammates.median() > 0.3


def test_different_teams_pass_the_rule_unless_the_battery_states_disagree():
    rng = np.random.default_rng(5)
    teams = dict(zip(TEAMS, 0.03 * rng.permutation(np.linspace(-1, 1, len(TEAMS))), strict=True))
    whole, off, limit = (season(rng, teams, wing=0.01, noise=0.01) for _ in range(3))
    good = verdict(whole, off, limit)
    assert good["passes"] and good["p_teammates"] < 0.01 and good["p_shuffled"] < 0.01 and good["p_states"] < 0.05
    other = dict(zip(TEAMS, reversed(list(teams.values())), strict=True))
    assert not verdict(whole, off, season(rng, other, wing=0.01, noise=0.01))["passes"]


def test_a_simulated_season_is_read_back():
    found = team_drag.rehearse(("teams 0.02 m² apart", 1), circuits=4)
    assert found["miss"] < 0.01 and found["held"] == 1


def test_the_report_has_every_team_and_what_other_choices_give(tmp_path):
    given = dict(zip(TEAMS, np.linspace(0.95, 1.01, len(TEAMS)), strict=True))
    sessions = [{"as read": race(k, given).assign(race=k > 0)} for k in range(3)]
    found, tables = team_drag.report(sessions, tmp_path)
    assert {f.name for f in tmp_path.iterdir()} == {"team_drag.json"} | {f"team_drag_{n}.csv" for n in tables}
    assert sorted(tables["teams"].index) == TEAMS and tables["teams"].drag.dropna().index.tolist() == RIVALS
    assert set(tables["cases"]) == {"as read", "engine speed taken out", *team_drag.SUBSETS}
    assert np.allclose(tables["cases"]["as read"], tables["teams"].drag[RIVALS])
    # Ranges on the whole field count what the two battery states disagree by, as the ones within an engine do.
    teams, evidence = tables["teams"], fit(pd.concat([s["as read"] for s in sessions]), engines=False)[0]
    narrow = season_drag(evidence, "team")
    assert (teams.high_field - teams.low_field > narrow.high - narrow.low + 1e-4).all()
    assert list(tables["revs"].index) == list(team_drag.REVS) and len(found["power_share"]) == 2
    assert tables["circuits"].shape == (3, len(TEAMS)) and len(tables["tow"]) == len(team_drag.TOW_S)


def test_spielberg_and_held_out_laps_are_left_out_where_the_field_bench_leaves_them_out():
    assert team_drag.season is straight_drag.season and team_drag.samples is straight_drag.samples
