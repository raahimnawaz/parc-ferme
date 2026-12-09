"""Where each draw's line, and its fitted path, turn tightest near Turns 3, 7 and 9, and where Turn 9's zone opens
(scratch)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from parc_ferme.sim.barcelona import load_setup

for folder in map(Path, sys.argv[1:]):
    cal, line, zones = load_setup(folder / "setup.npz")
    corners = pd.read_csv(folder / "corner_geometry.csv").set_index("corner").line_m
    d = line.lap_distance(line.s)
    k = np.abs(line.kappa)
    out = []
    for c in (3, 7, 9):
        apex = float(corners[c])
        w = (d >= apex - 100) & (d <= apex + 60)
        i = np.flatnonzero(w)[np.argmax(k[w])]
        out.append(f"T{c} line peak {d[i] - apex:+6.1f} m (R {1 / k[i]:5.0f} m)")
    print(folder.name, "  ".join(out))
