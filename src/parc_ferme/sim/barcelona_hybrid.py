"""Continuous Barcelona hybrid lap, starting on the main straight before T1 braking."""

import numpy as np
import pandas as pd

from .barcelona_sections import section_gates
from .turn2_mpcc import drive, horizon, turn2_gates

STATE_COLUMNS = ["speed_ms", "offset_m", "heading_rad", "beta_rad", "yaw_rad_s", "steer_rad"]


def course(model, lap, spacing, *, full, upstream_m=0.):
    """Unwrapped distance starting at the published T1 braking-section gate, with scoring gates exactly on mesh."""
    line = model.line
    gates = section_gates(model)
    t2 = turn2_gates(model)
    start = gates.end.iloc[0]-upstream_m
    end = start+line.length if full else t2[1]
    tr = lap.trace
    braking = tr.loc[tr.distance.between(start, t2[0]) & tr.brake.gt(0), "distance"]
    if braking.empty or braking.min() <= start+line.ds:
        raise ValueError("MPCC start must precede QSS braking")
    # Insert all section, scoring and aero boundaries before refining the intervals.
    events = np.r_[0., gates.end, t2, tr.distance[tr.straight_mode != np.roll(tr.straight_mode, 1)]]
    events = start + (events-start) % line.length
    special = np.unique(np.r_[start, events[(events > start+.001) & (events < end-.001)], end])
    nodes = np.concatenate([np.linspace(a, b, int(np.ceil((b-a)/spacing)), endpoint=False)
                            for a, b in zip(special[:-1], special[1:], strict=True)])
    nodes = np.r_[nodes, end]
    wrapped = nodes % line.length
    mid = .5*(nodes[1:]+nodes[:-1]) % line.length
    seg = (tr.distance.searchsorted(mid, side="right")-1) % len(tr)

    def interp(data):
        return np.interp(wrapped, line.lap_distance(line.s), data, period=line.length)

    v = np.sqrt(np.interp(wrapped, tr.distance, (tr.v_kph/3.6)**2, period=line.length))
    grid = pd.DataFrame({"distance": nodes, "qss_ms": v, "kappa": interp(line.kappa),
                         "left": interp(line.width_left), "right": interp(line.width_right),
                         "grade": interp(line.grade()), "deploy_ms": lap.deploy_below_kph/3.6,
                         "straight_mode": np.r_[tr.straight_mode.to_numpy()[seg], False]})
    if full:
        # Integrate the native QSS segment energy at every new boundary, including the timing-line seam.
        qss_edges = np.r_[tr.distance, tr.distance.iloc[0]+line.length]
        cumulative = np.r_[0., np.cumsum(tr.deploy_kw*tr.t_step)]
        turns, pos = np.divmod(nodes-qss_edges[0], line.length)
        energy = turns*cumulative[-1] + np.interp(pos+qss_edges[0], qss_edges, cumulative)
        grid["electric_budget_kj"] = np.r_[np.diff(energy), 0.]
    return grid, t2


def periodic_plan(grid, car, previous=None):
    """Optimise a periodic trajectory with free speed at the seam and every corner."""
    x, u, dt = horizon(grid, car, None, False, previous)
    if not np.allclose(x[:, 0], x[:, -1], rtol=0, atol=1e-5):
        raise ValueError("hybrid lap failed state closure")
    return x, u, dt


def upstream(model, car, lap, spacing, *, upstream_m=0.):
    grid, _ = course(model, lap, spacing, full=False, upstream_m=upstream_m)
    return drive(grid, car, track_speed=False)


def warm_start(old_grid, x, u, grid):
    old = old_grid.distance.to_numpy()
    new = grid.distance.to_numpy()
    old_mid, new_mid = .5*(old[1:]+old[:-1]), .5*(new[1:]+new[:-1])
    return (np.array([np.interp(new, old, values) for values in x]),
            np.array([np.interp(new_mid, old_mid, values) for values in u]))


def hybrid_trace(grid, car, x, u, dt, *, ice_kw=None, initial_charge_mj=None):
    """Audit rear-wheel energy with either a periodic battery or an explicit starting charge."""
    speed = .5*(x[0, :-1]+x[0, 1:])
    bias, net = u[1], u[2]
    transition = np.clip(-net/.2, 0., 1.)
    front = bias*net*transition**3*(10-15*transition+6*transition**2)
    power_kw = (net-front)*speed
    engine = car.ice_w/1000 if ice_kw is None else np.asarray(ice_kw)
    if ice_kw is not None and (engine.shape != dt.shape or not np.isfinite(engine).all()
                               or (engine < 0).any() or (engine > car.ice_w/1000+1e-4).any()):
        raise ValueError("invalid engine schedule")
    deployed = np.maximum(0., power_kw/car.driveline_eff-engine)*dt/1000
    regen_limit = car.mguk_w/1000
    if "regen_limit_kw" in grid:
        request = grid.regen_limit_kw.to_numpy()[:-1]
        if not np.isfinite(request).all() or (request < 0.).any():
            raise ValueError("invalid regeneration request")
        regen_limit = np.minimum(request, regen_limit)
    possible = car.regen_eff*np.clip(-power_kw, 0, regen_limit)*dt/1000
    if np.any(deployed*1000 > grid.electric_budget_kj.iloc[:-1].to_numpy()+1e-3):
        raise ValueError("hybrid exceeds a QSS segment deployment budget")
    if initial_charge_mj is None:
        recovery = possible*(deployed.sum()/possible.sum()) if possible.sum() else np.zeros_like(possible)
        charge = np.r_[0., np.cumsum(recovery-deployed)]
        charge -= charge.min()
    else:
        from .stint_state import battery_path
        power = car.rules["power_unit"]
        recovery, charge = battery_path(initial_charge_mj, deployed, possible, power["energy_store_mj"],
                                        power["harvest_per_lap_mj"])

    frame = pd.DataFrame(x.T, columns=STATE_COLUMNS)
    frame["distance"] = grid.distance
    frame["dt_s"] = np.r_[dt, 0.]
    frame["deployed_mj"] = np.r_[deployed, 0.]
    frame["recoverable_mj"] = np.r_[possible, 0.]
    frame["recovered_mj"] = np.r_[recovery, 0.]
    frame["charge_mj"] = charge
    return frame


