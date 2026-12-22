"""Spatial midpoint collocation on the Barcelona training line, with a signed DC motor and battery state."""

import casadi as ca
import numpy as np
import pandas as pd

from ..core.car import G
from . import ggv
from .barcelona_sections import BOUNDARIES
from .lapsim import simulate

# FIA Barcelona-Catalunya Doc 31, 13 June 2026. Distances are on the official 4,657 m centreline.
BARCELONA_LENGTH_M = 4657.
ALT1_GATES_M = ((820., 2100.), (2520., 2850.), (3480., 3750.))
PLUGIN = {"expand": True, "print_time": False}
# Starts IPOPT at a solved point: its own multipliers, a small barrier, and no push away from the bounds.
WARM_START = {"warm_start_init_point": "yes", "mu_strategy": "monotone", "mu_init": 1e-6,
              **{f"warm_start_{k}": 1e-8 for k in ("bound_push", "bound_frac", "slack_bound_push", "slack_bound_frac",
                                                   "mult_bound_push")}}


class EnergyLap:
    """Reusable constrained lap. Charge is periodic unless solve() is given a starting charge, as for a qualifying
    lap begun with a charged store. Each harvest cap has its own energy shadow price.

    session (energy_session.LapSession) runs the lap under one session's own FIA limits, with published losses and the
    field's measured speed off full throttle. Without it the lap runs the race's 250 kW sectors and power curve, and
    the backtest car's own wing zones, losses and grip. ice_offset_kw is added to the car's engine power."""

    def __init__(self, calibration, line, zones, fuel_kg, tyre_age, spacing_m=24., *, alt1_gates=ALT1_GATES_M,
                 session=None, ice_offset_kw=0.):
        car = calibration.car("", tyre_age, fuel_kg, age_weight=calibration.path.age_weight)
        line, steps = calibration.path.apply(line)
        geometry = ggv.TwoTrack()
        warm = simulate(line, car, zones, step_m=steps, two_track=geometry)
        s = line.lap_distance(line.s)
        ends = np.asarray(calibration.path.section_ends_m)
        order = np.argsort(s)
        distance = np.r_[0., np.cumsum(calibration.path.section_lengths_m)]
        # Include the physical gates and fixed aero changes exactly on every mesh.
        if session is None:
            mode = np.interp(s, warm.trace.distance, warm.trace.straight_mode, period=line.length) > .5
            switch = s[mode != np.roll(mode, 1)]
            field_gates = np.asarray(alt1_gates, float).reshape(-1, 2)/BARCELONA_LENGTH_M*distance[-1]
        else:
            switch = np.interp(session.switches(), distance, np.r_[0., ends])
            field_gates = session.on_path(session.gates_m).reshape(-1, 2)
        special = np.interp(field_gates.ravel(), distance, np.r_[0., ends])
        knots = np.r_[0., np.arange(spacing_m, line.length-1., spacing_m), ends, switch, special]
        knots = np.unique(np.round(knots, 6))
        knots = knots[np.r_[np.diff(knots) > .01, True]]
        knots[0], knots[-1] = 0., line.length
        grid = np.interp(knots, np.r_[0., ends], distance)
        ds = np.diff(grid)
        mid = (knots[1:]+knots[:-1])/2
        n = len(mid)

        def interp(x, series):
            return np.interp(x, s[order], np.asarray(series)[order], period=line.length)

        z = interp(knots, line.z)
        grade = np.diff(z)/ds
        centre = (grid[:-1]+grid[1:])/2
        active = interp(mid, mode) > .5 if session is None else session.wings_open(centre)
        cda_corner, cla = car.aero(active)
        curvature, node_curvature = np.abs(interp(mid, line.kappa)), interp(knots, line.kappa)
        if session is not None:
            curvature[session.straight(centre)] = node_curvature[session.straight(grid)] = 0.
        self.limit = car.mguk_w/1e6
        self.mode_limit = np.full(n, self.limit)
        for start, end in field_gates:
            self.mode_limit[(centre >= start) & (centre < end)] = .250
        opt = ca.Opti()
        drag, harvest_limit = opt.parameter(), opt.parameter()
        policy, regen_limit = opt.parameter(n), opt.parameter(n)
        # periodic = 1 closes the charge on itself; 0 fixes the start at soc_start and leaves the end free.
        periodic, soc_start, floor = opt.parameter(), opt.parameter(), opt.parameter(n)
        speed = opt.variable(n+1)  # m/s
        soc = opt.variable(n+1)  # MJ
        duty, recover = opt.variable(n), opt.variable(n)  # deployment fraction, recovered DC MW
        ice = opt.variable(n)  # MW at shaft
        bf, br = opt.variable(n), opt.variable(n)  # front/rear friction braking force (kN)
        a, b = speed[:-1], speed[1:]
        v = (a+b)/2
        dt = ds/v
        # Parameterise deployment by duty so a zero speed cap can't create opposing active inequalities.
        # Smooth conservatively over at most 0.1 kW at the linear power-curve knees.
        def lower_min(x, y):
            return .5*(x+y-ca.sqrt((x-y)**2+1e-8))

        kmh = 3.6*(v+.5*ca.sqrt((a-b)**2+1e-8))
        qualifying = session is not None and session.qualifying
        curve = 7.1-.020*kmh if qualifying else lower_min(1.8-.005*kmh, 6.9-.020*kmh)   # C5.2.8, Overtake or not
        raw = lower_min(self.mode_limit, curve)
        cap = ca.if_else(raw <= 0, 0, ca.if_else(raw < .0001, raw**2/.0002, raw-.00005))
        deploy = duty*cap
        electric = deploy-recover
        opt.subject_to(opt.bounded(10, speed, 110))
        # A race lap ends as it starts; a qualifying lap starts at the measured speed and may end slower.
        opt.subject_to(speed[0] == session.speed_kph[0]/3.6 if qualifying else speed[-1] == speed[0])
        store = car.rules["power_unit"]["energy_store_mj"]
        opt.subject_to(opt.bounded(0, soc, store))
        opt.subject_to(soc[0] == periodic*soc[-1] + (1-periodic)*soc_start)
        opt.subject_to(soc[1:] - soc[:-1] == -dt*electric)
        opt.subject_to(opt.bounded(floor, recover, regen_limit))
        opt.subject_to(opt.bounded(0, duty, policy))
        energy_cap = ca.dot(recover, dt) <= harvest_limit
        opt.subject_to(energy_cap)
        opt.subject_to(opt.bounded(0, ice, car.ice_w/1e6 + ice_offset_kw/1000))
        opt.subject_to(bf >= 0)
        opt.subject_to(br >= 0)
        down = .0005*car.rho*cla*v**2
        vertical = car.mass*G/1000
        lateral = car.mass*curvature*v**2/1000
        if session is None:
            motor = car.driveline_eff*deploy - recover/car.regen_eff
            rear_x = 1000*(car.driveline_eff*ice + motor)/v - br
            road, moving_mass, mu = car.mass*G*(car.crr + grade)/1000, car.mass, car.mu
        else:
            loss, cda_corner = session.losses, drag + session.wing_gap_m2
            shaft = ice + loss.motor*deploy - recover/loss.motor
            gear = loss.gearbox   # the gearbox loses power whichever way it flows
            rear_x = 1000*((gear+1/gear)/2*shaft - (1/gear-gear)/2*ca.sqrt(shaft**2+1e-6))/v - br
            drive = .5*(rear_x+ca.sqrt(rear_x**2+1e-4))
            road = loss.force(vertical, down, lateral, drive, geometry) + car.mass*G*grade/1000
            moving_mass, mu = car.mass*loss.inertia, car.mu*session.grip
        wheel = rear_x - bf
        drag_force = .0005*car.rho*(active*drag + (~active)*cda_corner)*v**2
        opt.subject_to(moving_mass*(b**2-a**2)/(2000*ds) == wheel-drag_force-road)

        # Axle limits use the same load-sensitive common-slip tyre peaks as the two-track QSS solver.
        pitch = wheel*geometry.cg_height/geometry.wheelbase
        roll = lateral*geometry.cg_height/geometry.track_width
        split = ca.interpolant("axle_peak", "linear", [np.linspace(0, 1, len(ggv._AXLE_PEAK))], ggv._AXLE_PEAK)
        for front, fx in ((True, bf), (False, rear_x)):
            weight = geometry.front_weight if front else 1-geometry.front_weight
            aero = geometry.front_aero if front else 1-geometry.front_aero
            roll_share = geometry.front_roll if front else 1-geometry.front_roll
            ref = weight*vertical + aero*down
            load = ref + (-pitch if front else pitch)
            opt.subject_to(load >= 2*roll_share*roll + 1e-6)
            safe_load = ca.fmax(load, .01)
            peak = mu*ref*(safe_load/ref)**.88*split(2*roll_share*roll/safe_load)
            opt.subject_to(fx**2+(weight*lateral)**2 <= peak**2)
        node_cap = [ggv.corner_speed(abs(k), car.mass, .5*car.rho*car.cla_corner, mu, geometry, 110.)
                    for k in node_curvature]
        start_speed = np.interp(knots, warm.trace.distance, warm.trace.v_kph/3.6, period=line.length)*.96
        flat_out = active
        if session is not None:
            measured, full = session.measured(grid)
            node_cap, start_speed = np.where(full, node_cap, np.minimum(node_cap, measured)), measured*.98
            flat_out = session.measured(centre)[1]
            # C5.12.4 and 6: power falls at most 150 kW at once, then 100 kW a second, so P kW takes (P-150)/100 s or
            # more to reach zero. held is the power still under that rate. Not modelled: the 1 s hold after the first
            # cut, and the ban on raising power again before a reset.
            held, ahead = opt.variable(n), np.arange(1, n+1) % n
            limited = session.cut_limited(centre)
            rate = np.flatnonzero(limited & limited[ahead] & ((ahead > 0) | (not qualifying)))
            sector_step = np.maximum(self.mode_limit-self.mode_limit[ahead], 0.)
            opt.subject_to(opt.bounded(0, held, self.limit))
            opt.subject_to(held <= deploy)
            opt.subject_to(held >= deploy-.150)
            opt.subject_to((held-held[ahead])[rate] <= .100*dt[rate]+sector_step[rate])
            opt.set_initial(held, .1)
        opt.subject_to(speed <= node_cap)
        # Tiny throughput and ICE costs break ties among equal-time allocations.
        opt.minimize(ca.sum1(dt) + 1e-5*ca.dot(dt, ice+recover))
        opt.set_initial(speed, start_speed)
        opt.set_initial(soc, store/2)
        opt.set_initial(ice, .25)
        self.ipopt = {"print_level": 0, "sb": "yes", "tol": 2e-7, "acceptable_tol": 2e-4, "acceptable_iter": 5,
                      "acceptable_constr_viol_tol": 1e-7, "max_iter": 550 if session is None else 1200,
                      "mu_strategy": "adaptive"}
        opt.solver("ipopt", PLUGIN, self.ipopt)
        self.opt, self.drag, self.harvest_limit = opt, drag, harvest_limit
        self.policy, self.regen_limit = policy, regen_limit
        self.periodic, self.soc_start, self.floor, self.store = periodic, soc_start, floor, store
        self.dt, self.speed, self.soc, self.electric, self.ice = dt, speed, soc, electric, ice
        self.price = opt.dual(energy_cap)
        self.deploy, self.recover = deploy, recover
        self.mid, self.grid, self.line_knots = mid, grid, knots
        self.warm = (np.interp(mid, warm.trace.distance, warm.trace.v_kph, period=line.length) if session is None
                     else 3.6*session.measured(centre)[0])
        self.threshold = warm.deploy_below_kph
        self.active, self.flat_out, self.session, self.curvature = active, flat_out, session, curvature
        self.cut_limited = None if session is None else limited
        self.section = np.array([name for name, _, _ in BOUNDARIES] + ["Run to finish"])[np.searchsorted(ends, mid)]
        self.cold = opt.value(opt.x, opt.initial())
        self.drift_s = .01   # a sound second pass loses under 0.0001 s
        self.twin = None
        self.previous = None
        self.max_harvest = car.rules["power_unit"]["harvest_per_lap_mj"] if session is None else session.harvest_mj

    def warm_started(self, sol):
        """The same problem, set to start from sol: its point and multipliers, with a small barrier. It lives in a copy
        so neither solver is rebuilt, made on first use so that constraints added after __init__ are in it."""
        if self.twin is None:
            self.twin = self.opt.copy()
            self.twin.solver("ipopt", PLUGIN, {**self.ipopt, **WARM_START})
        self.twin.set_value(self.twin.p, self.opt.value(self.opt.p, self.opt.initial()))
        self.twin.set_initial(self.twin.x, sol.value(self.opt.x))
        self.twin.set_initial(self.twin.lam_g, sol.value(self.opt.lam_g))
        return self.twin

    def solve(self, drag, harvest_mj=None, *, threshold=False, deploy_allowed=None, start_soc_mj=None,
              harvest_floor_kw=None):
        """Optionally prohibit deployment on selected mesh intervals while allowing recovery.

        start_soc_mj fixes the charge at the line and frees it at the end of the lap (a qualifying lap on a charged
        store) instead of closing it on itself. harvest_floor_kw forces at least that much DC recovery on each
        interval where it is positive and bans deployment there, whatever the pedal (super clipping). Leaving both
        as None solves the periodic lap unchanged.
        """
        opt = self.opt
        opt.set_value(self.drag, drag)
        harvest_mj = self.max_harvest if harvest_mj is None else harvest_mj
        if not (0 < drag and 0 < harvest_mj <= self.max_harvest):
            raise ValueError("expected positive drag and a harvest cap inside the regulatory limit")
        if start_soc_mj is not None and not 0 <= start_soc_mj <= self.store:
            raise ValueError("expected a starting charge inside the energy store")
        n = len(self.mid)
        floor = np.zeros(n) if harvest_floor_kw is None else np.asarray(harvest_floor_kw, float)/1000
        if floor.shape != (n,) or not np.all((floor >= 0) & (floor <= self.limit)):
            raise ValueError("expected one harvest floor per interval between zero and the MGU-K limit")
        opt.set_value(self.periodic, 1. if start_soc_mj is None else 0.)
        opt.set_value(self.soc_start, 0. if start_soc_mj is None else float(start_soc_mj))
        opt.set_value(self.floor, floor)
        opt.set_value(self.harvest_limit, harvest_mj)
        opt.set_value(self.regen_limit, self.limit*np.ones(n))
        allowed = (self.warm < self.threshold) if threshold else np.ones(n, bool)
        if deploy_allowed is not None:
            mask = np.asarray(deploy_allowed)
            if mask.shape != allowed.shape or mask.dtype != bool:
                raise ValueError("expected one boolean deployment permission per interval")
            allowed = allowed & mask
        allowed = allowed & (floor <= 0)
        opt.set_value(self.policy, allowed)
        if self.previous is not None:
            opt.set_initial(opt.x, self.previous)
        try:
            sol = opt.solve()
        except RuntimeError:
            # A nearby case can put a warm start on the wrong side of a power-cap kink.
            opt.set_initial(opt.x, self.cold)
            sol = opt.solve()
        relaxed_s = float(sol.value(ca.sum1(self.dt)))
        # Refine the relaxed solution with one physical motor direction per spatial interval.
        positive = (sol.value(self.electric) >= 0) & (floor <= 0)
        if self.session is not None:
            # While the cut rate still holds power up the motor can't charge yet, even where the two net out to it.
            positive |= allowed & self.cut_limited & (sol.value(self.deploy) > 5e-4)
        opt.set_value(self.policy, allowed & positive)
        opt.set_value(self.regen_limit, self.limit*(~positive))
        opt.set_initial(opt.x, sol.value(opt.x))
        try:
            # From the usual wide barrier a session's second pass can leave the first one's lap for one seconds slower
            # and still report success.
            sol = (opt if self.session is None else self.warm_started(sol)).solve()
        except RuntimeError:
            opt.set_initial(opt.x, self.cold)
            sol = opt.solve()
        if self.session is not None and sol.value(ca.sum1(self.dt)) > relaxed_s + self.drift_s:
            raise RuntimeError(f"the lap came out more than {self.drift_s} s slower than its first pass")
        self.previous = sol.value(opt.x)
        v, soc = sol.value(self.speed), sol.value(self.soc)
        dt, p = sol.value(self.dt), 1000*sol.value(self.electric)
        overlap = np.minimum(sol.value(self.deploy), sol.value(self.recover))
        if np.max(overlap) > .001:
            raise ValueError(f"simultaneous DC charge and discharge exceeds 1 kW: {overlap.max()*1000:.2f} kW")
        result = pd.DataFrame({"line_m": self.line_knots[:-1], "distance_m": self.grid[:-1], "ds_m": np.diff(self.grid),
                               "section": self.section, "straight_mode": self.active, "dt_s": dt,
                               "zone_limit_kw": 1000*self.mode_limit,
                               "entry_kph": v[:-1]*3.6, "exit_kph": v[1:]*3.6, "soc_start_mj": soc[:-1],
                               "soc_end_mj": soc[1:], "electric_kw": p, "ice_kw": sol.value(self.ice)*1000})
        if self.session is not None:
            result["curvature"] = self.curvature   # the replay's cornering loss needs it
        stats = dict(cda_m2=float(drag), harvest_cap_mj=float(harvest_mj), lap_s=float(sum(dt)),
                     price_s_per_mj=float(sol.value(self.price)), deploy_mj=float(dt @ np.maximum(p, 0)/1000),
                     recover_mj=float(dt @ np.maximum(-p, 0)/1000), soc_min_mj=float(min(soc)),
                     soc_max_mj=float(max(soc)), iterations=int(sol.stats()["iter_count"]))
        if self.session is not None:
            stats["relaxed_s"] = relaxed_s
        return stats, result
