"""Deterministic checks for the independent qualifying experiment, without live data."""
import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.qualifying import TRACKS, field_level, previous_profiles
from parc_ferme.bench.qualifying_audit import ideal_sampling
from parc_ferme.bench.qualifying_grip import crossing, observed
from parc_ferme.circuit import TUMFTM_NAMES
from parc_ferme.core.car import rules
from parc_ferme.sim.platform_motion import Platform, wake_strength, wind_profile
from parc_ferme.sim.qualifying import Entry
from parc_ferme.sim.tyre_state import Tyres, TyreState


def test_five_tracks_have_aero_and_map():
    assert len(TRACKS) == 5
    for circuit, fp3, qualifying, _ in TRACKS.values():
        assert circuit in TUMFTM_NAMES and fp3 < qualifying
        assert ["start_finish"] in rules()["active_aero"]["zones"][str(circuit)]


def test_no_lookahead_from_race(tmp_path):
    source = tmp_path / "debrief.json"
    source.write_text('{"session":{"key":11307}}')
    assert previous_profiles("Barcelona", source) == {}
    assert previous_profiles("Monza", tmp_path / "missing.json") == {}


def test_rotating_wheel_energy():
    model = Platform()
    v = 65.0
    kinetic = model.rotating_kg * v**2 / 2
    assert kinetic == pytest.approx(4 * model.wheel_inertia * (v / model.rolling_radius) ** 2 / 2)
    assert Platform(wheel_inertia=0).rotating_kg == 0
    with pytest.raises(ValueError):
        Platform(rolling_radius=0)
    with pytest.raises(ValueError):
        Entry("A", "B", 1, 4, charge_mj=4.1)


def test_heading_and_wake():
    head, cross = wind_profile([0, 0, 1, 1], [0, 1, 1, 0], 5, 0)
    np.testing.assert_allclose(head, [5, 0, -5], atol=1e-10)
    np.testing.assert_allclose(cross, [0, 5, 0], atol=1e-10)
    assert wake_strength(np.inf) == 0
    assert 0 < wake_strength(1, 2) < wake_strength(1) < wake_strength(.3) < 1
    with pytest.raises(ValueError):
        wake_strength(-.01)


def test_sampling_at_constant_speed():
    trace = pd.DataFrame({"distance": [0., 50., 100.], "dt_s": [1., 1., 0.]})
    assert np.max(ideal_sampling(trace, {"T1": 50.})) < 1e-9


def test_recovery_does_not_heat_rear_discs():
    z = np.zeros(3)
    tr = pd.DataFrame(dict(distance=[0., 20., 40.], dt_s=[1., 1., 0.], speed_ms=20., beta_rad=z,
                           yaw_rad_s=z, steer_rad=z, side_kn=z, front_kn=z, rear_kn=-1.,
                           recovered_mj=[.017, .017, 0.]))
    tyres = Tyres(0, 0, .001, 25, 40, TyreState(), rear_disc_mj=0., regen_eff=.85)
    recovered = tyres.advance(tr, np.full(3, 780.))
    friction = tyres.advance(tr.assign(recovered_mj=0.), np.full(3, 780.))
    np.testing.assert_allclose(recovered["rear_disc_heat_mj"], 0., atol=1.e-10)
    assert friction["rear_disc_heat_mj"][-1] > 0
    assert friction["rear_core_c"][-1] > recovered["rear_core_c"][-1]


def test_field_grip_is_the_zero_crossing(tmp_path):
    assert crossing((1., 1.08, 1.16), [-4., -2., 2.]) == pytest.approx(1.12)
    assert crossing((1., 1.08), [-4., -2.]) is None
    assert crossing((1., 1.08), [1., 2.]) is None
    assert field_level("Monza", tmp_path / "missing.json") == 1.
    saved = tmp_path / "grip.json"
    saved.write_text('{"circuits": {"Monza": {"level": 1.05}, "Mexico": {"level": null}}}')
    assert field_level("Monza", saved) == 1.05
    assert field_level("Mexico", saved) == 1.


def test_grip_uses_lifted_corners_on_the_fastest_lap():
    s = np.arange(5., 1000., 10.)
    lap = pd.DataFrame(dict(driver="A", lap_number=2, s=s, v=60.+abs(s-500)/50, throttle=100.))
    lap.loc[abs(lap.s-500) < 30, "throttle"] = 20.
    slow = lap.assign(lap_number=1, v=lap.v-20)
    laps = pd.DataFrame(dict(driver="A", lap_number=[1, 2], lap_time=[80., 75.]))
    seen = observed(pd.concat([slow, lap]), laps, {"T1": 500., "T2": 3.}, 1000.)
    assert seen.corner.tolist() == ["T1"]  # T2 is flat out
    assert seen.fp3.item() == pytest.approx(60.1)
    assert abs(seen.stations.item()-500).max() <= 50
