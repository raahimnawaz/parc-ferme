"""Step 10: the drivers' deceleration in the braking runs the fit takes, by speed, as percentiles, beside the fitted
field cars' straight-line deceleration. The upper percentiles are the drivers' plateau; the median mixes in the
onset, the release and trail braking. One draw's clean training laps; the deceleration doesn't depend on the line.

    PYTHONPATH=src PARC_FERME_DATA=~/parc-ferme/data python out/investigation-2026-12/step10/deceleration.py \
        BACKTEST FITS_CSV
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import barcelona_shape as bs  # noqa: E402

from parc_ferme.session import Session  # noqa: E402
from parc_ferme.sim.barcelona import RACE  # noqa: E402

BINS = [100, 125, 150, 175, 200, 225, 250]


def quantiles(smp, rows):
    lap = smp.driver_number.to_numpy() * 1000 + smp.lap_number.to_numpy()
    v, t = smp.v.to_numpy(), smp.t.to_numpy()
    same = (lap[2:] == lap[:-2]) & (t[2:] - t[:-2] > 0)
    a = np.full(len(v), np.nan)
    a[1:-1] = np.where(same, -(v[2:] - v[:-2]) / np.where(same, t[2:] - t[:-2], 1.0), np.nan)
    g = pd.Series(a[rows] / 9.81).groupby(pd.cut(v[rows] * 3.6, BINS), observed=True)
    return g.agg(rows="size", p50=lambda x: x.quantile(.5), p90=lambda x: x.quantile(.9),
                 p95=lambda x: x.quantile(.95), p99=lambda x: x.quantile(.99))


folder = Path(sys.argv[1])
bs.deceleration = quantiles
obs, _, info, table = bs.observations(Session(RACE), folder)
fits = pd.read_csv(sys.argv[2])
kph = np.array([(lo + hi) / 2 for lo, hi in zip(BINS[:-1], BINS[1:], strict=True)])[-len(table):]
table.insert(0, "kph", kph)
for variant in ("braking", "braking+minima"):
    r = fits[fits.draw.eq(folder.name) & fits.variant.eq(variant) & np.isclose(fits.u, 0.90)].iloc[0]
    for u in (0.90, 1.0):
        table[f"{variant} u={u:g}"] = bs.car_decel(r.mu_field, r.cla_field, obs.rho, info["fuel_kg"], u, kph)
print(f"{folder.name}: deceleration [g] in the braking rows, percentiles, beside each fitted field car on a straight")
print(table.round(2).to_string())
