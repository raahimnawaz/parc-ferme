"""Estimate continuous driver paths on a periodic, energy-budgeted MPCC lap."""

from dataclasses import dataclass

import numpy as np
from scipy.interpolate import CubicHermiteSpline
from scipy.ndimage import gaussian_filter1d

from ..core.track import Registration
from .barcelona_hybrid import hybrid_trace
from .turn2_mpcc import horizon


@dataclass
class History:
    """One row per green lap. Only the traffic scenario and tyre state can come from a test lap."""
    driver: np.ndarray
    start: np.ndarray
    finish: np.ndarray
    age: np.ndarray
    compound: np.ndarray
    controls: np.ndarray  # lap x 3 x reference station, m/s, fractional throttle and brake
    exposure: np.ndarray  # lap x reference station, 0 in clear air, 1 at zero headway

    def prior(self, i, *, individual, traffic):
        """Estimate the speed and pedal traces from already completed laps at every station."""
        past = (self.finish <= self.start[i]) & (self.start < self.start[i])
        same = self.driver[past] == self.driver[i]
        if not past.any() or (individual and not same.any()):
            raise ValueError("no eligible history")
        # The bandwidths and shrinkage below are fixed modelling choices, never fitted to test errors.
        base = np.exp(-abs(self.age[past]-self.age[i])/6)
        base *= np.where(self.compound[past] == self.compound[i], 1., .5)
        samples = self.controls[past]
        valid = np.isfinite(samples).all(axis=1)
        weights = valid * base[:, None]
        if traffic:
            delta = self.exposure[past] - self.exposure[i]
            # Missing observations leave the original tyre weights alone.
            weights *= np.exp(-.5*(np.nan_to_num(delta)/.35)**2)

        def aggregate(w):
            return np.einsum("ij,ikj->kj", w, np.nan_to_num(samples))

        total = weights.sum(axis=0)
        mean = aggregate(weights)/np.where(total > 0, total, np.nan)
        if individual:
            # Two equivalent pooled observations regularise sparse driver histories.
            personal = weights * same[:, None]
            mean = (aggregate(personal)+2*mean)/(personal.sum(axis=0)+2)
        supported = np.isfinite(mean).all(axis=0)
        if supported.mean() < .9:
            raise ValueError("insufficient prior coverage")
        stations = np.arange(len(total))
        for values in mean:
            values[~supported] = np.interp(stations[~supported], stations[supported], values[supported],
                                           period=len(stations))
        # The input grid is approximately 5 m. Wrap on the straight without a forced line or speed reset.
        smoothed = gaussian_filter1d(mean, 2., axis=1, mode="wrap")
        # A convolution of ones can exceed unity by one floating-point ulp.
        smoothed[1:] = np.clip(smoothed[1:], 0., 1.)
        return smoothed


def projected_distance(ref, x, y):
    """Map one ordered, closed trajectory to the fixed timing planes, including an arbitrary seam."""
    along, _ = Registration.identity().project(ref, x, y)
    d = np.unwrap(ref.lap_distance(along), period=ref.length)
    if (np.diff(d) <= 0).any() or abs(d[-1]-d[0]-ref.length) > 1e-4:
        raise ValueError("trajectory must make one forward lap")
    return d


def coordinates(line, distance, offset):
    s = line.lap_distance(line.s)
    nx, ny = line.normals()
    def at(values):
        return np.interp(distance, s, values, period=line.length)
    return at(line.x)+offset*at(nx), at(line.y)+offset*at(ny)


def clearance(line, car, tr):
    """Check a Hermite interpolation every 50 cm using the solved velocity directions."""
    s = tr.distance.to_numpy()
    sample = np.r_[np.arange(s[0], s[-1], .5), s[-1]]
    stations = line.lap_distance(line.s)
    kappa = np.interp(s, stations, line.kappa, period=line.length)
    slope = (1-kappa*tr.offset_m)*np.tan(tr.heading_rad+tr.beta_rad)
    off = CubicHermiteSpline(s, tr.offset_m, slope)(sample)
    left = np.interp(sample, stations, line.width_left, period=line.length)
    right = np.interp(sample, stations, line.width_right, period=line.length)
    return float(np.minimum(left-off, right+off).min()-car.rules["dimensions"]["width_m"]/2)


def narrower(grid):
    return grid.assign(left=grid.left-.1, right=grid.right-.1)


