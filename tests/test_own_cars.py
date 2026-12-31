"""Race pages that show every driver's own car: which laps it may come from, how it is driven, what the page says."""

import json
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.core.car import Car
from parc_ferme.debrief import channels, own_cars, summary
from parc_ferme.debrief.build import to_json
from parc_ferme.models import grip, profile
from parc_ferme.sim.drivetrain import Drivetrain
from parc_ferme.sim.lapsim import simulate
from parc_ferme.sim.model import CircuitModel, borrowed
from parc_ferme.site import render
from test_debrief import _Checker, _embedded, debrief  # noqa: F401
from test_profile import KNOWN, season

MIDDLE = Car(fuel_kg=8.0, mu=1.9, cla_corner=3.4, rho=1.15)
SPREADS = replace(KNOWN, session=KNOWN.session)


@pytest.fixture
def known(monkeypatch):
    """Five circuits' qualifying of six teams, and the middle car at the third. The field uses 90% of its grip there."""
    seen, _ = season(3, rounds=5)
    seen = seen.assign(circuit=seen["round"].map("c{}".format), tested=True, type="qualifying")
    monkeypatch.setattr(own_cars, "car_before", lambda saved, circuit: MIDDLE)
    monkeypatch.setattr(own_cars, "middle_share", lambda saved, kind, without: 0.9)
    return own_cars.Known({"c2": {"model": "line"}}, seen, {2: SPREADS})


def entries(seen):
    return [*seen[["team", "driver"]].drop_duplicates().itertuples(index=False, name=None)]


def test_a_drivers_car_is_the_middle_one_at_race_pace_with_their_own_part(known):
    who = entries(known.seen)
    found = own_cars.own_cars(known, "c2", who, rho=1.08, fuel_kg=20.0)
    own = profile.profiles(known.seen[known.seen["round"].ne(2)], SPREADS, 2, who)
    assert set(found.cars) == {driver for _, driver in who} and found.share == 0.9 and found.model == "line"
    for team, driver in who:
        car, part = found.cars[driver], own[team, driver].mean
        assert car.mu == pytest.approx(0.9 * MIDDLE.mu * np.exp(part[0]))
        assert car.cla_corner == pytest.approx(MIDDLE.cla_corner * np.exp(part[1]))
        assert car.cda_straight == pytest.approx(MIDDLE.cda_straight + part[2])
        assert (car.rho, car.fuel_kg) == (1.08, 20.0)
    row = next(r for r in found.rows if r["driver"] == who[0][1])
    assert row["grip_pct"] == pytest.approx(100 * own[who[0]].mean[0])
    assert row["grip_low"] < row["grip_pct"] < row["grip_high"]


def test_nothing_from_the_circuit_itself_shapes_a_drivers_part(known):
    who = entries(known.seen)
    before = own_cars.own_cars(known, "c2", who, rho=1.1, fuel_kg=20.0)
    known.seen.loc[known.seen["round"].eq(2), "log"] += 0.3 * known.seen.driver.eq(who[0][1])
    after = own_cars.own_cars(known, "c2", who, rho=1.1, fuel_kg=20.0)
    assert before.cars == after.cars


def test_a_driver_without_qualifying_laps_gets_the_teams_car(known):
    who = entries(known.seen)
    found = own_cars.own_cars(known, "c2", [*who, (who[0][0], "new")], rho=1.1, fuel_kg=20.0)
    team = profile.profiles(known.seen[known.seen["round"].ne(2)], SPREADS, 2, who)[who[0][0]]
    assert found.cars["new"].cla_corner == pytest.approx(MIDDLE.cla_corner * np.exp(team.mean[1]))


@pytest.fixture
def pair(bench_session):
    """A race's own model, and one searched on other laps whose driving gives the car half its battery power."""
    track, zones = bench_session.track, bench_session.model.zones
    fractions = bench_session.model.corner_fraction
    corners = {n: f * track.length for n, f in fractions.items()}
    asked = []

    class Half:
        def on(self, line, reference, car):
            asked.append((line, reference, car))
            return {"v_star": 40.0}

    race = CircuitModel(track, track, track, corners, fractions, zones, {"speed_integrated_lap_m": 1.0,
                                                                        "racing_line_m": 1.0})
    line = replace(track, name="searched")
    searched = CircuitModel(replace(track, name="other"), line, line, corners, fractions, ~zones,
                            {"speed_integrated_lap_m": 2.0, "racing_line_m": 2.0}, Half())
    return race, searched, asked


def test_a_borrowed_line_keeps_the_races_distances_and_its_own_driving(pair):
    race, searched, asked = pair
    model = borrowed(race, searched)
    assert model.reference is race.reference and model.line is searched.line and model.zones is searched.zones
    assert model.stats == {"speed_integrated_lap_m": 1.0, "racing_line_m": 2.0}
    assert model.driven(MIDDLE) == {"v_star": 40.0} and asked == [(searched.line, searched.reference, MIDDLE)]


