"""Barcelona energy-optimal lap grid and straight-line attribution experiment."""

from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from ..core import track
from ..debrief.profiles import STRAIGHTS
from ..laps import LAP_KEY, TIMING_COLUMNS
from ..models.energy import windows
from ..models.state import MAX_GAP_S
from ..models.track_traffic import corner_gaps
from ..telemetry import placed_samples
from .barcelona import fuel, load_setup
from .barcelona_backtest import split_laps
from .optimal_energy import EnergyLap

DRAGS = np.array([.20, .35, .50, .65, .80, .95, 1.10, 1.25])
CAPS = np.array([2., 4., 6., 8.5])
REFERENCE_FUEL = 35.
PUSH = 1.03         # a push lap is within 3% of the driver's best lap of the session
CLEAR_S = 2.        # and no car crossed any corner less than this ahead of it
QUALI_FUEL_KG = 8.  # stated, not measured: enough for an out lap, a push lap and an in lap


def policy_grid(setup, out):
    calibration, line, zones = setup
    age = calibration.reference_age
    main = EnergyLap(calibration, line, zones, REFERENCE_FUEL, age)
    traces, scores = [], []

    def record(model, label, drag, cap, *, threshold=False, fuel_kg=REFERENCE_FUEL, tyre_age=age):
        try:
            stats, trace = model.solve(drag, cap, threshold=threshold)
        except RuntimeError as err:
            raise RuntimeError(f"Barcelona {label}, drag {drag} m², budget {cap} MJ failed") from err
        straight_s = trace.loc[trace.section.isin(STRAIGHTS), "dt_s"].sum()
        scores.append(dict(study=label, straight_s=straight_s, fuel_kg=fuel_kg, tyre_age=tyre_age, **stats))
        traces.append(trace.assign(study=label, cda_m2=drag, harvest_cap_mj=cap))

    for drag, cap in product(DRAGS, CAPS):
        record(main, "grid", drag, cap)
    record(main, "speed rule", .5, 8.5, threshold=True)
    for drag, cap in ((.425, 3.), (.575, 5.), (.725, 7.)):
        record(main, "audit optimum", drag, cap)
        record(main, "audit speed rule", drag, cap, threshold=True)
    for label, kg, tyre_age, spacing in (("fine mesh", REFERENCE_FUEL, age, 12.), ("light fuel", 15., age, 24.),
                                         ("heavy fuel", 55., age, 24.), ("fresh set", REFERENCE_FUEL, 2., 24.),
                                         ("older set", REFERENCE_FUEL, 18., 24.)):
        model = EnergyLap(calibration, line, zones, kg, tyre_age, spacing_m=spacing)
        if label == "fine mesh":
            for drag, cap in product(DRAGS, CAPS):
                record(model, label, drag, cap)
            record(model, "fine mesh speed rule", .5, 8.5, threshold=True)
        else:
            record(model, label, .5, 8.5, fuel_kg=kg, tyre_age=tyre_age)
    frame, traces = pd.DataFrame(scores), pd.concat(traces, ignore_index=True)
    frame.to_csv(out/"scenario_laps.csv", index=False)
    traces.to_parquet(out/"scenario_traces.parquet", index=False)
    return frame, traces


def observed_windows(session, setup):
    calibration, line, zones = setup
    laps = split_laps(session)
    samples = placed_samples(session.car_data, session.location, laps, line, max_location_gap_s=MAX_GAP_S)
    sections = np.searchsorted(calibration.path.section_ends_m, line.lap_distance(line.s)) + 1
    mask = np.where(zones, sections, 0)
    records = []
    for (driver, lap), group in samples.groupby(["driver", "lap_number"]):
        car = calibration.car("", calibration.reference_age, fuel(lap))
        # A missing location interrupts a usable window, even if car telemetry continues.
        for _, part in group.groupby(group.s.isna().cumsum()):
            part = part.dropna(subset=["s"])
            if len(part) < 2:
                continue
            for row in windows(part, line, mask, car):
                if row["phase"] == "full throttle":
                    records.append(dict(driver=driver, lap=lap, mass_kg=car.mass, **row))
    data = pd.DataFrame(records)
    data["line_m"] = line.lap_distance(data.entry_m)
    data = data.merge(laps[["driver", "lap_number", "split"]], left_on=["driver", "lap"],
                      right_on=["driver", "lap_number"], validate="many_to_one")
    return data


