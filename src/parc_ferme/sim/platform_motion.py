"""Optional periodic suspension and air loads for the full-lap MPCC.

Parameters are sensitivity assumptions, not measured setup or aerodynamic maps.
"""

from dataclasses import dataclass

import casadi as ca
import numpy as np

from .roll import Roll


@dataclass(frozen=True)
class Platform:
    wheel_inertia: float = 1.15  # kg m² per wheel
    rolling_radius: float = 0.34
    pitch_inertia: float = 940.0
    pitch_stiffness: float = 1_150_000.0
    sprung_mass: float = 690.0
    heave_stiffness: float = 890_000.0
    damping: float = 0.78
    height_mm: float = 40.0
    rake_mm: float = 6.0
    aero_gain: float = 1.0

    def __post_init__(self):
        if (
            not np.isfinite(list(vars(self).values())).all()
            or min(
                self.rolling_radius,
                self.pitch_inertia,
                self.pitch_stiffness,
                self.sprung_mass,
                self.heave_stiffness,
                self.height_mm,
            )
            <= 0
            or min(self.wheel_inertia, self.aero_gain) < 0
            or not 0 < self.damping < 1
        ):
            raise ValueError("invalid suspension or wheel parameters")

    @property
    def rotating_kg(self):
        return 4 * self.wheel_inertia / self.rolling_radius**2

    def solve(self, opt, car, geo, grid, v, course, dt, force, cda, cla):
        """Apply relative wind, wake losses, suspension response and aero feedback at each midpoint."""
        columns = grid[["headwind_ms", "crosswind_ms", "wake"]].to_numpy()[:-1]
        if not np.isfinite(columns).all() or np.any((columns[:, 2] < 0) | (columns[:, 2] > 1)):
            raise ValueError("invalid wind or wake strength")
        head, cross, wake = (ca.DM(col).T for col in columns.T)
        longitudinal = v + head * ca.cos(course) + cross * ca.sin(course)
        transverse = cross * ca.cos(course) - head * ca.sin(course)
        air2 = longitudinal**2 + transverse**2
        speed = ca.sqrt(air2 + 1e-8)
        n = v.size2()
        # Coordinates in mm and mrad keep the optimisation well scaled. Positive pitch raises the nose.
        z = opt.variable(4, n + 1)
        opt.subject_to(z[:, -1] == z[:, 0])
        h, hd, p, pd = ca.vertsplit(z[:, :-1] / 1000.0)
        middle = 0.5 * (z[:, :-1] + z[:, 1:])
        height, angle = middle[0, :], middle[2, :]
        front = self.height_mm - height + angle * geo.wheelbase * (1 - geo.front_weight)
        rear = self.height_mm + self.rake_mm - height - angle * geo.wheelbase * geo.front_weight
        opt.subject_to(front >= 3.0)
        opt.subject_to(rear >= 3.0)
        # Saturate the response outside the nominal ride-height range.
        low = ca.tanh((30.0 - front) / 16.0)
        rake = ca.tanh((rear - front - 6.0) / 16.0)
        lift = cla * (1.0 - 0.16 * wake) * (1.0 + self.aero_gain * (0.045 * low + 0.018 * rake))
        drag = cda * (1.0 - 0.10 * wake) * (1.0 + self.aero_gain * (0.013 * low + 0.012 * rake))
        down = 0.0005 * car.rho * lift * air2
        resistance = 0.0005 * car.rho * drag * speed * longitudinal
        heave = Roll(self.sprung_mass, self.heave_stiffness, self.damping)
        pitch = Roll(self.pitch_inertia, self.pitch_stiffness, self.damping)
        h1, hd1, normal = heave.step(h, hd, 1000 * down, dt)
        moment = geo.cg_height * force + (geo.front_weight - geo.front_aero) * geo.wheelbase * down
        p1, pd1, transmitted = pitch.step(p, pd, 1000 * moment, dt)
        opt.subject_to(z[:, 1:] == 1000 * ca.vertcat(h1, hd1, p1, pd1))
        # The axle force split already accounts for the offset of the aero centre.
        transfer = transmitted / (1000 * geo.wheelbase) - (geo.front_weight - geo.front_aero) * normal / 1000
        series = dict(
            heave_mm=height,
            pitch_mrad=angle,
            front_height_mm=front,
            rear_height_mm=rear,
            airspeed_ms=speed,
            drag_kn=resistance,
            downforce_kn=down,
            cda_m2=drag,
            cla_m2=lift,
            pitch_transfer_kn=transfer,
            normal_aero_kn=normal / 1000,
        )
        return normal / 1000, transfer, resistance, series


def wind_profile(x, y, wind_ms, from_degrees, rotation_rad=0.0):
    """Project meteorological wind from north onto the heading and left normal of each chord."""
    dx, dy = np.diff(x), np.diff(y)
    if not np.isfinite([wind_ms, from_degrees, rotation_rad]).all() or wind_ms < 0 or np.any(np.hypot(dx, dy) == 0):
        raise ValueError("invalid heading or wind inputs")
    theta = np.arctan2(dy, dx) + rotation_rad
    direction = np.pi / 2 - np.deg2rad(from_degrees) - theta
    return wind_ms * np.cos(direction), wind_ms * np.sin(direction)


def wake_strength(gap_s, separation_m=0.0):
    """Plausible wake overlap for a leader at a supplied time gap and lateral separation."""
    gap = np.asarray(gap_s)
    if np.isnan(gap).any() or (gap < 0).any() or not np.isfinite(separation_m).all():
        raise ValueError("invalid following distance")
    return np.exp(-gap / 1.1 - 0.5 * (np.asarray(separation_m) / 2.1) ** 2)
