"""Single-car forward flying laps. Setup guesses are explicit and may differ between teammates."""

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from ..core.car import Car
from .driver_line import solve_line
from .lapsim import zone_mask
from .platform_motion import Platform, wake_strength, wind_profile
from .replay_energy import allocate
from .roll import Roll
from .tyre_state import Tyres, TyreState


@dataclass(frozen=True)
class Entry:
    driver: str
    team: str
    grip: float
    fuel_kg: float
    charge_mj: float = 3.8
    tyre_age: float = 1.0
    compound: str = "SOFT"
    wing: float = 0.0  # fractional lift increment, coupled to drag
    burn_scale: float = 1.0
    wear_rate: float = 0.0018
    surface_c: float = 92.0
    core_c: float = 86.0
    front_disc_mj: float = 1.0
    rear_disc_mj: float = 0.55

    def __post_init__(self):
        if not np.isfinite([v for v in vars(self).values() if not isinstance(v, str)]).all():
            raise ValueError("non-finite setup")
        if not (
            0 < self.charge_mj <= 4
            and 0 < self.fuel_kg
            and 0.7 < self.grip < 1.3
            and abs(self.wing) < 0.3
            and self.burn_scale > 0
            and self.wear_rate >= 0
        ):
            raise ValueError("invalid entry")


