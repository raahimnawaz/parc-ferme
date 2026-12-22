"""Build the five independent FP3 maps, control histories and held-out qualifying observations."""

import pickle
import re

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree

from ..core.car import air_density
from ..core.track import Track, curvature
from ..laps import lap_table
from ..openf1 import Client, _frame
from ..telemetry import moving_fixes, placed_samples
from .qualifying import CACHE as here
from .qualifying import DATA, TRACKS

base = DATA / "sessions"
events = {name: (row[1], row[2]) for name, row in TRACKS.items()}


def folder(s):
    return base / str(s) if (base / str(s) / "location.parquet").exists() else here / "sessions" / str(s)


def fetch(s, c):
    f = folder(s)
    if f.parent == base:
        return
    f.mkdir(exist_ok=True, parents=True)
    for name in ["laps", "weather", "drivers", "stints", "race_control", "session_result", "pit"]:
        p = f / (name + ".parquet")
        if not p.exists():
            z = _frame(c.get(name, session_key=s))
            z.to_parquet(p, index=False)
    timed = pd.read_parquet(f / "laps.parquet").dropna(subset=["date_start", "lap_duration"])
    if not len(timed):
        raise ValueError("no laps")
    print(s, len(timed), pd.read_parquet(f / "weather.parquet").rainfall.mean())
    start = timed.date_start.min().floor("s") - pd.Timedelta(seconds=10)
    end = (timed.date_start + pd.to_timedelta(timed.lap_duration, unit="s")).max().ceil("s") + pd.Timedelta(seconds=10)
    for table in ["location", "car_data"]:
        dst = f / (table + ".parquet")
        if dst.exists():
            continue
        frames = []
        for t in pd.date_range(start, end, freq="9min"):
            cache = f / (table + "-" + str(t.value) + ".parquet")
            if not cache.exists():
                stop = min(end, t + pd.Timedelta(minutes=9))
                q = {"date>": t.strftime("%Y-%m-%dT%H:%M:%S"), "date<": stop.strftime("%Y-%m-%dT%H:%M:%S")}
                x = _frame(c.get(table, session_key=s, **q))
                x.to_parquet(cache, index=False)
            frames.append(pd.read_parquet(cache))
            print(s, table, len(frames), len(frames[-1]), flush=True)
        df = pd.concat(frames, ignore_index=True).drop_duplicates(["driver_number", "date"])
        assert df.driver_number.nunique() >= 16 and len(df) > 25000
        df.to_parquet(dst, index=False)
        for p in f.glob(table + "-*.parquet"):
            p.unlink()


