"""The test of every driver's profile on their own laps: what is read off a lap, and what each version may know."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import profiles as bench
from parc_ferme.core.car import Car
from parc_ferme.models import profile
from parc_ferme.models.profile import PARTS, Profile
from parc_ferme.sim.lapsim import simulate
from test_profile import KNOWN, POINTS, season


@pytest.fixture(scope="module")
def circuit(bench_session):
    """What `bench.limit_car` saves of a circuit, for the bench track and a car near its limit."""
    model, car = bench_session.model, Car(fuel_kg=8.0, mu=1.9, cla_corner=3.4, rho=1.15)
    held = SimpleNamespace(**vars(model), driven=lambda _: {})
    return {"model": held, "windows": model.corner_fraction, "at": model.corner_fraction,
            "kinds": {"push": {"car": car}}}


def test_a_straight_runs_from_one_slow_corner_to_the_next(circuit):
    """This car takes the bench track's fourth corner nearly flat out, so the straight runs through it."""
    model, car = circuit["model"], circuit["kinds"]["push"]["car"]
    trace = simulate(model.line, car, model.zones).trace
    found = bench.straights(trace.distance.to_numpy() / model.line.length, trace.v_kph.to_numpy())
    slow = [model.corner_fraction[n] for n in (1, 2, 3)]
    begin, end = zip(*found.values(), strict=True)
    assert sorted(begin) == pytest.approx(slow, abs=0.02) and sorted(end) == pytest.approx(slow, abs=0.02)


def test_the_effects_have_the_right_signs(circuit):
    found = bench.effects(circuit).set_index("kind")
    assert (found.loc["corner", "grip"] > 0.4).all() and (found.loc["corner", "downforce"] > 0).all()
    assert (found.loc["straight", "drag"] < -0.02).all() and abs(found.loc["corner", "drag"]).max() < 0.05
    lap = found.loc["lap"]
    assert lap.grip < 0 and lap.downforce < 0 and lap.drag > 0


def test_a_car_is_found_from_the_laps_it_drives(circuit):
    """Cars with known differences drive the lap model. Read like real laps, they give those differences back."""
    effect = bench.effects(circuit)
    known = {"a": (0.02, 0.0, 0.0), "b": (-0.02, 0.05, 0.0), "c": (0.0, -0.05, 0.05), "d": (0.0, 0.0, -0.05)}
    middle, rows = circuit["kinds"]["push"]["car"], []
    for driver, own in known.items():
        car = Profile(np.array(own), None).of(middle)
        rows.append(effect.assign(log=np.log(bench.sim_readings(circuit, car, effect)), driver=driver, team=driver))
    laps = pd.concat(rows, ignore_index=True).assign(round=0, session=0, type="qualifying", part=1)
    sharp = profile.Spreads(**(vars(KNOWN) | {"team": (0.03, 0.08, 0.08), "weekend": (1e-6,) * 3,
                                              "session": {"qualifying": (1e-6,) * 3},
                                              "noise": dict.fromkeys(KNOWN.noise, 2e-4)}))
    found = profile.profiles(laps, sharp, at=0)
    said = np.array([found[driver, driver].mean for driver in known])
    assert said == pytest.approx(np.array(list(known.values())), abs=0.006)


def table(readings):
    """`season`'s readings as laps: two for every car in every part, a little apart, the second one quicker."""
    ids = ["round", "session", "type", "part", "team", "driver"]
    laps = pd.concat([readings.assign(lap_number=n, value=np.exp(readings.log + off * readings.kind.eq("lap")))
                      for n, off in ((1, 0.002), (2, 0.0))], ignore_index=True)
    return laps[[*ids, "lap_number", "kind", "point", "value"]].assign(circuit=laps["round"].map("c{}".format))


TWO = {f"c{k}": POINTS for k in range(2)}  # the effects at two circuits


def test_laps_become_one_reading_for_each_car_and_part():
    readings, _ = season(1, rounds=2)
    laps = table(readings)
    laps.loc[laps.index[3], "value"] *= 0.5  # a glitch of the feed, where the car's other lap is fine
    found = bench.readings(laps, TWO)
    assert len(found) == len(readings) and set(PARTS) <= set(found)
    keys = ["session", "part", "driver", "kind", "point"]
    both = found.merge(readings, on=keys, suffixes=("", "_real"))
    assert both.log.to_numpy() == pytest.approx(both.log_real.to_numpy(), abs=1e-9)


