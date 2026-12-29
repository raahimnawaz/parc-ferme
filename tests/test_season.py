"""One car for every circuit: a shared tyre grip and a downforce for each, found from corner speeds; and the bench that
fits it to practice and tests it on the races."""

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import circuits
from parc_ferme.bench import season as bench
from parc_ferme.core import track as T
from parc_ferme.core.car import Car, G
from parc_ferme.models import grip, season

MASS, RHO = 803.0, 1.17


def speeds(mu, area, radius):
    """The speed [km/h] at which a point mass runs out of grip in turns of these radii, levelling off towards 330."""
    spare = np.maximum(MASS / np.asarray(radius, float) - 0.5 * mu * RHO * area, 0)
    return 3.6 * ((spare / (mu * MASS * G)) ** 3 + (330 / 3.6) ** -6) ** (-1 / 6)


def table(radius):
    """`season.corner_table` of a circuit of simple turns: every car's speed in each."""
    return np.array([[speeds(mu, area, radius) for area in season.WINGS] for mu in season.GRIPS])


def made_up(seed, miss, grip_spread=0.0):
    """A season of 22 circuits with known answers, a grip of 1.8 and downforces around 3.5: the fit's input, and the
    grip and downforce at each circuit."""
    rng = np.random.default_rng(seed)
    known, seen = {}, {}
    for k in range(22):
        radius = np.exp(rng.uniform(np.log(18), np.log(170), rng.integers(6, 12)))
        mu, area = 1.8 * np.exp(grip_spread * rng.normal()), 3.5 * np.exp(0.2 * rng.normal())
        real = speeds(mu, area, radius) + miss * rng.normal(size=len(radius))
        known[f"c{k}"], seen[f"c{k}"] = (mu, area), season.misfit(table(radius), real)
    return seen, pd.DataFrame.from_dict(known, orient="index", columns=["grip", "downforce"])


def test_a_known_grip_and_every_downforce_are_found_without_errors():
    seen, known = made_up(1, miss=0.0)
    found = season.fit(seen)
    assert found.grip == pytest.approx(1.8, rel=0.005)
    assert found.circuits.downforce.to_numpy() == pytest.approx(known.downforce.to_numpy(), rel=0.02)


def test_the_ranges_hold_the_true_values_as_often_as_they_say():
    held, grips = [], []
    for seed in range(12):
        seen, known = made_up(seed, miss=7.0)
        found = season.fit(seen)
        held.append(known.downforce.between(found.circuits.low, found.circuits.high).mean())
        grips.append(found.grip)
    assert 0.70 < np.mean(held) < 0.90  # 80% ranges, 264 of them
    assert np.mean(grips) == pytest.approx(1.8, rel=0.01)


def test_a_circuit_of_slow_corners_stays_near_the_typical_downforce():
    seen, _ = made_up(3, miss=5.0)
    slow, fast = np.array([18.0, 20.0, 25.0, 30.0]), np.array([90.0, 110.0, 130.0, 150.0])
    for name, radius in {"slow": slow, "fast": fast}.items():  # both really run half as much wing again
        seen[name] = season.misfit(table(radius), speeds(1.8, 1.5 * 3.5, radius))
    found = season.fit(seen)
    c = found.circuits
    assert c.downforce["fast"] == pytest.approx(1.5 * 3.5, rel=0.08)
    assert abs(np.log(c.downforce["slow"] / found.downforce)) < abs(np.log(c.downforce["fast"] / found.downforce)) / 2
    assert c.high["slow"] - c.low["slow"] > 2 * (c.high["fast"] - c.low["fast"])


def test_one_car_for_all_misses_by_no_more_than_the_best_single_car():
    seen, _ = made_up(4, miss=6.0)
    found = season.fit(seen, own=())
    total = sum(s.squares for s in seen.values())
    i = np.argmin(np.abs(season.LN_GRIP - np.log(found.grip)))
    j = np.argmin(np.abs(season.LN_WING - np.log(found.downforce)))
    assert np.sqrt(total[i, j] / total.min()) < 1.005
    assert found.circuits.downforce.to_numpy() == pytest.approx(found.downforce)
    assert found.circuits.grip.to_numpy() == pytest.approx(found.grip)


