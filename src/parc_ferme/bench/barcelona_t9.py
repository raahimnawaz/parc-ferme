"""Paired, measured-entry T9 replay on the Barcelona FP2 long-run cohort."""
import argparse
from dataclasses import replace

import numpy as np
import pandas as pd

from ..core.track import Registration, driven_line
from ..laps import LAP_KEY
from ..models import grip
from ..paths import REPORTS, ROOT
from ..session import Session
from ..sim.barcelona_backtest import split_laps
from ..sim.barcelona_sections import section_gates, section_observations
from ..sim.ggv import TwoTrack, corner_speed
from ..sim.lapsim import VMAX, kernel_args, qss_speed, simulate, zone_mask
from ..telemetry import moving_fixes
from .barcelona_fp2 import FP2, RACE, eligible_stints
from .ggv import refitted_field_car


def gate_data(session, model, laps, edges):
    gates = pd.DataFrame({"section": np.arange(len(edges)), "end": edges})
    return section_observations(session, model, laps, gates, controls=True)


def matched_laps(session, model, entry, exit_m, point):
    archived = pd.read_csv(ROOT/"docs/barcelona-paired/fp2-other-laps.csv")
    keys = archived.loc[archived.seed.eq(0), [*LAP_KEY, "driver", "stint_number"]]
    laps = eligible_stints(session)[0].merge(keys, on=[*LAP_KEY, "stint_number"], validate="one_to_one")
    if len(laps) != len(keys):
        raise ValueError("frozen FP2 laps missing")
    main = gate_data(session, model, laps, [entry, exit_m, model.line.length]).query("section == 1")
    point_obs = gate_data(session, model, laps, [entry, point, exit_m, model.line.length]).query("section == 2")
    paired = laps.merge(main, on=LAP_KEY, validate="one_to_one", how="left")
    paired = paired.merge(point_obs[[*LAP_KEY, "entry_kph"]].rename(columns={"entry_kph": "point_kph"}),
                          on=LAP_KEY, how="left", validate="one_to_one")
    return paired.dropna(subset=["entry_kph", "observed_s", "min_kph"]).copy(), laps


def stations(ref, line, lo, hi):
    """Native path stations and their crossings of normal planes on the public map."""
    along, _ = Registration.identity().project(ref, line.x, line.y)
    d = ref.lap_distance(along)
    idx = np.flatnonzero((d >= lo-15) & (d <= hi+15))
    if not len(idx) or d[idx[0]] > lo or d[idx[-1]] < hi or np.any(np.diff(d[idx]) <= 0):
        raise ValueError("T9 requires a continuous forward path between both gates")
    return d[idx], line.s[idx]


def replay(ref, line, nodes, entry_speeds, kappa, car, vstar, zones, exit_m, point):
    d, s = stations(ref, line, nodes[0], nodes[-1])
    s = np.interp(nodes, d, s)
    grade = np.interp(s, line.s, line.grade())
    ds = np.r_[np.diff(s), s[-1]-s[-2]]
    args = kernel_args(car, zones)
    end, mark = np.searchsorted(nodes, [exit_m, point])
    if nodes[end] != exit_m or nodes[mark] != point:
        raise ValueError("the timing gates must be solver nodes")
    predictions, speeds = [], []
    inside = slice(0, end+1)
    peak = abs(kappa[inside]).argmax()
    cap = 3.6*corner_speed(abs(kappa[peak]), car.mass, .5*car.rho*car.cla_corner, car.mu, TwoTrack(), VMAX)
    for v0 in np.unique(entry_speeds):
        v = qss_speed(abs(kappa), grade, ds, *args, vstar, two_track=TwoTrack(), boundaries=(v0/3.6, VMAX))
        if abs(3.6*v[0]-v0) > 1e-8:
            raise ValueError("QSS changed the measured entry speed")
        j = v[inside].argmin()
        predictions.append({"entry_kph": v0, "predicted_min_kph": 3.6*v[j], "min_at_m": nodes[j],
                            "predicted_s": np.sum(2*ds[:end]/(v[:end]+v[1:end+1])), "predicted_point_kph": 3.6*v[mark],
                            "length_m": s[end]-s[0], "peak_kappa": abs(kappa[peak]), "peak_at_m": nodes[peak],
                            "lateral_cap_kph": cap, "at_peak_kph": 3.6*v[peak]})
        speeds.append(v*3.6)
    # Weight the plotted trace by lap even when several laps share the same measured approach speed.
    counts = np.unique(entry_speeds, return_counts=True)[1]
    return pd.DataFrame(predictions), np.average(speeds, axis=0, weights=counts)


