"""Opt-in pedal-dependent electrical limits for the full-lap driver replay."""

import numpy as np
from scipy.ndimage import gaussian_filter1d


def dynamic_grid(grid, pace, car, seed, charge_mj, *, credit=1.):
    """Use registered commands with the existing earlier-lap fallback for unsupported pedals.

    A released throttle permits partial harvesting. The brake flag opens the full
    recovery limit. These are requests only. Actual negative rear work is required.
    """
    pace = np.asarray(pace, dtype=float)
    if pace.shape != (3, len(grid)) or not np.isfinite(pace).all() or len(grid) < 3 or (pace[0] <= 0).any():
        raise ValueError("expected one speed and two pedal channels on the replay grid")
    if np.any((pace[1:] < 0) | (pace[1:] > 1)):
        raise ValueError("invalid fractional pedal")
    pedal, brake = .5 * (pace[1:, 1:] + pace[1:, :-1])
    stable = grid.replay_brake.to_numpy()[:-1]
    brake = np.where(np.isfinite(stable), stable / 100, brake)
    if not np.isin(stable[np.isfinite(stable)], [0., 100.]).all():
        raise ValueError("invalid brake flag")
    # Fade assistance below full throttle. No assistance with an active brake.
    assist = np.where(brake > 0, 0., pedal**2)
    recovery = np.maximum(brake, .3 * (1 - pedal)) * car.mguk_w / 1000
    if len(seed) != len(grid) or not np.allclose(grid.distance, seed.distance, rtol=0, atol=1.e-6):
        raise ValueError("dynamic energy needs the same replay stations")
    dt = seed.dt_s.to_numpy()[:-1]
    speed = seed.speed_ms.to_numpy()
    if np.any(dt <= 0.) or not np.isfinite(dt).all() or np.any(speed <= 0.) or not np.isfinite(speed).all():
        raise ValueError("invalid first-pass timing or speed")
    v = .5 * (speed[:-1] + speed[1:])
    predicted = np.clip(-seed.rear_kn.to_numpy()[:-1] * v, 0., recovery) * car.regen_eff * dt
    # Match accumulated work over several stations. Use only earlier pace and
    # the first-pass simulation. No observed speed from the replayed lap enters.
    kinetic = .0005 * seed.mass_kg.to_numpy() * (pace[0]**2 - speed**2)
    gap = .5 * (kinetic[:-1] + kinetic[1:])
    smooth_gap = gaussian_filter1d(gap, 3., mode="wrap")
    demand = np.maximum(0., smooth_gap / 2. + np.gradient(smooth_gap) / dt) / car.driveline_eff
    request = seed.deployed_mj.to_numpy()[:-1] * 1000 + demand * dt
    taper = np.clip(np.minimum(1800 - 18*v, 6900 - 72*v), 0, car.mguk_w / 1000)
    wanted = assist * np.minimum(request, taper * dt)
    power = car.rules["power_unit"]
    budget, forecast = allocate(wanted, predicted, charge_mj, power, credit=credit)
    # The taper in the physical solve still applies at actual midpoint speed.
    return grid.assign(motor_fraction=np.r_[assist, 0.], regen_limit_kw=np.r_[recovery, 0.],
                       deploy_ms=120., electric_budget_kj=np.r_[budget, 0.], planned_charge_mj=forecast)


def allocate(request_kj, potential_kj, charge_mj, power, *, credit=1., empty_store=False):
    """Distribute motor demand with a reserve and bank only previously available recovery.

    Credit is a planning discount. The final solve must also pass battery_path
    with the exact new wheel forces, no borrowing and no adjustment of the trace.
    A race lap steers the charge back towards half full. empty_store plans a single
    flying lap instead, free to spend everything above the 10% floor by the line.
    """
    request = np.asarray(request_kj, float)
    potential = np.asarray(potential_kj, float)
    capacity = power["energy_store_mj"] * 1000
    harvest = power["harvest_per_lap_mj"] * 1000
    soc = charge_mj * 1000
    if (request.ndim != 1 or request.shape != potential.shape or not np.isfinite([request, potential]).all()
            or np.any(request < 0.) or np.any(potential < 0.) or not 0 <= soc <= capacity
            or not 0 <= credit <= 1 or not np.isfinite([capacity, harvest]).all() or min(capacity, harvest) <= 0):
        raise ValueError("invalid deployment input")
    # Half-full is the reference. Only part of a surplus/deficit is corrected in one lap.
    available = credit * min(harvest, potential.sum())
    surplus = soc - .1 * capacity if empty_store else .7 * (soc - .5 * capacity)
    goal = max(0., available + surplus)
    scale = min(1., goal / max(request.sum(), 1.e-9))
    release = np.zeros_like(request)
    forecast = np.empty(len(request)+1)
    forecast[0] = charge_mj
    for i, demand in enumerate(request):
        release[i] = min(demand * scale, max(0., soc - .1 * capacity))
        soc -= release[i]
        gain = min(credit * potential[i], capacity - soc, harvest)
        harvest -= gain
        soc += gain
        forecast[i+1] = soc / 1000
    return release, forecast
