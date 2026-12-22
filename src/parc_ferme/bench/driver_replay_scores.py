"""Paired 55-lap Barcelona replay audit. Evaluation reads only completed traces."""

from dataclasses import replace

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from ..session import Session
from ..sim.barcelona_sections import section_gates
from ..telemetry import placed_samples
from .barcelona_fp2 import FP2
from .driver_lines import MAX_GAP_S
from .turn9_controls import key
from .turn9_stint import STINT, lap_sections


def paired_change(results, metric):
    """Resample drivers, preserving all laps paired within each driver."""
    table = results.pivot(index=["driver", "lap"], columns="mode", values=metric)
    if table.isna().any().any():
        raise ValueError("incomplete replay comparison")
    delta = table.replay.abs() - table.forecast.abs()
    drivers = delta.groupby("driver").agg(["sum", "size"])
    idx = np.random.default_rng(9).integers(len(drivers), size=(10000, len(drivers)))
    boot = drivers["sum"].to_numpy()[idx].sum(axis=1) / drivers["size"].to_numpy()[idx].sum(axis=1)
    return dict(
        change=delta.mean(), wins=int((delta < 0).sum()), lo=np.quantile(boot, 0.025), hi=np.quantile(boot, 0.975)
    )


def score(model, test, folder):
    """Compare native FP2 observations on identical laps, stations and supported sections."""
    if len(test) != 55 or test.duplicated(LAP_KEY).any() or test.driver.nunique() != 17:
        raise ValueError("expected the original 55 test laps")
    session = Session(FP2)
    ref = model.reference
    gates = section_gates(
        replace(model, line=ref, corner_s={k: v * ref.length for k, v in model.corner_fraction.items()})
    )
    samples = placed_samples(session.car_data, session.location, test, ref, max_location_gap_s=MAX_GAP_S)
    groups = dict(tuple(samples.groupby(LAP_KEY)))
    obs = pd.read_csv(STINT / "per-lap-sections.csv").query("mode=='predicted'")
    cols = ["section", "observed_s", "driven_m", "entry_kph_obs", "min_kph_obs", "exit_kph_obs"]
    sections = dict(tuple(obs.groupby(LAP_KEY)))
    rows, parts, checks, signals = [], [], [], []
    for lap in test.itertuples():
        pair = lap.driver_number, lap.lap_number
        k = key(lap)
        actual = groups[pair].dropna(subset=["s", "v"]).query("v>0")
        truth = sections[pair][cols].rename(columns=lambda c: c.removesuffix("_obs"))
        replay = pd.read_parquet(folder / f"{k}.parquet")
        forecast = pd.read_parquet(STINT / "closing" / f"{k}-traffic.parquet")
        np.testing.assert_allclose(replay.distance, forecast.distance, atol=1.0e-6)
        mask = replay.replay_brake.eq(100)
        for mode, tr in [("forecast", forecast), ("replay", replay)]:
            fields = dict(driver=lap.driver, lap=lap.lap_number, mode=mode)
            pred = np.sqrt(np.interp(actual.s, tr.ref_m, tr.speed_ms**2, period=ref.length))
            error = 3.6 * (pred - actual.v.to_numpy())
            sec = lap_sections(tr, model, gates, truth)
            parts.append(sec.assign(**fields))
            t9 = sec.loc[sec.section == "T9", "error_s"].item()
            rows.append(
                dict(
                    **fields,
                    observed_s=lap.lap_time,
                    sim_s=tr.dt_s.sum(),
                    error_s=tr.dt_s.sum() - lap.lap_time,
                    t9_error_s=t9,
                    n=len(actual),
                    speed_mae_kph=abs(error).mean(),
                    speed_bias_kph=error.mean(),
                    sections=sec.error_s.count(),
                    worst_s=sec.error_s.abs().max(),
                    sum_abs_s=sec.error_s.abs().sum(),
                    history_s=lap.previous_s - lap.lap_time,
                )
            )
            phase = np.select(
                [
                    ~actual.brake.isin([0, 100]) | ~actual.throttle.between(0, 100),
                    actual.brake == 100,
                    actual.throttle >= 95,
                    actual.throttle <= 5,
                ],
                ["unknown", "brake", "power", "coast"],
                default="partial",
            )
            signals.append(
                pd.DataFrame(
                    dict(**fields, phase=phase, station=actual.s.to_numpy(), error_kph=error, abs_kph=abs(error))
                )
            )
            checks.append(
                dict(
                    **fields,
                    stable_braking=mask.sum(),
                    drive_on_brake=(tr.net_kn[mask] > 0.1).sum(),
                    max_roll_deg=np.rad2deg(abs(tr.roll_rad)).max(),
                    margin_m=tr.margin_m.min(),
                    grip_residual=tr.grip_residual.max(),
                    mass_residual_kg=tr.mass_residual_kg.max(),
                    mean_brake_kn=-tr.net_kn[mask].mean(),
                    gear_coverage=replay.gear.notna().mean(),
                    control_coverage=replay.throttle.notna().mean(),
                )
            )
    laps = pd.DataFrame(rows)
    detail = pd.concat(parts, ignore_index=True)
    audit = pd.DataFrame(checks)
    raw = pd.concat(signals, ignore_index=True)
    mean = (
        detail.groupby(["section", "mode"], sort=False)
        .agg(
            n=("error_s", "count"),
            bias_s=("error_s", "mean"),
            mae_s=("error_s", lambda x: x.abs().mean()),
            length_error_m=("length_error_m", "mean"),
            distance_n=("length_s", "count"),
            distance_s=("length_s", "mean"),
            speed_s=("speed_s", "mean"),
        )
        .reset_index()
    )
    changes = pd.DataFrame({m: paired_change(laps, m) for m in ("error_s", "speed_mae_kph", "t9_error_s")}).T
    for file, frame in [
        ("laps", laps),
        ("sections", detail),
        ("audit", audit),
        ("signals", raw),
        ("section-means", mean),
    ]:
        frame.to_csv(folder / (file + ".csv"), index=False)
    changes.to_csv(folder / "changes.csv")
    print(laps[["error_s", "speed_mae_kph", "t9_error_s", "sum_abs_s", "history_s"]].abs().groupby(laps["mode"]).mean())
    print(raw.groupby("mode").abs_kph.agg(["size", "mean"]))
    print(changes)
    print(mean.pivot(index="section", columns="mode", values=["mae_s", "bias_s"]).round(4))
    print(audit.groupby("mode")[["stable_braking", "drive_on_brake"]].sum())
    return laps