def run(seed, fitted=None):
    session = Session(FP2)
    if fitted is None:
        race = Session(RACE)
        fit = grip.analyse(race, split_laps(race).query("split == 'train'"), seed=seed)
        car = refitted_field_car(fit)
        lap = simulate(fit.model.line, car, fit.model.zones, two_track=TwoTrack())
    else:
        fit, car, lap = fitted
    ref, searched = fit.model.reference, fit.model.line
    corners = {k: (f*ref.length+ref.start_s) % ref.length for k, f in fit.model.corner_fraction.items()}
    model = replace(fit.model, line=ref, corner_s=corners)
    window = section_gates(model).query("section == 'T9'").iloc[0]
    entry, exit_m = window.start, window.end
    # The full-lap figure used 231 equal distance intervals. Recover its quoted sampling station.
    point = round((ref.lap_distance(corners[9])+40)*231/ref.length)*ref.length/231
    paired, assigned = matched_laps(session, model, entry, exit_m, point)
    paths = {"public": ref, "searched": searched}
    end = exit_m+150.
    coord = {k: stations(ref, line, entry, end) for k, line in paths.items()}
    # Preserve the exact curvature extrema of both paths, including when transplanting one onto the other.
    union = np.unique(np.r_[entry, point, exit_m, end, coord["public"][0], coord["searched"][0]])
    nodes = union[(union >= entry) & (union <= end)]
    at = {k: np.interp(nodes, *p) for k, p in coord.items()}
    curv = {k: np.interp(at[k], t.s, t.kappa) for k, t in paths.items()}
    zone = zone_mask(ref, corners, car.rules["active_aero"]["zones"][str(session.meta["circuit_key"])])
    zones = np.interp(nodes+ref.start_s, ref.s, zone.astype(float), period=ref.length) >= .5
    scores, traces, checks = [], [], []
    for base, line in paths.items():
        alternatives = dict(curv)
        if base == "public":
            # A diagnostic local swap keeps the earlier public-map bend intact. Blend over 15 m
            # after the T9 marker, hold through the exit, then return to the public curvature.
            weight = np.clip((nodes-ref.lap_distance(corners[9]))/15, 0, 1)*np.clip((end-nodes)/15, 0, 1)
            alternatives["searched_after_marker"] = (1-weight)*curv["public"]+weight*curv["searched"]
        for donor, kappa in alternatives.items():
            pred, speed = replay(ref, line, nodes, paired.entry_kph, kappa, car, lap.deploy_below_kph/3.6,
                                 zones, exit_m, point)
            if base == donor:
                baseline = pred.set_index("entry_kph")
            data = paired.merge(pred, on="entry_kph", validate="many_to_one")
            data = data.assign(seed=seed, geometry=base, curvature=donor)
            scores.append(data)
            traces.append(pd.DataFrame({"seed": seed, "geometry": base, "curvature": donor, "ref_m": nodes,
                                        "kappa": kappa, "speed_kph": speed}))
        native = np.unique(np.r_[entry, point, exit_m, end, coord[base][0]])
        native = native[(native >= entry) & (native <= end)]
        native_k = np.interp(np.interp(native, *coord[base]), line.s, line.kappa)
        native_z = np.interp(native+ref.start_s, ref.s, zone.astype(float), period=ref.length) >= .5
        coarse, _ = replay(ref, line, native, paired.entry_kph, native_k, car, lap.deploy_below_kph/3.6,
                           native_z, exit_m, point)
        coarse = coarse.set_index("entry_kph")
        for key in ("predicted_min_kph", "predicted_s", "predicted_point_kph"):
            checks.append({"seed": seed, "path": base, "metric": key,
                           "max_abs_mesh_change": (baseline[key]-coarse[key]).abs().max()})
    out = REPORTS/str(FP2)/"t9"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(checks).to_csv(out/f"mesh-{seed}.csv", index=False)
    cols = [*LAP_KEY, "driver", "stint_number", "seed", "geometry", "curvature", "entry_kph", "observed_s",
            "predicted_s", "min_kph", "predicted_min_kph", "point_kph", "predicted_point_kph", "min_at_m",
            "length_m", "peak_at_m", "peak_kappa", "lateral_cap_kph", "at_peak_kph"]
    pd.concat(scores)[cols].to_csv(out/f"laps-{seed}.csv", index=False)
    pd.concat(traces).to_csv(out/f"traces-{seed}.csv", index=False)
    if seed == 0:
        edges = np.unique(np.r_[entry, np.arange(np.ceil(entry/5)*5, exit_m, 5), point, exit_m, ref.length])
        obs = gate_data(session, model, paired, edges)
        profile = obs.groupby("section").entry_kph.agg(n="count", median="median", p10=lambda v: v.quantile(.1),
                                                      p90=lambda v: v.quantile(.9))
        profile["ref_m"] = np.r_[0., edges[:-1]]
        for where, column in ((entry, "entry_kph"), (point, "point_kph"), (exit_m, "exit_kph")):
            v = paired[column].dropna()
            profile.loc[profile.ref_m.eq(where), ["n", "median", "p10", "p90"]] = [
                len(v), v.median(), v.quantile(.1), v.quantile(.9)]
        profile[profile.ref_m.between(entry, exit_m)].to_csv(out/"telemetry-profile.csv", index=False)
        # An independent reconstruction from FP2 positions checks whether the Sunday reference alone has the bend.
        checks = []
        for smooth in (40., 80.):
            rebuilt, stats = driven_line("FP2 position feed", moving_fixes(session.location), assigned, smooth_m=smooth)
            d, s = stations(ref, rebuilt, entry, end)
            k = abs(np.interp(s, rebuilt.s, rebuilt.kappa))
            ix = np.flatnonzero((d >= entry) & (d <= exit_m))
            j = ix[np.argmax(k[ix])]
            checks.append({"smoothing_m": smooth, "laps": stats["laps"], "peak_at_m": d[j], "radius_m": 1/k[j]})
        pd.DataFrame(checks).to_csv(out/"geometry-check.csv", index=False)


