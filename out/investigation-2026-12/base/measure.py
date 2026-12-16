"""Before/after measurements for the S1 arc-length fix. Run with PYTHONPATH pointing at the code version.

    measure.py page SEED OUT.pkl      grip.analyse on the page laps (seed None = "none"), plus the nominal car run
    measure.py s1 OUT.pkl             S1 reference lengths and minimum-curvature lines, page and training laps
    measure.py backtest SEED OUTDIR   the Barcelona backtest, with the line search drawn by SEED
"""

import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from parc_ferme import warmup
from parc_ferme.core import track as T
from parc_ferme.core.car import Car
from parc_ferme.models import grip, pace
from parc_ferme.session import Session

FIT_CALLS = []


def record_fits():
    orig = grip.fit_car

    def wrapped(line, zones, car, corner_fraction, v_target, **kw):
        r = orig(line, zones, car, corner_fraction, v_target, **kw)
        FIT_CALLS.append({"line": line.name, "line_m": line.length, "mu": r.car.mu, "cla": r.car.cla_corner,
                          "rms_kph": r.rms_kph, "corners": r.corners.copy()})
        return r

    grip.fit_car = wrapped


def geometry(tr: T.Track) -> dict:
    seg = np.hypot(np.diff(np.r_[tr.x, tr.x[0]]), np.diff(np.r_[tr.y, tr.y[0]]))
    return {"name": tr.name, "n": len(tr.s), "ds": tr.ds, "s_length": tr.length, "geom_length": float(seg.sum()),
            "seg_min": float(seg.min()), "seg_max": float(seg.max()), "seg_sd": float(seg.std())}


def corner_radii(line: T.Track, corner_s: dict, half_m: float = 50.0) -> dict:
    out = {}
    for n, sc in corner_s.items():
        d = np.abs(((line.s - sc + line.length / 2) % line.length) - line.length / 2)
        k = np.abs(line.kappa[d <= half_m]).max()
        out[int(n)] = float(1 / k)
    return out


def seeded(seed):
    """Make every circuit_model call draw its line search with `seed`."""
    import parc_ferme.sim.model as M

    orig = M.circuit_model

    def cm(s, car, laps=None, guard=None, seed_=None, **kw):
        return orig(s, car, laps, guard=guard, seed=seed)

    M.circuit_model = cm
    import parc_ferme.sim.barcelona_backtest as B
    B.circuit_model = cm
    import parc_ferme.sim.stint as ST
    ST.circuit_model = cm
    origa = grip.analyse

    def an(s, laps, clean_gap_s=1.5, seed_=None):
        return origa(s, laps, clean_gap_s=clean_gap_s, seed=seed)

    B.grip.analyse = an


def page(seed, out):
    s = Session(11307)
    t = warmup.laps(s)
    t["gap_ahead"] = pace.gap_ahead(t, s.intervals)
    record_fits()
    t0 = time.time()
    g = grip.analyse(s, t, seed=seed)
    took = time.time() - t0
    m = g.model
    res = {"seed": seed, "took_s": took, "rho": g.rho, "mu": g.field.car.mu, "cla": g.field.car.cla_corner,
           "se": g.field.se, "rms_kph": g.field.rms_kph, "corners": g.field.corners, "relative": g.relative,
           "relative_attrs": dict(g.relative.attrs), "clean": g.clean_air,
           "clean_attrs": None if g.clean_air is None else dict(g.clean_air.attrs), "w": g.w,
           "sections": g.sections, "stats": dict(m.stats), "ref": geometry(m.reference), "line": geometry(m.line),
           "min_curvature": geometry(m.min_curvature), "corner_kph": g.corner_kph, "flat_out": g.flat_out,
           "fits": FIT_CALLS, "line_radii": corner_radii(m.line, m.corner_s),
           "corner_fraction": m.corner_fraction}
    # The nominal car on its own minimum-time line, as `parc-ferme sim` runs it, with this seed's search.
    seeded(seed)
    import parc_ferme.sim.model as M
    from parc_ferme.sim.lapsim import simulate

    from parc_ferme.core.car import rules
    from parc_ferme.sim.lapsim import zone_mask

    t0 = time.time()
    model, r = M.run(s, "HAM", Car(fuel_kg=20.0))
    res["nominal_took_s"] = time.time() - t0
    c = s.circuit.corners
    s_ref, _ = T.Registration.identity().project(model.reference, c.x_m.to_numpy(), c.y_m.to_numpy())
    zones_ref = zone_mask(model.reference, dict(zip(c.number.astype(int), s_ref, strict=True)),
                          rules()["active_aero"]["zones"][str(s.meta["circuit_key"])])
    mc_lap = simulate(model.min_curvature, Car(fuel_kg=20.0),
                      M._on_line(model.min_curvature, model.reference, zones_ref))
    s_mc, _ = T.Registration.identity().project(model.min_curvature, c.x_m.to_numpy(), c.y_m.to_numpy())
    res["mc_corner_s"] = dict(zip(c.number.astype(int), s_mc, strict=True))
    res["mc_lap_s"] = mc_lap.lap_time
    res["nominal"] = {"summary": r.summary, "stats": dict(model.stats), "corners": r.corners,
                      "line": geometry(model.line), "min_curvature": geometry(model.min_curvature),
                      "trace": r.lap.trace[["distance", "t", "v_kph"]].copy(),
                      "mc_trace": mc_lap.trace[["distance", "t", "v_kph"]].copy(),
                      "corner_fraction": model.corner_fraction, "corner_s": model.corner_s,
                      "line_len": model.line.length, "mc_len": model.min_curvature.length,
                      "ref_len": model.reference.length, "start_s_line": model.line.start_s,
                      "line_obj": model.line, "mc_obj": model.min_curvature, "ref_obj": model.reference}
    Path(out).write_bytes(pickle.dumps(res))


def s1(out):
    from parc_ferme.sim.barcelona_backtest import split_laps
    from parc_ferme.sim.model import circuit_model

    s = Session(11307)
    t = warmup.laps(s)
    res = {}
    for name, laps in (("page", t), ("train", split_laps(s).query("split == 'train'"))):
        m = circuit_model(s, None, laps)
        res[name] = {"ref": geometry(m.reference), "min_curvature": geometry(m.min_curvature),
                     "stats": dict(m.stats), "radii": corner_radii(m.min_curvature, m.corner_s),
                     "corner_s": m.corner_s, "corner_fraction": m.corner_fraction, "ref_obj": m.reference,
                     "mc_obj": m.min_curvature, "laps": int(len(laps))}
    Path(out).write_bytes(pickle.dumps(res))


def backtest(seed, out):
    from parc_ferme.sim import barcelona_backtest as B

    record_fits()
    if seed is not None:
        seeded(seed)
    out = Path(out)
    t0 = time.time()
    results = B.run(Session(11307), out)
    results.to_csv(out / "scores_copy.csv", index=False)
    (out / "fits.pkl").write_bytes(pickle.dumps({"fits": FIT_CALLS, "took_s": time.time() - t0}))


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "page":
        page(None if sys.argv[2] == "none" else int(sys.argv[2]), sys.argv[3])
    elif mode == "s1":
        s1(sys.argv[2])
    elif mode == "backtest":
        backtest(None if sys.argv[2] == "none" else int(sys.argv[2]), sys.argv[3])
