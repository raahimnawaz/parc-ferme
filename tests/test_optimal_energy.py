from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.grip import rounded_rectangle
from parc_ferme.core.ers import deploy_fraction_array
from parc_ferme.models.energy import held_out
from parc_ferme.sim.barcelona import BarcelonaCalibration, BarcelonaPath
from parc_ferme.sim.barcelona_energy import CAPS, DRAGS
from parc_ferme.sim.energy_attribution import components, fit
from parc_ferme.sim.optimal_energy import ALT1_GATES_M, BARCELONA_LENGTH_M, EnergyLap


def test_energy_optimum_obeys_signed_power_store_and_spatial_state_equations():
    line, _ = rounded_rectangle()
    line = replace(line, z=np.zeros_like(line.s))
    zones = abs(line.kappa) < .001
    path = BarcelonaPath([line.length], [line.length], [0.], [0.], 1.)
    cal = BarcelonaCalibration(1.5, 4., 1.15, {}, 8., .003, 1., path)
    model = EnergyLap(cal, line, zones, 35., 8., spacing_m=35.)
    stats, t = model.solve(.5, 2.)
    assert (0 < stats["recover_mj"] <= 2.+1e-5) and stats["deploy_mj"] == pytest.approx(stats["recover_mj"], abs=1e-5)
    np.testing.assert_allclose(t.soc_end_mj-t.soc_start_mj, -t.electric_kw*t.dt_s/1000, atol=1e-5)
    np.testing.assert_allclose(t.soc_end_mj, np.roll(t.soc_start_mj, -1), atol=1e-6)
    assert t.soc_start_mj.between(-1e-6, 4.000001).all()
    np.testing.assert_allclose(t.exit_kph, np.roll(t.entry_kph, -1), atol=1e-5)
    cap = 350*deploy_fraction_array(np.maximum(t.entry_kph, t.exit_kph)/3.6)
    cap = np.minimum(cap, t.zone_limit_kw)
    expected_length = sum(b-a for a, b in ALT1_GATES_M)/BARCELONA_LENGTH_M*line.length
    assert t.loc[t.zone_limit_kw.eq(250.), "ds_m"].sum() == pytest.approx(expected_length, abs=.02)
    assert set(t.zone_limit_kw) == {250., 350.}
    assert (t.electric_kw <= cap+1e-3).all() and (t.electric_kw >= -350.001).all()


def test_the_250_kw_sectors_sit_at_the_fia_distances_on_our_lap():
    """FIA Doc 31 limits the motor to 250 kW over 820-2,100, 2,520-2,850 and 3,480-3,750 m past the control line of a
    4,657 m lap. Ours is 4,623 m along the measured path and starts 40 m past that line."""
    line, _ = rounded_rectangle()
    line = replace(line, z=np.zeros_like(line.s))
    path = BarcelonaPath([line.length], [4623.], [0.], [0.], 1.)
    cal = BarcelonaCalibration(1.5, 4., 1.15, {}, 8., .003, 1., path)
    model = EnergyLap(cal, line, abs(line.kappa) < .001, 35., 8., spacing_m=35.)
    limited = np.r_[False, model.mode_limit < .3, False]
    edges = model.grid[np.flatnonzero(limited[1:] != limited[:-1])]
    assert edges == pytest.approx([774.0, 2044.7, 2461.6, 2789.2, 3414.6, 3682.6], abs=.1)


def test_held_out_speeds_do_not_change_drag_or_deployment_forecast():
    laps = pd.DataFrame({"driver": ["A"]*16 + ["B"]*16, "lap": list(range(2, 18))*2})
    rng = np.random.default_rng(3)
    loss = rng.random((len(laps), len(DRAGS), len(CAPS)))
    fitted, policies, common, shared = fit(laps, loss)
    loss[held_out(laps.lap)] = rng.uniform(0, 100, loss[held_out(laps.lap)].shape)
    other, policies_again, common_again, shared_again = fit(laps, loss)
    pd.testing.assert_frame_equal(fitted, other)
    pd.testing.assert_frame_equal(policies, policies_again)
    assert common == common_again and shared == shared_again


def test_counterfactuals_preserve_total_sign_and_split_interactions():
    times = np.array([[16., 13.], [20., 16.]])
    drag, power = components(times, 1, 1, 0, 0)
    assert (drag, power) == (3.5, -3.5)
    assert sum(components(times, 1, 0, 0, 1)) == pytest.approx(times[1, 0]-times[0, 1])
    assert components(times, 1, 0, 0, 0) == (4., 0.)