def test_each_circuits_own_grip_is_found_when_it_is_asked_for():
    seen, known = made_up(5, miss=2.0, grip_spread=0.05)
    shared, own = season.fit(seen), season.fit(seen, own=("grip", "downforce"))
    assert shared.grip_spread == 0 and shared.circuits.grip.to_numpy() == pytest.approx(shared.grip)
    drawn, off = np.log(known).std(), np.log(own.circuits[["grip", "downforce"]] / known)
    assert (own.grip_spread, own.downforce_spread) == pytest.approx((drawn.grip, drawn.downforce), rel=0.2)
    assert off.grip.std() < drawn.grip / 2 and off.downforce.std() < drawn.downforce / 3
    assert own.miss == pytest.approx(2.0, rel=0.2) and shared.miss > own.miss


def test_the_speed_table_is_the_lap_sims(monkeypatch):
    monkeypatch.setattr(season, "GRIPS", np.array([1.5, 1.9]))
    monkeypatch.setattr(season, "WINGS", np.array([2.0, 3.0, 4.5]))
    a = np.linspace(0, 2 * np.pi, 1600, endpoint=False)
    line = T.build("oval", 450 * np.cos(a), 160 * np.sin(a), ds=2.0)
    zones, windows = np.abs(line.kappa) < 1 / 800, {1: 0.0, 2: 0.13, 3: 0.5}
    kph = season.corner_table(line, zones, Car(fuel_kg=35.0), windows)
    assert kph.shape == (2, 3, 3)
    car = Car(fuel_kg=35.0, mu=1.9, cla_corner=3.0)
    assert kph[1, 1] == pytest.approx(3.6 * grip.sim_corner_minima(line, car, zones, windows).to_numpy())


def test_the_misfit_between_two_modelled_cars_is_read_off_a_smooth_curve():
    radius = np.array([20.0, 40.0, 80.0, 140.0])
    real = speeds(1.75, 3.2, radius)
    seen = season.misfit(table(radius), real)
    i, j = np.argmin(np.abs(season.LN_GRIP - np.log(1.83))), np.argmin(np.abs(season.LN_WING - np.log(2.9)))
    mu, area = np.exp(season.LN_GRIP[i]), np.exp(season.LN_WING[j])
    assert seen.corners == 4
    assert seen.squares[i, j] == pytest.approx(np.sum((speeds(mu, area, radius) - real) ** 2), rel=1e-3)


def test_the_car_at_a_circuit_has_its_own_downforce_and_elsewhere_the_typical_one():
    seen, _ = made_up(6, miss=5.0)
    found, start = season.fit(seen), Car(fuel_kg=35.0, cda_straight=0.98)
    here, elsewhere = found.at("c3", start), found.at("unseen", start)
    assert (here.mu, here.cla_corner) == (found.grip, found.circuits.downforce["c3"])
    assert (elsewhere.mu, elsewhere.cla_corner) == (found.grip, found.downforce)
    assert here.cda_straight == elsewhere.cda_straight == 0.98 and here.fuel_kg == 35.0


def test_the_fit_reads_no_session_it_is_scored_on():
    fitted = [key for keys in bench.PRACTICE.values() for key in keys]
    assert len(set(fitted)) == len(fitted)
    # Spielberg's battery use stays unread until S9's next test there has run.
    assert set(bench.PRACTICE) == set(bench.RACES) == {*circuits.SESSIONS, "Barcelona"} - {"Spielberg"}
    raced = {key for keys in circuits.SESSIONS.values() for key in keys}
    assert not (raced | {bench.RACES["Barcelona"], circuits.QUALIFYING}) & set(fitted)
    assert all(race == circuits.SESSIONS[name][0] for name, race in bench.RACES.items() if name != "Barcelona")


def test_a_cars_miss_is_read_off_the_grid():
    radius = np.array([20.0, 40.0, 80.0, 140.0])
    real = speeds(1.75, 3.2, radius)
    off = speeds(1.812, 2.937, radius) - real  # a car between the grid's
    seen = season.misfit(table(radius), real)
    assert bench.miss(seen, 1.812, 2.937) == pytest.approx(np.sqrt(np.mean(off ** 2)), rel=1e-3)


def test_the_races_level_comes_from_the_other_races():
    rng, seen, cars = np.random.default_rng(8), {}, {}
    for k in range(8):  # every race has 4% more grip than the car, but the last has 20%
        radius = np.exp(rng.uniform(np.log(18), np.log(150), 9))
        area = 3.5 * np.exp(0.2 * rng.normal())
        seen[k] = season.misfit(table(radius), speeds(1.8 * (1.2 if k == 7 else 1.04), area, radius))
        cars[k] = Car(mu=1.8, cla_corner=area)
    assert bench.level(seen, cars, left_out=7) == pytest.approx(1.04, abs=0.002)
    assert bench.level(seen, cars, left_out=0) > 1.05


