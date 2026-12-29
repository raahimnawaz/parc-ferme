"""Car data cut to a lap and placed on distance."""

import numpy as np
import pandas as pd

CHANNELS = ("speed", "throttle", "brake", "n_gear", "rpm")


def lasting(seconds: float) -> pd.Timedelta:
    """A duration in whole microseconds, like the feed's dates. `pd.Timedelta(seconds=...)` can fall a nanosecond short,
    and `searchsorted` refuses that date."""
    return pd.Timedelta(microseconds=round(1e6 * seconds))


def moving_fixes(location: pd.DataFrame) -> pd.DataFrame:
    """Position samples without the feed's (0, 0) placeholder."""
    return location[(location.x != 0) | (location.y != 0)]


def lost_rows(car: pd.DataFrame) -> np.ndarray:
    """Which rows of one car's data, in time order, hold no new reading. With nothing new the feed repeats its last row,
    and only some rows later writes 104 for the pedals. A flagged row can have new revs and still the old speed."""
    speed, revs, gear = (np.r_[False, np.diff(car[k].to_numpy(float)) == 0] for k in ("speed", "rpm", "n_gear"))
    flagged = (car[["throttle", "brake"]].to_numpy(float) > 100).any(axis=1)
    held = speed & (flagged | revs & gear)
    reading = np.cumsum(~held)  # which reading each row is, or repeats
    return held & np.isin(reading, reading[held & flagged])


def lap_trace(car_data: pd.DataFrame, start: pd.Timestamp, duration: float) -> pd.DataFrame:
    """Samples of one driver's car data inside [start, start + duration], with the speed
    interpolated onto both ends, time in seconds from the line and distance in metres."""
    end = start + pd.to_timedelta(duration, unit="s")
    cd = car_data.sort_values("date")
    t_all = (cd["date"] - start).dt.total_seconds().to_numpy()
    inside = (t_all > 0) & (t_all < duration)
    if inside.sum() < 2:
        return pd.DataFrame(columns=["t", "distance", *CHANNELS])

    speed_all = cd["speed"].to_numpy(float)
    edges = np.interp([0.0, duration], t_all, speed_all)
    body = cd.loc[inside, list(CHANNELS)].reset_index(drop=True)
    first = body.iloc[[0]].assign(speed=edges[0])
    last = body.iloc[[-1]].assign(speed=edges[1])
    tr = pd.concat([first, body, last], ignore_index=True)
    tr.insert(0, "t", np.concatenate([[0.0], t_all[inside], [duration]]))

    v = tr["speed"].to_numpy(float) / 3.6
    dt = np.diff(tr["t"].to_numpy())
    tr.insert(1, "distance", np.concatenate([[0.0], np.cumsum(0.5 * (v[1:] + v[:-1]) * dt)]))
    tr.attrs["end"] = end
    return tr


def reckoned_positions(car_data: pd.DataFrame, laps: pd.DataFrame, line) -> pd.DataFrame:
    """Positions for a session whose own the feed lost: each timed lap's samples put along `line`, the line driven in
    another session at the circuit, by adding up the car's speed. On sessions that have positions this lands 7 to 13 m
    rms from them. `laps` needs driver_number, date_start and lap_duration."""
    from .core.track import FEED_UNITS_PER_M

    by, parts = dict(list(car_data.groupby("driver_number"))), []
    for w in laps.dropna(subset=["date_start", "lap_duration"]).itertuples():
        tr = lap_trace(by.get(w.driver_number, car_data.iloc[:0]), w.date_start, w.lap_duration)
        if len(tr) > 100:
            s = line.start_s + tr.distance / tr.distance.iloc[-1] * line.length
            at = {k: np.interp(s, line.s, getattr(line, k), period=line.length) for k in "xyz"}
            parts.append(pd.DataFrame({"driver_number": w.driver_number,
                                       "date": w.date_start + pd.to_timedelta(tr.t, unit="s")}).assign(**at))
    out = pd.concat(parts, ignore_index=True)
    out[["x", "y", "z"]] *= FEED_UNITS_PER_M
    out["date"] = out.date.astype(car_data.date.dtype)
    return out.sort_values(["driver_number", "date"], ignore_index=True)


def on_distance(trace: pd.DataFrame, grid: np.ndarray) -> pd.DataFrame:
    """Resample a lap trace onto a distance grid. Time is interpolated so deltas can be taken."""
    d = trace["distance"].to_numpy()
    out = {"distance": grid, "t": np.interp(grid, d, trace["t"].to_numpy())}
    for ch in CHANNELS:
        x = np.interp(grid, d, trace[ch].to_numpy(float))
        out[ch] = np.rint(x) if ch == "n_gear" else x
    return pd.DataFrame(out)


