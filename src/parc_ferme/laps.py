"""One row per driver lap, with tyre state, pit and neutralisation flags, and a green-lap mask."""

import numpy as np
import pandas as pd

OUTLIER_FACTOR = 1.07
WET_TYRES = ("INTERMEDIATE", "WET")
LAP_KEY = ["driver_number", "lap_number"]
TIMING_COLUMNS = {"lap_duration": "lap_time", "duration_sector_1": "s1", "duration_sector_2": "s2",
                  "duration_sector_3": "s3"}


def neutralisation_periods(race_control: pd.DataFrame) -> list[tuple]:
    """Half-open UTC intervals. An ending announcement leaves the restriction in force until release."""
    periods = []
    if race_control.empty:
        return periods
    active, start = None, None
    for row in race_control.dropna(subset=["date"]).sort_values("date", kind="stable").itertuples():
        msg = str(row.message).strip().upper()
        track = str(getattr(row, "scope", "")).upper() not in {"SECTOR", "DRIVER"}
        flag = str(getattr(row, "flag", "")).upper()
        at = pd.to_datetime(row.date, utc=True)
        if msg in {"VSC DEPLOYED", "VIRTUAL SAFETY CAR DEPLOYED"}:
            kind = "VSC"
        elif msg in {"SC DEPLOYED", "SAFETY CAR DEPLOYED"}:
            kind = "SC"
        elif track and (flag == "RED" or msg.startswith("RED FLAG")):
            kind = "Red flag"
        elif track and (msg in {"TRACK CLEAR", "GREEN FLAG", "GREEN LIGHT", "RACE RESUMED"}
                        or (flag == "GREEN" and "PIT" not in msg)):
            kind = None
        else:
            continue
        if kind != active:
            if active is not None:
                periods.append((start, at, active))
            active, start = kind, at
    if active is not None:
        periods.append((start, None, active))
    return periods


def lap_neutralisations(table, periods):
    """Intersect each car's own timed lap with race control, including partial and lapped-car laps."""
    starts = pd.to_datetime(table.date_start, utc=True)
    ends = starts + pd.to_timedelta(table.lap_time, unit="s")
    seconds = pd.Series(0., index=table.index)
    phases = pd.Series("", index=table.index)
    for start, end, phase in periods:
        left = starts.clip(lower=start)
        right = ends.clip(upper=end) if end is not None else ends
        seconds_in_phase = (right-left).dt.total_seconds().clip(lower=0).fillna(0.)
        hit = seconds_in_phase.gt(0)
        seconds += seconds_in_phase
        previous = phases.loc[hit]
        phases.loc[hit] = np.where(previous.eq(""), phase, previous + " / " + phase)
    return phases, seconds


def stops(pit: pd.DataFrame, laps: pd.DataFrame) -> pd.DataFrame:
    """A race's pit log with one entry for every out-lap the timing flags, on the lap before it. An entry is logged
    during the out-lap, so its time says which stop it is even when its lap number is wrong. Entries from any other lap
    are dropped, and a stop the log missed gets its out-lap's start and no durations. A log that already agrees with
    the out-laps is returned as it is."""
    out = laps[laps.is_pit_out_lap.fillna(False).astype(bool) & laps.lap_number.gt(1)]
    out = out[[*LAP_KEY, "date_start"]].assign(lap_number=out.lap_number - 1)
    wanted = pd.MultiIndex.from_frame(out[LAP_KEY])
    if set(wanted) == set(zip(*(pit[k] for k in LAP_KEY), strict=True)):
        return pit
    running = pd.merge_asof(pit.drop(columns="lap_number").sort_values("date"),
                            laps[[*LAP_KEY, "date_start"]].dropna().sort_values("date_start"),
                            left_on="date", right_on="date_start", by="driver_number").dropna(subset=["lap_number"])
    running["lap_number"] = running.lap_number.astype(int) - 1
    found = running[pd.MultiIndex.from_frame(running[LAP_KEY]).isin(wanted)].drop_duplicates(LAP_KEY)
    missed = out[~wanted.isin(pd.MultiIndex.from_frame(found[LAP_KEY]))]
    same = {k: pit[k].iloc[0] for k in ("session_key", "meeting_key") if k in pit}
    rows = pd.concat([found, missed.assign(date=missed.date_start, **same)])
    return rows.sort_values("date", ignore_index=True)[pit.columns]