AT = np.arange(-148.5, 150, 3.0)  # the slices around a corner


def corner(circuit, number, lowest_kph, error):
    """The slices of a corner taken at `lowest_kph`, and a car this much [km/h] off the real speed in each."""
    real = lowest_kph + 60 - 60 * np.exp(-(AT / 60) ** 2)
    return pd.DataFrame({"circuit": circuit, "corner": number, "lowest_kph": lowest_kph, "from_apex_m": AT,
                         "real_kph": real, "one": real + error})


def test_leaving_slow_corners_is_scored_60_m_after_them():
    slow = corner("A", 1, 80.0, np.where((AT > 50) & (AT < 70), 12.0, 90.0))
    beside = corner("A", 2, 180.0, 50.0)  # a fast corner 100 m from a slow one, whose slices reach its low speeds
    beside.loc[AT > 90, "real_kph"] = 80.0
    found = bench.leaving(pd.concat([slow, beside, corner("B", 1, 180.0, 50.0)]), ["one"])
    assert found.one.to_dict() == {"A": pytest.approx(12.0)}


def test_arriving_at_fast_corners_is_scored_over_the_whole_way_in():
    """Too fast on the approach and too slow at turn-in, by as much: the two mustn't cancel."""
    swing = np.where(AT < -60, 12.0, np.where(AT < -15, -12.0, 90.0))
    found = bench.arriving(pd.concat([corner("A", 1, 200.0, swing), corner("A", 2, 80.0, 50.0),
                                      corner("B", 1, 100.0, 50.0)]), ["one"])
    assert found.one.to_dict() == {"A": pytest.approx(12.0)}


def test_the_rules_count_circuits():
    names = [f"c{k}" for k in range(21)]
    misses = pd.DataFrame({"wing": [7.0] * 16 + [9.0] * 5, "one": [8.0] * 15 + [6.0] * 6, "barcelona": 8.5}, names)
    exits = pd.DataFrame({"wing": 10.0, "barcelona": [20.0] * 14 + [5.0] * 7}, names)
    entries = pd.DataFrame({"wing": 10.0, "barcelona": [20.0] * 12 + [5.0] * 4}, names[:16])
    area = pd.DataFrame({"practice": 3.0, "race": [3.2] * 15 + [3.5] * 6}, names)
    held = bench.verdicts(misses, exits, entries, area)
    assert held["count"].tolist() == [16, 16, 15, 14, 15, 12] and held["of"].tolist() == [21] * 5 + [16]
    assert held["needed"].tolist()[1:] == [15] * 4 + [12]
    assert held.holds.tolist()[1:] == [True, True, False, True, True]


def test_every_version_is_scored_on_the_race_it_drove():
    """Three races of simple turns. One draw's cars, and what each one's miss should come to."""
    radius = {"A": np.array([20.0, 60.0, 140.0]), "B": np.array([25.0, 45.0, 110.0]), "C": np.array([18.0, 80.0])}
    real, seen, cars, track = {}, {}, {}, {}
    for k, (n, r) in enumerate(radius.items()):
        real[n] = speeds(1.8 * 1.04, 3.0 + k, r)  # the races have 4% more grip than the cars
        seen[n] = season.misfit(table(r), real[n])
        cars[n], track[n] = Car(mu=1.8, cla_corner=3.0 + k), Car(mu=1.8 * 1.04, cla_corner=3.0 + k)
    found = bench.compared(seen, cars, track, Car(mu=2.0, cla_corner=2.3))
    off = {n: np.sqrt(np.mean((speeds(2.0, 2.3, r) - real[n]) ** 2)) for n, r in radius.items()}
    assert found.carried.to_dict() == pytest.approx(off, rel=0.01)
    assert found[["track", "level"]].to_numpy().max() < 0.3 and found.own.max() < 0.4  # the grid's own step
    assert found.practice_m2.tolist() == [3.0, 4.0, 5.0]
    assert found.grip.tolist() == [1.8] * 3 and found.race_grip.iloc[0] == pytest.approx(1.8 * 1.04, rel=0.02)


