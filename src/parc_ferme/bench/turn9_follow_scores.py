"""Score the frozen Turn 9 forecasts against positions, pedals, speeds and times."""

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from ..models.pace import CLEAR_AIR_S
from ..models.state import MAX_GAP_S
from ..session import Session
from .barcelona_fp2 import FP2
from .barcelona_section_trials import planes
from .sensors import FOLDER
from .turn9_actuation import OUT as ACTUATION
from .turn9_approach import DEST
from .turn9_controls import key
from .turn9_follow import CONTROL, MODES, OUT
from .turn9_stint import STINT, audit_transition, by_section, compare, score_trace


def closing_speed(ego, lead, crossing):
    """Observed speed difference at one timestamp, using only supported bracketing values."""
    velocities = []
    for frame in (ego, lead):
        j = frame.date.dt.as_unit("ns").searchsorted(crossing)
        if not 0 < j < len(frame):
            return np.nan
        two = frame.iloc[j-1:j+1]
        t = (two.date-crossing).dt.total_seconds().to_numpy()
        if not 0 < t[1]-t[0] <= MAX_GAP_S:
            return np.nan
        velocities.append(np.interp(0., t, two.speed)/3.6)
    return velocities[0]-velocities[1]


def encounters(session, test, folder=OUT):
    """Check identity, gap and relative speed after freezing every lap-start plan."""
    field = pd.read_csv(ACTUATION/"field.csv", dtype={"gate": str})
    at = field.query("section == 'T9' and gate == '20'")[LAP_KEY+["elapsed_s", "ahead", "gap_s", "ahead_m"]]
    forecast = pd.read_csv(folder/"forecast.csv").rename(columns={"gap_s": "forecast_gap_s"})
    view = test[[*LAP_KEY, "date_start"]].merge(forecast, on=LAP_KEY, validate="one_to_one")
    view = view.merge(at, on=LAP_KEY, validate="one_to_one")
    if len(view) != len(test) or view.gap_s.isna().any():
        raise ValueError("unresolved test traffic")
    codes = session.drivers.set_index("driver_number").name_acronym.to_dict()
    streams = {codes[n]: group.sort_values("date") for n, group in session.car_data.groupby("driver_number")}
    view["observed_closing_ms"] = [
        closing_speed(streams[lap.driver], streams[lap.ahead], lap.date_start+pd.Timedelta(seconds=lap.elapsed_s))
        for lap in view.itertuples()]
    view["close"] = view.gap_s < CLEAR_AIR_S
    view["called"] = view.p_close >= .5
    view["correct_leader"] = view.predicted_ahead.eq(view.ahead)
    view["arrival_error_s"] = view.eta_s-view.elapsed_s
    view["gap_error_s"] = view.forecast_gap_s-view.gap_s
    view["closing_error_ms"] = view.closing_ms-view.observed_closing_ms
    view["brier"] = (view.p_close-view.close.astype(float))**2
    return view


def evaluate_pedals():
    """Evaluate control probabilities with the same bin centres as the training labels."""
    labels = pd.read_parquet(STINT/"sections/observed.parquet", filters=[("split", "==", "test")])
    labels = labels.query("section == 'T9' and 41 <= bin <= 77")
    pair = [*LAP_KEY, "bin"]
    data = pd.read_csv(OUT/"controls.csv").merge(labels[pair+["brake", "throttle", "time_s"]],
                                                 on=pair, validate="one_to_one")
    if len(data) != len(labels) or data[["brake", "throttle", "time_s"]].isna().any().any():
        raise ValueError("unsupported control comparison")
    data["throttle_error"] = (data.throttle_pct-data.throttle).abs()
    data["brake_brier"] = (data.brake_probability-data.brake)**2
    # Use observed residence times only as common weights for scoring the two control profiles.
    data["braking"] = data.time_s*data.brake
    data["expected"] = data.time_s*data.brake_probability
    return data.groupby(LAP_KEY).agg(brake_brier=("brake_brier", "mean"), brake_s=("braking", "sum"),
                                      expected_brake_s=("expected", "sum"), throttle_pct=("throttle", "mean"),
                                      forecast_throttle_pct=("throttle_pct", "mean"),
                                      throttle_mae_pp=("throttle_error", "mean")).reset_index()


def results(detail):
    """Paired changes within measured traffic strata with whole-driver resampling."""
    rows, paired = [], []
    pairs = [(CONTROL, m) for m in MODES]+[("late", "both"), ("traffic", "both")]
    metrics = ["error_77_kph", "lap_error_s", "t9_error_s", "error_40_kph", "error_60_kph", "late_mae_kph"]
    for label, subset in (("all", detail), ("traffic", detail[detail.close]), ("clear", detail[~detail.close])):
        if subset.empty:
            continue
        values = subset.pivot(index=LAP_KEY, columns="mode", values=metrics)
        if (len(values.columns) != len(metrics)*(1+len(MODES)) or not np.isfinite(values.to_numpy()).all()
                or set(subset["mode"]) != {CONTROL, *MODES}):
            raise ValueError("missing matched scores")
        paired.append(compare(subset, pairs, metrics).assign(group=label))
        for mode, part in subset.groupby("mode", sort=False):
            row = dict(group=label, mode=mode, laps=len(part), drivers=part.driver_number.nunique())
            for metric in metrics:
                row[metric.replace("error", "mae")] = part[metric].abs().mean()
                if "error" in metric:
                    row[metric.replace("error", "bias")] = part[metric].mean()
            rows.append(row)
    return pd.DataFrame(rows), pd.concat(paired, ignore_index=True)