def placed_samples(car_data: pd.DataFrame, location: pd.DataFrame, laps: pd.DataFrame, ref, *,
                   max_location_gap_s: float | None = None) -> pd.DataFrame:
    """Every car-data sample of the given laps, placed on the reference line through the position feed.

    The feed snaps positions onto one line, so this gives where a car is around the lap (`s` on `ref`, and `f`
    as a lap fraction) but not across the track. `laps` needs driver_number, lap_number, date_start and lap_time;
    any of driver, team, compound and tyre_age it carries are copied onto the samples. `a` is the central
    difference of speed [m/s^2], and `lost` marks samples that only repeat an older one (`lost_rows`).
    """
    from scipy.spatial import cKDTree

    from .core.track import FEED_UNITS_PER_M

    tree = cKDTree(np.c_[ref.x, ref.y])
    cd_by = {d: g.sort_values("date").assign(lost=lost_rows) for d, g in car_data.groupby("driver_number")}
    lo_by = {d: g.sort_values("date") for d, g in moving_fixes(location).groupby("driver_number")}
    keep = [c for c in ("driver", "team", "compound", "tyre_age") if c in laps]
    parts = []
    for w in laps.itertuples():
        cd, lo = cd_by.get(w.driver_number), lo_by.get(w.driver_number)
        if cd is None or lo is None:
            continue
        t0 = w.date_start - pd.Timedelta(seconds=1)
        t1 = w.date_start + pd.Timedelta(seconds=w.lap_time + 1)
        c = cd[(cd.date > t0) & (cd.date < t1)]
        p = lo[(lo.date > t0) & (lo.date < t1)]
        if len(c) < 100 or len(p) < 100:
            continue
        tc = (c.date - w.date_start).dt.total_seconds().to_numpy()
        tp = (p.date - w.date_start).dt.total_seconds().to_numpy()
        _, j = tree.query(np.c_[p.x / FEED_UNITS_PER_M, p.y / FEED_UNITS_PER_M])
        sp = np.unwrap(ref.s[j] * 2 * np.pi / ref.length) * ref.length / (2 * np.pi)
        sp -= ref.length * np.round(np.interp(0.0, tp, sp) / ref.length)
        v = c.speed.to_numpy(float) / 3.6
        a = np.full(len(v), np.nan)
        a[1:-1] = (v[2:] - v[:-2]) / (tc[2:] - tc[:-2])
        s = np.mod(np.interp(tc, tp, sp), ref.length)
        if max_location_gap_s is not None:
            left = np.searchsorted(tp, tc, side="right") - 1
            right = np.searchsorted(tp, tc, side="left")
            supported = (left >= 0) & (right < len(tp))
            supported[supported] &= tp[right[supported]] - tp[left[supported]] <= max_location_gap_s
            s[~supported] = np.nan
        inside = (tc >= 0) & (tc <= w.lap_time)
        part = pd.DataFrame({"driver_number": w.driver_number, "lap_number": w.lap_number, "t": tc, "v": v, "a": a,
                             "throttle": c.throttle.to_numpy(), "brake": c.brake.to_numpy(), "s": s,
                             "f": s / ref.length, "lost": c.lost.to_numpy()})[inside]
        for col in keep:
            part[col] = getattr(w, col)
        parts.append(part)
    if not parts:
        columns = ["driver_number", "lap_number", "t", "v", "a", "throttle", "brake", "s", "f", "lost", *keep]
        return pd.DataFrame(columns=columns)
    return pd.concat(parts, ignore_index=True)


def corner_samples(session, green, selected, max_location_gap_s):
    """Project corner markers and selected lap telemetry onto the session's green-lap reference."""
    from .core.track import Registration, driven_line

    locations = moving_fixes(session.location)
    ref, _ = driven_line(session.circuit.name, locations, green)
    markers = session.circuit.corners
    positions, _ = Registration.identity().project(ref, markers.x_m.to_numpy(), markers.y_m.to_numpy())
    drivers = selected.driver_number.unique()
    locations = locations[locations.driver_number.isin(drivers)]
    data = session.car_data[session.car_data.driver_number.isin(drivers)]
    samples = placed_samples(data, locations, selected, ref, max_location_gap_s=max_location_gap_s)
    return ref, pd.Series(positions, index=markers.number), samples
