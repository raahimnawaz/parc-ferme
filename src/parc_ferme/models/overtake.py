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

DETECTION_GAP_S = 1.0         # FIA Barcelona-Catalunya Doc 31, 13 June 2026. The FIA sets it per circuit
GAP_SE_S = 0.1                # standard error of a gap from the position feed, against Barcelona's timing loops
GAP_MARGIN_S = 3 * GAP_SE_S   # misses none of the 448 training-lap crossings the loops put under the Detection Gap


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


def overtake_possible(tracks, driver, t, length, meta):
    """Whether `driver` may have Overtake at each time t [s], on a lap `length` long. Always, at a circuit whose lines
    aren't in rules_2026.toml."""
    t = np.asarray(t, float)
    fia = rules()["fia_map"].get(str(meta["circuit_key"]), {})
    if meta["session_name"] not in ("Race", "Sprint") or "detection_m" not in fia:
        return np.ones(len(t), bool)
    detection, activation = fia_to_lap([fia["detection_m"], fia["activation_m"]], length, meta["circuit_key"])
    clock, distance = tracks[driver]
    at = np.interp(t, clock, distance)
    crossed = at - (at - activation) % length - (activation - detection) % length  # before the last Activation Line
    # Looking a margin past the crossing also catches a car alongside that the feed puts behind.
    gap = road_gaps(tracks, driver, np.interp(crossed, distance, clock) + GAP_MARGIN_S, crossed, length) - GAP_MARGIN_S
    return (gap < DETECTION_GAP_S + GAP_MARGIN_S) | (crossed < distance[0])