def test_a_car_that_is_slow_on_every_straight_is_no_glitch():
    """Aston Martin's drag puts its cars far behind on every straight. A rule against the field would drop them."""
    readings, _ = season(1, rounds=2)
    dragging = readings.driver.eq("3a") & readings.kind.eq("straight")
    found = bench.readings(table(readings.assign(log=readings.log - 0.12 * dragging)), TWO)
    assert len(found) == len(readings)


def test_a_lap_over_the_sports_own_limit_is_no_push_lap():
    readings, _ = season(1, rounds=2)
    laps, slow = table(readings), readings.driver.iloc[0]
    cruising = laps.driver.eq(slow) & laps.session.eq(0) & laps.kind.eq("lap")
    laps.loc[cruising, "value"] *= 1.10
    found = bench.readings(laps, TWO)
    assert not (found.driver.eq(slow) & found.session.eq(0)).any() and (found.driver.eq(slow)).any()
    assert len(found[found.driver.ne(slow)]) == len(readings[readings.driver.ne(slow)])


@pytest.fixture(scope="module")
def made_up():
    """A season whose qualifyings follow one practice session each, driven by the same cars with more noise."""
    readings, _ = season(4, rounds=8, teams=6)
    practice = readings[readings.part.eq(0)].copy()
    practice["log"] += np.random.default_rng(1).normal(0, 0.004, len(practice))
    practice["type"], practice["session"], practice["tested"] = "practice", practice.session + 100, False
    return pd.concat([readings, practice], ignore_index=True)


BOTH = profile.Spreads(**(vars(KNOWN) | {"session": KNOWN.session | {"practice": (0.006, 0.02, 0.02)}}))


@pytest.mark.parametrize(("where", "changed"), [
    ("in the tested qualifying", {"real"}),
    ("in that weekend's practice", {"weekend", "copy"}),
    ("before it", {"usual", "car", "profile", "early", "weekend"}),
    ("after it", {"usual", "car", "profile", "weekend"})])
def test_each_version_reads_only_what_it_may(made_up, where, changed):
    """One driver is made slower in some of the sessions. Only the versions that may read those change."""
    slower = {"in the tested qualifying": made_up.session.eq(4), "in that weekend's practice": made_up.session.eq(104),
              "before it": made_up.session.lt(4), "after it": made_up.session.between(5, 99)}[where]
    slower &= made_up.driver.eq("1a")
    was, now = (bench.versions(made_up.assign(log=made_up.log - loss * slower * made_up.grip), 4, BOTH)
                for loss in (0.0, 0.05))
    assert {v for v in bench.VERSIONS if not np.allclose(was[v], now[v], atol=1e-12)} == changed


def test_a_profile_is_closer_than_the_middle_car_and_its_own_than_others(made_up):
    said = pd.concat([bench.versions(made_up, k, BOTH) for k in range(8)], ignore_index=True)
    off = bench.misses(said, "circuit")
    assert (off.loc["corner"].profile < off.loc["corner"].field).mean() > 0.8
    assert (off.loc["lap"].profile < off.loc["lap"].field).mean() > 0.8
    assert said.drop_duplicates(["round", "driver"]).others_closer.mean() < 0.35  # by chance, half are


