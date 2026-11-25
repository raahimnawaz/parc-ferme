"""S7 work balance over sampled, closed-throttle braking windows on a green lap."""

import numpy as np
import pandas as pd
from scipy.integrate import trapezoid

from .. import warmup
from ..core.car import Car, G, air_density
from ..core.track import Registration, driven_line
from ..telemetry import placed_samples
from .state import MAX_GAP_S


def wheel_work(t, v, z, car):
    """MJ removed at the wheels after road loads, conditional on still air and CdA 0.9–1.3 m²."""
    # Integer speed in km/h. Bound endpoint kinetic energy and the road-load integrals separately.
    slow = np.maximum(0., v - .5/3.6)
    fast = v + .5/3.6
    grade = car.mass * G * (z[-1] - z[0])

    def resistance(speed, cda):
        return grade + trapezoid((car.mass * G * car.crr + .5 * car.rho * cda * speed**2) * speed, t)

    low = .5 * car.mass * (slow[0]**2 - fast[-1]**2) - resistance(fast, 1.3)
    high = .5 * car.mass * (fast[0]**2 - slow[-1]**2) - resistance(slow, .9)
    return low / 1e6, high / 1e6


def brake_off_interval(t, brake, connected, last):
    """Sampling bounds on the brake-off time between this application and the next in the lap."""
    released = last + 1
    while released < len(t) and connected[released] and brake[released] == 100:
        released += 1
    if released == len(t) or not connected[released]:
        return None, None
    applied = released + 1
    while applied < len(t) and connected[applied] and brake[applied] == 0:
        applied += 1
    if applied == len(t) or not connected[applied]:
        return None, None
    return t[applied-1] - t[released], t[applied] - t[released-1]


def windows(samples, ref, corners, car):
    """One row per uninterrupted sampled brake-on window, including its preceding coast where observed."""
    t, v, s, throttle, brake = (samples[k].to_numpy(float) for k in ("t", "v", "s", "throttle", "brake"))
    valid_brake = np.isin(brake, [0, 100])
    valid = np.isfinite(s) & np.isfinite(v) & (v > 0) & (throttle >= 0) & (throttle <= 100) & valid_brake
    z = np.interp(s, ref.s, ref.z, period=ref.length)
    good_dt = (np.diff(t) > 0) & (np.diff(t) <= MAX_GAP_S)
    connected = np.r_[False, good_dt & valid[:-1] & valid[1:]]
    brake_connected = np.r_[False, good_dt & valid_brake[:-1] & valid_brake[1:]]
    braking = np.flatnonzero(valid & (throttle == 0) & (brake == 100))
    rows = []
    for group in np.split(braking, np.flatnonzero((np.diff(braking) != 1) | ~connected[braking[1:]]) + 1):
        if len(group) < 2:
            continue
        first, last = group[0], group[-1]
        lift = first
        while connected[lift] and throttle[lift-1] == 0 and brake[lift-1] == 0:
            lift -= 1
        work_lo, work_hi = wheel_work(t[group], v[group], z[group], car)
        if work_hi <= 0:
            continue
        whole = slice(lift, last + 1)
        total_lo, total_hi = wheel_work(t[whole], v[whole], z[whole], car)
        elapsed = t[last] - t[first]
        # With zero positive drive and the assumed wheel-to-DC efficiency, this is the largest
        # wheel work the motor could absorb even if it ran at its DC cap throughout the window.
        regen_max = car.mguk_w * elapsed / car.regen_eff / 1e6
        offsets = abs((corners.to_numpy() - s[last] + ref.length/2) % ref.length - ref.length/2)
        nearest = np.argmin(offsets)
        off_low, off_high = brake_off_interval(t, brake, brake_connected, last)
        rows.append({
            "corner": int(corners.index[nearest]) if offsets[nearest] <= 120. else None,
            "corner_offset_m": offsets[nearest],
            "lift_s": t[lift], "brake_start_s": t[first], "brake_end_s": t[last],
            "lift_kph": v[lift]*3.6, "brake_entry_kph": v[first]*3.6, "brake_exit_kph": v[last]*3.6,
            "brake_samples": len(group), "gap_before": not connected[lift],
            "gap_after": last+1 == len(t) or not connected[last+1],
            "lift_to_brake_end_low_mj": total_lo, "lift_to_brake_end_high_mj": total_hi,
            "brake_work_low_mj": max(0., work_lo), "brake_work_high_mj": work_hi,
            "conditional_friction_low_mj": max(0., work_lo - regen_max), "conditional_friction_high_mj": work_hi,
            "brake_off_to_next_low_s": off_low, "brake_off_to_next_high_s": off_high,
        })
    return pd.DataFrame(rows)


def analyse(session, driver, lap_number, fuel_kg):
    if session.meta["year"] != 2026 or not np.isfinite(fuel_kg) or fuel_kg < 0:
        raise ValueError("S7 requires a 2026 session and a finite nonnegative fuel load")
    laps = warmup.laps(session)
    green = laps[laps.green]
    selected = green[(green.driver == driver) & (green.lap_number == lap_number)]
    if len(selected) != 1:
        raise ValueError(f"no single green lap for {driver} on lap {lap_number}")
    lap = selected.iloc[0]
    loc = session.location
    loc = loc[(loc.x != 0) | (loc.y != 0)]
    ref, _ = driven_line(session.circuit.name, loc, green)
    markers = session.circuit.corners
    positions, _ = Registration.identity().project(ref, markers.x_m.to_numpy(), markers.y_m.to_numpy())
    corners = pd.Series(positions, index=markers.number)
    driver_loc = loc[loc.driver_number == lap.driver_number].sort_values("date")
    samples = placed_samples(session.car_data[session.car_data.driver_number == lap.driver_number], driver_loc,
                             selected, ref)
    # Discard placements interpolated through a position-feed dropout.
    clock = (driver_loc.date - lap.date_start).dt.total_seconds().to_numpy()
    times = samples.t.to_numpy()
    left = np.searchsorted(clock, times, side="right") - 1
    right = np.searchsorted(clock, times, side="left")
    supported = (left >= 0) & (right < len(clock))
    supported[supported] &= (clock[right[supported]] - clock[left[supported]]) <= MAX_GAP_S
    samples.loc[~supported, "s"] = np.nan
    wx = session.weather
    rho = air_density(wx.pressure.median(), wx.air_temperature.median(), wx.humidity.median())
    if not np.isfinite(rho) or rho <= 0:
        raise ValueError("weather observations do not support an air-density estimate")
    car = Car(fuel_kg=fuel_kg, rho=rho)
    rows = windows(samples, ref, corners, car)
    if rows.empty:
        raise ValueError("no supported closed-throttle braking windows")
    return rows.assign(driver=driver, lap_number=lap_number, fuel_kg=fuel_kg, mass_kg=car.mass, rho_kg_m3=rho,
                       wheel_to_dc_efficiency=car.regen_eff)
