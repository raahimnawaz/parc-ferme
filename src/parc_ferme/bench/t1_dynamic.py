"""Local MPCC bicycle replay of the Barcelona braking approach with matched QSS boundaries."""

import casadi as ca
import numpy as np

from ..core.car import G
from ..core.ers import deploy_fraction_array
from ..sim.ggv import _AXLE_PEAK, TwoTrack
from ..sim.roll import Roll
from ..sim.turn2_mpcc import entry_state

PITCH = Roll(inertia=1100., stiffness=900_000.)
ARMS = ("mpcc", "switches", "release", "pitch", "roll", "grip", "line", "joint", "joint_observed")


def transfer(opt, moment, dt, suspension, enable):
    """Propagate suspension state from zero rates, with static transfer as the reference."""
    z = opt.variable(2, moment.size2()+1)
    angle, rate = ca.vertsplit(z[:, :-1])
    phi, velocity, delivered = suspension.step(angle, rate, moment, dt)
    opt.subject_to(z[:, 0] == 0.)
    opt.subject_to(z[:, 1:] == ca.vertcat(phi, velocity))
    return moment+enable*(delivered-moment)


def request(x, action, shape, v, mass, resist, available, efficiency, taper, *, hold=False):
    """Form a wheel-force request from pedal timing and the training-only brake pulse."""
    release, onset, duration, intensity = action
    gain = shape.copy()
    if taper:
        # Taper the last third smoothly to zero while preserving total pulse area.
        gain *= .5+.5*np.cos(np.pi*np.clip(((np.arange(len(gain))+.5)/len(gain)-.65)/.35, 0., 1.))
        gain /= gain.mean()
    # Integrate the unconstrained pulse on a fine time grid to locate its phase along the road.
    t = np.linspace(0., duration, 301)
    profile = np.interp(t/duration, (np.arange(len(shape))+.5)/len(shape), gain)
    init = np.interp(onset, x, v)
    speed = np.maximum(10., init-intensity*np.r_[0., np.cumsum(.5*(profile[:-1]+profile[1:])*np.diff(t))])
    distance = onset+np.r_[0., np.cumsum(.5*(speed[:-1]+speed[1:])*np.diff(t))]
    phase = np.interp(x, distance, t)
    braking = np.clip(.5+(x-onset)/(v*.12), 0., 1.)
    if not hold:
        braking *= np.clip(.5+(distance[-1]-x)/(v*.12), 0., 1.)
    throttle = np.clip(.5+(release-x)/(v*.24), 0., 1.)
    demand = np.maximum(0., mass*intensity*np.interp(phase, t, profile)-resist)
    return throttle*(1.-braking)*efficiency*available/v-braking*demand, distance[-1]


