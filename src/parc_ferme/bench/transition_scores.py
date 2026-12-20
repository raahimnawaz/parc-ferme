"""Score complete paired laps and driver-block intervals for Barcelona's two pedal controllers."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import expit

from ..laps import LAP_KEY
from .corner_transitions import MODES, WINDOW, jobs, prepare
from .pedal_state import event_position, features
from .s9_profiles import supported

KEY = ["split", *LAP_KEY]
ARMS = ("map", "rule", *MODES)


def matched(data):
    """Require both windows, every arm and safe concatenation of battery-neutral replacements."""
    if "failure" not in data:
        data = data.assign(failure=np.nan)
    if (data.duplicated([*KEY, "turn", "mode"]).any() or set(data["mode"]) != set(ARMS)
            or set(data.turn) != {1, 7} or not data.groupby(KEY).size().eq(2*len(ARMS)).all()):
        raise ValueError("incomplete arm set")
    bad = data.groupby(KEY).failure.transform("count") > 0
    rows = data[~bad].copy()
    dynamic = rows[rows["mode"].isin(MODES)]
    if rows.empty or not np.isfinite(rows.lap_ms).all():
        raise ValueError("no paired clock")
    if (dynamic[["swing", "imbalance", "spent_kj", "budget_kj", "delta_ms"]].isna().any().any()
            or (dynamic.spent_kj > dynamic.budget_kj+.01).any()):
        raise ValueError("missing or excessive energy")
    # Both disjoint changes share the original start SOC and restore net energy at their joins.
    # Sum of ranges bounds their combined peak-to-peak excursion conservatively.
    bound = dynamic.groupby([*KEY, "mode"])[["swing", "imbalance"]].sum()
    if bound.swing.max() > 4. or bound.imbalance.max() > 1.e-5:
        raise ValueError("combined energy budget")
    for col in ("corner_ms", "speed_kph", "exit_kph", "entry_kph"):
        group = rows if col == "corner_ms" else rows[rows["mode"] != "rule"]
        if not group.groupby([*KEY, "turn"])[col].count().isin([0, len(ARMS)-(col != "corner_ms")]).all():
            raise ValueError("unequal coverage")
    return rows


def lap_panel(data):
    """Use one common QSS clock. Add signed window changes before taking absolute values."""
    index = [*KEY, "mode"]
    a, b = [data[data.turn == turn].set_index(index).sort_index() for turn in (1, 7)]
    if not a.index.equals(b.index):
        raise ValueError("mismatched windows")
    for mode in ("map", "rule"):
        np.testing.assert_allclose(a.xs(mode, level="mode").lap_ms, b.xs(mode, level="mode").lap_ms, atol=.001)
    both = a[["lap_ms"]].copy()
    both.lap_ms += b.delta_ms.fillna(0.)
    symmetric = b.lap_ms+a.delta_ms.fillna(0.)
    np.testing.assert_allclose(both.lap_ms, symmetric, atol=.001)
    return both.reset_index()


def comparison(frame, metrics, label):
    """Aggregate only common supported laps per metric and resample complete drivers."""
    rng = np.random.default_rng(7128)
    stats = []
    for split, panel in frame.groupby("split"):
        for metric in metrics:
            wide = panel.pivot(index=LAP_KEY, columns="mode", values=metric).dropna(axis=1, how="all").dropna()
            if wide.empty:
                raise ValueError(f"no matched values for {metric}")
            group = wide.abs().groupby(level="driver_number")
            totals = group.sum()
            n = len(totals)
            counts = rng.multinomial(n, np.ones(n)/n, size=5000)
            draws = (counts@totals.to_numpy())/(counts@group.size().to_numpy())[:, None]
            for control in ("map", "rule", "mpcc", "qss_pedals", "bin71"):
                if control not in wide:
                    continue
                ref = wide[control].abs()
                for j, arm in enumerate(wide):
                    x = wide[arm]
                    diff = x.abs()-ref
                    lo, hi = np.quantile(draws[:, j]-draws[:, wide.columns.get_loc(control)], [.025, .975])
                    stats.append(dict(split=split, window=label, metric=metric, control=control, mode=arm,
                                      laps=len(wide), drivers=n, mae=x.abs().mean(), control_mae=ref.mean(),
                                      change=diff.mean(), low=lo, high=hi, improved=(diff < 0.).sum()))
    return pd.DataFrame(stats)


def state_audit(folder, root, data, prefix=""):
    """After scoring, substitute observed speed on the same mesh to diagnose state mismatch."""
    out = root/"transitions"
    panels = prepare(folder, root, out, True)
    samples = pd.read_parquet(out/"samples.parquet")
    points = {key: block[["d", "t", "v", "brake", "throttle"]].to_numpy(float)
              for key, block in samples.groupby(LAP_KEY)}
    dynamic = data[data["mode"] == "both"].set_index([*LAP_KEY, "turn"])
    records = []
    for info, path, car, setup, _, _, _, sections in jobs(folder, root, panels):
        key = info["driver_number"], info["lap_number"]
        s, lengths = setup[0], setup[3]
        kappa = path.kappa[np.argsort(path.lap_distance(path.s))]
        for turn, apex, _, _, coeff, _, medians, action, obs, *_ in sections:
            if (*key, turn) not in dynamic.index:
                continue
            arm = dynamic.loc[(*key, turn)]
            before, after = WINDOW[turn]
            nodes = np.arange(np.searchsorted(s, apex-before), np.searchsorted(s, apex+after)+1, 5)
            mid = .5*(s[nodes[1:]]+s[nodes[:-1]])
            v = supported(points[key], mid)[:, 0]/3.6
            distance = np.diff(np.r_[0., np.cumsum(lengths)][nodes])
            k = abs(np.diff(np.r_[0., np.cumsum(kappa*lengths)][nodes])/distance)
            mass = np.diff(np.r_[0., np.cumsum(setup[5][4]*lengths)][nodes])/distance/1000
            aero = car.aero((mid < apex+action[0]) & (mid < apex-150.))[1]*car.rho/2000
            x = features(mid-apex, v, k, np.interp(mid+25., s, abs(kappa)), mass, aero, car.mu)
            probabilities = expit(coeff@np.stack(x))
            for j, target in enumerate(("off", "gas")):
                observed = event_position(mid-apex, probabilities[j])
                err = np.array([observed, arm["pred_"+target], medians[j]])-obs[j]
                if np.isfinite(err).all():
                    records.append(dict(turn=turn, split=info["split"], target=target, measured=abs(err[0]),
                                        simulated=abs(err[1]), median=abs(err[2])))
    group = pd.DataFrame(records).groupby(["turn", "split", "target"])
    group.mean().assign(laps=group.size()).to_csv(out/f"{prefix}state_audit.csv")


def timing_panel(original, replacement):
    """Reuse only unchanged arms after comparing the regenerated QSS controls by lap."""
    index = [*KEY, "turn", "mode"]
    keep = ["map", "rule"]
    clocks = ["corner_ms", "lap_ms", "speed_kph"]
    a, b = [df.loc[df["mode"].isin(keep)].set_index(index).sort_index()[clocks]
            for df in (original, replacement)]
    if not a.index.equals(b.index):
        raise ValueError("different timing-only cohort")
    np.testing.assert_allclose(a, b, atol=.001, rtol=0., equal_nan=True)
    return pd.concat([original[original["mode"].isin(["mpcc", "release"])], replacement], ignore_index=True)


def report(root, source=None, timing_only=False):
    out = root/"transitions"
    raw = pd.read_parquet(out/"runs.parquet")
    if timing_only:
        raw = timing_panel(raw, pd.read_parquet(out/"timing.parquet"))
    prefix = "timing-" if timing_only else ""
    if raw.groupby("split").size().to_dict() != {"driver": 279*12, "stint": 214*12}:
        raise ValueError("wrong Barcelona cohort")
    data = matched(raw)
    print("failed windows", raw.get("failure", pd.Series(dtype=str)).notna().sum(),
          "matched laps", len(data)//12)
    tables, transitions = [], []
    for turn in (1, 7):
        block = data[data.turn == turn]
        tables.append(comparison(block, ["corner_ms", "lap_ms", "speed_kph", "entry_kph", "exit_kph"], str(turn)))
        for switch in ("off", "gas"):
            for split, panel in block[block["mode"].isin(MODES)].groupby("split"):
                keep = panel.groupby(LAP_KEY)[switch+"_error"].transform("count") == len(MODES)
                for mode, arm in panel[keep].groupby("mode"):
                    error = arm[switch+"_error"]
                    transitions.append(dict(turn=turn, split=split, mode=mode, target=switch, laps=len(arm),
                                            bias_m=error.mean(), mae_m=abs(error).mean(),
                                            outside_m=arm[switch+"_outside"].mean(),
                                            median_mae_m=arm[switch+"_median"].abs().mean()))
    tables.append(comparison(lap_panel(data), ["lap_ms"], "both"))
    # Preserve the exact 374-lap comparison with the older QSS controller and the hand-picked bin.
    old = pd.read_parquet(root/"t1_inverse/backtest.parquet").query("mode == 'forecast'")
    fixed = pd.read_parquet(root/"t1_release/runs.parquet").query("mode == 'forecast_free'")
    panel = data[data.turn == 1].merge(old[KEY], on=KEY, validate="many_to_one")
    previous = []
    for arm, previous_rows in (("qss_pedals", old), ("bin71", fixed)):
        aligned = previous_rows.merge(panel[KEY].drop_duplicates(), on=KEY, validate="one_to_one")
        previous.append(aligned[KEY+["t1_ms", "lap_ms"]].rename(columns={"t1_ms": "corner_ms"}).assign(mode=arm))
    tables.append(comparison(pd.concat([panel, *previous]), ["corner_ms", "lap_ms"], "legacy_T1"))
    result = pd.concat(tables, ignore_index=True)
    result.to_csv(out/f"{prefix}scores.csv", index=False, float_format="%.6f")
    pd.DataFrame(transitions).to_csv(out/f"{prefix}events.csv", index=False, float_format="%.6f")
    data.groupby(["split", "turn", "mode"])[["entry_bias", "exit_bias", "speed_bias", "corner_ms", "lap_ms",
                                             "delta_ms", "beta"]].mean().to_csv(
        out/f"{prefix}bias.csv", float_format="%.6f")
    print(result.query("control=='map' and metric in ('corner_ms','lap_ms') and window!='legacy_T1'").pivot(
        index=["window", "metric", "split"], columns="mode", values="mae").round(2).to_string())
    if source:
        state_audit(source/"backtest", root, data, prefix)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--source", type=Path, help="also run the observed-speed diagnostic")
    parser.add_argument("--timing-only", action="store_true")
    args = parser.parse_args()
    report(args.root, args.source, args.timing_only)
