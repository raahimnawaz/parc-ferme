from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench import s9_backwards as back
from parc_ferme.laps import LAP_KEY
from parc_ferme.sim.barcelona import load_setup
from parc_ferme.sim.barcelona_energy import REFERENCE_FUEL
from parc_ferme.sim.energy_session import LapSession
from parc_ferme.sim.optimal_energy import EnergyLap

SETUP = Path(__file__).parent/"fixtures/barcelona-race.npz"
DRAG, RECHARGE = .95, 6.5
LATE = list(back.STRETCHES).index(back.LATE)


@pytest.fixture(scope="module")
def world():
    """A race session, one lap solved under it, and 12 laps by four drivers of two teams who all drove that lap."""
    setup = load_setup(SETUP)
    free = EnergyLap(*setup, REFERENCE_FUEL, setup[0].reference_age).solve(DRAG, 6.)[1]
    length = float(sum(setup[0].path.section_lengths_m))
    x = np.arange(0., length, 10.)
    session = LapSession(False, length, x, np.interp(x, free.distance_m, free.entry_kph),
                         np.interp(x, free.distance_m, free.ice_kw > 399.) > .5)
    lap = EnergyLap(*setup, REFERENCE_FUEL, setup[0].reference_age, session=session).solve(DRAG, RECHARGE)[1]
    rng, samples = np.random.default_rng(3), []
    for number in range(12):
        t = np.arange(rng.uniform(0., .27), lap.dt_s.sum() + .5, .27)   # the feed's rate
        place = np.interp(t, np.r_[0., lap.dt_s.cumsum()], np.r_[lap.distance_m, length])
        samples.append(pd.DataFrame(dict(
            driver_number=number % 4, lap_number=30 + number, driver=f"D{number % 4}", team=f"T{number % 2}", t=t,
            path_m=place, v=0., throttle=np.where(session.measured(place)[1], 100., 20.))))
    samples = back.driven(pd.concat(samples, ignore_index=True), lap, rng)
    return setup, session, lap, samples, back.lap_steps(samples, session, setup)


def test_driven_laps_show_the_solved_speed_in_whole_kph(world):
    _, session, lap, samples, _ = world
    kph = 3.6*samples.v
    assert np.allclose(kph, np.rint(kph))
    solved = np.interp(samples.path_m, lap.distance_m, lap.entry_kph, period=session.length_m)
    assert np.median(np.abs(kph - solved)) < 1.5   # rounding plus a few metres of position error
    assert samples.groupby(LAP_KEY).size().min() > 250


def test_steps_stop_where_a_laps_samples_do(world):
    setup, session, _, samples, steps = world
    assert steps.groupby(["driver", "lap"]).size().between(100, 115).all()
    middle = samples[samples.path_m.between(1000., 3000.)]
    x = back.lap_steps(middle, session, setup).x
    assert x.min() >= 1020. and x.max() <= 2980.


