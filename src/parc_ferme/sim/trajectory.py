"""Fixed-lag trajectory reconstruction using the MPCC vehicle equations.

Unlike a periodic prediction a measured lap can finish in a different state. Each window
inherits the previous committed state. No terminal pose is imposed at section boundaries.
"""
import casadi as ca
import numpy as np
import pandas as pd

from .barcelona_hybrid import STATE_COLUMNS
from .driver_line import clearance, coordinates, narrower
from .turn2_mpcc import horizon


def estimation_cost(grid, x, net, rate, vertical, lateral_ms2):
    """Soft telemetry residuals, lateral prior and steering smoothness. NaNs are unobserved."""
    def row(values):
        return ca.DM(np.asarray(values, dtype=float)).T

    def mid(values):
        return .5*(values[:-1]+values[1:])

    def robust(error):
        return 2*(ca.sqrt(1+error**2)-1)

    speed = grid.obs_ms.to_numpy()
    throttle = mid(grid.obs_throttle.to_numpy())
    brake = mid(grid.obs_brake.to_numpy())
    prior = mid(grid.prior_m.to_numpy())
    scale = mid(grid.prior_sd_m.to_numpy())
    if not np.all(np.isfinite(prior) & np.isfinite(scale) & (scale > 0)):
        raise ValueError("invalid lateral prior")
    # Missing channels contribute zero, including derivatives across a masked endpoint.
    v = .5*(x[0, :-1]+x[0, 1:])
    off = .5*(x[1, :-1]+x[1, 1:])
    observed = mid(speed)
    valid = row(np.isfinite(observed))
    residual = (v-row(np.nan_to_num(observed)))/1.5
    accel = (x[0, 1:]**2-x[0, :-1]**2)/(2*row(np.diff(grid.distance)))
    target = np.diff(speed**2)/(2*np.diff(grid.distance))
    cost = valid*(robust(residual) + .3*robust((accel-row(np.nan_to_num(target)))/6))
    # Binary brake samples indicate sign and onset, never a measured pressure.
    braking = .5*(ca.sqrt(net**2+.01)-net)/vertical
    driving = .5*(ca.sqrt(net**2+.01)+net)/vertical
    b = row(np.nan_to_num(brake))
    cost += row(np.isfinite(brake))*(b*(driving**2+ca.fmax(.1-braking, 0)**2)
                                     + (1-b)*braking**2)
    cost += row(np.isfinite(throttle))*(1-row(np.nan_to_num(throttle)))*driving**2
    # Motion channels are signed segment-midpoint values. Sparse position fixes
    # are at the left node. Scales include resampling and registration error.
    for name, predicted, sigma in (
        ("obs_steer_rad", .5*(x[5, :-1]+x[5, 1:]), np.deg2rad(.25)),
        ("obs_yaw_rad_s", .5*(x[4, :-1]+x[4, 1:]), np.deg2rad(1.)),
        ("obs_ay_ms2", lateral_ms2, .6),
        ("obs_offset_m", x[1, :-1], .2),
    ):
        if name in grid:
            values = grid[name].to_numpy()[:-1]
            valid = np.isfinite(values)
            target = row(np.where(valid, values, 0.))
            cost += row(valid)*robust((predicted-target)/sigma)
    return cost + ((off-row(prior))/row(scale))**2 + (rate/.5)**2


def rolling_estimate(grid, car, line, prior_states, window_m=480., advance_m=240.):
    """Solve overlapping windows. Pass the full six-state arrival condition to the next window."""
    for _ in range(2):
        tr = _estimate(grid, car, line, prior_states, window_m, advance_m)
        tr["clearance_m"] = clearance(line, car, tr)
        if tr.clearance_m.iloc[0] >= -1e-5:
            return tr
        grid = narrower(grid)
    raise ValueError("interpolated trajectory outside track")


