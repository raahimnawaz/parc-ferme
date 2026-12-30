"""The 2026 circuit table, and the bench that drives Barcelona's car on every circuit."""

import pickle
from dataclasses import replace
from importlib.resources import files
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import circuits as bench
from parc_ferme.bench import slices
from parc_ferme.bench.fake import GEARING, render
from parc_ferme.circuit import TUMFTM_NAMES
from parc_ferme.core import road
from parc_ferme.core import track as T
from parc_ferme.core.car import Car, air_density, race_car, race_rules, rules
from parc_ferme.models import grip
from parc_ferme.models.battery import recharge_limit
from parc_ferme.sim.drivetrain import DRAG
from parc_ferme.sim.lapsim import simulate, straight_zones
from parc_ferme.sim.model import CircuitModel
from parc_ferme.sim.pedal import Pedal

TABLE = rules()["circuits"]
IN_THE_RULES = {"15", "19"}  # Barcelona and Spielberg


def test_every_race_of_2026_has_a_length_and_zones():
    assert len(TABLE) == 21 and not IN_THE_RULES & set(TABLE)
    assert IN_THE_RULES | set(TABLE) <= set(rules()["active_aero"]["zones"])
    assert {"15"} | set(TABLE) <= set(rules()["fia_map"])  # Spielberg's length is the centreline database's
    # Barcelona's Overtake lines are distances on the FIA's map, and its race has the usual recharge limit.
    assert all({"overtake", "recharge_mj"} <= set(rules()["fia_map"][key]) for key in ("19", *TABLE))
    keys = [key for pair in bench.SESSIONS.values() for key in pair if key is not None]
    assert len(bench.SESSIONS) == 22 and len(set(keys)) == len(keys) == 43  # Interlagos had a wet qualifying


@pytest.mark.parametrize("key", sorted(TABLE, key=int))
def test_a_circuits_numbers_are_possible(key):
    c = TABLE[key]
    assert 3300 < c["length_m"] < 7100  # Monaco's 3,337 m to Spa's 7,004
    assert int(key) in TUMFTM_NAMES or 9 < c["width_m"] <= 15
    assert (key == "22") == (not c["zones"])  # Monaco is the only one without straight mode
    for z in c["zones"]:
        assert 0 < z["opens_m"] < 300 and 0 < z["closes_m"] < 300 and 150 < z["kph"] < 330
    # Zones run in the lap's order, one after another. Only one from the last corner to the first may cross the line.
    spans = sorted((z["after"], z["before"]) for z in c["zones"])
    across = [s for s in spans if s[0] > s[1]]
    assert len(across) <= 1 and across == spans[len(spans) - len(across):]
    inside = spans[:len(spans) - len(across)]
    assert all(a < b for a, b in inside) and all(p[1] <= q[0] for p, q in zip(inside, inside[1:], strict=False))
    assert not across or not inside or (across[0][1] <= inside[0][0] and inside[-1][1] <= across[0][0])


@pytest.mark.parametrize("key", ["19", *sorted(TABLE, key=int)])
def test_a_circuits_overtake_lines_and_recharge_limit_are_possible(key):
    c = rules()["fia_map"][key]
    (detect, before), (activate, past) = c["overtake"]
    assert 1 <= detect <= activate <= 22 and abs(before) < 150 and abs(past) < 150
    assert detect < activate or before < past
    assert c["recharge_mj"] in (7.0, 8.0, 8.5)  # FIA C5.2.10


def test_a_race_has_the_recharge_limit_the_fia_gave_it():
    usual = rules()
    assert usual["power_unit"]["harvest_per_lap_mj"] == 8.5
    assert race_rules(39) == usual | {"power_unit": usual["power_unit"] | {"harvest_per_lap_mj": 7.0}}  # Monza
    assert race_rules(15) == race_rules(63) == usual  # Barcelona, and a circuit that isn't in 2026


def test_a_races_car_has_its_circuits_limit_and_the_days_air():
    air = dict(pressure=[985.0, 986.0, 991.0], air_temperature=[24.0, 25.0, 27.0], humidity=[50.0, 48.0, 40.0])
    monza = SimpleNamespace(meta={"circuit_key": 39}, weather=pd.DataFrame(air))
    car = race_car(monza, 20.0, mu=1.6)
    assert car == Car(fuel_kg=20.0, rho=air_density(986.0, 25.0, 48.0), mu=1.6, rules=race_rules(39))
    assert recharge_limit(car) == 7.5  # Overtake's 0.5 MJ on top


