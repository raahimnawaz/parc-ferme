"""Step 9: why the replay runs slow on Hülkenberg. Reads backtest folders only; fits nothing.

    PYTHONPATH=src python out/investigation-2026-12/step9/hulkenberg.py BACKTEST [BACKTEST ...]

The first folder gets the full breakdown; every folder gets the two draw-level tests (traffic within stints, and the
main straight by the gap out of Turn 14).
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from parc_ferme.sim.barcelona_pace import PaceModel

pd.set_option("display.width", 200)
STRAIGHTS = ("Start to T1 braking", "Approach to T4", "Back straight", "Run to finish")


def load(folder):
    folder = Path(folder)
    laps = pd.read_csv(folder / "lap_predictions.csv")
    sections = pd.read_csv(folder / "section_predictions.csv")
    runs = pd.read_csv(folder / "condition_laps.csv").pivot_table(
        index=["driver", "lap_number"], columns="factor", values="prediction_s")
    terms = runs.drop(columns="baseline").sub(runs["baseline"], axis=0)
    gaps = pd.read_csv(folder / "race_conditions.csv")
    laps = laps.merge(terms["traffic"].rename("traffic_s").reset_index(), on=["driver", "lap_number"])
    return folder, laps, sections, terms, gaps


def who(driver):
    return np.select([driver.eq("HUL"), driver.eq("BOR")], ["HUL", "BOR"], "everyone else")


def breakdown(folder, laps, sections, terms, gaps):
    for clock in ("fixed", "race", "pace"):
        laps[f"err_{clock}"] = laps[clock] - laps.lap_time
    unseen = laps[laps.split.eq("driver")]
    print(f"## {folder.name}\n\nMean signed error per lap on unseen drivers [s], prediction minus measured:\n")
    print(unseen.groupby("driver")[["err_fixed", "err_race", "err_pace"]].mean().round(3).to_string())
    print("\nRace-condition terms per lap, each alone minus the revised path [s], all held-out laps:\n")
    t = terms.reset_index().assign(who=lambda d: who(d.driver))
    print(t.groupby("who")[[c for c in terms.columns if c in ("traffic", "rear_recovery", "fuel_burn", "limit_deploy",
                                                              "weather", "all")]].mean().round(3).to_string())
    s = sections.assign(err=sections.fixed - sections.observed_s, who=lambda d: who(d.driver))
    order = list(dict.fromkeys(s.section))
    table = s.pivot_table(index="section", columns="who", values="err", aggfunc="mean").reindex(order)
    print("\nRevised path's section error [s] (BOR: his held-out stint; everyone else: all other held-out laps):\n")
    print(table.round(3).to_string())
    corners = ~table.index.isin(STRAIGHTS)
    excess = table.sub(table["everyone else"], axis=0)
    print("\nExcess over everyone else [s]:", {k: dict(corners=round(float(excess.loc[corners, k].sum()), 3),
                                                     straights=round(float(excess.loc[~corners, k].sum()), 3))
                                             for k in ("HUL", "BOR")})
    pace = PaceModel.load(folder / "stint_pace.json")
    design, _ = pace.design(unseen)
    names = ["intercept", "age"] + ["opening"] * 2 * ("opening" in pace.features)
    names += ["compound"] * 2 * len(pace.max_age) * ("compound" in pace.features)
    names += ["driver"] * (1 + ("driver_slope" in pace.features)) * len(pace.drivers) * ("driver" in pace.features)
    names += ["race progress"] * ("race_progress" in pace.features)
    parts = pd.DataFrame(design * np.asarray(pace.coefficients), columns=names).T.groupby(level=0).sum().T
    parts = parts.groupby(unseen.driver.to_numpy()).mean()
    print("\nStint-pace term on unseen drivers, by feature [s]:\n")
    print(parts.assign(total=parts.sum(axis=1)).round(3).to_string())
    print("\nLast lap scored:", unseen.groupby("driver").lap_number.max().to_dict())
    columns = [c for c in gaps.columns if c.startswith("gap_t")]
    g = gaps.merge(laps[["driver_number", "lap_number", "driver", "split"]], on=["driver_number", "lap_number"])
    print("Median corner gap to the car ahead, unseen drivers [s]:",
          g[g.split.eq("driver")].groupby("driver")[columns].median().median(axis=1).round(2).to_dict())


def traffic_within_stints(laps):
    """Within each stint, regress the revised path's error on the traffic term and tyre age."""
    err = laps.fixed - laps.lap_time
    group = laps.groupby(["driver", "stint_number"])
    x = np.c_[laps.traffic_s - group.traffic_s.transform("mean"), laps.tyre_age - group.tyre_age.transform("mean")]
    y = (err - err.groupby([laps.driver, laps.stint_number]).transform("mean")).to_numpy()
    out = {}
    for name, keep in (("all held-out", laps.split.notna()), ("unseen minus HUL", laps.split.eq("driver")
                                                               & ~laps.driver.eq("HUL")), ("HUL", laps.driver.eq("HUL"))):
        m = keep.to_numpy()
        b, *_ = np.linalg.lstsq(x[m], y[m], rcond=None)
        r = y[m] - x[m] @ b
        dof = m.sum() - 2 - laps[m].groupby(["driver", "stint_number"]).ngroups
        out[name] = (b[0], np.sqrt(np.linalg.inv(x[m].T @ x[m])[0, 0] * (r @ r) / dof), int(m.sum()))
    return out