def score(model, car, laps, destination=OUT):
    """Re-score all four full-lap simulations using the same trace reader and field labels."""
    test = laps.query("split == 'test'")
    gates = planes(model)
    obs = pd.read_csv(FOLDER/"sections.csv").groupby(LAP_KEY)
    bins = pd.read_csv(FOLDER/"t9/per-lap-bins.csv").groupby(LAP_KEY)
    rows, parts, curves = [], [], []
    for mode in (CONTROL, *MODES):
        for _, group in test.groupby("driver_number"):
            previous = None
            for lap in group.sort_values("lap_number").itertuples():
                pair = (lap.driver_number, lap.lap_number)
                folder = DEST if mode == CONTROL else OUT if mode == "late" else destination
                tr = pd.read_parquet(folder/f"{key(lap)}-{mode}.parquet")
                previous = audit_transition(lap, tr, previous, car)
                row, curve, section = score_trace(model, car, lap, tr, mode, obs.get_group(pair),
                                                  gates, bins.get_group(pair))
                if section.error_s.notna().all():
                    np.testing.assert_allclose(section.error_s.sum(), row["lap_error_s"], atol=1.e-5)
                row["late_mae_kph"] = curve.loc[curve.bin.between(41, 77), "error_kph"].abs().mean()
                rows.append(row)
                parts.append(section)
                curves.append(curve)
    field = encounters(Session(FP2), test, destination).merge(evaluate_pedals(), on=LAP_KEY, validate="one_to_one")
    detail = pd.DataFrame(rows).merge(field, on=[*LAP_KEY, "driver"], validate="many_to_one")
    if len(detail) != 4*len(test):
        raise ValueError("incomplete paired comparison")
    scores, changes = results(detail)
    groups = field[LAP_KEY+["close"]]
    section = pd.concat(parts).merge(groups, on=LAP_KEY, validate="many_to_one")
    cuts = pd.concat([by_section(sub).assign(group="traffic" if close else "clear")
                      for close, sub in section.groupby("close")])
    profiles = pd.concat(curves).merge(groups, on=LAP_KEY, validate="many_to_one")
    bins = profiles.groupby(["mode", "close", "bin"]).agg(
        mae_kph=("error_kph", lambda x: x.abs().mean()), bias_kph=("error_kph", "mean")).reset_index()
    files = dict(scores=scores, changes=changes, laps=detail, sections=cuts, encounters=field, bins=bins)
    for name, table in files.items():
        table.to_csv(destination/f"{name}.csv", index=False, float_format="%.9f")
    print(scores.round(5).to_string(index=False))
    return files



def plot(files, destination=OUT):
    """Show paired changes on both scales within each measured traffic group."""
    import matplotlib.pyplot as plt

    navy, teal, orange = "#142f45", "#007769", "#be4820"
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 5.9))
    fig.subplots_adjust(left=.235, right=.96, bottom=.24, top=.735, wspace=.16)
    fig.text(.045, .896, "Turn 9   /   Does modelling the car ahead help?", color=navy,
             size=18, weight="bold")
    fig.text(.045, .826, "Barcelona FP2    •    Change in mean absolute error versus the previous pedal forecast",
             size=11, color=navy)
    labels = ["Late pedals", "Traffic forecast", "Both"]
    changes = files["changes"]
    data = changes[changes.baseline.eq(CONTROL)]
    for j, (ax, metric, factor, title) in enumerate(zip(
            axes, ("error_77_kph", "lap_error_s"), (1., 1000.), ("Section 77 (km/h)", "Whole lap (ms)"), strict=True)):
        ax.set_title(title, fontsize=12, weight="bold", color=navy, pad=12)
        ax.axvline(0., color=navy, lw=1., ls="--")
        ax.axhline(3., color="#d5dfe5", lw=.8)
        for group, offset in (("traffic", 0), ("clear", 4)):
            subset = data[(data["group"] == group) & (data.metric == metric)].set_index("candidate")
            for k, row in enumerate(subset.loc[list(MODES)].itertuples()):
                colour = teal if row.delta_mae < 0. else orange
                ax.plot([row.low*factor, row.high*factor], [offset+k]*2, color=colour, lw=2.)
                ax.scatter(row.delta_mae*factor, offset+k, color=colour, s=50, zorder=4)
            if j == 0:
                heading = "Traffic" if group == "traffic" else "Clear air"
                ax.text(-.51, offset-0.08, f"{heading}\n{int(subset.laps.iloc[0])} laps",
                        transform=ax.get_yaxis_transform(), ha="left", va="top", size=10, weight="bold", color=navy)
        ax.set_yticks([0, 1, 2, 4, 5, 6], labels*2 if j == 0 else [""]*6)
        ax.set_ylim(6.6, -.6)
        ax.margins(x=.08)
        ax.tick_params(colors=navy, length=0, pad=8)
        ax.spines[:].set_visible(False)
        ax.grid(axis="x", color="#dde5e9", lw=.7)
        ax.set_axisbelow(True)
    fig.text(.045, .103, "Left of zero is better. Lines give 95% intervals from 10,000 driver resamples.",
             size=10.5, color=navy)
    fig.text(.045, .053, "Traffic means a measured gap under two seconds at 20. Predictions use lap-start data.",
             size=10, color=navy)
    fig.savefig(destination/"changes.png", dpi=150)
    plt.close(fig)
