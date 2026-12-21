"""Every driver's race laps and time-matched location and speed samples for the lap map."""

import numpy as np
import pandas as pd

from ..core.track import FEED_UNITS_PER_M
from ..laps import LAP_KEY, TIMING_COLUMNS
from ..models.state import MAX_GAP_S
from ..telemetry import moving_fixes


def classification(session):
    """Preserve unclassified entries and lap deficits from the session result."""
    table = session.session_result.sort_values("position", kind="stable", na_position="last")
    codes = session.acronyms
    rows = []
    for r in table.itertuples():
        status = next((key.upper() for key in ("dsq", "dns", "dnf") if getattr(r, key, False) is True), "")
        rows.append(dict(driver=codes[r.driver_number], status=status,
                         position=None if pd.isna(r.position) else int(r.position),
                         laps=None if pd.isna(r.number_of_laps) else int(r.number_of_laps),
                         gap_s=r.gap_to_leader, gap_laps=getattr(r, "gap_to_leader_laps", None)))
    return rows


def race_timeline(session, laps):
    result, traces = {}, {}
    locations = moving_fixes(session.location.dropna(subset=["date", "x", "y"]))
    samples = session.car_data.dropna(subset=["date", "speed"])
    speeds = {d: g.sort_values("date") for d, g in samples.groupby("driver_number")}
    positions = {}
    angle = np.radians(session.circuit.rotation)
    for number, g in locations.groupby("driver_number"):
        xy = g.sort_values("date")[["date", "x", "y"]].drop_duplicates("date")
        if number in speeds:
            xy = pd.merge_asof(xy, speeds[number][["date", "speed"]], on="date", direction="nearest",
                               tolerance=pd.Timedelta(seconds=MAX_GAP_S/2))
        else:
            xy["speed"] = np.nan
        x, y = xy.x.to_numpy()/FEED_UNITS_PER_M, xy.y.to_numpy()/FEED_UNITS_PER_M
        xy["x"] = np.rint(x*np.cos(angle)-y*np.sin(angle)).astype(int)
        xy["y"] = -np.rint(x*np.sin(angle)+y*np.cos(angle)).astype(int)
        positions[number] = xy

    # Keep the final untimed attempts of retired cars even when the tyre-set feed stops early.
    timing = session.laps.rename(columns=TIMING_COLUMNS)
    context = ["stint_number", "compound", "tyre_age", "pit_in", "green", "neutralisation", "neutralised_s"]
    rows = timing.merge(laps[[*LAP_KEY, *context]], on=LAP_KEY, how="left", validate="one_to_one")
    for number, group in rows.groupby("driver_number"):
        code = session.acronyms[number]
        result[code], traces[code] = [], {}
        xy = positions.get(number)
        for r in group.sort_values("lap_number").itertuples():
            lap = int(r.lap_number)
            result[code].append(dict(lap=lap, time=r.lap_time, stint=r.stint_number, compound=r.compound,
                                     age=r.tyre_age, pitIn=r.pit_in is True, pitOut=r.is_pit_out_lap is True,
                                     green=r.green is True,
                                     phase=r.neutralisation if pd.notna(r.neutralisation) else "",
                                     neutralSeconds=round(r.neutralised_s, 2),
                                     sectors=[r.s1, r.s2, r.s3]))
            if xy is None or pd.isna(r.date_start) or not np.isfinite(r.lap_time):
                continue
            lo, hi = xy.date.searchsorted([r.date_start, r.date_start+pd.Timedelta(seconds=r.lap_time)])
            run = xy.iloc[lo:hi]
            if len(run) < 2:
                continue
            elapsed = (run.date-r.date_start).dt.total_seconds().to_numpy()
            # Decimate within continuous stretches and keep both sides of each gap.
            cut = np.diff(elapsed) > MAX_GAP_S
            keep = np.r_[True, np.diff(elapsed.astype(int)) > 0] | np.r_[cut, True] | np.r_[True, cut]
            traces[code][lap] = dict(ms=np.rint(1000*elapsed[keep]).astype(int).tolist(),
                                     x=run.x[keep].tolist(), y=run.y[keep].tolist(),
                                     speed=run.speed[keep].tolist(),
                                     breaks=np.flatnonzero(np.r_[False, cut][keep]).tolist())
    return {"drivers": result, "traces": traces}
