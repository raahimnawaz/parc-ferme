"""Spatial Frenet contouring controller for the Barcelona T1-to-T2 direction change."""

import casadi as ca
import numpy as np
import pandas as pd

from ..core.car import G
from ..models.grip import WINDOW
from .barcelona_backtest import project_distances
from .ggv import _AXLE_PEAK, TwoTrack
from .lapsim import BRAKE_FORCE_G

# Apply at most this much of the plan before solving again from the propagated state.
REPLAN_M = 20.
TIME_TOLERANCE = .01


def turn2_gates(model):
    """Project the training reference's two fixed T2 gates onto this draw's racing line."""
    ref = model.reference
    gates = ref.start_s + (model.corner_fraction[2] + np.array([-WINDOW, WINDOW])) * ref.length
    return project_distances(ref, model.line, gates)


def reference_grid(model, lap, subdivision=1):
    """Retain the S2 sample nodes, inserting the exact timing gates and optional refinement nodes."""
    line = model.line
    trace = lap.trace
    lo, hi = turn2_gates(model)
    inside = trace.distance.between(lo, hi, inclusive="neither")
    nodes = np.r_[lo, trace.distance[inside], hi]
    if subdivision < 1:
        raise ValueError("subdivision must be positive")
    grid = np.r_[np.concatenate([np.linspace(a, b, subdivision, endpoint=False)
                                 for a, b in zip(nodes[:-1], nodes[1:], strict=True)]), hi]
    native = np.isin(grid, nodes[1:-1])
    mid = .5*(grid[:-1]+grid[1:])
    line_distance = line.lap_distance(line.s)

    def interp(values, at):
        return np.interp(at, line_distance, values, period=line.length)

    # The source clock uses constant acceleration within each QSS segment.
    speed = np.sqrt(np.interp(grid, trace.distance, (trace.v_kph/3.6)**2))
    if np.any(interp(model.zones.astype(float), mid) > 0):
        raise ValueError("the Turn 2 corner model assumes corner aero throughout")
    grid_data = pd.DataFrame({"distance": grid, "qss_ms": speed, "s2_sample": native,
                              "kappa": interp(line.kappa, grid),
                              "left": interp(line.width_left, grid), "right": interp(line.width_right, grid)})
    # This local test uses the same speed-gated electrical policy as the S2 reference.
    grid_data["grade"] = interp(line.grade(), grid)
    grid_data["deploy_ms"] = lap.deploy_below_kph/3.6
    return grid_data


def entry_state(row, car):
    """Start tangent to the path with a steady-turn estimate of rear slip and yaw rate."""
    geo = TwoTrack()
    v, k = row.qss_ms, row.kappa
    rear = 1-geo.front_weight
    load = rear*car.mass*G + (1-geo.front_aero)*.5*car.rho*car.cla_corner*v*v
    ratio = np.clip(rear*car.mass*v*v*k/(car.mu*load), -.999, .999)
    rear_slip = np.tan(np.arcsin(ratio)/1.4)/11
    yaw = v*k
    beta = np.arcsin(np.clip(geo.wheelbase*geo.front_weight*yaw*np.cos(rear_slip)/v, -1, 1)) - rear_slip
    steer = np.arctan2(v*np.sin(beta)+geo.wheelbase*rear*yaw, v*np.cos(beta)) + rear_slip
    return np.array([v, 0., -beta, beta, yaw, steer])


class ControllerFailure(RuntimeError):
    """IPOPT could not solve this boundary-value problem."""