def solve_line(grid, car, line, previous=None, *, pace=None, corridor=None, preferred_offset=None,
               roll_model=None, work_target=None, audit=False, ice_budget_mj=None, prior_lap_s=None,
               balance_recovery=False, initial_charge_mj=None, platform=None):
    """The speed prior does not set motor availability or replace the optimisation constraints."""
    dynamic = "motor_fraction" in grid
    if dynamic and (initial_charge_mj is None or balance_recovery):
        raise ValueError("dynamic replay requires carried charge")
    if initial_charge_mj is not None and not dynamic:
        from .stint_state import funded_budget
        if balance_recovery:
            raise ValueError("choose periodic or carried charge")
        grid = grid.assign(electric_budget_kj=funded_budget(grid.electric_budget_kj, initial_charge_mj))
    for attempt in range(4 if platform is not None else 2):
        diagnostics = {} if audit else None
        pedal = grid.replay_brake.to_numpy()[:-1] if "replay_brake" in grid else None
        x, u, dt = horizon(grid, car, None, False, previous, pace=pace, corridor=corridor, pedal=pedal,
                           preferred_offset=preferred_offset, roll_model=roll_model,
                           work_target=work_target, diagnostics=diagnostics, ice_budget_mj=ice_budget_mj,
                           prior_lap_s=prior_lap_s, balance_recovery=balance_recovery, platform=platform)
        if not np.allclose(x[:, 0], x[:, -1], rtol=0, atol=1e-5) or not np.all(np.isfinite(dt) & (dt > 0)):
            raise ValueError("nonperiodic trajectory or invalid clock")
        engine = None if ice_budget_mj is None else diagnostics["ice_kw"][:-1]
        if engine is not None and engine@dt > 1000*ice_budget_mj+1e-3:
            raise ValueError("fuel budget exceeded")
        tr = hybrid_trace(grid, car, x, u, dt, ice_kw=engine, initial_charge_mj=initial_charge_mj)
        if dynamic:
            for name in ("motor_fraction", "regen_limit_kw", "electric_budget_kj", "planned_charge_mj"):
                tr[name] = grid[name].to_numpy()
        if audit:
            tr = tr.assign(**diagnostics)
        power = car.rules["power_unit"]
        if ((tr.recovered_mj > tr.recoverable_mj+1e-7).any()
                or (initial_charge_mj is None and abs(tr.deployed_mj.sum()-tr.recovered_mj.sum()) > 1e-6)
                or tr.charge_mj.max() > power["energy_store_mj"]+1e-6
                or tr.recovered_mj.sum() > power["harvest_per_lap_mj"]+1e-6):
            raise ValueError("failed energy audit")
        tr["x_m"], tr["y_m"] = coordinates(line, tr.distance, tr.offset_m)
        tr["margin_m"] = np.minimum(grid.left-tr.offset_m, grid.right+tr.offset_m)-car.rules["dimensions"]["width_m"]/2
        if tr.margin_m.min() >= -1e-5 and clearance(line, car, tr) >= -1e-5:
            return tr, (x, u)
        # Resolve on a narrower corridor instead of clipping the solved path.
        if platform is None or attempt == 0:
            grid = narrower(grid)
        else:
            guard = max(.2, .05-clearance(line, car, tr))
            grid = grid.assign(left=grid.left-guard, right=grid.right-guard)
        previous = x, u
    raise ValueError("path leaves track")


def solve_tyre_lap(grid, car, line, tyres, previous=None, *, seed=None, **options):
    """Solve a full MPCC lap with axle grip feedback, optionally seeded by a previous simulation.

    Each pass starts from the same initial tyre state. Use TyreState.final(trace) only after
    convergence to initialise the next lap. A missing seed starts with the wear schedule alone.
    """
    local = grid.copy()
    mass = local.mass_kg if "mass_kg" in local else np.full(len(local), car.mass)
    scales = ("front_grip_scale", "rear_grip_scale")
    if tyres is not None:
        if seed is not None and not np.array_equal(seed.distance, local.distance):
            raise ValueError("tyre seed and solver must use the same stations")
        schedule = tyres.schedule(local.distance) if seed is None else tyres.advance(seed, mass)
        for name in scales:
            local[name] = schedule[name]
    for iteration in range(1, 6):
        try:
            tr, previous = solve_line(local, car, line, previous, audit=True, **options)
        except (RuntimeError, ValueError):
            if previous is None:
                raise
            tr, previous = solve_line(local, car, line, audit=True, **options)
        if tyres is None:
            return tr
        schedule = tyres.advance(tr, mass)
        residual = max(np.max(abs(schedule[name][:-1]-local[name].to_numpy()[:-1])) for name in scales)
        if residual <= .001:
            tr = tr.assign(**schedule, grip_residual=residual, passes=iteration)
            for name in scales:
                tr["used_"+name] = local[name]
            return tr
        for name in scales:
            local[name] = schedule[name]
    raise ValueError(f"axle grip did not converge, maximum residual {residual:g}")
