"""Final-stint bias of the revised path and of the rear-recovery-only replay on all 214 stint laps vs the 195 the
release scored, per draw."""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import pandas as pd
from parc_ferme.bench import braking_split
from parc_ferme.sim.barcelona import load_setup

def one(folder):
    folder = Path(folder)
    cal, line, zones = load_setup(folder / "setup.npz")
    cond = pd.read_csv(folder / "race_conditions.csv").set_index(braking_split.LAP)
    p = pd.read_csv(folder / "lap_predictions.csv")
    s = p[p.split.eq("stint")]
    out = []
    for r in s.itertuples():
        w = cond.loc[(r.driver_number, r.lap_number)]
        rev = braking_split.replay(cal, line, zones, r, w)
        rr = braking_split.replay(cal, line, zones, r, w, factors=frozenset({"rear_recovery"}))
        out.append(dict(pub=not pd.isna(r.published_physics), lap=r.lap_time, fixed=r.fixed, rev=rev.lap_time,
                        rr=rr.lap_time))
    t = pd.DataFrame(out)
    pub = t[t.pub]
    return dict(draw=folder.name, check=float((t.rev - t.fixed).abs().max()), n_all=len(t), n_pub=len(pub),
                rev_all=(t.rev - t.lap).mean(), rr_all=(t.rr - t.lap).mean(),
                rev_pub=(pub.rev - pub.lap).mean(), rr_pub=(pub.rr - pub.lap).mean())

if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        r = pd.DataFrame(list(pool.map(one, sys.argv[1:])))
    print(r.round(3).to_string())
    for c in ("rev_all", "rr_all", "rev_pub", "rr_pub"):
        print(c, f"{r[c].mean():+.3f} ({r[c].min():+.3f} to {r[c].max():+.3f})")
