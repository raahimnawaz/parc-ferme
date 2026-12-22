from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.s9_sessions import before_braking
from parc_ferme.sim.barcelona import load_setup
from parc_ferme.sim.energy_attribution import exit_speeds
from parc_ferme.sim.energy_session import STRAIGHTS_M, WING_LINES_M, LapSession, inside
from parc_ferme.sim.optimal_energy import BARCELONA_LENGTH_M, EnergyLap

SETUP = Path(__file__).parent/"fixtures/barcelona-race.npz"
FUEL = 35.


@pytest.fixture(scope="module")
def setup():
    return load_setup(SETUP)


@pytest.fixture(scope="module")
def free_lap(setup):
    """A lap without a session: no cut-rate limit, race rules. Its speeds stand in for the measured profile."""
    return EnergyLap(*setup, FUEL, 8.).solve(.95, 6.)[1]


@pytest.fixture(scope="module")
def laps(setup, free_lap):
    """Each session solved once: (session, model, stats, trace)."""
    length = float(sum(setup[0].path.section_lengths_m))
    x = np.arange(0., length, 10.)
    speed = np.interp(x, free_lap.distance_m, free_lap.entry_kph)
    full = np.interp(x, free_lap.distance_m, free_lap.ice_kw > 399.) > .5
    out = {}
    for name in ("race", "qualifying"):
        session = LapSession(name == "qualifying", length, x, speed, full)
        model = EnergyLap(*setup, FUEL, 8., session=session)
        start = model.store if session.qualifying else None
        out[name] = session, model, *model.solve(.95, 6., start_soc_mj=start)
    return out


def test_fia_distances_land_where_the_car_feed_reads_the_timing_loops():
    """The feed shows the two sector loops' own speeds 1,564 and 3,320 m along our path (medians of the clean race
    laps). The FIA has the loops at 1,619 and 3,384 m, and its drawn control line lands 40 m before our zero."""
    session = LapSession(False, 4623., np.zeros(1), np.zeros(1), np.ones(1, bool))
    assert session.on_path((1619., 3384.)) == pytest.approx([1564., 3320.], abs=5.)
    assert session.on_path(0.) == pytest.approx(4583., abs=5.)
    # The straights were read on our own path, just past the exits of T3, T9 and T14.
    straights = np.array([[1401., 1540.], [2960., 3290.], [4400., 640.]])
    assert session.on_path(STRAIGHTS_M) == pytest.approx(straights, abs=1.)


def test_wings_open_after_the_fia_line_and_close_at_the_first_lift():
    """At 300 km/h the 0.45 s from the line to half open is 37.5 m."""
    x = np.arange(0., BARCELONA_LENGTH_M, 10.)
    full = ~inside(x, [(700., 1200.), (1600., 2100.), (2450., 2900.), (3350., 4400.)])
    session = LapSession(True, BARCELONA_LENGTH_M, x, np.full(len(x), 300.), full)
    assert session.wings() == pytest.approx(
        np.array([[1375.5, 1600.], [2260.5, 2450.], [3008.5, 3350.], [4460.5, 700.]]))
    places = np.array([1375., 1376., 1601., 4470., 5., 699., 701.])
    assert session.wings_open(places).tolist() == [False, True, False, True, True, True, False]
    assert len(WING_LINES_M) == 4


def test_qualifying_spends_a_full_store_on_the_overtake_curve(laps):
    session, model, stats, t = laps["qualifying"]
    fastest = np.maximum(t.entry_kph, t.exit_kph)
    assert (t.electric_kw <= np.clip(7100 - 20*fastest, 0, 350) + .01).all()
    assert (t.electric_kw > np.clip(1800 - 5*fastest, 0, 350) + 1.).any()   # above the race curve
    assert set(t.zone_limit_kw) == {350.}   # the 250 kW sectors are for races
    assert t.entry_kph.iloc[0] == pytest.approx(session.speed_kph[0], abs=1e-3)
    assert t.soc_start_mj.iloc[0] == pytest.approx(model.store, abs=1e-6)
    assert t.exit_kph.iloc[-1] < t.entry_kph.iloc[0] - 1.   # the battery is spent before the line
    with pytest.raises(ValueError, match="regulatory limit"):
        model.solve(.95, 7.5, start_soc_mj=model.store)   # qualifying recharges 7 MJ at most


def test_a_race_lap_closes_on_itself_inside_the_250_kw_sectors(laps):
    session, model, stats, t = laps["race"]
    fastest = np.maximum(t.entry_kph, t.exit_kph)
    assert (t.electric_kw <= np.clip(1800 - 5*fastest, 0, t.zone_limit_kw) + .01).all()
    sector = inside(t.distance_m + t.ds_m/2, session.on_path(session.gates_m))
    assert (t.zone_limit_kw == np.where(sector, 250., 350.)).all()
    assert t.exit_kph.iloc[-1] == pytest.approx(t.entry_kph.iloc[0], abs=1e-5)
    assert stats["deploy_mj"] == pytest.approx(stats["recover_mj"], abs=1e-5)
    assert model.max_harvest == 8.5


