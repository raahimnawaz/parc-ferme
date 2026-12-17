"""The current line search for car0 over the 8 draws (seeds None, 1-7): lap time, length, offsets (scratch).
usage: pattern_car0.py context.pkl"""
import pickle
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from parc_ferme.sim.lapsim import simulate
from parc_ferme.sim.model import _on_line
from parc_ferme.sim.raceline import min_time_line

CTX = pickle.loads(Path(sys.argv[1]).read_bytes())


def one(seed):
    ref, zones_ref, car, width = CTX["ref"], CTX["zones_ref"], CTX["car0"], CTX["width"]
    t0 = time.time()
    r = min_time_line(ref, car, zones_ref, width, corners=list(CTX["fractions"].values()), seed=seed)
    lap = simulate(r.line, car, _on_line(r.line, ref, zones_ref))
    return seed, r.offsets, lap.lap_time, r.lap_time_s, r.line.length, r.evaluations, time.time() - t0


if __name__ == "__main__":
    with Pool(4) as pool:
        rows = pool.map(one, [None, 1, 2, 3, 4, 5, 6, 7])
    for seed, _, lap, obj, length, ev, took in rows:
        print(f"seed {seed}: lap {lap:.4f} s, search objective {obj:.4f} s, {length:.1f} m, {ev} evals, {took:.0f} s")
    laps = np.array([r[2] for r in rows])
    print(f"lap {laps.min():.4f}-{laps.max():.4f} s, mean {laps.mean():.4f}")
    np.savez(Path(sys.argv[1]).with_name("pattern_car0.npz"), offsets=np.array([r[1] for r in rows]), laps=laps,
             objective=np.array([r[3] for r in rows]), length=np.array([r[4] for r in rows]))