def test_a_circuit_with_a_guessed_road_doesnt_shape_the_car():
    radius = np.array([20.0, 60.0, 140.0])
    saved = {n: {"tables": {0: table(radius), 1: table(1.1 * radius)}, "target": speeds(1.8, 3.5, radius)}
             for n in ("Spa", "Baku", "Las Vegas", "Singapore", "Monza")}
    assert list(bench.fitted(saved, 0)) == ["Spa", "Monza"]
    assert bench.fitted(saved, 0)["Spa"].squares.min() < bench.fitted(saved, 1)["Spa"].squares.min()
    assert set(bench.COUNTED) == set(bench.RACES) - {"Barcelona", "Baku", "Las Vegas", "Singapore"}


def test_a_corner_with_a_guessed_road_is_left_out():
    seen = pd.DataFrame({"corner": [4, 5, 9, 10], "v": [30.0, 40.0, 50.0, 60.0]})
    found = grip.CornerSpeeds(pd.DataFrame(), seen, seen, dict.fromkeys((4, 5, 9, 10), 3.0))
    kept = bench.measured_corners("Yas Marina", found)
    assert kept.target.to_dict() == {4: 30.0, 10: 60.0} and kept.apex == {4: 3.0, 10: 3.0}
    assert list(bench.measured_corners("Monza", found).target.index) == [4, 5, 9, 10]
    rows = pd.DataFrame({"circuit": ["Yas Marina", "Yas Marina", "Monza"], "corner": [5, 4, 5]})
    assert bench.measured_rows(rows).index.tolist() == [1, 2]


def test_a_race_on_a_guessed_road_is_driven_but_nothing_is_learned_from_it():
    radius = {"A": [20.0, 60.0, 140.0], "B": [25.0, 45.0, 110.0], "C": [18.0, 80.0, 150.0], "Baku": [22.0, 50.0, 130.0]}
    more = dict.fromkeys(radius, 1.04) | {"Baku": 1.3}
    seen = {n: season.misfit(table(np.array(r)), speeds(1.8 * more[n], 3.5, np.array(r))) for n, r in radius.items()}
    cars = dict.fromkeys(radius, Car(mu=1.8, cla_corner=3.5))
    found = bench.compared(seen, cars, cars, Car(mu=2.0, cla_corner=2.3))
    assert found.races_over_practice.to_numpy() == pytest.approx(1.04, abs=0.002)
    assert found.race_grip.to_numpy() == pytest.approx(1.8 * 1.04, rel=0.01)
    assert found.race_m2.isna().to_dict() == {"A": False, "B": False, "C": False, "Baku": True}
    assert found.race_m2.dtype == float
    assert found.carried.notna().all()


@pytest.mark.parametrize("by_speed", [False, True])
def test_a_made_up_season_has_misses_of_the_size_asked_for(by_speed):
    rng = np.random.default_rng(1)
    tables = {k: table(np.exp(rng.uniform(np.log(18), np.log(150), 10))) for k in range(22)}
    truth = season.SeasonCar(1.8, (1.7, 1.9), 3.5, 0.0, 0.2, 7.0, pd.DataFrame())
    seen, known = bench.imagined(tables, truth, 3, by_speed)
    off = [seen[k].squares.min() for k in tables]
    assert np.log(known / 3.5).std() == pytest.approx(0.2, rel=0.4)
    assert 0 < np.sqrt(np.sum(off) / 220) < 7.5  # the best car for each circuit takes up some of it
    found = season.fit(seen)
    assert found.miss == pytest.approx(7.0, rel=0.25) and found.grip == pytest.approx(1.8, rel=0.04)


def test_a_made_up_season_says_whether_its_truth_was_found():
    rng = np.random.default_rng(2)
    tables = {k: table(np.exp(rng.uniform(np.log(18), np.log(150), 10))) for k in range(12)}
    truth = season.SeasonCar(1.8, (1.7, 1.9), 3.5, 0.0, 0.2, 5.0, pd.DataFrame())
    found = pd.DataFrame([bench.recovered(tables, truth, grows, seed) for grows in (False, True) for seed in (0, 1)])
    assert found.errors.tolist() == ["one size"] * 2 + ["grow with speed"] * 2
    assert found.grip.to_numpy() == pytest.approx(1.8, rel=0.05) and found.downforce_held.between(0.3, 1).all()
    assert found.grip_held.dtype == bool and (found.downforce_off < 0.2).all()