def test_a_known_car_is_scored_on_the_race_but_not_fitted_to_it(pair):
    race, searched, _ = pair
    target = pd.Series({n: 40.0 for n in race.corner_fraction})
    model, field = grip.known_car(race, searched, MIDDLE, target, lambda m: m.corner_fraction)
    real = grip.sim_corner_minima(searched.line, MIDDLE, searched.zones, race.corner_fraction, driven={"v_star": 40.0})
    assert field.car == MIDDLE and model.line is searched.line
    assert field.corners.sim_kph.to_numpy() == pytest.approx(3.6 * real.reindex(target.index).to_numpy())


def test_every_car_laps_the_line_the_way_it_was_searched(bench_session):
    model, length = bench_session.model, bench_session.track.length
    cars = {"AAA": MIDDLE, "BBB": replace(MIDDLE, mu=1.7)}
    sims = channels.car_sims(model, cars, length, driven=lambda car: {"v_star": 40.0})
    assert sims["AAA"]["time"] < sims["BBB"]["time"]
    lap = simulate(model.line, MIDDLE, model.zones, v_star=40.0).lap_time
    assert sims["AAA"]["time"] == pytest.approx(lap) and lap != simulate(model.line, MIDDLE, model.zones).lap_time
    effects = channels.parameter_effects(model.line, model.zones, MIDDLE, lambda car: {"v_star": 40.0})
    assert effects["base_lap_s"] == pytest.approx(lap)


@pytest.mark.parametrize("points", [3, -3])
def test_a_line_that_starts_beside_the_start_line_is_placed_where_it_is(bench_session, points):
    """A line from other laps starts a few metres before or after the race's own start. Its lap keeps its place."""
    model, track = bench_session.model, bench_session.track
    moved = replace(track, x=np.roll(track.x, -points), y=np.roll(track.y, -points))
    here = channels.car_sims(model, {"AAA": MIDDLE}, track.length)["AAA"]
    there = channels.car_sims(SimpleNamespace(**(vars(model) | {"reference": moved})), {"AAA": MIDDLE},
                              track.length)["AAA"]
    x, off = channels.grid(track.length), points * track.length / len(track.s)
    speed, asked = (np.array(sim["ch"]["v"], float) for sim in (there, here))
    assert speed == pytest.approx(np.interp(x + off, x, asked, period=track.length), abs=6)
    clock = np.array(there["ch"]["t"]) / 1000
    assert clock[0] == pytest.approx(0, abs=1e-3) and np.diff(clock).min() > 0 and clock[-1] < there["time"]


def test_only_the_settings_the_lap_uses_are_listed(bench_session):
    """With measured losses in the drivetrain, the default lap's efficiency, rolling and recovery limit do nothing."""
    model = bench_session.model
    plain = channels.parameter_effects(model.line, model.zones, MIDDLE)["params"]
    losses = {"train": Drivetrain.team("McLaren", "2026-06-14")}
    more = channels.parameter_effects(model.line, model.zones, MIDDLE, lambda car: losses)
    measured = more["params"]
    assert {p["sym"] for p in plain} - {p["sym"] for p in measured} == {"η", "C_rr", "E"}


@pytest.fixture
def own_page(debrief):  # noqa: F811
    d = json.loads(to_json(debrief))
    codes = list(d["telemetry"]["laps"])
    sims = list(d["telemetry"]["sims"].values())
    d["telemetry"]["sims"] = {c: sims[k % len(sims)] for k, c in enumerate(codes)}
    rows = [{"driver": c, "team": d["cars"][c]["team"], "mu": 1.7, "cla": 3.2, "cda": 0.98, "lap_s": 80.0 + k,
             "best_s": 81.5 + k} | {f"{part}{end}": v for part in ("grip", "downforce")
                                    for end, v in (("_pct", 1.0), ("_low", 0.2), ("_high", 1.8))}
            | {"drag_m2": 0.02, "drag_low": 0.0, "drag_high": 0.04} for k, c in enumerate(codes)]
    d["own_cars"] = {"share": 0.9, "guessed_road": False, "shown": codes[0], "rows": rows}
    return d


def test_the_page_shows_each_drivers_car_and_says_what_is_not_known(own_page):
    html = render.page(own_page)
    checker = _Checker()
    checker.feed(html)
    text = " ".join(" ".join(checker.text).split())
    assert not checker.errors and checker.stack == []
    assert set(_embedded(html)["sims"]) == set(own_page["telemetry"]["laps"])
    assert "Each driver's own car" in text and "1.50 s quicker" in text
    assert "90% of their qualifying grip" in text and "hasn't been tested" in text
    assert "battery line doesn't balance" in text
    assert "to this session's corner speeds" not in text and "road's width here is a guess" not in text
    own_page["own_cars"]["guessed_road"] = True
    assert "road's width here is a guess" in render.page(own_page)


def test_a_page_without_own_cars_says_nothing_about_them(debrief):  # noqa: F811
    html = render.page(debrief)
    assert "own car" not in html and "to this session's corner speeds" in html
    assert summary.findings(debrief)
