"""Separate sampling sensitivity, physical consistency, whole-lap timing and speed validation."""

import pickle

import numpy as np
import pandas as pd
from scipy.interpolate import PchipInterpolator

from ..core.track import Registration
from ..telemetry import moving_fixes
from .qualifying import CACHE, DATA, DEST, TRACKS


def precision(name):
    """Calibrate two fixed sector locations from FP3 only, then test the qualifying clock."""
    _, p, q, _ = TRACKS[name]
    ref = pickle.loads((CACHE / f"{name}.pkl").read_bytes())
    rows = []
    gates = []
    for session in (p, q):
        path = DATA / "sessions" / str(session)
        if not (path / "location.parquet").exists():
            path = CACHE / "sessions" / str(session)
        loc = moving_fixes(pd.read_parquet(path / "location.parquet")).sort_values("date")
        along, _ = Registration.identity().project(ref, loc.x, loc.y, feed=True)
        loc["s"] = ref.lap_distance(along)
        groups = dict(tuple(loc.groupby("driver_number")))
        laps = pd.read_csv(CACHE / f"{session}-laps.csv")
        for lap in laps.itertuples():
            x = groups[lap.driver_number]
            start = pd.Timestamp(lap.date_start)
            t = (x.date - start).dt.total_seconds().values
            ok = (t >= -5) & (t <= lap.lap_time + 5)
            t = t[ok]
            s = np.unwrap(x.s.values[ok], period=ref.length)
            s -= ref.length * np.round(np.interp(0.0, t, s) / ref.length)
            clock = np.array([lap.s1, lap.s1 + lap.s2])
            if session == p:
                gates.append(np.interp(clock, t, s))
                continue
            seam = np.flatnonzero((s[:-1] <= 0) & (s[1:] > 0))
            offset = np.nan
            if len(seam) == 1:
                k = seam.item()
                if t[k + 1] - t[k] <= 0.8:
                    offset = t[k] - s[k] * (t[k + 1] - t[k]) / (s[k + 1] - s[k])
            for j, station in enumerate(np.median(gates, axis=0)):
                idx = np.flatnonzero((s[:-1] <= station) & (s[1:] > station))
                if len(idx) != 1:
                    continue
                i = idx.item()
                if t[i + 1] - t[i] > 0.8:
                    continue
                f = (station - s[i]) / (s[i + 1] - s[i])
                est = t[i] + f * (t[i + 1] - t[i])
                rows.append(
                    dict(
                        track=name,
                        driver=lap.driver,
                        lap=lap.lap_number,
                        gate=j + 1,
                        elapsed_ms=1000 * (est - clock[j]),
                        spacing_s=t[i + 1] - t[i],
                        spacing_m=s[i + 1] - s[i],
                        start_offset_ms=1000 * offset,
                        aligned_ms=1000 * (est - clock[j] - offset),
                        clear=lap.clear,
                    )
                )
    return pd.DataFrame(rows)


def ideal_sampling(trace, markers, hz=3.7):
    """A noise-free simulated progress trace sampled at 100 uniform phases per marker."""
    time = np.r_[0.0, np.cumsum(trace.dt_s.values[:-1])]
    progress = PchipInterpolator(time, trace.distance)
    idx = trace.distance.values.searchsorted(list(markers.values()))
    t = time[idx, None]
    s = trace.distance.values[idx, None]
    left = t - (np.arange(100) + 0.5) / 100 / hz
    right = left + 1 / hz
    before, after = progress(left), progress(right)
    predicted = left + (s - before) / (after - before) / hz
    return np.abs(predicted - t) * 1000


def corner_table(track, trace, markers):
    """Nodes coincide with the mapped corners. Between-apex midpoints keep sections disjoint."""
    s = trace.distance.values
    clock = np.r_[0.0, np.cumsum(trace.dt_s.values[:-1])]
    apex = np.array(list(markers.values()))
    limits = np.r_[0.0, 0.5 * (apex[:-1] + apex[1:]), s[-1]]
    rows = []
    for j, (label, d) in enumerate(markers.items()):
        i = np.argmin(abs(s - d))
        assert abs(s[i] - d) < 1e-5
        edges = np.interp(limits[j : j + 2], s, clock)
        row = dict(
            track=track,
            driver=trace.driver.iloc[0],
            team=trace.team.iloc[0],
            corner=label,
            station_m=d,
            time_s=clock[i],
            section_s=np.diff(edges).item(),
            speed_kph=trace.speed_ms.iloc[i] * 3.6,
        )
        for k in [
            "fuel_kg",
            "charge_mj",
            "front_surface_c",
            "rear_surface_c",
            "front_core_c",
            "rear_core_c",
            "front_disc_heat_mj",
            "rear_disc_heat_mj",
            "front_wear_laps",
            "rear_wear_laps",
            "offset_m",
            "front_grip_scale",
            "rear_grip_scale",
            "steer_rad",
            "roll_rad",
            "heave_mm",
            "pitch_mrad",
            "front_height_mm",
            "rear_height_mm",
            "drag_kn",
            "downforce_kn",
            "airspeed_ms",
            "straight_mode",
            "headwind_ms",
            "wake",
            "brake_prior",
            "throttle_prior",
            "front_kn",
            "rear_kn",
        ]:
            row[k] = trace[k].iloc[i]
        for k in ["deployed_mj", "recovered_mj"]:
            row[k] = np.diff(np.interp(limits[j : j + 2], s, np.r_[0.0, trace[k].values[:-1].cumsum()])).item()
        row["burn_kg"] = -np.diff(np.interp(limits[j : j + 2], s, trace.fuel_kg)).item()
        rows.append(row)
    return pd.DataFrame(rows)


