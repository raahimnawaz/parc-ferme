"""An ingested session: its stored tables, and the two it repairs. The feed's dates are in whole microseconds."""

import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from parc_ferme import paths
from parc_ferme.core import track as T
from parc_ferme.session import Session
from parc_ferme.telemetry import lasting, reckoned_positions

START = pd.Timestamp("2026-06-07 13:00", tz="UTC")
AWKWARD_S = 129.682  # Melbourne has this lap. pd.Timedelta(seconds=129.682) is a nanosecond short


def feed(seconds, **columns):
    """One car's samples, dated as the feed dates them."""
    dates = START + pd.to_timedelta(np.round(1e6 * np.asarray(seconds)), unit="us")
    return pd.DataFrame({"date": dates.astype("datetime64[us, UTC]"), "driver_number": 1, **columns})


@pytest.fixture
def ingested(tmp_path, monkeypatch):
    """Writes a session's folder: its circuit, its name and any tables."""
    monkeypatch.setattr(paths, "DATA", tmp_path)

    def write(key, circuit, name="Race", **tables):
        folder = tmp_path / "sessions" / str(key)
        folder.mkdir(parents=True)
        (folder / "meta.json").write_text(json.dumps({"circuit_key": circuit, "year": 2026, "session_name": name}))
        for table, rows in tables.items():
            rows.to_parquet(folder / f"{table}.parquet", index=False)
        return Session(key)

    return write


def test_a_duration_in_the_feeds_own_resolution_finds_its_place():
    dates = feed(np.arange(0, 200, 0.25)).date
    with pytest.raises(ValueError, match="losslessly"):
        dates.searchsorted(START + pd.Timedelta(seconds=AWKWARD_S))
    assert dates.searchsorted(START + lasting(AWKWARD_S)) == 519
    laps = np.arange(60_000, 140_000) / 1000
    assert all(lasting(x).value == round(1e9 * x) for x in laps[::7])


def test_rebuilt_positions_join_the_feeds_samples():
    a = np.linspace(0, 2 * np.pi, 800, endpoint=False)
    line = T.build("ring", 500 * np.cos(a), 500 * np.sin(a))
    line = replace(line, z=np.zeros(len(line.s)))
    t = np.arange(0, 100, 0.25)
    cars = feed(t, speed=200, throttle=100, brake=0, n_gear=7, rpm=11000)
    laps = pd.DataFrame({"driver_number": [1], "date_start": [cars.date.iloc[8]], "lap_duration": [60.123]})
    rebuilt = reckoned_positions(cars, laps, line)
    joined = pd.merge_asof(rebuilt, cars[["date", "speed"]], on="date", direction="nearest")
    assert len(joined) > 200 and (joined.speed == 200).all()


def test_a_failed_repair_never_passes_for_the_feeds_own_table(ingested):
    """Monaco's race lost its positions, and they're rebuilt from second practice (11293). Here that has no stints."""
    raw = feed([0.0, 1.0], x=[1, 2], y=[1, 2], z=[0, 0])
    race = ingested(11299, 22, location=raw)
    ingested(11293, 22, "Practice 2", location=raw, laps=raw, pit=raw)
    with pytest.raises(FileNotFoundError, match="stints"):
        race.location  # noqa: B018
    assert len(race.table("location")) == 2 and len(ingested(1, 15, location=raw).location) == 2


def test_an_error_inside_a_repair_is_not_a_missing_table(ingested, monkeypatch):
    race = ingested(11234, 10, pit=feed([1.0], lap_number=3), laps=feed([0.0], lap_number=1))

    def broken(*_):
        raise AttributeError("a mistake in the repair")

    monkeypatch.setattr("parc_ferme.session.stops", broken)
    with pytest.raises(AttributeError):
        race.pit  # noqa: B018