def test_the_drawn_corners_are_numbered_without_gaps():
    drawn = {key: [n for n, *_ in c["corners"]] for key, c in TABLE.items() if "corners" in c}
    assert drawn == {"153": list(range(1, 23)), "12": list(range(1, 16))}


def test_a_new_circuits_zones_are_measured_from_its_corners():
    """Monza, on a round lap of its length with made-up corners. The flaps are half open `half_open_s` past the FIA's
    line. A zone ends 150 m before the next corner, or where the FIA ends it if that is earlier: 275 m before T11."""
    a = np.linspace(0, 2 * np.pi, 4000, endpoint=False)
    radius = TABLE["39"]["length_m"] / (2 * np.pi)
    corners = {n: 480.0 * n for n in range(1, 12)}
    zones = {tuple(z): (start, end) for z, start, end in
             straight_zones(T.build("circle", radius * np.cos(a), radius * np.sin(a)), corners, 39)}
    late = rules()["active_aero"]["half_open_s"]
    assert list(zones) == [(11, 1), (3, 4), (7, 8), (10, 11)]
    assert zones[11, 1] == pytest.approx((corners[11] + 249 + late * 272 / 3.6, corners[1] - 150))
    assert zones[10, 11] == pytest.approx((corners[10] + 136 + late * 266 / 3.6, corners[11] - 275))


def square(side=500.0, radius=60.0):
    """A square lap with four equal corners."""
    a = np.linspace(0, np.pi / 2, 60)
    points, at = [], np.zeros(2)
    for k in range(4):
        c, s = np.cos(k * np.pi / 2), np.sin(k * np.pi / 2)
        turn = np.array([[c, -s], [s, c]])
        straight = np.c_[np.linspace(0, side, 100, endpoint=False), np.zeros(100)]
        arc = np.c_[side + radius * np.sin(a), radius * (1 - np.cos(a))]
        points.append(at + np.r_[straight, arc[:-1]] @ turn.T)
        at = at + arc[-1] @ turn.T
    x, y = np.concatenate(points).T
    return T.build("square", x, y)


@pytest.fixture(scope="module")
def field():
    """A field of three equal cars, two laps each, on the square, as a session and the model of its road."""
    track, car = square(), Car(fuel_kg=35.0, mu=1.6, cla_corner=2.4)
    middle = [(k + 1) * 500 + (k + 0.5) * 60 * np.pi / 2 for k in range(4)]
    model = SimpleNamespace(reference=track, line=track, zones=np.zeros(len(track.s), bool),
                            corner_s=dict(enumerate(middle, 1)),
                            corner_fraction={n: s / track.length for n, s in enumerate(middle, 1)})
    lap = simulate(track, car, model.zones)
    rng, start = np.random.default_rng(3), pd.Timestamp("2026-03-01 14:00", tz="UTC")
    data, places, laps = [], [], []
    for number in (1, 2, 3):
        for n in (1, 2):
            cd, loc = render(lap, GEARING, start, number, np.array([0.2, 0.24, 0.28]), rng)
            data.append(cd)
            places.append(loc)
            laps.append({"driver_number": number, "driver": "ABC"[number - 1], "team": "one", "lap_number": n,
                         "date_start": start, "lap_time": lap.lap_time, "green": True})
            start += pd.Timedelta(seconds=lap.lap_time)
    session = SimpleNamespace(car_data=pd.concat(data, ignore_index=True),
                              location=pd.concat(places, ignore_index=True))
    return SimpleNamespace(session=session, laps=pd.DataFrame(laps), model=model, car=car, lap=lap)


def test_the_fields_corner_speeds_are_read_at_its_apexes(field):
    speeds = grip.corner_speeds(field.session, field.laps, field.model)
    assert list(speeds.target.index) == [1, 2, 3, 4] == list(speeds.apex)
    windows = speeds.on(field.model)
    simulated = grip.sim_corner_minima(field.model.line, field.car, field.model.zones, windows)
    # The feed's samples are a few metres apart, so the slowest one is a little faster than the slowest point.
    assert speeds.target.to_numpy() == pytest.approx(simulated.to_numpy(), rel=0.01)


