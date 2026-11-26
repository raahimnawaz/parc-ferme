"""S7 work balance over sampled, closed-throttle braking windows on a green lap."""

import numpy as np
import pandas as pd
from scipy.integrate import trapezoid

from .. import warmup
from ..core.car import Car, G, air_density
from ..core.track import Registration, driven_line
from ..sim.lapsim import zone_mask
from ..telemetry import placed_samples
from .state import MAX_GAP_S

MAX_WING_TRANSITION_S = .400  # FIA Section C, front and rear wing adjuster systems.


def drag_work_difference(t, speed, car, close_s):
    """Joules of corner-mode drag saved if the wings close linearly from the latest trigger."""
    if close_s is None or t[0] >= close_s + MAX_WING_TRANSITION_S:
        return 0.
    # Insert both ramp endpoints. Trapezoidal road-load integration interpolates v³ between readings.
    # On each piece v³ and open fraction are both linear, so the midpoint Simpson rule is exact.
    knots = np.unique(np.r_[t, np.clip([close_s, close_s + MAX_WING_TRANSITION_S], t[0], t[-1])])
    v3 = np.interp(knots, t, speed**3)
    opened = np.clip(1. - (knots - close_s) / MAX_WING_TRANSITION_S, 0., 1.)
    product = v3 * opened
    midpoint_term = (v3[:-1] + v3[1:]) * (opened[:-1] + opened[1:])
    integral = np.sum(np.diff(knots) * (product[:-1] + midpoint_term + product[1:]) / 6.)
    return .5 * car.rho * (car.cda_corner - car.cda_straight) * integral


def wheel_work(t, v, z, car, close_s=None):
    """MJ removed at the wheels after road loads, for one assumed wing history in still air."""
    # Integer speed in km/h. Bound endpoint kinetic energy and the road-load integrals separately.
    slow = np.maximum(0., v - .5/3.6)
    fast = v + .5/3.6
    grade = car.mass * G * (z[-1] - z[0])

    def resistance(speed, cda):
        corner = trapezoid((car.mass * G * car.crr + .5 * car.rho * cda * speed**2) * speed, t)
        return grade + corner - drag_work_difference(t, speed, car, close_s)

    low = .5 * car.mass * (slow[0]**2 - fast[-1]**2) - resistance(fast, 1.3)
    high = .5 * car.mass * (fast[0]**2 - slow[-1]**2) - resistance(slow, .9)
    return low / 1e6, high / 1e6


def brake_off_samples(brake, connected, last):
    """First brake-off sample and next brake-on sample, when both edges have continuous coverage."""
    released = last + 1
    while released < len(brake) and connected[released] and brake[released] == 100:
        released += 1
    if released == len(brake) or not connected[released]:
        return None
    applied = released + 1
    while applied < len(brake) and connected[applied] and brake[applied] == 0:
        applied += 1
    if applied == len(brake) or not connected[applied]:
        return None
    return released, applied


def brake_off_interval(t, brake, connected, last):
    """Sampling bounds on time between brake release and reapplication."""
    edges = brake_off_samples(brake, connected, last)
    if edges is None:
        return None, None
    released, applied = edges
    return t[applied-1] - t[released], t[applied] - t[released-1]


def disc_cooling_interval(t, v, edges, half_distance_m):
    """Brake-off time, distance, and optional fraction of excess disc heat retained by convection."""
    result = dict.fromkeys(("brake_off_to_next_low_s", "brake_off_to_next_high_s", "brake_off_distance_low_m",
                            "brake_off_distance_high_m", "disc_heat_retained_low", "disc_heat_retained_high"))
    if edges is None:
        return result
    released, applied = edges
    result.update(brake_off_to_next_low_s=t[applied-1] - t[released],
                  brake_off_to_next_high_s=t[applied] - t[released-1])
    outer = slice(released-1, applied+1)
    inner = slice(released, applied)
    if np.all(np.isfinite(v[outer]) & (v[outer] >= 0)):
        short = trapezoid(np.maximum(0., v[inner] - .5/3.6), t[inner])
        long = trapezoid(v[outer] + .5/3.6, t[outer])
        result.update(brake_off_distance_low_m=short, brake_off_distance_high_m=long)
        if half_distance_m is not None:
            result.update(disc_heat_retained_low=2**(-long / half_distance_m),
                          disc_heat_retained_high=2**(-short / half_distance_m))
    return result


