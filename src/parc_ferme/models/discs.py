"""Front-axle stored energy, sharing the replay's cooling law and assumptions."""
import numpy as np

from ..core.car import G
from ..sim.lapsim import RaceLoads, disc_heat


def braking_inputs(v, accel_g, brake, dt, *, interval=True, edges=True):
    """Use the kinetic energy change over each step. The original S5 support mask is binding.

    A fractional on/off switch on the grid brackets a transition between two samples.
    Count that interval only when speed loss exceeds road losses (wheel_brake_kw).
    Never join the last speed of one lap to its own first speed.
    Without a brake reading (NaN), count any speed loss beyond road losses.
    """
    valid = np.isfinite(accel_g)
    brake = np.nan_to_num(brake, nan=100.)
    active = brake >= 50
    if edges:
        transition = (brake > 0) | np.r_[brake[1:] > 0, False]
        active |= transition & valid & np.r_[valid[1:], False]
    if not interval:
        return v, accel_g, active
    end = np.r_[v[1:], np.nan]
    # m * mean(v) * (v_next - v) equals the signed change in kinetic energy.
    slope = np.divide(end-v, dt*G, out=np.full_like(v, np.nan, dtype=float), where=(dt > 0) & valid)
    return (v+end)/2, slope, active


def wheel_brake_kw(fx, v, braking):
    return np.where(braking, np.maximum(-fx, 0.)*v/1000, 0.)


def front_heat(fx, v, braking, dt, ds, front_share=RaceLoads.front_share,
               half_distance_m=RaceLoads.cooling_half_distance_m):
    power = wheel_brake_kw(fx, v, braking)*front_share
    if not np.all(np.isfinite(power)):
        return np.full_like(power, np.nan)
    return disc_heat(power, dt, np.broadcast_to(ds, power.shape), half_distance_m)[0]


def carry(heat, driven_m, lap_m, start_mj, half_distance_m=RaceLoads.cooling_half_distance_m):
    """An initial offset from the periodic solution decays exponentially along the lap."""
    delta = 0. if start_mj is None else start_mj - heat[0]
    carried = heat + delta*np.exp2(-driven_m/half_distance_m)
    end = heat[0] + delta*2**(-lap_m/half_distance_m)
    return carried, max(carried.max(), end), end
