"""Surveyed roads: where the tarmac is, how wide, how it slopes and how high, placed under the timing feed's line.
How each was measured: docs/barcelona-road.md and docs/circuits.md. Nothing here is fitted to lap data."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from ..paths import road_path
from .track import Track, _window, periodic_smooth

MAX_GAP_M = 20.0  # a track point farther than this from the surveyed centreline is on another layout
PARTS = ("road", "dips", "banking")
MEASURED = {"road": "width_m", "dips": "height_m", "banking": "right_up"}


def survey(circuit_key) -> pd.DataFrame:
    """The surveyed road, one row per station along its centreline in timing-feed metres: x_m, y_m, the width between
    the white lines, the cross-slope (positive rising to the right) and the height, the last two only where they were
    measured. Barcelona's comes with the package; the others are read from the data folder."""
    for path in (Path(__file__).with_name(f"road_{circuit_key}.csv"), road_path(circuit_key)):
        if path.exists():
            return pd.read_csv(path)
    raise ValueError(f"no road survey for circuit {circuit_key}")


def on_surveyed_road(track: Track, circuit_key, parts=PARTS) -> Track:
    """`track`, in timing-feed metres, on the surveyed road. "road" puts the white lines where they are instead of half
    a width either side of `track`, which is a driven line and not the centre; "dips" makes laps feel crests and
    dips, at the surveyed heights; "banking" adds the cross-slope."""
    if not set(parts) <= set(PARTS):
        raise ValueError(f"a surveyed road has {PARTS}, not {tuple(parts)}")
    table = survey(circuit_key)
    if missing := [p for p in parts if MEASURED[p] not in table]:
        raise ValueError(f"no {' or '.join(missing)} in the survey of circuit {circuit_key}")
    centre = table[["x_m", "y_m"]].to_numpy()
    gap, i = cKDTree(centre).query(np.c_[track.x, track.y], k=2)
    if gap[:, 0].max() > MAX_GAP_M:
        raise ValueError(f"the track runs {gap[:, 0].max():.0f} m from the surveyed centreline")
    near = 1 / np.maximum(gap, 1e-6)
    near /= near.sum(axis=1, keepdims=True)

    def at(column):
        return np.sum(near * table[column].to_numpy()[i], axis=1)

    changes = {}
    if "road" in parts:
        nx, ny = track.normals()
        along = np.roll(centre, -1, axis=0) - np.roll(centre, 1, axis=0)
        left = (np.c_[-along[:, 1], along[:, 0]] / np.hypot(*along.T)[:, None])[i[:, 0]]
        # Distance from the centreline itself, not from its nearest station, measured along the track's own normal.
        to_centre = np.sum((centre[i[:, 0]] - np.c_[track.x, track.y]) * left, axis=1)
        to_centre = periodic_smooth(to_centre / np.sum(left * np.c_[nx, ny], axis=1), _window(track.ds, 12.0))
        changes |= {"width_left": at("width_m") / 2 + to_centre, "width_right": at("width_m") / 2 - to_centre}
    if "dips" in parts:
        z = periodic_smooth(at("height_m"), _window(track.ds, 12.0))
        changes |= {"z": z - z.mean(), "dips": True}
    if "banking" in parts:
        changes["bank"] = at("right_up")
    return replace(track, **changes)
