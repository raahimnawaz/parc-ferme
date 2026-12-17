"""Do the new wing tests catch the old midpoint closing, and a closing the braking pass ignores?"""
import sys

import numpy as np

sys.path.insert(0, "tests")
import test_sim  # noqa: E402

from parc_ferme.sim import lapsim  # noqa: E402

real_closing, real_qss = lapsim.wing_closing, lapsim.qss_speed


def midpoint(zones, v, ds, close_s):
    """The first version: one value a segment, at its midpoint's time."""
    v_next = np.roll(v, -1)
    straight = np.asarray(zones, float) * ((v_next ** 2 - v ** 2) / (2 * ds) > -0.5) > 0.5
    out = np.zeros(len(v))
    dt = 2 * ds / (v + v_next)
    for start in np.flatnonzero(np.roll(straight, 1) & ~straight):
        t, j = 0.0, start
        while t < close_s and not straight[j]:
            out[j] = max(1.0 - (t + 0.5 * dt[j]) / close_s, 0.0)
            t += dt[j]
            j = (j + 1) % len(v)
    return out


def blind_braking(k, grade, ds, cla_c, cda_c, *rest, **kw):
    """The braking pass and corner limit keep corner aero; only the forward pass sees the closing wings."""
    car = test_sim.Car()
    return real_qss(k, grade, ds, np.full(len(k), car.cla_corner), np.full(len(k), car.cda_corner), *rest, **kw)


for name, patch in (("midpoint", ("wing_closing", midpoint)), ("blind braking", ("qss_speed", blind_braking))):
    setattr(lapsim, *patch)
    if patch[0] == "wing_closing":
        test_sim.wing_closing = patch[1]
    for test in ("test_wings_close_linearly_in_time_from_where_the_car_leaves_straight_mode",
                 "test_the_cost_of_closing_wings_matches_the_braking_integrated_in_time"):
        try:
            getattr(test_sim, test)()
            verdict = "passes (not caught)"
        except AssertionError as e:
            verdict = "FAILS: " + (str(e).splitlines() or ["assert"])[0][:110]
        print(f"{name:14s} {test[:60]:60s} {verdict}")
    lapsim.wing_closing, lapsim.qss_speed, test_sim.wing_closing = real_closing, real_qss, real_closing
