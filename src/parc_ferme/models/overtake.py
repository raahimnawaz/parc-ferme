"""When a car may use Overtake, read from the position feed.

Overtake raises the battery's limit at high speed (FIA C5.2.8 ii). In a race a car has it from the Activation Line if
it crossed the Detection Line just before less than the Detection Gap behind any other car, and until the next
Activation Line. In practice and qualifying it is always on (FIA Section B, Issue 09, 1 Oct 2026, B7.2.3). The feed
doesn't say who has it, so the gap is measured here, and a car the feed can't rule out counts as having it.
"""

import numpy as np

from ..core.car import rules
from ..core.track import Registration
from ..sim.lapsim import fia_to_lap
from ..telemetry import moving_fixes

DETECTION_GAP_S = 1.0         # at every race of 2026, from its power unit information. The FIA sets it per event
GAP_SE_S = 0.1                # standard error of a gap from the position feed against the timing loops: 0.06 to 0.16
GAP_MARGIN_S = 3 * GAP_SE_S   # misses 38 of the 9,728 training-lap crossings the loops put under it at 17 races


def race_tracks(location, ref, origin):
    """Each car's (clock [s] after `origin`, distance [m]) along `ref`, pit laps included. The distance runs on from
    lap to lap and never falls."""
    tracks = {}
    for number, fixes in moving_fixes(location).sort_values("date").groupby("driver_number"):
        s, _ = Registration.identity().project(ref, fixes.x.to_numpy(), fixes.y.to_numpy(), feed=True)
        tracks[number] = ((fixes.date - origin).dt.total_seconds().to_numpy(),
                          np.maximum.accumulate(np.unwrap(s, period=ref.length)))
    return tracks


def road_gaps(tracks, driver, t, s, length):
    """Seconds since another car was last at the same point of the lap: the time gap to the car ahead on the road,
    whatever lap it is on. `tracks` maps each driver to (time, race distance) arrays, both increasing."""
    t, s = np.asarray(t, float), np.asarray(s, float)
    gap = np.full(len(t), np.inf)
    for other, (to, ro) in tracks.items():
        if other == driver:
            continue
        at = np.interp(t, to, ro)
        target = s + np.floor((at - s) / length) * length
        seen = (t >= to[0]) & (t <= to[-1]) & (target >= ro[0])
        gap = np.where(seen, np.minimum(gap, t - np.interp(target, ro, to)), gap)
    return gap


def overtake_lines(session, ref):
    """How far along `ref` the race's Detection and Activation Lines are [m]. None where any lap may have Overtake: out
    of a race, or at a circuit whose lines aren't in the rules."""
    key = session.meta["circuit_key"]
    fia = rules()["fia_map"].get(str(key), {})
    if session.meta["session_name"] not in ("Race", "Sprint"):
        return None
    if "overtake" in fia:
        corners = session.circuit.corners
        s, _ = Registration.identity().project(ref, corners.x_m.to_numpy(), corners.y_m.to_numpy())
        at = dict(zip(corners.number, s, strict=True))
        return tuple(float((at[corner] + past) % ref.length) for corner, past in fia["overtake"])
    if "detection_m" in fia:
        return tuple(fia_to_lap([fia["detection_m"], fia["activation_m"]], ref.length, key))
    return None


def overtake_possible(tracks, driver, t, length, lines):
    """Whether `driver` may have Overtake at each time t [s], on a lap `length` long with its Detection and Activation
    `lines` (`overtake_lines`). Always, without them."""
    t = np.asarray(t, float)
    if lines is None:
        return np.ones(len(t), bool)
    detection, activation = lines
    clock, distance = tracks[driver]
    at = np.interp(t, clock, distance)
    crossed = at - (at - activation) % length - (activation - detection) % length  # before the last Activation Line
    # Looking a margin past the crossing also catches a car alongside that the feed puts behind.
    gap = road_gaps(tracks, driver, np.interp(crossed, distance, clock) + GAP_MARGIN_S, crossed, length) - GAP_MARGIN_S
    return (gap < DETECTION_GAP_S + GAP_MARGIN_S) | (crossed < distance[0])