def clean_laps(session, *, push=PUSH, clear_s=CLEAR_S, detection_s=None):
    """Push laps in clean air: within `push` of the driver's best, neither an out lap nor an in lap, and no car
    less than clear_s ahead at any corner. With detection_s, also no car less than that ahead at any corner of the
    two laps before, so Overtake can't be armed (drag_bound's CLEAR_LAPS window, rounded up to whole laps)."""
    laps = session.laps.rename(columns=TIMING_COLUMNS).dropna(subset=["date_start", "lap_time"]).copy()
    out_lap = session.laps.set_index(LAP_KEY).is_pit_out_lap.fillna(False).astype(bool)
    key = pd.MultiIndex.from_frame(laps[LAP_KEY])
    after = pd.MultiIndex.from_arrays([laps.driver_number, laps.lap_number + 1])
    driven = ~out_lap.reindex(key, fill_value=False).to_numpy() & ~out_lap.reindex(after, fill_value=False).to_numpy()
    circuit = session.circuit
    ref = track.build(circuit.name, circuit.outline.x, circuit.outline.y)
    idx = cKDTree(np.c_[ref.x, ref.y]).query(circuit.corners[["x_m", "y_m"]])[1]
    corners = dict(zip(circuit.corners.number, ref.s[idx]/ref.length, strict=True))
    gaps = corner_gaps(session.location, laps[[*LAP_KEY, "date_start", "lap_time"]], ref, corners)
    wide = gaps.pivot_table(index=LAP_KEY, columns="corner", values="corner_gap", aggfunc="min")
    closest = wide.min(axis=1).where(wide.notna().sum(axis=1) >= len(corners)-1)
    laps["closest_s"] = closest.reindex(key).to_numpy()
    laps["ratio"] = laps.lap_time/laps[driven].groupby("driver_number").lap_time.transform("min").reindex(laps.index)
    keep = driven & (laps.ratio <= push).to_numpy() & (laps.closest_s >= clear_s).to_numpy()
    if detection_s is not None:
        for back in (1, 2):
            before = pd.MultiIndex.from_arrays([laps.driver_number, laps.lap_number - back])
            keep &= (closest.reindex(before) >= detection_s).to_numpy()
    laps = laps[keep].copy()
    laps["driver"] = laps.driver_number.map(session.acronyms)
    laps["team"] = laps.driver_number.map(session.teams)
    return laps[[*LAP_KEY, "date_start", "lap_time", "driver", "team", "ratio", "closest_s"]].reset_index(drop=True)


def qualifying_windows(session, setup, laps=None, *, fuel_kg=QUALI_FUEL_KG):
    """Full-throttle powered windows of qualifying push laps in clean air, at one stated fuel load."""
    calibration, line, zones = setup
    laps = clean_laps(session) if laps is None else laps
    samples = placed_samples(session.car_data, session.location, laps, line, max_location_gap_s=MAX_GAP_S)
    sections = np.searchsorted(calibration.path.section_ends_m, line.lap_distance(line.s)) + 1
    mask = np.where(zones, sections, 0)
    car = calibration.car("", calibration.reference_age, fuel_kg)
    records = []
    for (driver, team, lap), group in samples.groupby(["driver", "team", "lap_number"]):
        for _, part in group.groupby(group.s.isna().cumsum()):
            part = part.dropna(subset=["s"])
            if len(part) < 2:
                continue
            records.extend(dict(driver=driver, team=team, lap=lap, mass_kg=car.mass, **row)
                           for row in windows(part, line, mask, car) if row["phase"] == "full throttle")
    data = pd.DataFrame(records)
    data["line_m"] = line.lap_distance(data.entry_m)
    return data


def run(session, source, out):
    from .energy_attribution import analyse

    out.mkdir(parents=True, exist_ok=True)
    setup = load_setup(source/"setup.npz")
    with TemporaryDirectory(prefix=".energy-", dir=out) as staging:
        target = Path(staging)
        scores, traces = policy_grid(setup, target)
        rows = observed_windows(session, setup)
        rows.to_parquet(target/"powered_windows.parquet", index=False)
        report = analyse(session, setup, source, target, scores, traces, rows)
        # A failed solve or inverse fit leaves the previous completed report usable.
        for path in sorted(target.iterdir(), key=lambda p: p.name == "summary.json"):
            path.replace(out/path.name)
    return report
