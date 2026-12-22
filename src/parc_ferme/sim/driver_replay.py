"""Conditional driver replay on a full MPCC lap. All controls are registered by track station."""

import numpy as np

from ..core.car import G
from .lapsim import BRAKE_FORCE_G

# Effective rolling radius for reporting total torque at the contact patches.
WHEEL_RADIUS_M = 0.35


def calibration(controls, speed_ms, training_trace):
    """Infer effective wheel force from earlier laps only, using the simulated road load.

    Speed changes over driven distance approximate longitudinal acceleration. Combining tyre
    forces, power limits and vehicle motion in the replay keeps these noisy targets soft.
    """
    v = np.asarray(speed_ms)
    tr = training_trace
    if len(controls) != len(tr) or v.shape != (len(tr),):
        raise ValueError("training grid mismatch")
    length = 0.5 * (tr.speed_ms.to_numpy()[1:] + tr.speed_ms.to_numpy()[:-1]) * tr.dt_s.to_numpy()[:-1]
    if np.any(length <= 0):
        raise ValueError("nonpositive training path step")
    road = tr.road_kn.to_numpy()[:-1]
    inertia = tr.mass_kg.to_numpy()[:-1] * np.diff(v**2) / (2000 * length)
    # Suppress implausible peaks from sparse sampling near the timing line.
    effort = np.clip(inertia + road, -45.0, 20.0)
    return controls.assign(speed_ms=v, force_kn=np.r_[effort, np.nan])


def replay_inputs(grid, controls, training, prior):
    """Match earlier examples at each station by throttle, brake and engaged gear.

    The caller supplies the earlier speed profile. Current speed,
    RPM, lap duration and timing splits are excluded from the control frame.
    """
    if set(controls) != {"throttle", "brake", "gear", "stable_brake"}:
        raise ValueError("expected registered pedals, gear and supported brake flags only")
    n = len(grid)
    if not training or len(controls) != n or prior.shape != (3, n):
        raise ValueError("missing calibration or inconsistent grid")
    x = controls[["throttle", "brake", "gear"]].to_numpy(float)
    bank = np.stack([r[["throttle", "brake", "gear", "speed_ms", "force_kn"]].to_numpy(float) for r in training])
    # Dimensionless bandwidths in pedal fraction and gears. Blend sparse matches
    # with the driver's earlier pace. Never convert time between position fixes to speed.
    distance = (bank[:, :, :3] - x[None]) / np.array([0.25, 0.25, 0.75])
    weights = np.exp(-0.5 * np.sum(distance**2, axis=2))
    weights = np.nan_to_num(weights)
    pace = prior.copy()
    v = bank[:, :, 3]
    w = weights * np.isfinite(v)
    total = w.sum(axis=0)
    estimate = (w * np.nan_to_num(v)).sum(axis=0)
    pace[0] = (estimate + (total + 2) * prior[0]) / (2 * total + 2)
    pace[1:] = np.where(np.isfinite(x[:, :2].T), x[:, :2].T, prior[1:])
    # A segment's force depends on the state at both ends, especially through a shift.
    force = bank[:, :-1, 4]
    weight = np.sqrt(weights[:, :-1] * weights[:, 1:]) * np.isfinite(force)
    count = weight.sum(axis=0)
    request = (weight * np.nan_to_num(force)).sum(axis=0) / np.maximum(count, 1.0e-8)
    stable = controls.stable_brake.to_numpy()[:-1]
    if not np.all(np.isnan(stable) | np.isin(stable, [0.0, 100.0])):
        raise ValueError("invalid supported brake state")
    request = np.where(stable == 100.0, np.minimum(request, 0.0), request)
    # The solver's 2 kN force scale becomes 4 kN at full support.
    confidence = 0.25 * count / (count + 2.0)
    local = grid.assign(
        replay_brake=controls.stable_brake.to_numpy(),
        target_kn=np.r_[request, 0.0],
        effort_weight=np.r_[confidence, 0.0],
    )
    return local, pace


def wheel_estimates(trace, grid, controls, radius_m=WHEEL_RADIUS_M):
    """Audit supported flags and report signed total wheel torque and positive braking effort."""
    if radius_m <= 0 or not np.isfinite(radius_m):
        raise ValueError("invalid rolling radius")
    force = trace.net_kn.to_numpy()
    limit = -trace.mass_kg.to_numpy() * G * BRAKE_FORCE_G / 1000
    flags = grid.replay_brake.to_numpy()
    fixed = np.isfinite(flags)
    if (
        not np.isfinite(force[fixed]).all()
        or np.any((flags == 100) & (force > limit + 1.0e-5))
        or np.any((flags == 0) & (force < limit - 1.0e-5))
    ):
        raise ValueError("wheel force disagrees with recorded brake state")
    return trace.assign(
        gear=controls.gear.to_numpy(),
        throttle=controls.throttle.to_numpy(),
        brake=controls.brake.to_numpy(),
        replay_brake=flags,
        target_kn=grid.target_kn.to_numpy(),
        effort_weight=grid.effort_weight.to_numpy(),
        wheel_torque_nm=1000 * radius_m * force,
        braking_force_kn=np.maximum(0.0, -force),
    )