def planner(n, beta_limit=.14, flexible=False, feedback=False, timing_only=False):
    """Compile once per mesh. Use the Turn 2 spatial bicycle and both axle contact constraints."""
    opt = ca.Opti()
    geo = TwoTrack()
    x, u = opt.variable(6, n+1), opt.variable(4, n)
    start, finish = opt.parameter(6), opt.parameter()
    road, limits = opt.parameter(10, n), opt.parameter(2, n+1)
    ds, k, grade, mass, lift, drag, duty, target, weight, budget = ca.vertsplit(road)
    cfg = opt.parameter(10)
    mu, crr, eff, ice, regen, motor, pitch_on, roll_on, combined, balance = ca.vertsplit(cfg)
    v, offset, heading, beta, yaw, steer = ca.vertsplit(.5*(x[:, :-1]+x[:, 1:]))
    rate, bias, net, side = ca.vertsplit(u)
    course = heading+beta
    dt = ds*(1-offset*k)/(v*ca.cos(course))
    lf, lr = geo.wheelbase*(1-geo.front_weight), geo.wheelbase*geo.front_weight
    vx, vy = v*ca.cos(beta), v*ca.sin(beta)
    slips = (steer-ca.atan2(vy+lf*yaw, vx), -ca.atan2(vy-lr*yaw, vx))
    transition = ca.fmin(1., ca.fmax(0., -net/.2))
    brake = net*transition**3*(10-15*transition+6*transition**2)
    front = bias*brake
    rear = net-front
    pitch = transfer(opt, net*geo.cg_height*1000, dt, PITCH, pitch_on)/(geo.wheelbase*1000)
    roll = transfer(opt, side*geo.cg_height*1000, dt, Roll(), roll_on)/(geo.track_width*1000)
    peak = ca.interpolant("axle", "linear", [np.linspace(0., 1., len(_AXLE_PEAK))], _AXLE_PEAK)
    lateral = []
    for i, fx in enumerate((front, rear)):
        ref = mass*G*(geo.front_weight if not i else 1-geo.front_weight)
        ref += lift*v*v*(geo.front_aero if not i else 1-geo.front_aero)
        load = ref+(pitch if i else -pitch)
        shift = roll*(1-geo.front_roll if i else geo.front_roll)
        fy = 0.
        for wheel in (.5*load-shift, .5*load+shift):
            opt.subject_to(wheel >= .001)
            rel = ca.fmax(wheel/(.5*ref), .00001)
            fy += .5*mu*ref*rel**.88*ca.sin(1.4*ca.atan(11*rel**-.13*slips[i]))
        safe = ca.fmax(load, .001)
        cap = mu*ref*(safe/ref)**.88*peak(2*ca.fabs(shift)/safe)
        # Keep the original force circle in all modes. Also reduce cornering stiffness under braking.
        fy *= ca.sqrt(ca.fmax(.1, 1.-combined*.5*(fx/cap)**2))
        opt.subject_to((fx**2+fy**2)/cap**2 <= 1.)
        opt.subject_to(opt.bounded(-np.tan(np.pi/2.8)/11, slips[i], np.tan(np.pi/2.8)/11))
        lateral.append(fy)
    front_y = lateral[0]*ca.cos(steer)+front*ca.sin(steer)
    opt.subject_to(side == front_y+lateral[1])
    forward = rear+front*ca.cos(steer)-lateral[0]*ca.sin(steer)
    loss = drag*v**2+mass*G*(crr+grade)
    change = ca.vertcat((forward*ca.cos(beta)+side*ca.sin(beta)-loss)/mass,
                        v*ca.sin(course), yaw-k*ds/dt,
                        (-forward*ca.sin(beta)+side*ca.cos(beta))/(mass*v)-yaw,
                        (lf*front_y-lr*lateral[1])/(mass*lf*lr), rate)
    opt.subject_to(x[:, 1:]-x[:, :-1] == ca.repmat(dt, 6, 1)*change)
    opt.subject_to(x[:, 0] == start)
    opt.subject_to(x[0, -1] == finish)
    opt.subject_to(x[1, -1] == 0.)
    opt.subject_to(x[2, -1]+x[3, -1] == 0.)
    opt.subject_to(opt.bounded(10., x[0, :], 110.))
    opt.subject_to(opt.bounded(-.45, x[2, :], .45))
    if not 0. < beta_limit <= .14:
        raise ValueError("sideslip limit outside replay range")
    opt.subject_to(opt.bounded(-beta_limit, x[3, :], beta_limit))
    opt.subject_to(opt.bounded(-.45, x[5, :], .45))
    opt.subject_to(opt.bounded(-limits[0, :], x[1, :], limits[1, :]))
    opt.subject_to(opt.bounded(-.9, rate, .9))
    opt.subject_to(opt.bounded(.15, bias, .85))
    # Electric work must fit the original segment allocations and return the same net charge.
    taper = ca.fmax(0., ca.fmin(motor, ca.fmin(1800-18*v, 6900-72*v)))
    shaft = net*v/eff
    opt.subject_to(shaft <= ice+(1. if flexible else duty)*taper)
    if not flexible:
        opt.subject_to((shaft-ice)*dt <= budget)
    electric = ca.fmax(0., shaft-ice)
    recovered = ca.fmin(motor, ca.fmax(0., -rear*v*regen))
    power = opt.variable(2, n)
    opt.subject_to(power[0,:] >= (shaft-ice)/100.)
    opt.subject_to(power[0,:] >= 0.)
    if flexible:
        opt.subject_to(ca.sum2(power[0,:]*dt) <= ca.sum2(budget)/100.)
    opt.subject_to(power[1,:] <= (bias-1)*brake*v*regen/100.)
    opt.subject_to(power[1,:] <= motor/100.)
    opt.subject_to(ca.sum2((power[1,:]-power[0,:])*dt)/10 >= balance)
    control_cost = weight*((net-target)/6)**2
    if feedback:
        from .pedal_state import transitions
        full = eff*(ice+(1. if flexible else duty)*taper)/v
        control_cost, bind, probabilities = transitions(
            opt, ca, v, k, mass, lift, mu, full, net, target, weight, timing_only)
    cost = 1+.12*offset**2+.01*rate**2+.005*(bias-.55)**2+control_cost
    opt.minimize(ca.sum2(dt*cost))
    opt.solver("ipopt", {"expand": True, "print_time": False},
               {"sb": "yes", "print_level": 0, "tol": 2.e-6, "max_iter": 160,
                "acceptable_tol": 1.e-3, "acceptable_iter": 3, "acceptable_constr_viol_tol": 1.e-6,
                "mu_strategy": "adaptive"})

    def solve(seed, controls, data, bounds, config, policy=None):
        for parameter, value in ((start, seed[:, 0]), (finish, seed[0, -1]), (road, data),
                                 (limits, bounds), (cfg, config)):
            opt.set_value(parameter, value)
        opt.set_initial(x, seed)
        opt.set_initial(u, controls)
        if feedback:
            bind(policy)
        sol = opt.solve()
        outputs = (x, u, dt, electric, recovered, probabilities) if feedback else (x, u, dt, electric, recovered)
        return tuple(sol.value(item) for item in outputs)

    return solve


