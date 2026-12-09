"""Step 4: where the revised path's heavy-braking-section error sits, by section and corner, over the 8 draws."""
import sys
import numpy as np
import pandas as pd

S = "/private/tmp/claude-501/s/134738899477/scratchpad/out/after"
DRAWS = ["backtest"] + [f"backtest_{k}" for k in range(1, 8)]
HEAVY = ["T1–T3", "T4", "T5–T6", "T7–T8", "T10–T12"]
split = sys.argv[1] if len(sys.argv) > 1 else "driver"
rows, crow = [], []
for d in DRAWS:
    sp = pd.read_csv(f"{S}/{d}/section_predictions.csv")
    sp = sp[sp.split.eq(split)].dropna(subset=["observed_s"])
    for model in ("fixed", "race"):
        e = (sp[model] - sp.observed_s).groupby(sp.section, sort=False).mean()
        rows.append(e.rename(f"{d}/{model}"))
    cp = pd.read_csv(f"{S}/{d}/corner_predictions.csv")
    cp = cp[cp.split.eq(split)]
    for model in ("fixed", "race"):
        for phase, obs in (("entry", "entry_to_apex_s"), ("exit", "apex_to_exit_s")):
            ok = cp.dropna(subset=[obs, f"{model}_{phase}"])
            e = (ok[f"{model}_{phase}"] - ok[obs]).groupby(ok.corner).agg(["mean", "size"])
            for c, r in e.iterrows():
                crow.append(dict(draw=d, model=model, phase=phase, corner=c, error=r["mean"], n=r["size"]))
sec = pd.concat(rows, axis=1)
for model in ("fixed", "race"):
    cols = [c for c in sec.columns if c.endswith("/" + model)]
    m = sec[cols]
    heavy = m.loc[HEAVY].sum()
    print(f"== {split} / {model}: heavy-braking sum {heavy.mean():+.3f} ({heavy.min():+.3f} to {heavy.max():+.3f})")
    for s_ in m.index:
        print(f"   {s_:22s} {m.loc[s_].mean():+.3f} ({m.loc[s_].min():+.3f} to {m.loc[s_].max():+.3f})")
c = pd.DataFrame(crow)
t = c.groupby(["model", "corner", "phase"]).agg(error=("error", "mean"), lo=("error", "min"), hi=("error", "max"), n=("n", "mean")).reset_index()
for model in ("fixed", "race"):
    print(f"== {split} / {model}: per corner, entry (corner start to apex) and exit (apex to corner end)")
    x = t[t.model.eq(model)].pivot(index="corner", columns="phase", values=["error", "lo", "hi", "n"])
    for corner in sorted(x.index, key=lambda v: int(v)):
        r = x.loc[corner]
        print(f"   T{int(corner):<3d} entry {r[('error','entry')]:+.3f} ({r[('lo','entry')]:+.3f} to {r[('hi','entry')]:+.3f})  exit {r[('error','exit')]:+.3f} ({r[('lo','exit')]:+.3f} to {r[('hi','exit')]:+.3f})  laps {r[('n','entry')]:.0f}")
