"""Item 6 at Barcelona with the car held fixed (scratch): for car0 (the fit on the minimum-curvature line) and the
global chain's field car, the lap and the nine-corner misfit on the pattern search's 8 draws and the global line,
each built by circuit_model as S3 builds it and scored by corner_fit with S3's windows."""
import pickle
import sys
import time
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path

import numpy as np

here = Path(__file__).parent
CTX = pickle.loads((here / "context.pkl").read_bytes())
G = np.load(here / "analyse_global.npz")
CARS = {"car0": CTX["car0"], "global field car": replace(CTX["car0"], mu=float(G["mu"]), cla_corner=float(G["cla"]))}
W = {}


def init():
    from parc_ferme import warmup
    from parc_ferme.models import pace
    from parc_ferme.session import Session
    s = Session(11307)
    laps = warmup.laps(s)
    laps["gap_ahead"] = pace.gap_ahead(laps, s.intervals)
    W.update(s=s, laps=laps)


def one(job):
    from parc_ferme.models.grip import corner_fit
    from parc_ferme.sim.lapsim import simulate
    from parc_ferme.sim.model import circuit_model
    name, method, seed = job
    car, apex, v_ref = CARS[name], CTX["apex"], CTX["v_ref"]
    t0 = time.time()
    m = circuit_model(W["s"], car, W["laps"], guard={n: apex[n] for n in v_ref.index}, seed=seed, method=method)
    took = time.time() - t0
    windows = {n: ((m.line.lap_distance(m.corner_s[n]) + apex[n]) / m.line.length) % 1.0 for n in v_ref.index}
    fit = corner_fit(m.line, m.zones, car, windows, v_ref)
    lap = simulate(m.line, car, m.zones)
    return (name, method, seed, lap.lap_time, lap.deploy_below_kph, m.line.length, fit.rms_kph,
            fit.corners.set_index("corner").diff_kph.round(2).to_dict(), took)


if __name__ == "__main__":
    jobs = [(c, "global", None) for c in CARS] + [(c, "pattern", sd) for c in CARS for sd in (None, 1, 2, 3, 4, 5, 6, 7)]
    with Pool(4, initializer=init) as pool:
        rows = pool.map(one, jobs, chunksize=1)
    for name, method, seed, lap, vs, length, rms, diffs, took in rows:
        print(f"{name:>16} {method:>7} {str(seed):>4}: lap {lap:.4f} s (v* {vs:.1f} km/h), {length:.1f} m, misfit "
              f"{rms:5.2f} km/h | " + " ".join(f"T{k}{v:+.1f}" for k, v in diffs.items()) + f" | {took:.0f} s",
              flush=True)
    (here / "bench_same_car.pkl").write_bytes(pickle.dumps(rows))
    for name in CARS:
        pat = [r for r in rows if r[0] == name and r[1] == "pattern"]
        glo = [r for r in rows if r[0] == name and r[1] == "global"][0]
        laps, rms = np.array([r[3] for r in pat]), np.array([r[6] for r in pat])
        print(f"{name}: pattern lap {laps.min():.3f}-{laps.max():.3f} (mean {laps.mean():.3f}), global {glo[3]:.3f} s "
              f"({laps.min() - glo[3]:.2f}-{laps.max() - glo[3]:.2f} s faster); misfit pattern {rms.min():.2f}-"
              f"{rms.max():.2f} (mean {rms.mean():.2f}), global {glo[6]:.2f} km/h")