def test_a_step_the_flaps_open_in_counts_the_share_of_it_they_are_shut(world):
    _, session, _, _, steps = world
    shut = steps.groupby("x").shut_m2.first()/session.wing_gap_m2
    for opens in session.wings()[:, 0]:
        step = back.STEP_M*(opens//back.STEP_M + .5)
        assert shut[step] == pytest.approx(opens/back.STEP_M % 1., abs=.05)
        assert shut[step + back.STEP_M] == 0.


def test_the_fia_limit_by_speed_place_and_session(world):
    _, race, *_ = world
    qualifying = LapSession(True, race.length_m, race.distance_m, race.speed_kph, race.full_throttle)
    v = np.array([250., 300., 330., 342., 350.])/3.6
    clear, sector = np.full(5, 100.), np.full(5, float(race.on_path(1000.)))
    assert np.allclose(back.limit_kw(race, v, clear), [350., 300., 150., 60., 0.])
    assert np.allclose(back.limit_kw(race, v, sector), [250., 250., 150., 60., 0.])
    assert np.allclose(back.limit_kw(qualifying, v, sector), [350., 350., 350., 260., 100.])


def test_known_drag_and_battery_come_back_from_the_speeds(world):
    _, session, lap, _, steps = world
    drag = back.anchored_drag(steps, session, 400.)
    assert drag.to_numpy() == pytest.approx(DRAG, abs=.03)
    assert list(drag.index) == ["T0", "T1", "field"]
    used = back.use_by_step(steps, back.battery_kw(steps, 400., drag["field"], session.losses), session)
    kw, share = back.measured_split(used)
    middle = lap.distance_m + lap.ds_m/2
    x = share.index.to_numpy()
    seconds = used.dt_s.sum().to_numpy()
    solved = np.interp(x, middle, lap.electric_kw)
    true = [np.average(solved[i], weights=seconds[i]) for i in (back.inside(x, [s]) for s in back.STRETCHES.values())]
    assert np.abs(kw - true).mean() < 12.
    assert kw[LATE] == pytest.approx(true[LATE], abs=20.)


def test_battery_by_step_follows_the_lap_that_was_driven(world):
    _, session, lap, _, steps = world
    used = back.use_by_step(steps, back.battery_kw(steps, 400., DRAG, session.losses), session)
    table = back.by_step(used, lap)
    pit = table.loc[100.:560.]   # full throttle all the way
    assert len(pit) == 12 and (pit.used_kw - pit.optimum_kw).abs().median() < 15.


def test_engine_makers_with_two_drivers_get_their_own_reading(world, monkeypatch):
    _, session, lap, _, steps = world
    teams = {"D0": "McLaren", "D2": "Williams", "D1": "Haas F1 Team", "D3": "Audi"}
    solved = dict(recharge_mj=6., matched=True, optimum_s=80., cost_s=.01, pit_cost_s=.004, optimum=lap,
                  optimum_kw=np.zeros(len(back.STRETCHES)))
    monkeypatch.setattr(back, "split_cost", lambda job: solved)
    with ThreadPoolExecutor(1) as pool:
        _, split, costs, profiles, _ = back.measure(
            SETUP, {"race": session}, {"race": steps.assign(team=steps.driver.map(teams))}, (400.,), pool, detail=True)
    laps = costs[costs.who != "draw"].set_index("who").laps
    assert laps["field"] == 12 and laps["Mercedes engine"] == 6
    assert not {"Ferrari engine", "Audi engine"} & set(laps.index)   # one driver each, so already in the driver rows
    own = split[split.who == "Mercedes engine"]
    assert (own.low <= own.used_kw + 1e-6).all() and (own.used_kw <= own.high + 1e-6).all()
    assert set(profiles.who) == {"field", "Mercedes engine"}


def test_the_speed_trap_and_the_feed_agree_on_a_lap_that_was_driven(world):
    _, _, lap, samples, _ = world
    first, trap = np.interp([back.STRETCHES[back.LATE][0], back.TRAP_M], lap.distance_m, lap.entry_kph)
    laps = samples.groupby(LAP_KEY)[["driver"]].first().reset_index()
    laps["team"] = laps.driver.map({"D0": "McLaren", "D2": "Williams", "D1": "Haas F1 Team", "D3": "Audi"})
    laps["st_speed"] = np.where(laps.lap_number == laps.lap_number.min(), np.nan, trap)   # one lap has no reading
    table = back.trap_gains(laps, samples, {"Mercedes engine": lap}).set_index("driver")
    assert table.laps.to_dict() == {"D0": 2, "D1": 3, "D2": 3, "D3": 3}
    assert table.trap_kph.to_numpy() == pytest.approx(trap - first, abs=1.)
    assert table.feed_kph.to_numpy() == pytest.approx(trap - first, abs=1.)
    assert table.optimum_kph[["D0", "D2"]].to_numpy() == pytest.approx(trap - first, abs=.01)
    assert table.optimum_kph[["D1", "D3"]].isna().all()   # no best plan solved for their engine makers


def test_a_stronger_engine_needs_more_drag_and_leaves_less_battery(world):
    _, session, _, _, steps = world
    weak, strong = (back.anchored_drag(steps, session, kw)["field"] for kw in (380., 430.))
    assert .08 < strong - weak < .20
    used = [back.battery_kw(steps, 400., d, session.losses)[steps.full].mean() for d in (.9, 1.)]
    assert used[1] > used[0]   # more drag for the same speed takes more battery


def test_the_optimums_own_split_costs_nothing_and_a_later_one_does(world, monkeypatch):
    monkeypatch.setattr(back, "RECHARGE_MJ", {"race": (6., 7.)})   # enough to bracket the match, and half the solves
    _, session, _, _, steps = world
    everywhere = back.use_by_step(steps, np.zeros(len(steps)), session)
    _, share = back.measured_split(everywhere)
    first = back.split_cost((SETUP, session, 400., DRAG, (np.full(len(back.STRETCHES), 135.), share)))
    own = back.split_cost((SETUP, session, 400., DRAG, (first["optimum_kw"], share)))
    assert own["matched"] and own["recharge_mj"] == pytest.approx(first["recharge_mj"], abs=.15)
    assert -.002 < own["cost_s"] < .004 and -.002 < own["pit_cost_s"] < .004
    late, seconds = first["optimum_kw"].copy(), first["weight"] @ first["optimum"].dt_s
    late[LATE] += 60.
    late[LATE - 1] -= 60.*seconds[LATE]/seconds[LATE - 1]   # the same energy, spent later on the straight
    moved = back.split_cost((SETUP, session, 400., DRAG, (late, share)))
    assert moved["cost_s"] > own["cost_s"] + .003
    assert own["pit_cost_s"] + .003 < moved["pit_cost_s"] < moved["cost_s"] + .001   # fewer stretches held, less lost
    t, weight = moved["held"].dt_s.to_numpy(), moved["weight"][LATE]
    assert weight @ (moved["held"].electric_kw*t)/(weight @ t) == pytest.approx(late[LATE], abs=3.)