def test_every_driver_is_put_in_their_own_car(circuit, monkeypatch):
    """Five circuits like the bench track, and drivers whose cars differ from the middle one by known amounts. Each
    one's best lap is closer to the lap model in their own car, found at the other circuits, than in the middle car."""
    monkeypatch.setattr(bench, "car_before", lambda saved, name: saved[name]["kinds"]["push"]["car"])
    middle, effect = circuit["kinds"]["push"]["car"], bench.effects(circuit)
    known = {"a": (0.03, 0.0, 0.0), "b": (-0.02, 0.06, 0.05), "c": (0.0, -0.06, 0.05), "d": (-0.01, 0.0, -0.1)}
    driven = {d: bench.sim_readings(circuit, Profile(np.array(own), None).of(middle), effect)
              for d, own in known.items()}
    laps = pd.concat([effect[["kind", "point"]].assign(
        value=v * np.where(effect.kind.eq("lap"), 1 + slower, 1.0), driver=d, team=d, lap_number=n, part=1, round=k,
        circuit=f"c{k}", session=k, type="qualifying", tested=True)
        for k in range(5) for d, v in driven.items() for n, slower in ((1, 0.004), (2, 0.0))], ignore_index=True)
    held = circuit | {"kinds": circuit["kinds"] | {"quali": {"car": middle}}}
    saved, tight = {f"c{k}": held for k in range(5)}, profile.Spreads(
        **(vars(KNOWN) | {"team": (0.03, 0.08, 0.08), "noise": dict.fromkeys(KNOWN.noise, 1e-3)}))
    found = bench.drive(laps, dict.fromkeys(saved, effect), saved, dict.fromkeys(range(5), tight))
    assert len(found) == 5 * 4 * len(effect)
    lap = found[found.kind.eq("lap")]
    assert lap.real.to_numpy() == pytest.approx(lap.driver.map({d: v[-1] for d, v in driven.items()}).to_numpy())
    off = found[["middle", "own"]].sub(found.real, axis=0).pow(2).groupby(found.kind).mean() ** 0.5
    assert (off.own < 0.4 * off.middle).all()


def test_the_rules_count_circuits_and_drivers():
    """Six circuits and four drivers. The profile is right everywhere but at one circuit's corners and for one driver's
    laps. A fifth driver ran once, and the seventh circuit has a guessed road, so neither counts."""
    rows = [(f"c{k}" if k < 6 else bench.GUESSED_ROADS[0], d, kind, n, 0.01 * (i - 1.5) * (1 + n / 9))
            for k in range(7) for i, d in enumerate("abcd") for kind in KNOWN.noise for n in range(1 + (kind != "lap"))]
    rows += [("c0", "once", "corner", 0, 0.05)]
    said = pd.DataFrame(rows, columns=["circuit", "driver", "kind", "point", "real"]).assign(
        round=0, level=100.0, others_closer=0.0, sd=0.01, field=0.0)
    said["profile"] = said.real + 0.02 * (said.circuit.eq("c1") & said.kind.eq("corner"))
    said["profile"] += 0.05 * (said.driver.eq("a") & said.kind.eq("lap"))
    said = said.assign(**{version: said.real + 0.015 for version in ("usual", "car", "early", "weekend", "copy")})
    said.loc[said.circuit.eq("c2"), ["weekend", "copy"]] = np.nan
    said.loc[said.circuit.eq("c3"), "weekend"] = said.real
    said.loc[said.driver.eq("b"), "others_closer"] = 0.6
    found = bench.rules(said)
    found = found.set_index(found.rule.str.split().str[0])
    assert found["count"].to_dict() == {"1a": 5, "1b": 2, "2a": 3, "2b": 4, "3a": 5, "3b": 0, "4": 1, "5a": 84,
                                        "5b": 100, "5c": 75}
    assert found.of.to_dict() == {"1a": 6, "1b": 4, "2a": 4, "2b": 4, "3a": 6, "3b": 6, "4": 5,
                                  "5a": 100, "5b": 100, "5c": 100}
    assert found.holds["5c"] and not found.holds["5b"]


def test_the_table_of_cars_has_every_driver_and_team_with_a_range(made_up):
    """In percent for grip and downforce and in m^2 for drag, at the last circuit, from the tested type of session."""
    table = bench.cars(made_up, KNOWN)
    found = profile.profiles(made_up[made_up.type.eq("qualifying")], profile.learn(
        made_up[made_up.type.eq("qualifying")], KNOWN), at=7)
    assert len(table) == 6 * 3 and set(table.team) == {f"T{k}" for k in range(6)}
    one = table[table.driver.eq("1a")].iloc[0]
    own = found["T1", "1a"]
    assert one.grip == pytest.approx(100 * own.mean[0]) and one.drag == pytest.approx(own.mean[2])
    sd = np.sqrt(np.diag(own.cov))
    assert one.downforce_high - one.downforce_low == pytest.approx(2 * 1.2816 * 100 * sd[1])
    assert table[table.driver.isna()].team.tolist() == [f"T{k}" for k in range(6)]