def summarise(out):
    seeds = range(3)
    frames = pd.concat([pd.read_csv(out/f"laps-{k}.csv") for k in seeds], ignore_index=True)
    groups = ["seed", "geometry", "curvature"]
    keys = [*LAP_KEY, "entry_kph", "min_kph", "observed_s", "point_kph"]
    expected = frames.query("seed == 0 and geometry == 'public' and curvature == 'public'")[keys]
    expected = expected.sort_values(LAP_KEY).reset_index(drop=True)
    summaries = []
    for (seed, base, donor), g in frames.groupby(groups):
        pd.testing.assert_frame_equal(g[keys].sort_values(LAP_KEY).reset_index(drop=True), expected)
        row = dict(seed=seed, geometry=base, curvature=donor, laps=len(g), point_laps=g.point_kph.count())
        for k in ["entry_kph", "observed_s", "min_kph", "point_kph", "predicted_s", "predicted_min_kph",
                  "predicted_point_kph", "length_m", "peak_at_m", "peak_kappa", "lateral_cap_kph", "at_peak_kph"]:
            row[k] = g[k].mean()
        row["tightest_radius_m"] = 1/row["peak_kappa"]
        for key, obs, pred in [("time_mae_s", "observed_s", "predicted_s"),
                               ("min_mae_kph", "min_kph", "predicted_min_kph"),
                               ("point_mae_kph", "point_kph", "predicted_point_kph")]:
            row[key] = (g[obs]-g[pred]).abs().mean()
        summaries.append(row)
    pd.DataFrame(summaries).to_csv(out/"scores.csv", index=False, float_format="%.7f")
    direct = frames[frames.geometry.eq(frames.curvature)]
    columns = ["predicted_min_kph", "predicted_s", "predicted_point_kph"]
    model = direct.groupby([*LAP_KEY, "geometry"])[columns].mean().unstack("geometry")
    model.columns = [f"{name}_{metric}" for metric, name in model.columns]
    measured = direct.drop_duplicates(LAP_KEY)[["driver", "stint_number", *keys]]
    measured.merge(model.reset_index(), on=LAP_KEY, validate="one_to_one").sort_values(LAP_KEY).to_csv(
        out/"paired-laps.csv", index=False, float_format="%.7f")
    plot(out, seeds)


