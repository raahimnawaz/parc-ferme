"""Independent held-out check using the s9-sessions checkout's session-aware solver and training-only splits.

Run with that checkout's src on PYTHONPATH. The bank is read only. The scorer never uses a held-out
exit speed to set drag, battery budget, split or power. The whole-lap solver supplies the power schedule.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from parc_ferme.bench.s9_backwards import NOMINAL_KW, STRETCHES, split_cost

from parc_ferme.bench.s9_sessions import session_windows
from parc_ferme.sim.barcelona import load_setup
from parc_ferme.sim.energy_attribution import exit_speeds


def balance(trace, cap, race, capacity=4.):
    """Check every battery increment, continuity, limits and the boundary condition."""
    a, b = (trace[c].to_numpy() for c in ("soc_start_mj", "soc_end_mj"))
    mj = (trace.dt_s*trace.electric_kw).to_numpy()/1000
    np.testing.assert_allclose(a-b, mj, atol=1e-6)
    np.testing.assert_allclose(a[1:], b[:-1], atol=1e-6)
    np.testing.assert_allclose(a[0], b[-1] if race else capacity, atol=1e-5)
    recovered = -np.minimum(mj, 0.).sum()
    if min(*a, *b) < -1e-5 or max(*a, *b) > capacity+1e-5 or recovered > cap+1e-5:
        raise ValueError("Infeasible battery trace")
    return dict(harvest_mj=recovered, spent_mj=np.maximum(mj, 0.).sum(), net_mj=b[-1]-a[0])


def solve(args):
    path, session, engine, drag, split, team = args
    result = split_cost((path, session, engine, drag, split[None]))[0]
    if result["held"] is None:
        raise RuntimeError(f"No matched solution for {team}, {engine} kW, {session.qualifying=}")
    return args, result


def study(path, bank, out, workers):
    setup = load_setup(path)
    out.mkdir(parents=True, exist_ok=True)
    race, quali, sessions = session_windows(setup, bank, True)
    tables = {"race": race, "qualifying": quali}
    if not all(np.allclose(t.track_m, setup[1].length, rtol=0., atol=.01) for t in tables.values()):
        raise ValueError("Session and setup use different reference lines")
    drag = pd.read_csv(bank/"backwards_drag.csv", index_col=0)
    info = pd.read_csv(bank/"backwards_split.csv").query("who == 'field'")
    train = set(race.team[race.split == "train"])
    if set(drag.index) != train | {"field"}:
        raise ValueError("Anchors must come from race training teams only")
    jobs = []
    for (name, engine), group in info.groupby(["session", "engine_kw"]):
        split = group.set_index("stretch").loc[list(STRETCHES), "used_kw"].to_numpy()
        for team in sorted(train | {"field"}):
            jobs.append((path, sessions[name], engine, float(drag.loc[team, str(engine)]), split, team))
    checks, frames = [], []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for args, result in pool.map(solve, jobs):
            _, session, engine, area, _, team = args
            name = "qualifying" if session.qualifying else "race"
            rows = tables[name]
            rows = rows[rows.team.isin(train) if team == "field" else rows.team.eq(team)]
            if rows.empty:
                continue
            group = np.where(rows.unseen, "qualifying unseen", "qualifying train") if session.qualifying else rows.split
            meta = dict(session=name, engine=engine, anchor=team, drag=area)
            frame = rows[["team", "driver", "lap", "zone", "entry_m", "exit_kph"]].assign(**meta, sample=group)
            for method in ("optimum", "held"):
                trace = result[method]
                check = balance(trace, result["recharge_mj"], not session.qualifying)
                checks.append(dict(**meta, **check, method=method, cap_mj=result["recharge_mj"],
                                   matched=result["matched"], lap_s=trace.dt_s.sum()))
                pred = exit_speeds(rows, trace, setup, area, ice_offset_kw=engine-NOMINAL_KW, session=session)
                frame[method] = pred-rows.exit_kph
            frames.append(frame)
            print(name, engine, team, len(rows), flush=True)
    paired = pd.concat(frames, ignore_index=True)
    paired["car"] = np.where(paired.anchor == "field", "field", "team")
    summary = paired.assign(optimum=paired.optimum.abs(), held=paired.held.abs())
    for group, cols in (("scores", []), ("zones", ["zone"])):
        scores = summary.groupby(["car", "engine", "sample", *cols]).agg(
            n=("held", "size"), free_mae=("optimum", "mean"), split_mae=("held", "mean"))
        scores.assign(change=scores.split_mae-scores.free_mae).to_csv(out/(group+".csv"))
    paired.to_csv(out/"paired.csv", index=False)
    pd.DataFrame(checks).to_csv(out/"energy.csv", index=False)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("setup", "bank", "out"):
        p.add_argument(key, type=Path)
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    study(args.setup, args.bank, args.out, args.workers)