def horizon(grid, car, initial, track_speed, previous=None, *, terminal=None, reusable=False,
            maximise_exit=False, state_guess=None, corridor=None, pedal=None, free_terminal_speed=False,
            pace=None, estimate=False, preferred_offset=None, roll_model=None, work_target=None, diagnostics=None,
            ice_budget_mj=None, prior_lap_s=None, balance_recovery=False, platform=None):
    """Plan to the corner exit with dynamic bicycle, axle force limits and rate-limited steering."""
    geo = TwoTrack()
    ds = np.diff(grid.distance)
    n = len(ds)
    mid = grid.select_dtypes("number").rolling(2).mean().iloc[1:]

    def row(a):
        return ca.DM(np.asarray(a, dtype=float)).T

    opt = ca.Opti()
    x = opt.variable(6, n+1)
    u = opt.variable(4, n)  # steer rate, front and rear longitudinal kN, lateral body force kN
    v, offset, heading, beta, yaw, steer = ca.vertsplit(.5*(x[:, :-1]+x[:, 1:]))
    rate, front_control, rear_control, side = ca.vertsplit(u)
    planned_energy = "electric_budget_kj" in grid
    if balance_recovery and (initial is not None or not planned_energy or ice_budget_mj is None):
        raise ValueError("recovery balance requires a periodic fuel-budgeted lap")
    if planned_energy:
        # One net wheel force and a brake bias avoid opposed drive and braking on long horizons.
        net = rear_control
        transition = ca.fmin(1., ca.fmax(0., -net/.2))
        braking = net*transition**3*(10-15*transition+6*transition**2)
        front_x = front_control*braking
        rear_x = net-front_x
        opt.subject_to(opt.bounded(0, front_control, 1))
    else:
        front_x, rear_x = front_control, rear_control
    kappa = row(mid.kappa)
    course = heading + beta
    dt = row(ds)*(1-offset*kappa)/(v*ca.cos(course))
    lf, lr = geo.wheelbase*(1-geo.front_weight), geo.wheelbase*geo.front_weight
    vx, vy = v*ca.cos(beta), v*ca.sin(beta)
    slips = (steer-ca.atan2(vy+lf*yaw, vx), -ca.atan2(vy-lr*yaw, vx))
    peak = ca.interpolant("axle_peak", "linear", [np.linspace(0, 1, len(_AXLE_PEAK))], _AXLE_PEAK)
    if "mass_kg" in grid:
        mass = grid.mass_kg.to_numpy()[:-1]
        if initial is not None or not np.isfinite(mass).all() or (mass < car.rules["mass"]["minimum_kg"]).any():
            raise ValueError("mass schedule requires a periodic solve and valid segment masses")
        mass_t = row(mass/1000)
        vertical = mass_t*G
    else:
        mass_t = car.mass/1000
        vertical = car.mass*G/1000
    if "straight_mode" in grid:
        drag_area, lift_area = car.aero(grid.straight_mode.to_numpy()[:-1])
        cda, cla = row(drag_area), row(lift_area)
    else:
        cda, cla = car.cda_corner, car.cla_corner
    aero = .0005*car.rho*cla*v**2
    pitch = (front_x+rear_x)*geo.cg_height/geo.wheelbase
    drag = .0005*car.rho*cda*v**2
    inertia_t = mass_t
    if platform is not None:
        if initial is not None or not planned_energy or estimate:
            raise ValueError("platform dynamics require a periodic power plan")
        aero, pitch, drag, platform_outputs = platform.solve(
            opt, car, geo, grid, v, course, dt, front_x+rear_x, cda, cla)
        inertia_t = mass_t+platform.rotating_kg/1000
    roll = side*geo.cg_height/geo.track_width
    if roll_model is not None:
        if initial is not None:
            raise ValueError("dynamic roll requires periodic boundary conditions")
        roll_states, roll = roll_model.periodic(opt, side, dt, geo)
    lateral = []
    grip_columns = ["front_grip_scale", "rear_grip_scale"]
    if any(name in grid for name in grip_columns):
        if not all(name in grid for name in grip_columns):
            raise ValueError("expected grip for both axles")
        scales = grid[grip_columns].to_numpy()[:-1]
        if not (np.isfinite(scales) & (scales > 0)).all():
            raise ValueError("invalid axle grip")
    for front, slip, fx in zip((True, False), slips, (front_x, rear_x), strict=True):
        axle = "front" if front else "rear"
        column = axle+"_grip_scale"
        mu = car.mu*row(grid[column].iloc[:-1]) if column in grid else car.mu
        weight = geo.front_weight if front else 1-geo.front_weight
        ref = weight*vertical + (geo.front_aero if front else 1-geo.front_aero)*aero
        load = ref + (-pitch if front else pitch)
        shift = roll*(geo.front_roll if front else 1-geo.front_roll)
        fy = 0
        for wheel in (.5*load-shift, .5*load+shift):
            opt.subject_to(wheel >= .001)
            relative = ca.fmax(wheel/(.5*ref), 1e-5)
            stiffness = 11*relative**-.13
            fy += .5*mu*ref*relative**.88*ca.sin(1.4*ca.atan(stiffness*slip))
        cap = mu*ref*(ca.fmax(load, .001)/ref)**.88*peak(2*ca.fabs(shift)/ca.fmax(load, .001))
        if planned_energy:
            opt.subject_to((fx**2+fy**2)/cap**2 <= 1.)
        else:
            opt.subject_to(fx**2 + fy**2 <= cap**2)
        opt.subject_to(opt.bounded(-np.tan(np.pi/2.8)/11, slip, np.tan(np.pi/2.8)/11))
        lateral.append(fy)

    front_y = lateral[0]*ca.cos(steer) + front_x*ca.sin(steer)
    opt.subject_to(side == front_y + lateral[1])
    forward = rear_x + front_x*ca.cos(steer) - lateral[0]*ca.sin(steer)
    road = drag + vertical*(car.crr + row(mid.grade))
    # Uniform-mass bicycle yaw inertia m*lf*lr is an assumption shared by both modes.
    change = ca.vertcat((forward*ca.cos(beta)+side*ca.sin(beta)-road)/inertia_t,
                        v*ca.sin(course), yaw-kappa*row(ds)/dt,
                        (-forward*ca.sin(beta)+side*ca.cos(beta))/(mass_t*v)-yaw,
                        (lf*front_y-lr*lateral[1])/(mass_t*lf*lr), rate)
    opt.subject_to(x[:, 1:] - x[:, :-1] == ca.repmat(dt, 6, 1)*change)
    if work_target is not None:
        # The local experiment holds the model's own entry speed and changes only
        # the work to the second gate. All subsequent states remain free.
        if initial is not None or not planned_energy:
            raise ValueError("work intervention requires periodic energy plan")
        for i, weight, speed_squared in work_target:
            if not (0 <= i < n and 0 <= weight <= 1 and speed_squared > 0):
                raise ValueError("invalid work gate")
            opt.subject_to((1-weight)*x[0, i]**2+weight*x[0, i+1]**2 == speed_squared)
    if initial is None:
        # The full-lap solve chooses its speed at the main-straight seam.
        opt.subject_to(x[:, 0] == x[:, -1])
    else:
        if reusable:
            boundary = opt.parameter(6)
            opt.set_value(boundary, initial)
            opt.subject_to(x[:, 0] == boundary)
        else:
            opt.subject_to(x[:, 0] == initial)
        if terminal is None and estimate:
            # A reconstruction window has no known exit pose or speed.
            pass
        elif terminal is None:
            if not maximise_exit:
                opt.subject_to(x[0, -1] == grid.qss_ms.iloc[-1])
            opt.subject_to(x[1, -1] == 0)
            opt.subject_to(x[2, -1] + x[3, -1] == 0)
        else:
            first = 1 if free_terminal_speed else 0
            opt.subject_to(x[first:, -1] == terminal[first:])
    opt.subject_to(opt.bounded(10, x[0, :], 110))
    opt.subject_to(opt.bounded(-.45, x[2:4, :], .45))
    if "beta_cap_rad" in grid:
        cap = grid.beta_cap_rad.to_numpy()
        if not np.isfinite(cap).all() or (cap <= 0).any():
            raise ValueError("invalid body sideslip bounds")
        active = np.flatnonzero(cap < .45)
        if len(active):
            opt.subject_to(opt.bounded(-row(cap[active]), x[3, active.tolist()], row(cap[active])))
    opt.subject_to(opt.bounded(-.45, x[5, :], .45))
    half = car.rules["dimensions"]["width_m"]/2
    opt.subject_to(opt.bounded(row(np.minimum(0, half-grid.right)), x[1, :], row(np.maximum(0, grid.left-half))))
    if corridor is not None:
        centre, tolerance = corridor
        nodes = np.flatnonzero(np.isfinite(centre))
        opt.subject_to(opt.bounded(row(centre[nodes]-tolerance), x[1, nodes.tolist()],
                                   row(centre[nodes]+tolerance)))
    if pedal is not None:
        if not planned_energy or len(pedal) != n:
            raise ValueError("pedal replay requires one state per net-wheel-force interval")
        # Use the same observable brake threshold as the existing braking benchmark.
        # A sample transition or unsupported interval leaves the force free.
        for pressed in (False, True):
            segments = np.flatnonzero(pedal == (100 if pressed else 0)).tolist()
            if segments:
                force = rear_control[:, segments]
                load = vertical[:, segments] if "mass_kg" in grid else vertical
                threshold = -load*BRAKE_FORCE_G
                opt.subject_to(force <= threshold if pressed else force >= threshold)
    opt.subject_to(opt.bounded(-.9, rate, .9))
    if not planned_energy:
        opt.subject_to(front_x <= 0)
        opt.subject_to(-front_x*rear_x <= 1e-5)  # kN squared, relaxed complementarity
    # Freeze the QSS deployment policy and apply the power taper at the actual speed.
    motor_kw = ca.fmax(0, ca.fmin(car.mguk_w/1000, ca.fmin(1800-18*v, 6900-72*v)))
    duty = row(mid.qss_ms < grid.deploy_ms.iloc[0])
    available_kw = duty*motor_kw
    centre = 0.
    if preferred_offset is not None:
        if estimate or np.shape(preferred_offset) != (n+1,) or not np.isfinite(preferred_offset).all():
            raise ValueError("expected one finite preferred offset per prediction node")
        centre = row(.5*(preferred_offset[1:]+preferred_offset[:-1]))
    cost = 1 + .12*(offset-centre)**2 + .01*rate**2
    if planned_energy:
        # QSS budgets shaft energy by segment. Unspent electrical energy can stay in the store.
        budget_kw = row(grid.electric_budget_kj.iloc[:-1])/dt
        available_kw = .5*(available_kw+budget_kw-ca.sqrt((available_kw-budget_kw)**2+.01))
        cost += 1e-6*(front_control-.5)**2
    if planned_energy:
        if ice_budget_mj is None:
            opt.subject_to(rear_x <= car.driveline_eff*(car.ice_w/1000 + available_kw)/v)
        else:
            if initial is not None or diagnostics is None or not np.isfinite(ice_budget_mj) or ice_budget_mj <= 0:
                raise ValueError("a positive fuel budget requires an audited full lap")
            # Bound combustion power and its integral. This auxiliary upper bound
            # avoids a kink where rear torque changes sign during braking.
            fraction = opt.variable(1, n)
            combustion = fraction*(car.ice_w/1000)
            opt.subject_to(opt.bounded(0, fraction, 1))
            opt.subject_to(rear_x <= car.driveline_eff*(combustion+available_kw)/v)
            opt.subject_to(ca.sum2(combustion*dt)/1000 <= ice_budget_mj)
            if previous is None:
                opt.set_initial(fraction, .6)
            else:
                v0 = .5*(previous[0][0, :-1]+previous[0][0, 1:])
                opt.set_initial(fraction, np.clip(previous[1][2]*v0/(car.driveline_eff*car.ice_w/1000), 0., 1.))
            # Prefer using the engine allowance before drawing on the motor.
            cost += 1e-7*(car.ice_w/1000-combustion)
        if balance_recovery:
            # Conservative smooth bounds in kW on actual demand and recoverable
            # brake power. The final audit still checks the unsmoothed trace.
            rear_kw = rear_x*v
            excess = rear_kw/car.driveline_eff-combustion
            spend = .5*(excess+ca.sqrt(excess**2+.01))
            braking_kw = .5*(-rear_kw+ca.sqrt(rear_kw**2+.01)-.1)
            limit_kw = car.mguk_w/1000
            supply = .5*car.regen_eff*(braking_kw+limit_kw-ca.sqrt((braking_kw-limit_kw)**2+.01))
            opt.subject_to(ca.sum2((supply-spend)*dt)/1000 >= 0.)
    else:
        if ice_budget_mj is not None:
            raise ValueError("a fuel budget requires a deployment plan")
        opt.subject_to(rear_x*v <= car.driveline_eff*(car.ice_w/1000 + available_kw))
    if track_speed:
        cost += 5*(v-row(mid.qss_ms))**2
    if pace is not None:
        if track_speed or not planned_energy:
            raise ValueError("a pace prior requires a separate QSS energy plan and no measured-speed objective")
        # Previous laps supply soft targets only. The QSS speed still controls motor eligibility.
        speed, throttle, brake = pace
        if any(np.shape(a) != (n+1,) or not np.isfinite(a).all() for a in pace):
            raise ValueError("pace requires finite speed and controls at each node")
        if np.any(speed <= 0) or any(np.any((a < 0) | (a > 1)) for a in (throttle, brake)):
            raise ValueError("pace requires positive m/s and fractional controls")

        def midpoint(a):
            return row(.5*(a[1:]+a[:-1]))

        # Penalise disagreement at scales of 5 m/s and 15 m/s². A lift or braking history
        # discourages opposite wheel effort without equating a pedal signal to wheel force.
        acceleration = (x[0, 1:]-x[0, :-1])/dt
        expected = row(np.diff(speed**2)/(2*ds))
        positive = .5*(net+ca.sqrt(net**2+.01))
        # In replay, the earlier speed profile regularises the unobserved wheel effort.
        speed_scale = 1.75 if "replay_brake" in grid else 5.
        cost += ((v-midpoint(speed))/speed_scale)**2 + ((acceleration-expected)/15)**2
        cost += .05*((1-midpoint(throttle))*(positive/vertical)**2
                     + (1-midpoint(brake))*((net-positive)/vertical)**2)
    if "target_kn" in grid or "effort_weight" in grid:
        if pace is None or not {"target_kn", "effort_weight"}.issubset(grid):
            raise ValueError("effort guidance needs a pace prior, force and coverage")
        force, coverage = grid[["target_kn", "effort_weight"]].to_numpy().T
        if not np.isfinite([force, coverage]).all() or np.any((coverage < 0) | (coverage > 1)):
            raise ValueError("invalid wheel effort target")
        # Soft net wheel force in kN over just the covered fraction of each control interval.
        cost += row(coverage[:-1])*((net-row(force[:-1]))/2.)**2
        if "front_effort_kn" in grid:
            # Match axle allocation only where there is a commanded braking pulse.
            front = grid.front_effort_kn.to_numpy()[:-1]
            if not np.isfinite(front).all() or (front > 0).any():
                raise ValueError("invalid front braking target")
            cost += row(coverage[:-1]*(force[:-1] < 0))*((front_x-row(front))/2.)**2
    if estimate:
        if not planned_energy or pace is not None or track_speed or maximise_exit:
            raise ValueError("reconstruction requires an independent energy plan and measurement objective")
        from .trajectory import estimation_cost
        # Spatial quadrature avoids a spurious incentive to cover a bad observation faster.
        # Body-frame CG acceleration, including resistance along the velocity vector.
        lateral_ms2 = (side-road*ca.sin(beta))/mass_t
        cost = estimation_cost(grid, x, net, rate, vertical, lateral_ms2)
        objective = ca.sum2(row(ds)*cost)
    else:
        objective = ca.sum2(dt*cost)
    if prior_lap_s is not None:
        if initial is not None or pace is None or not np.isfinite(prior_lap_s) or prior_lap_s <= 0:
            raise ValueError("a lap-time prior requires a positive historical time and pace profile")
        # An auxiliary scalar keeps the Hessian of the timing penalty sparse.
        clock = opt.variable()
        opt.subject_to(clock == ca.sum2(dt))
        opt.set_initial(clock, prior_lap_s)
        objective += ((clock-prior_lap_s)/2.)**2
    opt.minimize(-x[0, -1] + 1e-8*objective if maximise_exit else objective)
    if previous is None:
        guess = state_guess
        if guess is None:
            guess = np.column_stack([entry_state(r, car) for r in grid.itertuples()])
        opt.set_initial(x, guess)
        opt.set_initial(u[3, :], mass_t*row(mid.kappa*mid.qss_ms**2))
        if planned_energy:
            opt.set_initial(u[1, :], .5)
            initial_force = (mass_t*row(np.diff(grid.qss_ms**2)/(2*ds))
                             + row(.0005*car.rho*car.cda_corner*mid.qss_ms**2) + vertical*row(car.crr+mid.grade))
            opt.set_initial(u[2, :], initial_force)
    else:
        opt.set_initial(x, previous[0])
        opt.set_initial(u, previous[1])
    options = {"sb": "yes", "print_level": 0, "tol": 1e-7, "max_iter": 600}
    if planned_energy:
        options.update(mu_strategy="adaptive", acceptable_tol=1e-3, acceptable_iter=4,
                       acceptable_constr_viol_tol=1e-7, max_iter=900)
    opt.solver("ipopt", {"expand": True, "print_time": False}, options)
    if reusable:
        if initial is None:
            raise ValueError("a reusable horizon needs an entry state")
        cold_start = opt.initial()

        def solve(state):
            opt.set_value(boundary, state)
            try:
                result = opt.solve()
            except RuntimeError:
                # A previous lap's controls can be a poor initial guess for this input.
                opt.set_initial(cold_start)
                result = opt.solve()
            xx, uu = result.value(x), result.value(u)
            opt.set_initial(x, xx)
            opt.set_initial(u, uu)
            return xx, uu, result.value(dt)
        return solve
    try:
        sol = opt.solve()
    except RuntimeError:
        if estimate:
            # Long windows can accumulate large spatial costs. Preserve the relative
            # measurement weights and all constraints while rescaling IPOPT's objective.
            options.update(obj_scaling_factor=.01)
        elif planned_energy or opt.stats()["return_status"] not in ("Maximum_Iterations_Exceeded",
                                                                    "Infeasible_Problem_Detected"):
            raise
        else:
            # Retry from the original seed with an adaptive barrier: a long braking approach can run out of
            # iterations, and rounding alone can end a replan in a false infeasibility (seen on CI's Linux 3.12).
            options.update(mu_strategy="adaptive", acceptable_tol=1e-3, acceptable_iter=4,
                           acceptable_constr_viol_tol=1e-7, max_iter=1200)
        opt.solver("ipopt", {"expand": True, "print_time": False}, options)
        sol = opt.solve()
    if diagnostics is not None:
        if platform is not None:
            for name, value in platform_outputs.items():
                diagnostics[name] = np.r_[np.asarray(sol.value(value)).reshape(n), np.nan]
        if ice_budget_mj is not None:
            limit = sol.value(combustion)
            demand = np.maximum(0., sol.value(rear_x*v/car.driveline_eff))
            diagnostics["ice_kw"] = np.r_[np.minimum(demand, np.maximum(limit, 0.)), 0.]
        if roll_model is not None:
            diagnostics["roll_rad"], diagnostics["roll_rate_rad_s"] = sol.value(roll_states)
        for name, value in (("load_shift_kn", roll), ("road_kn", road), ("forward_kn", forward),
                            ("side_kn", side), ("rear_kn", rear_x), ("front_kn", front_x)):
            diagnostics[name] = np.r_[np.asarray(sol.value(value)).reshape(n), np.nan]
    return (np.asarray(sol.value(x)).reshape(6, n+1), np.asarray(sol.value(u)).reshape(4, n),
            np.asarray(sol.value(dt)).reshape(n))