def replace_window(solve, path, car, setup, trace, scale, apex, action, shape, arm, stride=5, *,
                   horizon=90., free_after=None, diagnostics=None, approach=340., feedback=None):
    """Replace the QSS trajectory locally. Rejoin at equal speed and net stored energy."""
    from types import SimpleNamespace

    s, _, slope, lengths, _, args, _, duty = setup[:8]
    v, dt, drive, regen = trace[:4]
    start = np.searchsorted(s, apex-approach)
    nodes = np.arange(start, np.searchsorted(s, apex+horizon)+1, stride)
    a, b = nodes[0], nodes[-1]
    order = np.argsort(path.lap_distance(path.s))
    road = s[nodes]
    mid = .5*(road[1:]+road[:-1])-apex

    def total(values):
        return np.diff(np.r_[0., np.cumsum(values)][nodes])

    ds = total(lengths)
    kappa = path.kappa[order]
    k = total(kappa*lengths)/ds
    grade = total(slope*lengths)/ds
    mass = total(args[4]*lengths)/ds/1000
    seed = np.column_stack([entry_state(SimpleNamespace(qss_ms=v[j], kappa=kappa[j]), car) for j in nodes])
    speed = .5*(v[nodes[1:]]+v[nodes[:-1]])
    power = total(drive*dt)/1000
    net_mj = (regen[a:b]-drive[a:b])@dt[a:b]/1.e6
    fraction = total(lengths*duty)*scale/ds
    straight = (mid < action[0]) & (mid < -150.)
    if approach != 340.:
        straight = (mid < action[0]) & (total(setup[4]*lengths) > .5*ds)
    drag, lift = [x*car.rho/2000 for x in car.aero(straight)]
    loss = drag*speed**2+mass*G*(car.crr+grade)
    available = (car.ice_w+fraction*car.mguk_w*deploy_fraction_array(speed))/1000
    joint = arm.startswith("joint")
    command, stop = request(mid, action, shape, speed, mass, loss, available, car.driveline_eff,
                            arm == "release" or joint)
    weight = np.clip(.5+(stop-mid)/12., 0., 1.)
    if free_after is not None:
        weight *= np.clip(.5+(free_after-mid)/12., 0., 1.)
    data = np.stack([ds, k, grade, mass, lift, drag, fraction, command, weight, power])
    width = 2. if arm == "line" or joint else .20
    bounds = np.clip(np.stack([w[order[nodes]] for w in (path.width_right, path.width_left)])
                     -car.rules["dimensions"]["width_m"]/2, 0., width)
    config = np.array([car.mu, car.crr, car.driveline_eff, car.ice_w/1000, car.regen_eff, car.mguk_w/1000,
                       arm == "pitch" or joint, arm == "roll" or joint, arm == "grip" or joint, net_mj])
    controls = np.stack([np.zeros_like(k), np.full_like(k, .55), mass*np.diff(v[nodes]**2)/(2*ds)+loss,
                         mass*speed**2*k])
    if feedback is None:
        state, u, time, electric, recovered = solve(seed, controls, data, bounds, config)
    else:
        from .pedal_state import event_position
        model, active = feedback
        tail, _ = request(mid, action, shape, speed, mass, loss, available, car.driveline_eff, False, hold=True)
        ahead = np.interp(mid+apex+25., s, abs(kappa))
        state, u, time, electric, recovered, probs = solve(
            seed, controls, data, bounds, config, (model, np.stack([mid, ahead, tail]), active))
        if diagnostics is not None:
            diagnostics.update(pred_off=event_position(mid, probs[0]), pred_gas=event_position(mid, probs[1]))
    spent = electric@time/1000
    if diagnostics is not None:
        late = (mid >= -18.) & (mid < 40.)
        diagnostics.update(request_end=stop, spent_kj=spent*1000., budget_kj=power.sum(),
                           late_kj=electric[late]@time[late], late_budget=power[late].sum(),
                           positive_kj=np.maximum(u[2, late], 0.)@(ds[late]),
                           brake_kj=np.maximum(-u[2, late], 0.)@(ds[late]))
    fraction_used = (net_mj+spent)/(recovered@time/1000)
    if not 0 <= fraction_used <= 1.00001 or spent > power.sum()/1000+1.e-5:
        raise ValueError("local battery allocation")
    flow = (regen-drive)*dt/1.e6
    soc = np.cumsum(np.r_[0., flow[:a], (recovered*fraction_used-electric)*time/1000, flow[b:]])
    if abs(soc[-1]) > 1.e-5 or np.ptp(soc) > 4. or np.any(np.abs(state[3]) > .14001):
        raise ValueError("hybrid replay audit")
    return road, state, time, time.sum()-dt[a:b].sum(), np.ptp(soc), abs(soc[-1])