def solve_flying_lap(
    ref,
    circuit,
    corners,
    entry,
    stations,
    pace,
    offset,
    weather,
    *,
    gap_s=np.inf,
    platform=None,
    credit=0.78,
    seed=None,
):
    """Iterate fuel and thermal feedback from the same independent pre-lap state on each pass."""
    s = np.asarray(stations)
    if platform is None:
        platform = Platform()
    speed, throttle, brake = pace
    ds = np.diff(s)
    if s[0] != 0 or not np.isclose(s[-1], ref.length) or (ds <= 0).any():
        raise ValueError("one ordered lap required")
    mid = 0.5 * (s[1:] + s[:-1])

    def sample(values, at=s):
        return np.interp(at, ref.s, values, period=ref.length)

    car = Car(fuel_kg=entry.fuel_kg, mu=1.75 * entry.grip, rho=weather["rho"])
    car = replace(
        car,
        cla_corner=car.cla_corner * (1 + entry.wing),
        cla_straight=car.cla_straight * (1 + 0.6 * entry.wing),
        cda_corner=car.cda_corner * (1 + 0.7 * entry.wing),
        cda_straight=car.cda_straight * (1 + 0.35 * entry.wing),
    )
    power = car.rules["power_unit"]
    mask = zone_mask(ref, corners, car.rules["active_aero"]["zones"][str(circuit)])

    def pad(v):
        return np.r_[v, v[0]]

    def average(v):
        return 0.5 * (v[:-1] + v[1:])

    head, cross = wind_profile(
        sample(ref.x), sample(ref.y), weather["wind_ms"], weather["direction"], weather["rotation"]
    )
    wake = np.broadcast_to(wake_strength(gap_s), len(mid))
    active = (sample(mask.astype(float), mid) > 0.5) & (average(brake) < 0.25)
    v = average(speed)
    dt = ds / v
    accel = np.diff(speed**2) / (2 * ds)
    grade = sample(ref.grade())
    cda, _ = car.aero(active)
    shaft = (car.mass * (accel + 9.81 * (car.crr + average(grade))) + 0.5 * cda * car.rho * v**2) * v / 1000
    request = (
        average(throttle) ** 2
        * (1 - average(brake))
        * np.minimum(car.mguk_limit_w(v) / 1000, 85 + np.maximum(0, shaft / car.driveline_eff - car.ice_w / 1000))
        * dt
    )
    recovery = np.maximum(average(brake), 0.3 * (1 - average(throttle))) * car.mguk_w / 1000
    predicted = car.regen_eff * np.clip(-0.45 * shaft, 0, recovery) * dt
    budget, planned = allocate(request, predicted, entry.charge_mj, power, credit=credit, empty_store=True)
    grid = pd.DataFrame(
        dict(
            distance=s,
            kappa=sample(ref.kappa),
            grade=grade,
            qss_ms=speed,
            deploy_ms=120.0,
            straight_mode=pad(active),
            left=sample(ref.width_left),
            right=sample(ref.width_right),
            headwind_ms=pad(head),
            crosswind_ms=pad(cross),
            wake=pad(wake),
            motor_fraction=pad(average(throttle)),
            electric_budget_kj=np.r_[budget, 0.0],
            regen_limit_kw=pad(recovery),
            planned_charge_mj=planned,
        )
    )
    fresh = {"SOFT": 0.0, "MEDIUM": -0.009, "HARD": -0.016}[entry.compound]
    initial = TyreState(entry.surface_c, entry.core_c, entry.surface_c, entry.core_c, entry.front_disc_mj)
    tyres = Tyres(
        entry.tyre_age,
        fresh,
        entry.wear_rate,
        weather["air"],
        weather["track"],
        initial,
        wear_per_10c=1.14,
        rear_disc_mj=entry.rear_disc_mj,
        regen_eff=car.regen_eff,
    )
    schedule = tyres.schedule(s)
    mass = car.mass - entry.burn_scale * s / 4600
    scales = ["front_grip_scale", "rear_grip_scale"]
    if mass.min() < car.mass - entry.fuel_kg:
        raise ValueError("insufficient starting fuel")
    for iteration in range(1, 7):
        if iteration > 1 and seed is None:
            raise ValueError("missing state from previous feedback pass")
        grid["mass_kg"] = mass
        for key in scales:
            grid[key] = schedule[key]
        tr, seed = solve_line(
            grid,
            car,
            ref,
            previous=seed,
            pace=pace,
            preferred_offset=offset,
            roll_model=Roll(),
            initial_charge_mj=entry.charge_mj,
            audit=True,
            platform=platform,
        )
        schedule = tyres.advance(tr, mass)
        vm = average(tr.speed_ms.values)
        duration = tr.dt_s.values[:-1]
        prop = np.maximum(0, tr.rear_kn.values[:-1] * vm / car.driveline_eff)
        ice = np.minimum(prop, car.ice_w / 1000)
        flow = np.minimum(ice / 0.48 * entry.burn_scale, car.rules["mass"]["fuel_energy_flow_mj_per_h"] / 3.6)
        burn = flow * duration / (1000 * car.rules["mass"]["fuel_lhv_mj_per_kg"])
        fuel = entry.fuel_kg - np.r_[0.0, burn.cumsum()]
        if fuel.min() < 0:
            raise ValueError("fuel exhausted")
        target = car.mass - entry.fuel_kg + fuel
        dm = abs(target - mass).max()
        residual = max(abs(schedule[k][:-1] - grid[k].values[:-1]).max() for k in scales)
        if residual < 0.001 and dm < 0.025:
            break
        mass = target
    else:
        raise ValueError(f"feedback did not converge {dm:g} kg {residual:g} grip")
    work = (
        (
            tr.forward_kn.values[:-1] * np.cos(average(tr.beta_rad.values))
            + tr.side_kn.values[:-1] * np.sin(average(tr.beta_rad.values))
            - tr.road_kn.values[:-1]
        )
        * vm
        * duration
    )
    delta = 0.0005 * (mass[:-1] + platform.rotating_kg) * np.diff(tr.speed_ms.values**2)
    np.testing.assert_allclose(delta, work, atol=0.001, rtol=0)
    np.testing.assert_allclose(tr.deployed_mj.values[:-1], (prop - ice) * duration / 1000, atol=1e-6)
    tr = tr.assign(
        **schedule,
        driver=entry.driver,
        team=entry.team,
        compound=entry.compound,
        fuel_kg=fuel,
        mass_kg=mass,
        ice_kw=np.r_[ice, 0.0],
        wake=grid.wake,
        headwind_ms=grid.headwind_ms,
        throttle_prior=throttle,
        brake_prior=brake,
        preferred_offset_m=offset,
        straight_mode=grid.straight_mode,
        iterations=iteration,
        grip_residual=residual,
        mass_residual=dm,
        closure_kj=np.r_[delta - work, 0.0],
    )
    for axle in ("front", "rear"):
        tr[axle + "_wear_laps"] = tr.tyre_age_laps + tr[axle + "_extra_age_laps"]
    return tr, seed
