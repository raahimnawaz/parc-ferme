"""Replay full-throttle straight-mode runs between the race model's braking and corner boundaries."""

from dataclasses import replace

import numpy as np
from numba import njit

from ..core.car import G
from ..core.ers import deploy_fraction
from .lapsim import disc_heat


@njit(cache=True)
def _speeds(v, active, ds, mass, resist, aero, curvature, downforce, mu, power, reference_drive,
            electric, ice, motor, eff):
    """Apply a smooth kinetic-energy gain along each uninterrupted positive-drive run.

    Fix speed and the derivative of the correction at both ends. One amplitude governs the
    whole run, so an interior grip constraint reduces the whole gain instead of inserting a lift.
    """
    n = len(v)
    origin = np.flatnonzero(~active)[0]
    revised = v.copy()
    shape = np.zeros(n)
    step = 1
    while step < n:
        first = step
        length = 0.
        surplus = 0.
        while step < n and active[(origin+step) % n]:
            i = (origin+step) % n
            mid = .5*(v[i]+v[(i+1) % n])
            surplus += 2*ds[i]*(power[i]-reference_drive[i])/(mid*mass[i])
            length += ds[i]
            step += 1
        if step-first >= 2:
            along = 0.
            for k in range(first, step):
                i = (origin+k) % n
                shape[i] = surplus/np.pi * np.sin(np.pi*along/length)**2
                along += ds[i]
            lo, hi = 0., 1.
            for _ in range(12):
                amplitude = .5*(lo+hi)
                feasible = True
                for k in range(first, step):
                    i = (origin+k) % n
                    j = (i+1) % n
                    u = np.sqrt(v[i]**2 + amplitude*shape[i])
                    w = np.sqrt(v[j]**2 + amplitude*shape[j])
                    mid = .5*(u+w)
                    drive = (mass[i]*(w**2-u**2)/(2*ds[i]) + resist[i] + aero*mid**2)*mid
                    grip = mu*(mass[i]*G + downforce*u**2)
                    lateral = mass[i]*curvature[i]*u**2
                    traction = np.sqrt(max(0., grip**2-lateral**2))*mid
                    available = eff*(ice+min(electric[i], motor*deploy_fraction(mid)))
                    # Tolerate an existing base-solver discretisation residual, never enlarge it.
                    limit = max(reference_drive[i], min(power[i], available, traction))
                    loses_speed = v[j] >= v[i] and w < u
                    if drive < 0 or drive > limit+1. or loses_speed or (lateral > grip and u > v[i]+1e-6):
                        feasible = False
                        break
                if feasible:
                    lo = amplitude
                else:
                    hi = amplitude
            for k in range(first, step):
                i = (origin+k) % n
                revised[i] = np.sqrt(v[i]**2 + lo*shape[i])
        step += 1
    return revised


def replay(lap, line, car, straight_drag_m2, cooling_half_distance_m):
    """Keep all original braking segments and electrical limits; fit the effective drag under positive drive."""
    tr = lap.trace.copy()
    v = tr.v_kph.to_numpy()/3.6
    ds = tr.path_step_m.to_numpy()
    mass = tr.fuel_kg.to_numpy() + car.rules["mass"]["minimum_kg"]
    order = np.argsort(line.lap_distance(line.s), kind="stable")
    grade = line.grade()[order]*line.ds/ds
    resist = car.crr*mass*G + mass*G*grade
    mid = .5*(v+np.roll(v, -1))
    accel = (np.roll(v, -1)**2-v**2)/(2*ds)
    old_aero = .5*car.rho*car.cda_straight
    new_aero = .5*car.rho*straight_drag_m2
    power = (mass*accel + resist + old_aero*mid**2)*mid
    # Wheel power needed to carry the reference speed trace under the revised road load.
    reference_drive = power - (old_aero-new_aero)*mid**3
    active = tr.straight_mode.to_numpy() & (tr.wheel_brake_kw.to_numpy() == 0) & (reference_drive > 0)
    if not active.any() or straight_drag_m2 == car.cda_straight:
        return lap
    if straight_drag_m2 > car.cda_straight or active.all():
        raise ValueError("powered-straight replay requires a drag reduction and fixed run boundaries")
    revised = _speeds(v, active, ds, mass, resist, new_aero, abs(line.kappa[order]),
                      .5*car.rho*car.cla_straight, car.mu, power, reference_drive, tr.deploy_kw.to_numpy()*1000,
                      car.ice_w, car.mguk_w, car.driveline_eff)
    following = np.roll(revised, -1)
    mid = .5*(revised+following)
    dt = ds/mid
    drive = (mass*(following**2-revised**2)/(2*ds) + resist + new_aero*mid**2)*mid
    if np.any(drive[active] < -1.):
        raise ValueError("straight replay introduced a new braking application")
    # The clipped power convention is the same as in the base solver. Curtail surplus recovery to
    # preserve its lap-end charge change; rear friction takes any remaining rear wheel demand.
    deploy = tr.deploy_kw.to_numpy(copy=True)
    deploy[active] = np.clip(drive[active]/car.driveline_eff-car.ice_w, 0, car.mguk_limit_w(mid[active]))/1000
    spent = np.dot(deploy, dt)/1000
    raw_regen = tr.regen_kw.to_numpy()
    available = np.dot(raw_regen, dt)/1000
    target = spent + lap.harvest_mj - lap.deploy_mj
    regen = raw_regen * np.clip(target/available, 0., 1.) if available > 0 else raw_regen.copy()
    soc = np.r_[0., np.cumsum((regen-deploy)*dt)/1000]
    if np.ptp(soc) > car.rules["power_unit"]["energy_store_mj"]:
        raise ValueError("corrected replay exceeds the usable battery window")
    pmax = car.driveline_eff*(car.ice_w + np.where(mid < lap.deploy_below_kph/3.6, car.mguk_limit_w(mid), 0.))
    tr.loc[active, "throttle"] = 100*np.clip(drive[active]/pmax[active], 0., 1.)
    tr["v_kph"], tr["t_step"], tr["t"] = revised*3.6, dt, np.r_[0., np.cumsum(dt)[:-1]]
    tr["deploy_kw"], tr["regen_kw"], tr["soc_mj"] = deploy, regen, soc[:-1]-soc.min()
    tr["rear_friction_kw"] = np.maximum(0., tr.wheel_brake_kw-tr.front_brake_kw-regen/car.regen_eff)
    tr["front_heat_mj"], tr["front_cooling_kw"] = disc_heat(tr.front_brake_kw.to_numpy(), dt, ds,
                                                            cooling_half_distance_m)
    return replace(lap, trace=tr, lap_time=float(dt.sum()), harvest_mj=float(np.dot(regen, dt)/1000),
                   deploy_mj=float(spent), soc_swing_mj=float(np.ptp(soc)))