def test_one_number_of_grip_is_found_again(field):
    windows = field.model.corner_fraction
    target = grip.sim_corner_minima(field.model.line, field.car, field.model.zones, windows)
    start = Car(fuel_kg=35.0, mu=1.2, cla_corner=2.4)
    found = bench.best_grip(field.model, start, windows, target)
    assert found.mu == pytest.approx(1.6, rel=1e-3) and found.cla_corner == 2.4


def test_one_car_is_found_again_from_every_circuit_but_the_one_it_is_scored_on(field, tmp_path):
    start = Car(fuel_kg=35.0, mu=1.2, cla_corner=1.0)
    for name, radius in zip(bench.SESSIONS, (40.0, 90.0, 150.0), strict=False):
        line = square(radius=radius)
        model = SimpleNamespace(line=line, zones=np.zeros(len(line.s), bool))
        windows = field.model.corner_fraction
        target = grip.sim_corner_minima(line, field.car, model.zones, windows)
        (tmp_path / f"{name}-road-3.pkl").write_bytes(pickle.dumps((model, windows, target, {"frozen": start})))
    found = bench.shared(tmp_path, "road", 3)
    assert found.circuit.tolist() == list(bench.SESSIONS)[:3] and (found.seed == 3).all()
    assert found.mu.to_numpy() == pytest.approx(field.car.mu, rel=0.01)
    assert found.cla.to_numpy() == pytest.approx(field.car.cla_corner, rel=0.03)
    assert found[["left_out", "all"]].to_numpy().max() < 0.2


def test_one_circuit_has_no_others_to_fit_a_car_to(field, tmp_path):
    """`circuits OUT 4 Monza` in a new folder."""
    m, windows = field.model, field.model.corner_fraction
    target = grip.sim_corner_minima(m.line, field.car, m.zones, windows)
    saved = (m, windows, target, {"frozen": field.car})
    (tmp_path / "Monza-road-0.pkl").write_bytes(pickle.dumps(saved))
    found = bench.shared(tmp_path, "road", 0)
    assert found.empty and list(found) == ["circuit", "case", "seed", "mu", "cla", "left_out", "all"]


def test_a_run_of_one_circuit_keeps_the_others_rows(tmp_path):
    def rows(value, *circuits):
        return pd.DataFrame({"circuit": circuits, "asked_m2": value})

    path = tmp_path / "asked.csv"
    assert len(bench.keep(rows(1.0, "Monza", "Suzuka"), path, list(bench.SESSIONS))) == 2
    merged = bench.keep(rows(np.inf, "Monza"), path, ["Monza"])
    assert dict(zip(merged.circuit, merged.asked_m2, strict=True)) == {"Suzuka": 1.0, "Monza": np.inf}
    pd.testing.assert_frame_equal(pd.read_csv(path), merged)


def test_the_slices_show_where_in_the_corner_a_wrong_car_is_wrong(field, tmp_path, monkeypatch):
    """The field's own car matches in every slice. One that puts down half the power matches at the apex and is slow
    out of the corner."""
    monkeypatch.setattr(slices, "MIN_SAMPLES", 1)  # six laps, where a race has hundreds
    monkeypatch.setattr(bench, "SESSIONS", {"square": (1, None)})
    monkeypatch.setattr(bench, "Session", lambda key: field.session)
    monkeypatch.setattr(bench.warmup, "laps", lambda session: field.laps)
    m = field.model
    model = CircuitModel(m.reference, m.line, m.line, m.corner_s, m.corner_fraction, m.zones, {})
    parts = {}
    for case, car in {"right": field.car, "weak": replace(field.car, driveline_eff=0.5)}.items():
        for seed in bench.SEEDS:
            saved = (model, None, None, {"frozen": car})
            (tmp_path / f"square-{case}-{seed}.pkl").write_bytes(pickle.dumps(saved))
        sliced = bench.slice_corners("square", case, tmp_path)
        rows = pd.concat([pd.DataFrame({"circuit": "square", "corner": [1, 2, 3, 4], "case": road,
                                        "observed_kph": 100.0, "frozen_kph": v})
                          for road, v in {"road": 95.0, "settled": 98.0}.items()])
        asked = pd.DataFrame({"circuit": "square", "corner": [1, 2, 3, 4], "case": "road", "asked_m2": 2.4})
        parts[case] = bench.corners(rows, sliced, asked)
    assert parts["right"][list(slices.PHASES)].abs().to_numpy().max() < 3
    assert parts["weak"].apex.abs().max() < 3 and parts["weak"].away.max() < -10
    assert parts["weak"].road.tolist() == [-5.0] * 4 and parts["weak"].lowest_kph.tolist() == [100.0] * 4
    assert parts["weak"].settled.tolist() == [-2.0] * 4 and parts["weak"].now.isna().all()
    assert parts["weak"].race_asks_m2.tolist() == [2.4] * 4 and parts["weak"].quali_asks_m2.isna().all()