def closure_scenario(t, throttle, brake, connected, first, lift, eligible):
    """Bracket an optional straight-mode activation using the latest observed lift/brake trigger."""
    full_throttle = eligible & (throttle == 100) & (brake == 0)
    anchor = first
    while connected[anchor] and not full_throttle[anchor]:
        anchor -= 1
    if not full_throttle[anchor]:
        return "approach_unconfirmed", t[lift]
    approach = slice(anchor, first+1)
    trigger = np.flatnonzero((throttle[approach] == 0) | (brake[approach] == 100))[0]
    return "eligible_approach", t[anchor + trigger]


def windows(samples, ref, corners, car, zones=(), disc_half_distance_m=None):
    """One row per uninterrupted sampled brake-on window, including its preceding coast where observed."""
    t, v, s, throttle, brake = (samples[k].to_numpy(float) for k in ("t", "v", "s", "throttle", "brake"))
    if disc_half_distance_m is not None and (not np.isfinite(disc_half_distance_m) or disc_half_distance_m <= 0):
        raise ValueError("disc cooling half-distance must be finite and positive")
    eligible = {}
    for zone in zones or ():
        end = min(corners.index) if zone == ["start_finish"] else zone[-1]
        mask = zone_mask(ref, corners.to_dict(), [zone])
        eligible[end] = np.interp(s, ref.s, mask.astype(float), period=ref.length) > .5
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
        offsets = abs((corners.to_numpy() - s[last] + ref.length/2) % ref.length - ref.length/2)
        nearest = np.argmin(offsets)
        corner = int(corners.index[nearest]) if offsets[nearest] <= 120. else None
        if corner in eligible:
            status, close_s = closure_scenario(t, throttle, brake, connected, first, lift, eligible[corner])
        elif zones is None or corner is None:
            status, close_s = "zone_unknown", t[lift]
        else:
            status, close_s = "outside_configured_approach", None
        work_lo, fixed_hi = wheel_work(t[group], v[group], z[group], car)
        late_lo, work_hi = wheel_work(t[group], v[group], z[group], car, close_s)
        if work_hi <= 0:
            continue
        whole = slice(lift, last + 1)
        total_lo, fixed_total_hi = wheel_work(t[whole], v[whole], z[whole], car)
        late_total_lo, total_hi = wheel_work(t[whole], v[whole], z[whole], car, close_s)
        elapsed = t[last] - t[first]
        # With zero positive drive and the assumed wheel-to-DC efficiency, this is the largest
        # wheel work the motor could absorb even if it ran at its DC cap throughout the window.
        regen_max = car.mguk_w * elapsed / car.regen_eff / 1e6
        edges = brake_off_samples(brake, brake_connected, last)
        rows.append({
            "corner": corner,
            "corner_offset_m": offsets[nearest],
            "lift_s": t[lift], "brake_start_s": t[first], "brake_end_s": t[last],
            "lift_kph": v[lift]*3.6, "brake_entry_kph": v[first]*3.6, "brake_exit_kph": v[last]*3.6,
            "brake_samples": len(group), "gap_before": not connected[lift],
            "gap_after": last+1 == len(t) or not connected[last+1],
            "aero_approach": status, "late_close_start_s": close_s,
            "late_close_end_s": None if close_s is None else close_s + MAX_WING_TRANSITION_S,
            "fixed_corner_brake_low_mj": max(0., work_lo), "fixed_corner_brake_high_mj": max(0., fixed_hi),
            "late_close_brake_low_mj": max(0., late_lo), "late_close_brake_high_mj": work_hi,
            "fixed_corner_lift_low_mj": total_lo, "fixed_corner_lift_high_mj": fixed_total_hi,
            "late_close_lift_low_mj": late_total_lo, "late_close_lift_high_mj": total_hi,
            "lift_to_brake_end_low_mj": total_lo, "lift_to_brake_end_high_mj": total_hi,
            "brake_work_low_mj": max(0., work_lo), "brake_work_high_mj": work_hi,
            "conditional_friction_low_mj": max(0., work_lo - regen_max), "conditional_friction_high_mj": work_hi,
            **disc_cooling_interval(t, v, edges, disc_half_distance_m), "disc_half_distance_m": disc_half_distance_m,
        })
    return pd.DataFrame(rows)


def analyse(session, driver, lap_number, fuel_kg, disc_half_distance_m=None):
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
    zones = car.rules["active_aero"]["zones"].get(str(session.meta["circuit_key"]))
    rows = windows(samples, ref, corners, car, zones, disc_half_distance_m)
    if rows.empty:
        raise ValueError("no supported closed-throttle braking windows")
    return rows.assign(driver=driver, lap_number=lap_number, fuel_kg=fuel_kg, mass_kg=car.mass, rho_kg_m3=rho,
                       wheel_to_dc_efficiency=car.regen_eff)
