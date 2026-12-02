"""Replay full-throttle straight-mode runs between the race model's braking and corner boundaries."""

from dataclasses import replace

import numpy as np
from numba import njit

from ..core.car import G
from ..core.ers import deploy_fraction
from .lapsim import VMAX, disc_heat


@njit(cache=True)
def _speeds(v, active, ds, mass, resist, aero, curvature, downforce, mu, power, electric, ice, motor, eff):
    """Forward power/grip limit and backward coasting limit from the fixed end of each run."""
    n = len(v)
    start = np.flatnonzero(~active)[0]
    caps = v.copy()
    for step in range(n-1, -1, -1):
        i = (start+step) % n
        if not active[i] or not active[i-1]:
            continue
        j = (i+1) % n
        # Zero drive at the coasting limit. Solve the midpoint road-load work balance.
        speed = caps[j]
        for _ in range(5):
            mid = .5*(speed+caps[j])
            speed = np.sqrt(max(1., caps[j]**2 + 2*ds[i]*(resist[i]+aero*mid**2)/mass[i]))
        denom = mass[i]*curvature[i] - mu*downforce
        lateral = min(VMAX, np.sqrt(mu*mass[i]*G/denom)) if denom > 0 else VMAX
        caps[i] = max(v[i], min(speed, lateral))
    revised = v.copy()
    for step in range(n):
        i = (start+step) % n
        j = (i+1) % n
        if not active[i] or not active[j]:
            continue
        vi = revised[i]
        grip = mu*(mass[i]*G + downforce*vi**2)
        longitudinal = np.sqrt(max(0., grip**2-(mass[i]*curvature[i]*vi**2)**2))
        speed = v[j]
        for _ in range(5):
            mid = .5*(vi+speed)
            available = min(power[i], eff*(ice + min(electric[i], motor*deploy_fraction(mid))))
            force = min(available/mid, longitudinal) - resist[i] - aero*mid**2
            speed = np.sqrt(max(1., vi**2 + 2*ds[i]*force/mass[i]))
        revised[j] = max(v[j], min(caps[j], speed))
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
    active = (tr.straight_mode.to_numpy() & (tr.throttle.to_numpy() >= 95)
              & (tr.wheel_brake_kw.to_numpy() == 0) & (power > 0))
    if not active.any() or straight_drag_m2 == car.cda_straight:
        return lap
    if straight_drag_m2 > car.cda_straight or active.all():
        raise ValueError("powered-straight replay requires a drag reduction and fixed run boundaries")
    revised = _speeds(v, active, ds, mass, resist, new_aero, abs(line.kappa[order]),
                      .5*car.rho*car.cla_straight, car.mu, power, tr.deploy_kw.to_numpy()*1000,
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