def test_each_corner_asks_for_the_downforce_the_field_has(field, tmp_path):
    """However much the frozen car has. A corner no downforce could make that fast asks for an endless amount."""
    m, true, windows = field.model, field.car, field.model.corner_fraction
    target = grip.sim_corner_minima(m.line, true, m.zones, windows)
    target.loc[4] = 200.0
    for seed in bench.SEEDS:
        saved = (m, windows, target, {"frozen": replace(true, cla_corner=1.0 + 0.2 * seed)})
        (tmp_path / f"square-road-{seed}.pkl").write_bytes(pickle.dumps(saved))
    asked = bench.downforce_asked("square", "road", tmp_path).set_index("corner").asked_m2
    np.testing.assert_allclose(asked[[1, 2, 3]], true.cla_corner, rtol=0.01)
    assert asked[4] == np.inf
    assert bench.downforce_asked("round", "road", tmp_path) is None


def test_spielbergs_battery_use_is_not_read_to_time_its_lines(field, tmp_path, monkeypatch):
    """It stays unread until S9's next test there. The default lap needs none of it."""
    monkeypatch.setattr(bench, "SESSIONS", {"Spielberg": (1, None)})
    monkeypatch.setattr(bench, "Session", lambda key: field.session)
    monkeypatch.setattr(bench.warmup, "laps", lambda session: field.laps)
    monkeypatch.setattr(bench, "measure", lambda *_: pytest.fail("read"))
    for case in ("road", "settled"):
        for seed in bench.SEEDS:
            saved = (field.model, None, None, {"frozen": field.car})
            (tmp_path / f"Spielberg-{case}-{seed}.pkl").write_bytes(pickle.dumps(saved))
    timed = bench.both_starts("Spielberg", tmp_path)
    assert timed.default_s.to_numpy() == pytest.approx(field.lap.lap_time, rel=1e-3) and timed.measured_s.isna().all()


def test_both_starts_lines_are_timed_with_one_car_driven_both_ways(field, tmp_path, monkeypatch):
    foot = {"pedal": Pedal(0.3, 0.005, 0.25)}
    monkeypatch.setattr(bench, "SESSIONS", {"square": (1, None)})
    monkeypatch.setattr(bench, "Session", lambda key: field.session)
    monkeypatch.setattr(bench.warmup, "laps", lambda session: field.laps)
    monkeypatch.setattr(bench, "measure", lambda *_: SimpleNamespace(on=lambda line, reference, car: foot))
    models = {}
    for case, radius, car in (("road", 60.0, field.car), ("settled", 80.0, replace(field.car, mu=1.0))):
        line = square(radius=radius)
        models[case] = SimpleNamespace(line=line, reference=line, zones=np.zeros(len(line.s), bool))
        for seed in bench.SEEDS:
            saved = (models[case], None, None, {"frozen": car})
            (tmp_path / f"square-{case}-{seed}.pkl").write_bytes(pickle.dumps(saved))
    timed = bench.both_starts("square", tmp_path).groupby("case")[["default_s", "measured_s"]].agg(["min", "max"])
    for case, m in models.items():
        default = simulate(m.line, field.car, m.zones).lap_time
        measured = simulate(m.line, replace(field.car, **DRAG), m.zones, **foot).lap_time
        assert timed.loc[case].tolist() == [default, default, measured, measured] and measured > default


