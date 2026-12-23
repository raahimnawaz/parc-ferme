"""Cars with a known engine inertia and a known loss of drive, sampled like the feed, to check `models/shifts.py`.

They step through time and cut the drive for 30 ms at a change, so nothing here shares the measurement's energy
balance. Their drag, rolling resistance, wheels and engine power differ from the values it assumes.
"""

import numpy as np
import pandas as pd
from numba import njit

from ..core.car import G
from ..core.ers import deploy_fraction

RATIOS = np.array([8.9, 11.6, 14.1, 16.8, 19.8, 22.5, 25.9, 29.1])  # km/h per 1000 rpm
INTERVALS = np.array([0.20, 0.22, 0.24, 0.26, 0.28, 0.32])
MASS, WHEELS_KG = 840.0, 40.0
STEP_S = 0.002
CUT_STEPS = 15
SMOOTH_STEPS = 100  # the feed's revs take about 0.2 s to cross a change


@njit(cache=True)
def _drive(v, gear, n, turn, upshift_rpm, engine_kgm2, lost_s, ice_kw, battery_kw, ramp_from, ramp_kw_s):
    """Speed [m/s], revs and gear at every step of a full-throttle run whose battery power falls from `ramp_from`, and
    the energy [J] each change up handed to the car."""
    out, given = np.empty((3, n)), np.zeros(8)
    left, high, low, handed = 0, 0.0, 0.0, 0.0
    for i in range(n):
        spin = low + (high - low) * left / CUT_STEPS if left else turn[gear] * v
        rpm = spin * 30 / np.pi
        out[0, i], out[1, i], out[2, i] = v, rpm, gear + 1
        battery = max(battery_kw - ramp_kw_s * STEP_S * max(0, i - ramp_from), -150.0)
        push = 950 * (ice_kw * min(1.0, (0.27 * rpm + 165) / 3000) + battery * deploy_fraction(v)) / v
        turning = engine_kgm2 * turn[gear] ** 2
        if left:
            extra = (handed / v - lost_s * push) / (CUT_STEPS * STEP_S)
            given[gear - 1] += extra * v * STEP_S
            push += extra
            turning = 0.0
            left -= 1
        elif gear < 7 and rpm > upshift_rpm[gear]:
            gear += 1
            high, low, left = spin, turn[gear] * v, CUT_STEPS
            handed = 0.5 * engine_kgm2 * (high ** 2 - low ** 2)
        v += STEP_S * (push - 0.54 * v * v - 0.012 * MASS * G) / (MASS + WHEELS_KG + turning)
    return out, given


def simulated_runs(engine_kgm2, lost_s, seed, *, drivers=20, straights=4, laps=14):
    """Full-throttle runs in the shape `models.shifts.full_throttle` returns, and the energy [kJ] handed over by the
    change up from each gear of each run. Each driver has a usual battery power on each straight, varies it by 25 kW
    from lap to lap and backs it off part-way down a third of the runs."""
    rng = np.random.default_rng(seed)
    turn = 120 * np.pi / RATIOS
    runs, handed_over = [], []
    for driver, straight in np.ndindex(drivers, straights):
        usual_kw = rng.uniform(0, 350)
        for lap in range(1, laps + 1):
            t = SMOOTH_STEPS * STEP_S + np.cumsum(rng.choice(INTERVALS, rng.integers(10, 40)))
            n = int(t[-1] / STEP_S) + 2
            v0 = rng.uniform(150, 250) / 3.6
            gear = int(np.searchsorted(RATIOS[:-1] * 11900 / 3600, v0, side="right"))
            ramp_from = rng.integers(0, n) if rng.random() < 1 / 3 else n
            (speed, rpm, engaged), given = _drive(
                v0, gear, n, turn, rng.normal(11900, 150, 8), engine_kgm2, lost_s, 380 * rng.normal(1, 0.03),
                rng.normal(usual_kw, 25), ramp_from, rng.uniform(50, 250))
            box = np.ones(SMOOTH_STEPS) / SMOOTH_STEPS
            grid = STEP_S * np.arange(SMOOTH_STEPS - 1, n)
            runs.append(pd.DataFrame({
                "team": "Bench", "driver_number": driver + 1, "lap": lap, "run": len(runs), "start_m": 800.0 * straight,
                "t": t, "speed": np.rint(3.6 * np.interp(t, grid, np.convolve(speed, box, "valid"))),
                "rpm": np.rint(np.interp(t, grid, np.convolve(rpm, box, "valid")) * rng.normal(1, 0.004, len(t))),
                "n_gear": engaged[(t / STEP_S).astype(int)].astype(int), "mass_kg": MASS,
                "throttle": 100, "brake": 0}))
            handed_over.append(given / 1000)
    truth = pd.DataFrame(handed_over, columns=range(1, 9)).rename_axis("run").melt(
        var_name="gear", value_name="given_kj", ignore_index=False).set_index("gear", append=True).given_kj
    return pd.concat(runs, ignore_index=True), truth
