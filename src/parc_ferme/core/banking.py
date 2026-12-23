"""Measured banking, placed on a track. The profiles and how they were measured: docs/barcelona-banking.md."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from .track import Track

MAX_GAP_M = 20.0  # a track point farther than this from the surveyed centreline is on another layout


def survey(circuit_key) -> pd.DataFrame:
    """The surveyed centreline in timing-feed metres (x_m, y_m) with its cross-slope, positive rising to the right."""
    path = Path(__file__).with_name(f"banking_{circuit_key}.csv")
    if not path.exists():
        raise ValueError(f"no banking survey for circuit {circuit_key}")
    return pd.read_csv(path)


def with_banking(track: Track, circuit_key) -> Track:
    """`track`, in timing-feed metres, with the cross-slope of the nearest surveyed points."""
    table = survey(circuit_key)
    gap, i = cKDTree(table[["x_m", "y_m"]]).query(np.c_[track.x, track.y], k=2)
    if gap[:, 0].max() > MAX_GAP_M:
        raise ValueError(f"the track runs {gap[:, 0].max():.0f} m from the surveyed centreline")
    near = 1 / np.maximum(gap, 1e-6)
    return replace(track, bank=np.sum(near * table.right_up.to_numpy()[i], axis=1) / near.sum(axis=1))