def test_a_road_with_nothing_more_measured_is_not_driven_twice(tmp_path, monkeypatch):
    monkeypatch.setattr(road, "road_path", lambda key: tmp_path / f"road_{key}.csv")
    table = pd.DataFrame({"x_m": [0.0, 1.0], "y_m": 0.0, "width_m": 12.0})
    table.to_csv(tmp_path / "road_1.csv", index=False)
    table.assign(right_up=0.01).to_csv(tmp_path / "road_2.csv", index=False)
    table.assign(right_up=0.01, height_m=3.0).to_csv(tmp_path / "road_3.csv", index=False)
    assert [bench.parts_at("whole", k) for k in (1, 2, 3)] == [None, ("road", "banking"), ("road", "dips", "banking")]
    assert bench.parts_at("now", 1) == () and bench.parts_at("road", 1) == ("road",)


def test_the_rules_need_more_wins_than_luck():
    assert [bench.needed(n) for n in (22, 10, 9, 8)] == [16, 9, 8, 7]


def test_the_grip_a_circuit_needs_is_ranked_against_its_tyres():
    """Every race has a Pirelli sheet, and the bench's circuits are named as they are there."""
    sheets = pd.read_csv(files("parc_ferme.core").joinpath("tyres_2026.csv"), comment="#").set_index("circuit")
    assert set(sheets.index) == set(bench.SESSIONS) | {"Barcelona"}
    assert set(sheets.circuit_key.astype(str)) == IN_THE_RULES | set(TABLE)
    assert sheets.hard.isin([1, 2, 3]).all() and sheets.psi_front.between(22, 31).all()
    needs = pd.concat({"now": pd.DataFrame({"grip_pct": 2.0 * sheets.hard.drop("Barcelona")})})
    found, chance = bench.tyres(needs)
    assert found == pytest.approx(1.0) and chance == pytest.approx(0.36, abs=0.005)


def test_misses_average_the_draws_and_the_rules_count_circuits():
    def drawn(case, circuit, seed, frozen):
        return pd.DataFrame({"case": case, "circuit": circuit, "seed": seed, "corner": [1, 2], "observed_kph": 100.0,
                             "frozen_kph": [100 + frozen, 100 - frozen], "flat_kph": 110.0, "grip_kph": 100.0,
                             "own_kph": 100.0})

    rows = [drawn("now", f"c{i}", seed, 6.0 + 2 * seed) for i in range(8) for seed in (0, 1)]
    rows += [drawn("road", f"c{i}", seed, 5.0 if i else 9.0) for i in range(8) for seed in (0, 1)]
    table = bench.misses(pd.concat(rows, ignore_index=True))
    assert table.loc[("now", "c3"), "frozen"] == pytest.approx(7.0)  # the mean of 6 and 8, not their RMS
    rule = bench.verdicts(table).set_index("rule")
    assert rule.loc["1 now: circuits passed", "count"] == 8
    assert rule.loc["2 now: frozen beats flat", "holds"]
    assert tuple(rule.loc["3 road beats now", ["count", "of", "needed", "holds"]]) == (7, 8, 7, True)


def test_holding_back_is_the_race_against_qualifying_at_the_same_corners():
    race = pd.DataFrame({"case": "now", "circuit": "c", "seed": [0, 0, 0, 1], "corner": [1, 2, 3, 1],
                         "observed_kph": [90.0, 180.0, 50.0, 90.0]})
    quali = pd.DataFrame({"case": "quali", "circuit": "c", "seed": 0, "corner": [1, 2], "observed_kph": [100.0, 200.0]})
    assert bench.held_back(pd.concat([race, quali])).to_dict() == pytest.approx({"c": 10.0})


def test_qualifying_is_scored_on_one_lap_a_driver(monkeypatch):
    laps = pd.DataFrame({"driver_number": [1, 1, 1, 2, 2], "lap_time": [80.0, 78.0, 70.0, 79.0, 81.0],
                         "green": [True, True, False, True, True]}, index=[4, 5, 6, 7, 8])
    monkeypatch.setattr(bench, "Session", lambda key: key)
    monkeypatch.setattr(bench.warmup, "laps", lambda session: laps)
    session, best = bench.best_laps(11303)
    assert session == 11303 and list(best.index[best.green]) == [5, 7]
