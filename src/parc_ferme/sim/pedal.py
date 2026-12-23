"""How a driver feeds the power back in after a corner.

The lap model goes to full power as soon as the tyres allow it. Drivers take longer. At a corner's slowest point they
are already part way down the pedal, further down in a faster corner, and they add to it at a steady rate. That rate
depends on the circuit, from 13 % a second in Budapest's race to 43 % in Baku's, so fit the law to a session at the
circuit being simulated (`models/pedal.py`).

The pedal is read as a share of the power on offer. That is a simplification: an engine map needn't be linear.
"""

from typing import NamedTuple

from numba import njit


class Pedal(NamedTuple):
    start: float  # share of the pedal at the slowest point of a corner taken at no speed
    per_ms: float  # share added for each m/s of speed there
    per_s: float  # share added each second after it


@njit(cache=True)
def press(share, v, after, held, ds, pedal):
    """Pedal at the end of a segment driven from v to `after`. The foot waits at the start while the car slows, or while
    a corner or the brakes hold it (`held`), and then goes down with time. A car that slows flat out with nothing
    holding it has run out of power, and its driver stays flat out."""
    if (after < v and share < 1.0) or (after <= v and held):
        return min(1.0, pedal.start + pedal.per_ms * after)
    return min(1.0, share + pedal.per_s * 2 * ds / (v + after))