def qss_trace(lap, length):
    tr = lap.trace
    return pd.DataFrame({"distance": np.r_[tr.distance, tr.distance.iloc[0]+length],
                         "speed_ms": np.r_[tr.v_kph, tr.v_kph.iloc[0]]/3.6,
                         "dt_s": np.r_[tr.t_step, 0.]})


def interval(trace, start, end, length):
    """Read the clock and speed between gates, including gates on either side of the lap seam."""
    dist = trace.distance.to_numpy()
    speed = trace.speed_ms.to_numpy()
    clock = np.r_[0., trace.dt_s.to_numpy()[:-1].cumsum()]
    turns, offset = np.divmod(np.array([start, end])-dist[0], length)
    where = dist[0]+offset
    gates = np.sqrt(np.interp(where, dist, speed**2))
    # QSS acceleration is constant per segment. Dynamic timing gates are inserted at solve nodes.
    i = np.clip(np.searchsorted(dist, where, side="right")-1, 0, len(speed)-2)
    weight = (where-dist[i])/(dist[i+1]-dist[i]) * (speed[i]+speed[i+1])/(speed[i]+gates)
    times = turns*clock[-1]+clock[i]+weight*np.diff(clock)[i]
    included = (dist-start) % length
    interior = speed[(included > 1e-8) & (included < end-start-1e-8)]
    return {"time_s": times[1]-times[0], "entry_kph": 3.6*gates[0], "exit_kph": 3.6*gates[1],
            "min_kph": 3.6*min(gates.min(), interior.min(initial=np.inf))}


def charge_neutral_plan(grid, car, previous, fraction):
    """Preserve the QSS deployment locations, scaling their budgets to recoverable rear braking work."""
    budget = grid.electric_budget_kj.copy()
    for _ in range(8):
        bounded = grid.assign(electric_budget_kj=budget*fraction)
        print(f"Hybrid periodic solve, {len(grid)-1} intervals, {fraction:.3f} of the QSS electrical budget",
              flush=True)
        x, u, dt = periodic_plan(bounded, car, previous)
        trace = hybrid_trace(bounded, car, x, u, dt)
        deployed = trace.deployed_mj.sum()
        recovered = min(trace.recoverable_mj.sum(), car.rules["power_unit"]["harvest_per_lap_mj"])
        swing = trace.charge_mj.max()
        ratio = min(recovered/max(1e-10, deployed), car.rules["power_unit"]["energy_store_mj"]/max(1e-10, swing))
        if deployed <= 1e-8 or ratio >= 1:
            return trace, x, u, fraction
        # Leave a small margin because changing deployment also changes the braking trajectory.
        fraction *= .95*ratio
        previous = x, u
    raise ValueError("could not close the hybrid battery budget after eight replans")


def replay_plan(grid, car, guide_x, guide_u, fraction):
    """Drive one lap with finite lookahead, aiming at the periodic plan's future state every solve."""
    grid = grid.assign(electric_budget_kj=grid.electric_budget_kj*fraction)
    distance = grid.distance.to_numpy()
    state = guide_x[:, 0]
    states, controls, times = [], [], []
    start = 0
    while start < len(grid)-1:
        end = min(len(grid)-1, np.searchsorted(distance, distance[start]+240.))
        take = end if end == len(grid)-1 else np.searchsorted(distance, distance[start]+80.)
        hint = guide_x[:, start:end+1], guide_u[:, start:end]
        x, u, dt = horizon(grid.iloc[start:end+1], car, state, False, hint, terminal=guide_x[:, end])
        count = take-start
        states.append(x[:, :count])
        controls.append(u[:, :count])
        times.append(dt[:count])
        state = x[:, count]
        start = take
    x = np.column_stack([*states, state])
    if not np.allclose(x[:, 0], x[:, -1], rtol=0, atol=1e-5):
        raise ValueError("hybrid controller failed to return to its initial state")
    trace = hybrid_trace(grid, car, x, np.hstack(controls), np.concatenate(times))
    if (trace.recovered_mj > trace.recoverable_mj+1e-7).any() or (
        abs(trace.deployed_mj.sum()-trace.recovered_mj.sum()) > 1e-6 or
        trace.charge_mj.max() > car.rules["power_unit"]["energy_store_mj"]+1e-6 or
        trace.recovered_mj.sum() > car.rules["power_unit"]["harvest_per_lap_mj"]+1e-6
    ):
        raise ValueError("hybrid controller replay failed its periodic energy audit")
    return trace