def samples(name, s, ref=None):
    def read(t):
        return pd.read_parquet(folder(s) / (t + ".parquet"))

    rc = read("race_control")
    a = lap_table(read("laps"), read("stints"), read("pit"), rc, reconcile=False)
    d = read("drivers").drop_duplicates("driver_number").set_index("driver_number")
    a["driver"] = a.driver_number.map(d.name_acronym)
    a["team"] = a.driver_number.map(d.team_name)
    deleted = set()
    for msg in rc.message.fillna(""):
        match = re.search(r"CAR (\d+).*?DELETED.*?LAP (\d+)\b", msg)
        if match:
            deleted.add(tuple(map(int, match.groups())))
    wx = read("weather").sort_values("date")
    a = a.dropna(subset=["date_start", "s1", "s2", "s3", "lap_time", "team"])
    a = a[
        a.green & a.compound.isin(["SOFT", "MEDIUM", "HARD"]) & ((a.s1 + a.s2 + a.s3 - a.lap_time).abs() < 0.025)
    ].copy()
    a = a.loc[[(r.driver_number, r.lap_number) not in deleted for r in a.itertuples()]]
    a = a[a.lap_time <= a.lap_time.min() * 1.06].copy()
    for t in rc.loc[rc.flag.isin(["YELLOW", "DOUBLE YELLOW", "RED"]), "date"].dropna():
        a = a[~((a.date_start <= t) & (a.date_start + pd.to_timedelta(a.lap_time, unit="s") >= t))]
    a = pd.merge_asof(
        a.sort_values("date_start"),
        wx[["date", "rainfall", "pressure", "humidity", "air_temperature", "wind_speed"]],
        left_on="date_start",
        right_on="date",
        direction="nearest",
    )
    a = a[a.rainfall == 0].copy()
    a["rho"] = [air_density(r.pressure, r.air_temperature, r.humidity) for r in a.itertuples()]
    loc = moving_fixes(read("location")).sort_values("date")
    if ref is None:
        lines = []
        drivers = dict(tuple(loc.groupby("driver_number")))
        for r in a.itertuples():
            w = drivers[r.driver_number]
            ts = (w.date - r.date_start).dt.total_seconds().to_numpy()
            t = np.r_[0.0, ts[(ts > 0) & (ts < r.lap_time)], r.lap_time]
            if np.diff(t).max() > 2 or len(t) < 100:
                continue
            pts = np.array([np.interp(t, ts, w[k]) / 10 for k in ["x", "y", "z"]]).T
            ds = np.linalg.norm(np.diff(pts[:, :2], axis=0), axis=1)
            if ds.max() > 155 or np.linalg.norm(pts[-1, :2] - pts[0, :2]) > 80:
                continue
            u = np.r_[0.0, ds.cumsum()]
            lines.append([np.interp(np.arange(1400) / 1400, u / u[-1], v) for v in pts.T])
        assert len(lines) >= 15
        x, y, z = np.median(lines, axis=0)
        xy = np.c_[x, y]
        # Separate map smoothness from driver choice. Repair short folded progress sequences.
        u = np.roll(xy, -1, axis=0) - xy
        for j in np.flatnonzero((u * (np.roll(xy, -3, axis=0) - np.roll(xy, 3, axis=0))).sum(axis=1) < 0):
            ids = np.arange(j - 2, j + 4) % len(xy)
            xy[ids] = np.linspace(xy[ids[0]], xy[ids[-1]], len(ids))
        xy = gaussian_filter1d(xy, 2.4, axis=0, mode="wrap")
        steps = np.linalg.norm(np.roll(xy, -1, axis=0) - xy, axis=1)
        u = np.r_[0, steps.cumsum()[:-1]]
        h = np.linspace(0, steps.sum(), len(xy), endpoint=False)
        x, y, z = [
            np.interp(h, u, t, period=steps.sum()) for t in (xy[:, 0], xy[:, 1], gaussian_filter1d(z, 7.0, mode="wrap"))
        ]
        ref = Track(name, h, x, y, curvature(x, y), np.full_like(h, 6.0), np.full_like(h, 6.0), h[1], z - z.mean())
        print(name, len(lines), round(ref.length, 1), round(np.max(abs(ref.kappa)), 3))
        assert np.max(abs(ref.kappa)) < 0.15 and np.max(abs(ref.grade())) < 0.35
    length = ref.length
    dist, i = cKDTree(np.c_[ref.x, ref.y]).query(np.c_[loc.x, loc.y] / 10)
    origin = loc.date.min()
    loc = loc.assign(clock=(loc.date - origin).dt.total_seconds(), station=ref.s[i], error=dist)
    streams = {}
    for n, w in loc.groupby("driver_number"):
        w = w[w.error < 16]
        streams[n] = (w.clock.values, np.unwrap(w.station.values, period=length))
    # Car ahead if another driver passed the current station within the last 1.5 or 3 s.
    # Compare at ~4 Hz throughout the lap, including slow cars on in/out laps.
    tf = {}
    for n, w in a.groupby("driver_number"):
        t, u = streams[n]
        i = np.logical_or.reduce(
            [(t >= st) & (t <= st + dt)
             for st, dt in zip((w.date_start - origin).dt.total_seconds(), w.lap_time, strict=True)]
        )
        t, u = t[i], u[i]
        near = np.zeros(len(t), bool)
        tow = near.copy()
        for other, (ot, ou) in streams.items():
            if other == n or len(ot) < 2:
                continue
            now = np.interp(t, ot, ou)
            ahead = (now - u + 2) % length - 2
            j = np.clip(np.searchsorted(ot, t), 1, len(ot) - 1)
            ok = (ot[j] - ot[j - 1] < 1.2) & (t <= ot[-1]) & (t >= ot[0])
            for window, flag in [(1.5, near), (3.0, tow)]:
                delta = now - np.interp(t - window, ot, ou)
                flag |= ok & (delta > 1) & (delta < 120 * window) & (ahead <= delta + 2)
        for idx, r in w.iterrows():
            st = (r.date_start - origin).total_seconds()
            inside = (t >= st) & (t < st + r.lap_time)
            if inside.sum() < 100:
                continue
            a.loc[idx, "gap_max"] = np.diff(np.r_[st, t[inside], st + r.lap_time]).max()
            a.loc[idx, "near"] = near[inside].mean()
            a.loc[idx, "tow"] = tow[inside].mean()
        tf[n] = (t, near, tow)
    a = a[a.gap_max <= 2.0].copy()
    a["session"] = s
    a["circuit"] = name
    a["phase"] = "Q" if s == events[name][1] else "P"
    cd = read("car_data").sort_values("date")
    y = placed_samples(cd, loc, a, ref, max_location_gap_s=0.8).dropna(subset=["s"]).copy()
    y = y.merge(a[["driver_number", "lap_number", "date_start"]], on=["driver_number", "lap_number"])
    # A second, independent sensor check. Never use simulator errors to select laps.
    quality = []
    for (driver, lap), w in y.groupby(["driver_number", "lap_number"]):
        t = w.t.values
        if len(t) < 100:
            continue
        path = np.r_[0.0, np.cumsum(0.5 * (w.v.values[:-1] + w.v.values[1:]) * np.diff(t))]
        diff = np.unwrap(w.s.values, period=length) - path
        jump = np.max(abs(diff - np.interp(t - 2, t, diff)))
        quality.append(dict(driver_number=driver, lap_number=lap, jump_m=jump, sample_gap=np.diff(t).max()))
    a = a.merge(pd.DataFrame(quality), on=["driver_number", "lap_number"], how="left")
    a["supported"] = (a.jump_m <= 50) & (a.sample_gap <= 2.0)
    a[~a.supported].to_csv(here / f"{s}-excluded.csv", index=False)
    a = a[a.supported].copy()
    y = y.merge(a[["driver_number", "lap_number"]], on=["driver_number", "lap_number"])
    y["clock"] = (y.date_start - origin).dt.total_seconds() + y.t
    for n, w in y.groupby("driver_number"):
        t, near, tow = tf[n]
        for col, vals in [("near", near), ("tow", tow)]:
            y.loc[w.index, col] = np.interp(w.clock, t, vals.astype(float)) > 0
    y = y.drop(columns="date_start")
    a["clear"] = a.near.eq(0)
    print(
        name,
        s,
        len(a),
        "clean",
        a.clear.sum(),
        "drivers",
        a[a.clear].driver.nunique(),
        "3s",
        a.tow.eq(0).sum(),
        "rho",
        a.rho.median(),
        "projection",
        np.percentile(dist, [25, 50]),
    )
    a.to_csv(here / f"{s}-laps.csv", index=False)
    y.to_parquet(here / f"{s}-samples.parquet", index=False)
    return ref


def prepare_inputs():
    client = Client(min_interval=1.0, retries=6)
    here.mkdir(parents=True, exist_ok=True)
    for name, (p, q) in events.items():
        for session in (p, q):
            fetch(session, client)
        ref = samples(name, p)
        (here / f"{name}.pkl").write_bytes(pickle.dumps(ref))
        samples(name, q, ref)


if __name__ == "__main__":
    prepare_inputs()