def score(out=DEST):
    scores = []
    corners = []
    sampling = []
    official = []
    missing = []
    for name, (_, p, q, _) in TRACKS.items():
        folder = out / name
        line, _, _, marks, _, _, profiles = pickle.loads((folder / "inputs.pkl").read_bytes())
        official.append(precision(name))
        target = pd.read_csv(CACHE / f"{q}-laps.csv")
        readings = pd.read_parquet(CACHE / f"{q}-samples.parquet")
        practice = pd.read_csv(CACHE / f"{p}-laps.csv")
        for code in profiles:
            path = folder / f"{code}.parquet"
            if not path.exists():
                missing.append((name, code))
                continue
            tr = pd.read_parquet(path)
            assert (
                tr.closure_kj.abs().max() < 0.001 and tr.grip_residual.max() <= 0.001 and tr.mass_residual.max() < 0.025
            )
            assert tr.charge_mj.between(-1e-6, 4.000001).all() and tr.fuel_kg.min() > 0
            assert tr.front_height_mm.min() >= 3 - 1e-5 and tr.rear_height_mm.min() >= 3 - 1e-5
            assert np.max(np.diff(tr.fuel_kg)) < 1.0e-8
            np.testing.assert_allclose(
                np.diff(tr.charge_mj), tr.recovered_mj.values[:-1] - tr.deployed_mj.values[:-1], atol=1.0e-6
            )
            times = tr.dt_s.sum()
            c = corner_table(name, tr, marks)
            np.testing.assert_allclose(
                [c.section_s.sum(), c.burn_kg.sum(), c.deployed_mj.sum(), c.recovered_mj.sum()],
                [times, tr.fuel_kg.iloc[0] - tr.fuel_kg.iloc[-1], tr.deployed_mj.sum(), tr.recovered_mj.sum()],
                atol=1e-6,
            )
            corners.append(c)
            err = ideal_sampling(tr, marks)
            sampling.append(pd.DataFrame(dict(track=name, driver=code, error_ms=err.ravel())))
            a = target[(target.driver == code) & target.clear].sort_values("lap_time")
            b = practice[(practice.driver == code) & practice.clear].lap_time.min()
            row = dict(
                track=name,
                driver=code,
                team=tr.team.iloc[0],
                seconds=times,
                practice=b,
                clear_laps=len(a),
                fuel_used=tr.fuel_kg.iloc[0] - tr.fuel_kg.iloc[-1],
                deploy=tr.deployed_mj.sum(),
                recovery=tr.recovered_mj.sum(),
                min_charge=tr.charge_mj.min(),
                max_work_error=tr.closure_kj.abs().max(),
                credit=tr.recovery_credit.iloc[0],
                grip_error=tr.grip_residual.max(),
                mass_error=tr.mass_residual.max(),
            )
            if len(a):
                r = a.iloc[0]
                g = readings[(readings.driver == code) & (readings.lap_number == r.lap_number)]
                speed = np.interp(g.s, tr.distance, tr.speed_ms) * 3.6
                row.update(
                    target=r.lap_time,
                    err=times - r.lap_time,
                    mae=abs(times - r.lap_time),
                    speed_mae=abs(speed - 3.6 * g.v).mean(),
                    n=len(g),
                )
            scores.append(row)
    x = pd.DataFrame(scores)
    x.to_csv(out / "laps.csv", index=False)
    pd.concat(corners, ignore_index=True).to_csv(out / "corners.csv", index=False)
    z = pd.concat(sampling, ignore_index=True)
    gates = pd.concat(official, ignore_index=True)
    gates.to_csv(out / "gates.csv", index=False)
    matched = gates.dropna(subset=["aligned_ms"])
    print("aligned comparisons", len(matched))
    print(matched[["elapsed_ms", "aligned_ms", "spacing_s", "spacing_m"]].abs().quantile([.5, .95]))
    stats = matched.groupby("track").agg(
        n=("driver", "size"), raw_median_ms=("elapsed_ms", lambda a: a.abs().median()),
        aligned_median_ms=("aligned_ms", lambda a: a.abs().median()),
        aligned_p95_ms=("aligned_ms", lambda a: a.abs().quantile(.95)),
        median_interval_s=("spacing_s", "median"))
    stats.to_csv(out / "gate_summary.csv")
    print(stats.to_string())
    z.groupby("track").error_ms.describe(percentiles=[0.5, 0.9, 0.95]).to_csv(out / "ideal_sampling.csv")
    print("ideal interpolation ms", z.error_ms.describe(percentiles=[0.5, 0.95]))
    print("real timing", len(gates), gates.elapsed_ms.abs().describe(percentiles=[0.5, 0.95]))
    print(
        gates.groupby("track").elapsed_ms.agg(["size", "median", lambda y: y.abs().median(), lambda y: y.abs().mean()])
    )
    print(
        x.groupby("track").agg(
            {"seconds": "size", "clear_laps": "sum", "mae": ["size", "count", "mean"], "speed_mae": "mean"}
        )
    )
    if missing:
        raise RuntimeError(f"Missing laps {missing}")
    return x


if __name__ == "__main__":
    score()
