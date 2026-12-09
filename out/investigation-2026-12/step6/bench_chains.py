"""Item 6 (scratch): S3's pattern chain over its 8 draws on this branch (field car, misfit per corner, its lap on its
own line), next to the global chain; car0's per-corner misfit on the minimum-curvature line; and each line's tightest
curvature near each fitted corner's apex (car0's lines)."""
import pickle
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

here = Path(__file__).parent
CTX = pickle.loads((here / "context.pkl").read_bytes())
W = {}


def init():
    from parc_ferme import warmup
    from parc_ferme.models import pace
    from parc_ferme.session import Session
    s = Session(11307)
    laps = warmup.laps(s)
    laps["gap_ahead"] = pace.gap_ahead(laps, s.intervals)
    W.update(s=s, laps=laps)


def chain(job):
    from parc_ferme.models import grip
    from parc_ferme.sim.lapsim import simulate
    method, seed = job
    t0 = time.time()
    res = grip.analyse(W["s"], W["laps"], seed=seed, method=method)
    f, m = res.field, res.model
    lap = simulate(m.line, f.car, m.zones)
    return (method, seed, f.car.mu, f.car.cla_corner, f.se, f.rms_kph,
            f.corners.set_index("corner").diff_kph.round(2).to_dict(), lap.lap_time, m.line.length, time.time() - t0)


def peaks():
    from parc_ferme.core import track as T
    ref, width, apex, v_ref = CTX["ref"], CTX["width"], CTX["apex"], CTX["v_ref"]
    lines = {"min-curvature": T.min_curvature_offsets(ref, width, 0.3)}
    pat = np.load(here / "pattern_car0.npz")
    for i, sd in enumerate([None, 1, 2, 3, 4, 5, 6, 7]):
        lines[f"pattern {sd}"] = pat["offsets"][i]
    g = np.load(here / "global_car0.npz")
    lines["grid"], lines["global"] = g["grid"], g["final"]
    out = {}
    for name, a in lines.items():
        line = T.line_from_offsets(ref, a, name)
        s_l, _ = T.Registration.identity().project(ref, line.x, line.y)
        row = {}
        for n in v_ref.index:
            c = (CTX["corner_s_ref"][n] + apex[n]) % ref.length
            d = np.angle(np.exp(2j * np.pi * (s_l - c) / ref.length)) * ref.length / (2 * np.pi)
            near = np.abs(d) <= 50.0
            row[n] = float(np.abs(line.kappa[near]).max())
        out[name] = row
    return out


if __name__ == "__main__":
    from parc_ferme.models.grip import corner_fit
    from parc_ferme.sim.model import circuit_model
    init()
    shape = circuit_model(W["s"], None, W["laps"])
    apex, v_ref = CTX["apex"], CTX["v_ref"]
    win = {n: ((shape.line.lap_distance(shape.corner_s[n]) + apex[n]) / shape.line.length) % 1.0 for n in v_ref.index}
    f0 = corner_fit(shape.line, shape.zones, CTX["car0"], win, v_ref)
    print(f"car0 on the minimum-curvature line: misfit {f0.rms_kph:.2f} km/h | "
          + " ".join(f"T{k}{v:+.1f}" for k, v in f0.corners.set_index("corner").diff_kph.items()), flush=True)
    print("real corner minima, km/h: " + " ".join(f"T{k} {3.6 * v:.1f}" for k, v in v_ref.items()), flush=True)
    pk = peaks()
    for name, row in pk.items():
        print(f"{name:>14}: " + " ".join(f"T{k} {v:.4f}" for k, v in row.items()), flush=True)
    with Pool(4, initializer=init) as pool:
        rows = pool.map(chain, [("pattern", sd) for sd in (None, 1, 2, 3, 4, 5, 6, 7)], chunksize=1)
    for method, seed, mu, cla, se, rms, diffs, lap, length, took in rows:
        print(f"{method} {str(seed):>4}: mu {mu:.3f} (+-{100 * se[0]:.0f}%) ClA {cla:.3f} (+-{100 * se[1]:.0f}%) misfit "
              f"{rms:5.2f} | " + " ".join(f"T{k}{v:+.1f}" for k, v in diffs.items())
              + f" | lap {lap:.3f} s, {length:.1f} m, {took:.0f} s", flush=True)
    (here / "bench_chains.pkl").write_bytes(pickle.dumps({"car0_mc": f0.corners, "peaks": pk, "rows": rows}))
