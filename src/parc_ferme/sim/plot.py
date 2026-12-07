from pathlib import Path

import numpy as np


def plot(result, model, path: Path, title: str) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from .compare import on_fraction

    real, fake = result.real, result.fake
    length = real.distance.iloc[-1]
    f, vr = on_fraction(real.distance.to_numpy(), real.speed.to_numpy(float))
    _, vs = on_fraction(fake.distance.to_numpy(), fake.speed.to_numpy(float))
    tr = result.lap.trace
    _, zone = on_fraction(tr.distance.to_numpy(), tr.straight_mode.to_numpy(float))
    _, soc = on_fraction(tr.distance.to_numpy(), tr.soc_mj.to_numpy())

    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(12, 6.5), sharex=True, height_ratios=[3, 1])
    x = f * length
    ax.fill_between(x, 0, 360, where=zone > 0.5, color="#7339e6", alpha=0.08, lw=0, label="straight-mode zone")
    ax.plot(x, vr, color="#141820", lw=1.4, label=f"{result.summary['driver']} lap {result.summary['lap_number']} "
            f"({result.summary['real_lap_s']:.3f} s)")
    ax.plot(x, vs, color="#d4462f", lw=1.2,
            label=f"nominal 2026 car, fake telemetry ({result.summary['sim_lap_s']:.3f} s)")
    for n, fc in model.corner_fraction.items():
        ax.text(fc * length, 352, f"T{n}", ha="center", fontsize=8, color="#586273")
    ax.set_ylim(60, 360)
    ax.set_ylabel("speed [km/h]")
    ax.legend(loc="lower right", fontsize=8, frameon=False)
    ax.set_title(title, loc="left", fontsize=11)
    ax.grid(alpha=0.2)
    ax2.plot(x, soc, color="#138a47", lw=1.2)
    ax2.set_ylabel("battery [MJ]")
    ax2.set_xlabel("distance from the line [m]")
    ax2.grid(alpha=0.2)
    ax2.set_xlim(0, length)
    ax2.set_ylim(0, max(1.0, float(np.max(soc)) * 1.15))
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_lines(model, path: Path, sections: tuple[tuple[float, float], ...]) -> None:
    """Where each line sits across the track, against distance, for selected stretches of the lap."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from ..core.track import Registration

    ref = model.reference
    dist = ref.lap_distance(ref.s)
    order = np.argsort(dist)
    fig, axes = plt.subplots(len(sections), 1, figsize=(12, 2.6 * len(sections)))
    for ax, (a, b) in zip(np.atleast_1d(axes), sections, strict=True):
        w = order[(dist[order] >= a) & (dist[order] <= b)]
        ax.fill_between(dist[w], -ref.width_right[w], ref.width_left[w], color="#d3d9e2", lw=0, label="track")
        for line, colour, label in ((model.min_curvature, "#7339e6", "minimum curvature"),
                                    (model.line, "#d4462f", "minimum time")):
            s_ref, lateral = Registration.identity().project(ref, line.x, line.y)
            d = ref.lap_distance(s_ref)
            k = np.argsort(d)
            keep = (d[k] >= a) & (d[k] <= b)
            ax.plot(d[k][keep], lateral[k][keep], color=colour, lw=1.4, label=label)
        for n, fc in model.corner_fraction.items():
            x = fc * ref.length
            if a <= x <= b:
                ax.axvline(x, color="#586273", lw=0.6, ls=":")
                ax.text(x, ref.width_left[w].max() + 0.4, f"T{n}", ha="center", fontsize=8, color="#586273")
        ax.set_xlim(a, b)
        ax.set_ylabel("left of reference [m]")
        ax.grid(alpha=0.2)
    np.atleast_1d(axes)[0].legend(fontsize=8, frameon=False, loc="lower right", ncol=3)
    np.atleast_1d(axes)[-1].set_xlabel("distance from the line [m]")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_energy_attribution(drivers, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cars = sorted((r for r in drivers if r["sample"] == "held" and r["matched_laps"]), key=lambda r: r["observed_s"])
    y = np.arange(len(cars))
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 8.3), sharex=True, sharey=True)
    for ax, key, title in zip(axes, ("observed_s", "deployment_s", "drag_s"),
                              ("Measured straight time", "Modelled deployment", "Modelled drag"), strict=True):
        values = np.array([r[key] for r in cars])
        ax.axvline(0, color="#7e8996", linewidth=.8)
        if key == "observed_s":
            ax.scatter(values, y, s=26, color="#323942", zorder=2)
        else:
            fine = np.array([r["fine_"+key] for r in cars])
            ax.hlines(y, values, fine, color="#bbc3c7", lw=1.5)
            ax.scatter(values, y, s=28, color="#057078", label="24 m mesh", zorder=3)
            ax.scatter(fine, y, s=32, marker="x", color="#af4a14", label="12 m mesh", zorder=4)
        ax.set_title(title, fontsize=12, loc="left", pad=11)
        ax.grid(axis="y", color="#e0e4e6", alpha=.55, lw=.6)
        ax.tick_params(length=0)
        ax.spines[["top", "right", "left"]].set_visible(False)
    axes[0].set_yticks(y, [f'{r["driver"]}  ({r["matched_laps"]})' for r in cars])
    axes[0].invert_yaxis()
    axes[0].set_xlim(-.85, 1.2)
    axes[0].set_xticks([-.5, 0., .5, 1.])
    fig.subplots_adjust(top=.84, bottom=.12, left=.12, right=.98, wspace=.11)
    fig.suptitle("Barcelona 2026 · gains and losses on four straights", x=.075, y=.97, ha="left",
                 fontsize=17, weight="bold")
    fig.text(.075, .92, "Seconds per lap against matched rivals. Negative is faster. Parentheses give held-out laps.")
    fig.legend(*axes[1].get_legend_handles_labels(), loc="lower left", bbox_to_anchor=(.068, .036), ncol=2,
               frameon=False)
    fig.text(.075, .025, "21 drivers with matches. Stroll had three usable race laps and no matched comparison.",
             color="#4d565d", fontsize=9)
    fig.savefig(path, dpi=165)
    plt.close(fig)


def plot_turn2(traces, profile, path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, sharey=True, figsize=(10, 4.5), layout="constrained")
    origin = traces.distance.min()
    for axis, (sample, name) in zip(axes, [("driver", "Held-out drivers"), ("stint", "Held-out final stints")],
                                    strict=True):
        observed = profile[profile.split.eq(sample)]
        meters = observed.distance_m-origin
        axis.fill_between(meters, observed.lower, observed.upper, color="#269980", alpha=.18,
                          label="Telemetry, middle 50%")
        axis.plot(meters, observed.speed, "o-", ms=3, color="#126354", label="Telemetry, median")
        for key, label, color, style in (("qss", "QSS", "#152c4d", "--"), ("mpcc", "Free MPCC", "#c15123", "-")):
            trace = traces[traces.model.eq(key)]
            axis.plot(trace.distance-origin, 3.6*trace.speed_ms, style, color=color, lw=2, label=label)
        axis.set(xlabel="Distance from entry gate (m)", title=name)
        axis.grid(axis="y", alpha=.2)
        axis.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Speed (km/h)")
    axes[0].legend(frameon=False, fontsize=8)
    fig.suptitle("Barcelona Turn 2  ·  speed between the timing gates")
    fig.savefig(path, dpi=170)
    plt.close(fig)


def plot_hybrid_sections(model, sections, scores, path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    from matplotlib.colors import TwoSlopeNorm

    summary = scores[scores.section.isin(sections.section)].pivot(index="section", columns=["split", "model"],
                                                                 values="mae_time_s").reindex(sections.section)
    fig, axes = plt.subplots(1, 2, figsize=(12, 6.4), layout="constrained", width_ratios=[1, 1.2])
    track, bars = axes
    line = model.line
    coords = np.stack([line.x, line.y], axis=1)
    segments = np.stack([coords, np.roll(coords, -1, axis=0)], axis=1)
    lap_m = line.lap_distance(line.s)
    sect = np.minimum(np.searchsorted(sections.end, lap_m), len(sections)-1)
    driver = (summary["driver", "hybrid"]-summary["driver", "qss"]).to_numpy()
    stint = (summary["stint", "hybrid"]-summary["stint", "qss"]).to_numpy()
    extent = max(.01, np.abs(driver).max())
    curve = LineCollection(segments, linewidths=5, cmap="RdBu_r", norm=TwoSlopeNorm(0., -extent, extent))
    curve.set_array(driver[sect])
    track.add_collection(curve)
    track.autoscale()
    track.set_aspect("equal")
    track.set_axis_off()
    track.set_title("Barcelona · section gates", loc="left")
    for i, section in enumerate(sections.itertuples(), 1):
        idx = np.argmin(abs(lap_m-(section.start+section.end)/2))
        track.annotate(str(i), coords[idx], ha="center", va="center", fontsize=9, fontweight="bold",
                       bbox={"boxstyle": "circle,pad=.25", "fc": "white", "ec": "#42526c", "lw": .7})
    fig.colorbar(curve, ax=track, orientation="horizontal", shrink=.8, pad=.04,
                 label="Change in time error on unseen drivers (s)")
    y = np.arange(len(sections))
    for values, offset, label, color in ((driver, -.17, "Unseen drivers", "#22587b"),
                                         (stint, .17, "Final stints", "#c26b32")):
        bars.barh(y+offset, values, .30, label=label, color=color)
    bars.axvline(0, c="#263749", lw=.9)
    bars.set_yticks(y, [f"{i}.  {s}" for i, s in enumerate(sections.section, 1)], fontsize=9)
    bars.invert_yaxis()
    bars.set_xlabel("Hybrid minus QSS mean absolute time error (s)")
    bars.set_title("Negative values favour the hybrid", loc="left")
    bars.legend(frameon=False)
    bars.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Barcelona  ·  full-lap hybrid against held-out telemetry", fontsize=15)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_upstream_speed(profile, qss, local, full, gates, path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), sharey=True, layout="constrained")
    for ax, split, title in zip(axes, ["driver", "stint"], ["Unseen drivers", "Final stints"], strict=True):
        observed = profile[profile.split.eq(split)]
        ax.fill_between(observed.distance_m, observed.lower, observed.upper, color="#208c76", alpha=.18)
        ax.plot(observed.distance_m, observed.median_kph, ".-", c="#14674e", label="Telemetry median")
        for name, trace, color, style in (("QSS", qss, "#243956", "--"), ("Upstream MPCC", local, "#ad482c", ":"),
                                          ("Full-lap hybrid", full, "#773ba1", "-")):
            part = trace[trace.distance.between(local.distance.iloc[0]-2., gates[1]+2.)]
            ax.plot(part.distance, 3.6*part.speed_ms, color=color, ls=style, lw=1.6, label=name)
        ax.axvspan(*gates, color="#9ca7ba", alpha=.11)
        ax.text(np.mean(gates), .95, "T2 scoring window", transform=ax.get_xaxis_transform(),
                ha="center", va="top", fontsize=8)
        ax.set(title=title, xlabel="Distance from timing line (m)")
        ax.grid(axis="y", alpha=.2)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Speed (km/h)")
    axes[0].legend(frameon=False, fontsize=8)
    fig.suptitle("Barcelona  ·  braking for T1 and carrying speed into T2")
    fig.savefig(path, dpi=160)
    plt.close(fig)
