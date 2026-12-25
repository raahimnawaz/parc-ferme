"""An ingested session: its stored tables, and the two it repairs. The feed's dates are in whole microseconds."""

import json

import numpy as np
import pandas as pd
import pytest

from parc_ferme import paths
from parc_ferme.session import Session

START = pd.Timestamp("2026-06-07 13:00", tz="UTC")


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