def _estimate(grid, car, line, prior_states, window_m, advance_m):
    s = grid.distance.to_numpy()
    if not 0 < advance_m < window_m or not np.all(np.diff(s) > 0):
        raise ValueError("estimation windows must overlap and progress forwards")
    if prior_states.shape != (6, len(grid)) or not np.isfinite(prior_states).all():
        raise ValueError("one finite predicted state per node is required")
    initial = prior_states[:, 0].copy()
    if np.isfinite(grid.obs_ms.iloc[0]):
        initial[0] = grid.obs_ms.iloc[0]
    if "obs_offset_m" in grid and np.isfinite(grid.obs_offset_m.iloc[0]):
        # Only the lap entry can be initialised from a fix. Overlapping windows
        # must still honour their committed six-state arrival condition.
        half = car.rules["dimensions"]["width_m"]/2
        initial[1] = np.clip(grid.obs_offset_m.iloc[0], half-grid.right.iloc[0], grid.left.iloc[0]-half)
    start, end = 0, len(s)-1
    states, controls, times, solves = [], [], [], []
    retries = 0
    while start < end:
        stop = min(end, s.searchsorted(s[start]+window_m))
        commit = stop if stop == end else s.searchsorted(s[start]+advance_m)
        local = grid.iloc[start:stop+1]
        guess = prior_states[:, start:stop+1].copy()
        guess[:, 0] = initial
        try:
            x, u, dt = horizon(local, car, initial, False, state_guess=guess, estimate=True)
        except RuntimeError:
            # Move the free far boundary by up to 3 nodes, retaining all committed states.
            # The same measurements, weights and dynamics apply to every retained interval.
            retries += 1
            if stop < end:
                extra = min(stop+3, end)
                wider = grid.iloc[start:extra+1]
                hint = prior_states[:, start:extra+1].copy()
                hint[:, 0] = initial
                x, u, dt = horizon(wider, car, initial, False, state_guess=hint, estimate=True)
            else:
                cold = local.assign(obs_ms=np.nan, obs_brake=np.nan, obs_throttle=np.nan)
                seed_x, seed_u, _ = horizon(cold, car, initial, False, state_guess=guess, estimate=True)
                x, u, dt = horizon(local, car, initial, False, previous=(seed_x, seed_u), estimate=True)
        if not np.allclose(x[:, 0], initial, rtol=0, atol=1e-5):
            raise ValueError("discontinuous window arrival")
        n = commit-start
        states.append(x[:, :n])
        controls.append(u[:, :n])
        times.append(dt[:n])
        solves.extend([len(states)]*n)
        start, initial = commit, x[:, n]
    x = np.column_stack([*states, initial])
    u = np.hstack(controls)
    dt = np.concatenate(times)
    tr = pd.DataFrame(x.T, columns=STATE_COLUMNS)
    tr["distance"] = s
    tr["window"] = [*solves, len(states)]
    tr["retries"] = retries
    tr["dt_s"] = np.r_[dt, 0.]
    tr["net_kn"] = np.r_[u[2], np.nan]
    tr["x_m"], tr["y_m"] = coordinates(line, s, x[1])
    half = car.rules["dimensions"]["width_m"]/2
    tr["margin_m"] = np.minimum(grid.left.to_numpy()-x[1], grid.right.to_numpy()+x[1])-half
    if tr.margin_m.min() < -1e-5 or not (np.isfinite(dt) & (dt > 0)).all():
        raise ValueError("invalid trajectory bounds or time")
    # Enforce only observed-lap energy limits. Do not pretend the car returned to its initial charge.
    rear = u[2] - u[1]*np.minimum(u[2], 0.)
    power = rear*.5*(x[0, :-1]+x[0, 1:])
    deploy = np.maximum(power/car.driveline_eff-car.ice_w/1000, 0.)*dt
    if (deploy > grid.electric_budget_kj.to_numpy()[:-1]+1e-3).any():
        raise ValueError("estimator exceeds segment deployment budget")
    tr["deployed_kj"] = np.r_[deploy, 0.]
    return tr


def calibrated_radius(errors, scales, level=.9):
    """Split-conformal radius using one maximum normalised error per calibration lap."""
    if not 0 < level < 1 or errors.shape != scales.shape or errors.ndim != 2:
        raise ValueError("supply one scale per station and lap, with a valid coverage level")
    if not (np.isfinite(errors) & np.isfinite(scales) & (scales > 0)).all():
        raise ValueError("missing error or nonpositive scale")
    rank = int(np.ceil((len(errors)+1)*level))
    if rank > len(errors):
        raise ValueError("too few independent calibration laps")
    return np.sort(np.max(np.abs(errors)/scales, axis=1))[rank-1]