@pytest.mark.parametrize("name", ["race", "qualifying"])
def test_off_full_throttle_no_lap_beats_the_measured_speed(laps, name):
    session, model, _, t = laps[name]
    speed, full = session.measured(model.grid[:-1])
    assert (~full).sum() > 20
    assert (t.entry_kph.to_numpy()[~full] <= 3.6*speed[~full] + 1e-3).all()
    assert (t.entry_kph.to_numpy()[full] > 3.6*speed[full] + .5).any() or name == "race"


def test_the_speed_rule_reads_the_measured_speed(setup, laps):
    """Deployment below a speed threshold means the field's own speed, not the backtest car's lap: with a field 4%
    faster than that lap, some of its places below the threshold are above it here."""
    session = replace(laps["race"][0], speed_kph=1.04*laps["race"][0].speed_kph)
    model = EnergyLap(*setup, FUEL, 8., session=session)
    _, t = model.solve(.95, 6., threshold=True)
    speed = 3.6*session.measured((model.grid[1:] + model.grid[:-1])/2)[0]
    assert (t.electric_kw[speed >= model.threshold] <= .1).all()
    assert (t.electric_kw[speed < model.threshold] > 100.).any()


def fastest_cut(t, limited):
    """Largest drop in deployment beyond what C5.12 allows (150 kW at once, then 100 kW a second), kW."""
    p, clock, worst = np.maximum(t.electric_kw.to_numpy(), 0.), np.r_[0., np.cumsum(t.dt_s)[:-1]], -np.inf
    sector = t.zone_limit_kw.to_numpy()
    edges = np.flatnonzero(np.diff(np.r_[0, limited.astype(int), 0]))
    for a, b in zip(edges[::2], edges[1::2], strict=True):
        for i in range(a, b):
            for j in range(i + 1, b):
                sector_step = np.maximum(sector[i:j] - sector[i + 1:j + 1], 0.).sum()
                worst = max(worst, p[i] - p[j] - 150. - 100.*(clock[j] - clock[i]) - sector_step)
    return worst


def test_power_falls_no_faster_than_the_rules_allow(laps, free_lap):
    for session, model, _, t in laps.values():
        limited = session.cut_limited((model.grid[1:] + model.grid[:-1])/2)
        assert limited.sum() > 20
        assert fastest_cut(t, limited) < .1
    session = laps["race"][0]
    middle = (free_lap.distance_m + free_lap.ds_m/2).to_numpy()
    assert fastest_cut(free_lap, session.cut_limited(middle)) > 50.   # without the limit the optimum breaks it


@pytest.mark.parametrize("name", ["race", "qualifying"])
def test_the_replay_reproduces_the_solved_lap(setup, laps, name):
    """The window replay and the solver must share one physics. One mesh interval at a time: over longer stretches the
    replay's fixed time steps differ by up to 2 km/h out of slow corners, with or without a session."""
    session, model, _, t = laps[name]
    flat = t[t.ice_kw > 399.9]
    rows = pd.DataFrame(dict(line_m=flat.line_m, entry_kph=flat.entry_kph, start_s=0., end_s=flat.dt_s,
                             mass_kg=setup[0].car("", 8., FUEL).mass))
    gap = exit_speeds(rows, t, setup, .95, session=session) - flat.exit_kph.to_numpy()
    assert len(rows) > 100
    assert np.abs(gap).max() < .3 and abs(gap.mean()) < .05


def test_the_second_pass_keeps_the_first_passs_lap(setup, laps):
    """Restarted from a wide barrier it could leave that lap and report success seconds slower (3.9 s here)."""
    session, *_ = laps["race"]
    model = EnergyLap(*setup, FUEL, 8., session=session)
    floor = 150.*before_braking(model, 200.)
    stats, trace = model.solve(.8, 7., harvest_floor_kw=floor)
    assert abs(stats["lap_s"] - stats["relaxed_s"]) < .001
    assert (trace.electric_kw[floor > 0] <= -149.99).all()
    model.drift_s = -1.   # no lap passes this guard
    with pytest.raises(RuntimeError, match="slower than its first pass"):
        model.solve(.8, 7., harvest_floor_kw=floor)


def test_a_motor_still_cutting_its_power_is_not_set_to_charge(setup, laps):
    """The first pass may spend and charge on the same interval. Where the FIA rate still holds the spending up, the
    second pass has to keep that side: set to charge, this lap slowed by 0.6 s to have the power gone in time."""
    session, *_ = laps["race"]
    model = EnergyLap(*setup, FUEL, 8., session=session)
    model.drift_s = 9.   # let a slower lap through, to see it
    last = np.searchsorted(model.grid, 1925.) - 1
    assert model.flat_out[last] and not model.flat_out[last + 1]
    model.opt.subject_to(model.electric[last-2:last] >= .21)
    stats, trace = model.solve(.95, 8.5)
    assert abs(stats["lap_s"] - stats["relaxed_s"]) < .001
    assert 0. < trace.electric_kw[last] < 60.