def straight_by_gap(sections, gaps, section="Start to T1 braking", gap="gap_t14"):
    """The revised path's error on a straight against the gap out of the corner before it, within each driver."""
    g = sections[sections.section.eq(section)].merge(gaps[["driver_number", "lap_number", gap]],
                                                     on=["driver_number", "lap_number"])
    err = g.fixed - g.observed_s
    centred = err - err.groupby(g.driver).transform("mean")
    bins = pd.cut(g[gap], [0, .5, 1., 1.5, 2.5, 99], labels=["<0.5", "0.5-1", "1-1.5", "1.5-2.5", ">2.5"])
    return centred.groupby(bins, observed=True).agg(["size", "mean", "sem"])


def main(folders):
    data = [load(f) for f in folders]
    breakdown(*data[0])
    rows, straights = [], []
    for folder, laps, sections, _, gaps in data:
        rows += [dict(draw=folder.name, set=k, coefficient=b, se=se, laps=n)
                 for k, (b, se, n) in traffic_within_stints(laps).items()]
        for section, gap in (("Start to T1 braking", "gap_t14"), ("Back straight", "gap_t9")):
            straights.append(straight_by_gap(sections, gaps, section, gap)["mean"].rename(f"{folder.name}|{section}"))
    rows = pd.DataFrame(rows)
    print("\nRevised path's error per second of traffic term, within stints, tyre age held [s/s]:\n")
    print(rows[rows.draw.eq(data[0][0].name)].round(3).to_string(index=False))
    print("\nOver the draws, mean (min to max):",
          {k: f"{v.mean():+.3f} ({v.min():+.3f} to {v.max():+.3f})" for k, v in rows.groupby("set").coefficient})
    for section, gap in (("Start to T1 braking", "gap_t14"), ("Back straight", "gap_t9")):
        print(f"\n{section}: revised path's error by the gap at {gap[4:].upper()}, within each driver [s]:\n")
        print(straight_by_gap(data[0][2], data[0][4], section, gap).round(3).to_string())
        over = pd.concat([s for s in straights if s.name.endswith(section)], axis=1)
        print("\nOver the draws, mean by gap:", over.mean(axis=1).round(3).to_dict(),
              "range:", (over.max(axis=1) - over.min(axis=1)).max().round(3))


if __name__ == "__main__":
    main(sys.argv[1:])
