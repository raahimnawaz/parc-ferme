"""Front-axle stored energy, sharing the replay's cooling law and assumptions."""
import numpy as np

from ..sim.lapsim import RaceLoads, disc_heat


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