def plot(out, seeds):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    obs = pd.read_csv(out/"telemetry-profile.csv")
    x = obs.ref_m.to_numpy()
    fig, (speed_ax, curve_ax) = plt.subplots(2, 1, sharex=True, figsize=(9.5, 6.7),
                                            gridspec_kw={"height_ratios": [1.35, 1.]})
    fig.subplots_adjust(left=.095, right=.97, top=.82, bottom=.15, hspace=.18)
    fig.suptitle("Barcelona T9  |  Where QSS loses speed", x=.095, y=.97, ha="left", fontsize=19, weight="bold")
    fig.text(.095, .895, "Same measured approach speed on each FP2 lap · three frozen car fits", color="#465569")
    speed_ax.fill_between(x, obs.p10, obs.p90, color="#8b98aa", alpha=.21, label="Telemetry 10th–90th percentile")
    speed_ax.plot(x, obs["median"], color="#222d3e", lw=2.1, label="Median telemetry")
    traces = pd.concat([pd.read_csv(out/f"traces-{k}.csv") for k in seeds])
    gx = np.linspace(x[0], x[-1], 750)
    for name, color, style in [("public", "#007f78", "-"), ("searched", "#b55514", "--")]:
        group = traces[traces.geometry.eq(name) & traces.curvature.eq(name)].groupby("seed")
        for ax, col in [(speed_ax, "speed_kph"), (curve_ax, "kappa")]:
            curves = [np.interp(gx, frame.ref_m, frame[col].abs()) for _, frame in group]
            ax.fill_between(gx, np.min(curves, axis=0), np.max(curves, axis=0), color=color, alpha=.12)
            ax.plot(gx, np.mean(curves, axis=0), c=color, ls=style, lw=2.1, label=name.capitalize()+" line")
    for ax in (curve_ax, speed_ax):
        ax.axvline(x[-1]-100, color="#8895a0", linestyle=":", linewidth=1)
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#e0e5eb")
        ax.spines[["top", "right"]].set_visible(False)
    speed_ax.text(x[-1]-100, .96, " T9 marker", transform=speed_ax.get_xaxis_transform(), va="top", color="#566276")
    speed_ax.set_ylabel("Speed (km/h)")
    speed_ax.legend(ncol=4, frameon=False, loc="lower left", bbox_to_anchor=(-.018, 1.015), fontsize=8.8)
    curve_ax.set(ylabel="Absolute curvature (1/m)", xlabel="Distance around the public reference line (m)",
                 xlim=(x[0], x[-1]), ylim=(0, .0184))
    peak = traces[traces.geometry.eq("public") & traces.curvature.eq("public")].query("seed == 0")
    region = peak[peak.ref_m.between(x[0], x[-1])]
    apex = region.loc[region.kappa.abs().idxmax()]
    curve_ax.annotate(f"{1/abs(apex.kappa):.0f} m radius", (apex.ref_m, abs(apex.kappa)), xytext=(12, 8),
                      textcoords="offset points", color="#006962", weight="bold")
    fig.text(.095, .044, "Coloured bands span the three fits. Curvature is calculated from each reconstructed path.",
             color="#465569", fontsize=9)
    fig.savefig(out/"barcelona-t9.png", dpi=165, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--seed", type=int, choices=range(3))
    action.add_argument("--score", action="store_true")
    args = parser.parse_args()
    if args.score:
        summarise(REPORTS/str(FP2)/"t9")
    else:
        run(args.seed)