def reconcile_stints(stints: pd.DataFrame, pit: pd.DataFrame, laps: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Stint boundaries rebuilt from pit-in laps, compounds kept from the stints table.

    OpenF1's stint boundaries are occasionally wrong while its pit log agrees with the out-lap flag,
    so the pit log sets the boundaries. Returns the stints and {driver_number: (old_ends, new_ends)}
    for every driver whose boundaries moved. Drivers whose stop count disagrees are left unchanged.
    """
    completed = laps.dropna(subset=["lap_duration"]).groupby("driver_number").lap_number.max()
    out, moved = [], {}
    for drv, g in stints.sort_values("stint_number").groupby("driver_number"):
        g = g.copy()
        pit_laps = sorted(pit.loc[pit.driver_number == drv, "lap_number"].astype(int)) if not pit.empty else []
        if len(pit_laps) == len(g) - 1:
            ends = [*pit_laps, int(max(completed.get(drv, g.lap_end.max()), g.lap_end.max()))]
            starts = [1, *(p + 1 for p in pit_laps)]
            if list(g.lap_end) != ends[:-1] + [g.lap_end.iloc[-1]]:
                moved[drv] = (list(g.lap_end), ends)
            g["lap_start"], g["lap_end"] = starts, ends
        out.append(g)
    return pd.concat(out, ignore_index=True), moved


def lap_table(laps: pd.DataFrame, stints: pd.DataFrame, pit: pd.DataFrame,
              race_control: pd.DataFrame, *, reconcile: bool = True) -> pd.DataFrame:
    if reconcile:
        stints, _ = reconcile_stints(stints, pit, laps)
    t = laps.rename(columns=TIMING_COLUMNS)
    t = t[["driver_number", "lap_number", "date_start", "lap_time", "s1", "s2", "s3",
           "i1_speed", "i2_speed", "st_speed", "is_pit_out_lap"]].copy()

    st = stints[["driver_number", "stint_number", "lap_start", "lap_end", "compound", "tyre_age_at_start"]]
    t = t.merge(st, on="driver_number", how="left")
    t = t[(t.lap_number >= t.lap_start) & (t.lap_number <= t.lap_end)]
    t = t.drop_duplicates(["driver_number", "lap_number"], keep="last")
    t["tyre_age"] = t.tyre_age_at_start + t.lap_number - t.lap_start

    pit_in = set(zip(pit.driver_number, pit.lap_number, strict=True)) if not pit.empty else set()
    t["pit_in"] = [(d, n) in pit_in for d, n in zip(t.driver_number, t.lap_number, strict=True)]
    t["pit_out"] = t.is_pit_out_lap.fillna(False).astype(bool)
    t["neutralisation"], t["neutralised_s"] = lap_neutralisations(t, neutralisation_periods(race_control))
    t["neutralised"] = t.neutralised_s.gt(0)

    clean = (t.lap_number > 1) & ~t.pit_in & ~t.pit_out & ~t.neutralised & t.lap_time.notna()
    clean &= ~t.compound.isin(WET_TYRES)
    median = t[clean].groupby("driver_number").lap_time.transform("median")
    t["green"] = clean & (t.lap_time < OUTLIER_FACTOR * median.reindex(t.index))
    t["green"] = t["green"].fillna(False).astype(bool)
    cols = ["driver_number", "lap_number", "stint_number", "compound", "tyre_age", "lap_time",
            "s1", "s2", "s3", "i1_speed", "i2_speed", "st_speed", "date_start",
            "pit_in", "pit_out", "neutralised", "neutralisation", "neutralised_s", "green"]
    return t[cols].sort_values(["driver_number", "lap_number"]).reset_index(drop=True)


def within_stint_slope(t: pd.DataFrame, x: str = "tyre_age", y: str = "lap_time") -> tuple[float, float, int]:
    """Slope of y on x with a separate intercept per driver stint. Returns (slope, stderr, n)."""
    g = t.groupby(["driver_number", "stint_number"])
    xc = t[x] - g[x].transform("mean")
    yc = t[y] - g[y].transform("mean")
    n, k = len(t), g.ngroups
    sxx = float((xc ** 2).sum())
    if n - k - 1 <= 0 or sxx == 0:
        return float("nan"), float("nan"), n
    slope = float((xc * yc).sum() / sxx)
    resid = yc - slope * xc
    stderr = float(np.sqrt((resid ** 2).sum() / (n - k - 1) / sxx))
    return slope, stderr, n


def thirds(lap_numbers):
    """The first and last third of the distinct laps, equal in size, for early-versus-late stint changes."""
    laps = np.unique(lap_numbers)
    k = len(laps) // 3
    return laps[:k], laps[len(laps)-k:]
