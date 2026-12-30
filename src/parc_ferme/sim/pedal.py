"""How a driver feeds the power back in after a corner.

The lap model goes to full power as soon as the tyres allow it. Drivers take longer. At a corner's slowest point they
are already part way down the pedal, further down in a faster corner, and they add to it at a steady rate. That rate
depends on the circuit, from 13 % a second in Budapest's race to 43 % in Baku's, so fit the law to a session at the
circuit being simulated (`models/pedal.py`).

The pedal is read as a share of the power on offer. That is a simplification: an engine map needn't be linear.
"""

from typing import NamedTuple

import numpy as np
from numba import njit

# How a driver passes from holding a corner to feeding the power in. Chosen on the pedal traces of Barcelona's race, on
# which the pedal after a corner comes out right to 0.002 on average, and 4 to 10 % closer on laps kept out of the
# choice than with a foot that jumps back to the start whenever the car slows.
GAINING = 2.0  # a car that gains speed this fast [m/s^2] is fed at the full rate
SETTLE_S = 0.1  # a car held back has its driver's foot back near the start of an exit after this long [s]


class Pedal(NamedTuple):
    start: float  # share of the pedal at the slowest point of a corner taken at no speed
    per_ms: float  # share added for each m/s of speed there
    per_s: float  # share added each second after it


@njit(cache=True)
def pressed_past_full(share, v, gain, asked, dt, pedal):
    """`press` before the pedal is held at the floor, so it still says how much a smaller `share` would matter."""
    fed = min(1.0, max(0.0, gain / GAINING, 1.0 - (asked - gain) / GAINING))
    start = min(1.0, max(0.0, pedal.start + pedal.per_ms * v))
    over = max(share - start, 0.0) * np.exp(-(1.0 - fed) * dt / SETTLE_S)
    return min(share, start) + over + fed * pedal.per_s * dt


@njit(cache=True)
def press(share, v, gain, asked, dt, pedal):
    """Pedal `dt` seconds later, at speed v. A driver whose car gains speed (`gain` [m/s^2]), or gains all of what the
    pedal asks for (`asked`), adds pedal at the steady rate. One whose car a corner or the brakes hold back settles to
    the pedal that an exit from this speed starts with. In between it is some of each, so two lines that hardly differ
    give laps that hardly differ."""
    return min(1.0, pressed_past_full(share, v, gain, asked, dt, pedal))
