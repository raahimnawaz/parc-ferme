"""T1 action experiment. Replay every segment and reprice battery duty for each intervention."""

import numpy as np
from numba import njit
from scipy.optimize import brentq

from ..core.car import G
from ..core.ers import deploy_fraction
from ..sim.lapsim import VMAX, VMIN, _drive_accel, _path_steps, kernel_args, qss_speed

LIFT, REGEN, FRICTION = 1, 2, 4
RELEASE_S, PRESSURE_S, COAST_W = .240, .060, 60000.


def inputs(path, car, zones, brakes, steps, loads, duty):
    """Rotate the original race grid into timing-line order without changing physical distances."""
    s = path.lap_distance(path.s)
    order = np.argsort(s)
    ds, grade = _path_steps(path, steps)
    args = kernel_args(car, zones, loads)
    values = tuple(x[order] if isinstance(x, np.ndarray) else x for x in args)
    return (s[order], abs(path.kappa[order]), grade[order], ds[order], zones[order], values,
            brakes.utilisation, duty[order], loads.front_share, car.regen_eff, car.mguk_w)


@njit(cache=True)
def response(scale, setup, apex, action, shape, switches):
    """Constrain predicted pedal forces by the existing QSS speed envelope and available tyre force."""
    s, k, grade, ds, zones, args, util, duty, front, eff_r, motor = setup
    cla, cda, cla_z, cda_z, mass, mu, roll, eff, ice, mguk, rho2, traction, rear = args
    available = mguk*duty*scale
    v = qss_speed(k, grade, ds, cla, cda, cla_z, cda_z, mass, mu, roll, eff, ice, available, rho2,
                  traction, rear, VMAX, brake_utilisation=util)
    n = len(s)
    recovery = np.zeros(n)
    mechanical = np.zeros(n)
    closed = np.zeros(n, np.bool_)
    release, onset, duration, intensity = action
    time = 0.
    pressure = 0.
    lift, regen, mech = switches & LIFT, switches & REGEN, switches & FRICTION
    # Before release and after rejoining the speed envelope the unmodified QSS passes are authoritative.
    if switches:
        start = np.searchsorted(s, apex-430.)
        original_next = v[start]
        for i in range(start, n-1):
            speed, m = v[i], mass[i]
            dt = ds[i]/speed
            x = .5*(s[i]+s[i+1])-apex
            if x > 80. and pressure < .01 and speed == original_next:
                break
            original_next = v[i+1]
            braking = x >= onset and time < duration and x <= 80.
            pedal = braking and (regen or mech)
            tq = 1.
            if lift and x < 0. and time < duration:
                tq = min(1., max(0., .5+(release-x)/(speed*RELEASE_S)))
            demand = 0.
            resist = rho2*cda[i]*speed**2+roll[i]+m*G*grade[i]
            if pedal:
                u = (time+.5*dt)/duration*len(shape)-.5
                a = min(len(shape)-1., max(0., u))
                j = int(a)
                gain = shape[j]+(a-j)*(shape[min(j+1, len(shape)-1)]-shape[j])
                demand = max(0., m*intensity*gain-resist)
            # A 45% rear share and the DC limit bound recovery. Hydraulic braking gets the residual.
            electric = min((1.-front)*demand, motor/(eff_r*speed))
            hydraulic = demand-electric if mech else 0.
            pressure += (hydraulic-pressure)*(-np.expm1(-dt/PRESSURE_S))
            motor_force = electric if regen else 0.
            if regen and lift and tq == 0. and not braking and x < onset:
                motor_force = COAST_W/speed
            if pedal or pressure > 1. or motor_force > 0. or tq < 1.:
                closed[i] = True
                grip = mu*(m*G+rho2*cla[i]*speed**2)
                lateral = m*speed**2*k[i]
                usable = np.sqrt(max(0., grip*grip-lateral*lateral))
                if pedal or pressure > 1. or motor_force > 0.:
                    longitudinal = -min(util*usable, pressure+motor_force)
                else:
                    longitudinal = min(usable, tq*eff*(ice+available[i]*deploy_fraction(speed))/speed)
                acc = (longitudinal-resist)/m
                recovery[i] = min(motor_force, max(0., -longitudinal))
                mechanical[i] = max(0., -longitudinal-recovery[i])
            else:
                acc = _drive_accel(speed, True, m, k[i], grade[i], cla_z[i], cda_z[i], mu, roll[i],
                                   eff, ice, available[i], rho2, traction, rear)
            v[i+1] = min(original_next, np.sqrt(max(VMIN**2, speed**2+2.*ds[i]*acc)))
            if x >= onset:
                time += 2.*ds[i]/(speed+v[i+1])
        else:
            raise ValueError("T1 intervention did not rejoin the full-lap envelope")
    # Replay the same wheel power balance as the S9 control, including the untouched rest of the lap.
    trace = np.empty((5, n))
    trace[0] = v
    for i in range(n):
        nxt = v[(i+1) % n]
        mid = .5*(v[i]+nxt)
        acc = (nxt*nxt-v[i]*v[i])/(2.*ds[i])
        area = cda_z[i] if zones[i] and acc > -.5 and not closed[i] else cda[i]
        required = (mass[i]*(acc+G*grade[i])+rho2*area*mid*mid+roll[i])*mid
        brake = max(0., -required)
        automatic = max(0., brake-(recovery[i]+mechanical[i])*mid)
        dc = min(motor, eff_r*min(brake, recovery[i]*mid+(1.-front)*automatic))
        trace[1, i] = ds[i]/mid
        trace[2, i] = min(available[i]*deploy_fraction(mid), max(0., required/eff-ice))
        trace[3, i] = dc
        trace[4, i] = max(0., brake-dc/eff_r)
    return trace


def neutral(setup, apex, action, shape, switches, reference_scale):
    """Close the battery by solving for full-lap duty, allowing friction to replace small surplus recovery."""
    def residual(factor):
        _, dt, drive, regen, _ = response(factor, setup, apex, action, shape, switches)
        return (drive-regen)@dt/1.e6

    solve = switches or reference_scale is None
    scale = brentq(residual, 0., 1., xtol=1.e-9) if solve else reference_scale
    trace = response(scale, setup, apex, action, shape, switches)
    _, dt, drive, regen, friction = trace
    spill = 0.
    if abs((drive-regen)@dt) > 10.:
        if not solve or not residual(scale-1.e-7) < 0. < residual(scale+1.e-7):
            raise ValueError("unbracketed discharge")
        scale -= 1.e-7
        trace = response(scale, setup, apex, action, shape, switches)
        _, dt, drive, regen, friction = trace
        spill = (regen-drive)@dt
        if not 0. < spill <= 2000.:
            raise ValueError(f"recovery discontinuity of {spill:.2f} J")
        excess = regen*(spill/(regen@dt))
        regen -= excess
        friction += excess/setup[-2]
    soc = np.r_[0., np.cumsum((regen-drive)*dt)/1.e6]
    if (not np.isfinite(trace).all() or abs(soc[-1]) > 1.e-5 or np.ptp(soc) > 4.
            or regen@dt > 8.5e6 or np.any((regen > 0.) & (drive > 0.))):
        raise ValueError("failed replay energy audit")
    return trace, (scale, abs(soc[-1]), np.ptp(soc), spill)
