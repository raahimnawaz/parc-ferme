"""On-track traffic from the times cars pass the same corner, irrespective of race position."""

from itertools import pairwise

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from ..core.track import FEED_UNITS_PER_M
from ..telemetry import moving_fixes
from .state import max_travel_m


def corner_gaps(location, laps, reference, corners, *, include_leader=False):
    """Interpolate forward crossings bracketed by two nearby fixes. Use the whole field for traffic,
    then assign gaps to the requested timed laps. A car being lapped can be ahead of the leader.
    """
    tree = cKDTree(np.c_[reference.x, reference.y])
    by_corner = {n: [] for n in corners}
    origin = location.date.min()
    for driver, g in moving_fixes(location).groupby("driver_number"):
        g = g.sort_values("date").drop_duplicates("date")
        t = (g.date - origin).dt.total_seconds().to_numpy()
        _, nearest = tree.query(g[["x", "y"]].to_numpy()/FEED_UNITS_PER_M)
        dist = reference.lap_distance(reference.s[nearest])
        length = reference.length
        step = (np.diff(dist) + length/2) % length - length/2
        dt = np.diff(t)
        supported = (dt > 0) & (dt <= 1.5) & (step > 5*dt) & (step < max_travel_m(dt))
        for n, fraction in corners.items():
            to_line = (fraction*length - dist[:-1]) % length
            hits = np.flatnonzero(supported & (to_line < step))
            times = t[hits] + dt[hits]*to_line[hits]/step[hits]
            if len(times):
                times = times[np.r_[True, np.diff(times) > 3]]
                by_corner[n].extend((float(ts), driver) for ts in times)
    records = []
    for n, hits in by_corner.items():
        hits.sort()
        for (last, other), (ts, driver) in pairwise(hits):
            if driver != other:
                records.append((driver, ts, n, ts-last, other))
    result = []
    crossings = pd.DataFrame(records, columns=["driver_number", "ts", "corner", "corner_gap", "leader"])
    for driver, group in laps.groupby("driver_number"):
        times = crossings[crossings.driver_number == driver].copy()
        group = group.sort_values("date_start")
        start = (group.date_start - origin).dt.total_seconds().to_numpy()
        end = start + group.lap_time.to_numpy()
        idx = np.searchsorted(start, times.ts, side="right") - 1
        valid = (idx >= 0) & (times.ts.to_numpy() < end[idx])
        times = times[valid].copy()
        times["lap_number"] = group.lap_number.to_numpy()[idx[valid]]
        result.append(times)
    frame = pd.concat(result, ignore_index=True)
    keys = ["driver_number", "lap_number", "corner"]
    if include_leader:
        return frame.sort_values("corner_gap").drop_duplicates(keys)[[*keys, "corner_gap", "leader", "ts"]]
    return frame.groupby(keys, as_index=False).corner_gap.min()