def drive(grid, car, *, track_speed):
    initial = entry_state(grid.iloc[0], car)
    previous = None
    parts = []
    i = 0
    while i < len(grid)-1:
        local = grid.iloc[i:]
        try:
            x, u, dt = horizon(local, car, initial, track_speed, previous)
        except RuntimeError as exc:
            if "return_status is" not in str(exc):
                raise
            status = str(exc).split("return_status is")[-1].strip(" '\n")
            raise ControllerFailure(f"{status} at {local.distance.iloc[0]:.2f} m") from exc
        count = min(len(dt), local.distance.searchsorted(local.distance.iloc[0]+REPLAN_M))
        data = pd.DataFrame(x[:, :count].T, columns=["speed_ms", "offset_m", "heading_rad", "beta_rad",
                                                     "yaw_rad_s", "steer_rad"])
        data["dt_s"] = dt[:count]
        data["distance"] = local.distance.to_numpy()[:count]
        data["solve"] = len(parts)+1
        parts.append(data)
        initial, previous = x[:, count], (x[:, count:], u[:, count:])
        i += count
    final = dict(zip(data.columns[:6], initial, strict=True))
    parts.append(pd.DataFrame([{**final, "dt_s": 0., "distance": grid.distance.iloc[-1], "solve": len(parts)}]))
    return pd.concat(parts, ignore_index=True)
