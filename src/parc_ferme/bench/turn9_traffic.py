"""Post-score field review. No traffic or pedal measurements here are forecast inputs."""

import numpy as np
import pandas as pd

from ..core.track import Registration
from ..laps import LAP_KEY
from ..models.pace import CLEAR_AIR_S
from ..models.state import MAX_GAP_S, max_travel_m
from ..telemetry import moving_fixes
from .barcelona_section_trials import planes
from .sensors import t9_edges
from .turn9_controls import split_phase


def passages(times, position, lateral, stations, length):
    """Interpolate each supported forward passage including crossings of the lap seam."""
    dx = (np.diff(position)+length/2) % length-length/2
    dt = np.diff(times)
    valid = ((dt > 0) & (dt <= MAX_GAP_S) & (dx > 5*dt) & (dx < max_travel_m(dt))
             & (abs(lateral[:-1]) <= 14.) & (abs(lateral[1:]) <= 14.))
    extended = np.r_[stations, stations+length]
    start = extended.searchsorted(position[:-1])
    stop = extended.searchsorted(position[:-1]+dx)
    counts = np.where(valid, stop-start, 0)
    i = np.repeat(np.arange(len(dx)), counts)
    j = start[i]+np.arange(len(i))-np.repeat(np.cumsum(counts)-counts, counts)
    crossing = times[i]+dt[i]*(extended[j]-position[i])/dx[i]
    return pd.DataFrame(dict(station=j % len(stations), time=crossing))


def neighbours(times, drivers, index):
    """The last and next other car to cross this gate, regardless of scoring position."""
    prev = index-1
    while prev >= 0 and drivers[prev] == drivers[index]:
        prev -= 1
    after = index+1
    while after < len(drivers) and drivers[after] == drivers[index]:
        after += 1
    lead = (drivers[prev], times[index]-times[prev]) if prev >= 0 else (None, np.nan)
    tail = (drivers[after], times[after]-times[index]) if after < len(drivers) else (None, np.nan)
    return *lead, *tail


def separation(stream, now, gate, length):
    """Confirm relative position at the same instant independently of crossing order."""
    t, s, lateral = stream
    i = t.searchsorted(now)-1
    if i < 0 or i+1 >= len(t) or np.max(abs(lateral[i:i+2])) > 14.:
        return np.nan
    dt = t[i+1]-t[i]
    dx = (s[i+1]-s[i]+length/2) % length-length/2
    if not (0 < dt <= MAX_GAP_S and 0 <= dx <= max_travel_m(dt)):
        return np.nan
    return (s[i]+dx*(now-t[i])/dt-gate+length/2) % length-length/2


def review_stations(model):
    """Ten regular gates per timing section plus the specific T8 and T9 diagnostic locations."""
    gates = planes(model)
    rows = []
    for section in gates.itertuples():
        for bin_id in range(5, 100, 10):
            station = section.start+(bin_id-.5)/100*(section.end-section.start)
            rows.append((section.section, str(bin_id), station, True))
    edges = t9_edges(model)
    for label, station in (("entry", edges[0]), ("20", edges[20]), ("40", edges[40]),
                           ("apex", model.corner_fraction[9]*model.reference.length),
                           ("77", edges[76:78].mean()), ("exit", edges[-1])):
        rows.append(("T9", label, station, False))
    table = pd.DataFrame(rows, columns=["section", "gate", "ref_m", "regular"])
    return table.sort_values("ref_m").reset_index(drop=True)


def measured_traffic(model, session, laps):
    """Read the entire field after scoring. Keep unsupported crossings missing."""
    ref = model.reference
    points = review_stations(model)
    origin = laps.date_start.min()
    lo, hi = origin-pd.Timedelta(seconds=100), laps.date_start.max()+pd.Timedelta(seconds=200)
    moving = moving_fixes(session.location[session.location.date.between(lo, hi)])
    names = session.drivers.set_index("driver_number").name_acronym.to_dict()
    streams, events = {}, []
    for driver, data in moving.groupby("driver_number"):
        loc = data.sort_values("date").drop_duplicates("date")
        t = (loc.date-origin).dt.total_seconds().to_numpy()
        along, lateral = Registration.identity().project(ref, loc.x, loc.y, feed=True)
        s = ref.lap_distance(along)
        streams[driver] = (t, s, lateral)
        crossings = passages(t, s, lateral, points.ref_m.to_numpy(), ref.length)
        events.append(crossings.assign(number=driver))
    field = pd.concat(events, ignore_index=True).sort_values(["station", "time"])
    lookup = {i: (g.time.to_numpy(), g.number.to_numpy()) for i, g in field.groupby("station")}
    rows = []
    for lap in laps.itertuples():
        start = (lap.date_start-origin).total_seconds()
        for gate in points.itertuples():
            times, drivers = lookup[gate.Index]
            first, end = times.searchsorted([start, start+lap.lap_time])
            matches = np.flatnonzero(drivers[first:end] == lap.driver_number)
            row = dict(driver_number=lap.driver_number, driver=lap.driver, lap_number=lap.lap_number,
                       section=gate.section, gate=gate.gate, regular=gate.regular, ref_m=gate.ref_m)
            if len(matches) == 1:
                i = first+matches[0]
                lead, gap, tail, behind = neighbours(times, drivers, i)
                distance = separation(streams[lead], times[i], gate.ref_m, ref.length) if lead else np.nan
                row.update(elapsed_s=times[i]-start, ahead=names.get(lead), gap_s=gap, ahead_m=distance,
                           behind=names.get(tail), behind_s=behind)
            rows.append(row)
    result = pd.DataFrame(rows)
    result["near"] = result.gap_s.lt(CLEAR_AIR_S).where(result.gap_s.notna())
    result["confirmed"] = (result.gap_s.lt(CLEAR_AIR_S) & result.ahead_m.gt(0.)
                           & result.ahead_m.lt(240.)).where(result.ahead_m.notna())
    return result


def pedal_review(laps, field, car_data):
    """Check brake use up to 40 and measure continuing braking and throttle from 40 to 77."""
    gates = field[(field.section == "T9") & field.gate.isin(["20", "40", "77"])]
    times = gates.pivot(index=LAP_KEY, columns="gate", values="elapsed_s")
    cols = [*LAP_KEY, "driver", "date_start", "tyre_age", "brake_s",
            *[f"observed_{i}_kph" for i in (20, 40, 60, 77)]]
    panel = laps[cols].join(times, on=LAP_KEY, validate="one_to_one")
    rows = []
    for number, sub in panel.groupby("driver_number"):
        feed = car_data[car_data.driver_number == number].sort_values("date")
        for lap in sub.to_dict("records"):
            start = lap.pop("date_start")
            lo, mid, hi = (lap.pop(gate, np.nan) for gate in ("20", "40", "77"))
            rows.append(lap)
            if not 0 <= lo < mid < hi:
                continue
            t = (feed.date-start).dt.total_seconds().to_numpy()
            brake, throttle = feed.brake.to_numpy(), feed.throttle.to_numpy()
            try:
                early = split_phase(t, brake, throttle, lo, mid)
                late = split_phase(t, brake, throttle, mid, hi)
            except ValueError:
                continue
            np.testing.assert_allclose(early["brake_s"], lap["brake_s"], atol=1.e-5)
            lap.update(late_brake_s=late["brake_s"], late_throttle_pct=late["throttle_pct"],
                       late_samples=late["pedal_samples"], late_duration_s=hi-mid)
    return pd.DataFrame(rows).reindex(columns=[c for c in cols if c != "date_start"] + [
        "late_brake_s", "late_throttle_pct", "late_samples", "late_duration_s"])


def section_exposure(samples):
    """Summarise supported headways and retain the closest approach in each section."""
    group = [*LAP_KEY, "section"]
    regular = samples[samples.regular].copy()
    regular["near"] = regular.near.astype(float)
    summary = regular.groupby(group).agg(supported=("gap_s", "count"), near_share=("near", "mean"),
                                         behind_s=("behind_s", "min")).reset_index()
    closest = regular.dropna(subset=["gap_s"]).sort_values("gap_s").drop_duplicates(group)
    return summary.merge(closest[[*group, "gate", "ahead", "gap_s", "ahead_m"]], how="left",
                         on=group, validate="one_to_one")


def annotate(detail, field, controls):
    """Expose the traffic before and after braking and rank misses without reference to their gaps."""
    view = detail.merge(controls.drop(columns="driver"), on=LAP_KEY, validate="many_to_one")
    for gate in ("entry", "20", "40", "apex", "77", "exit"):
        cols = ["gap_s", "ahead", "ahead_m", "behind", "behind_s"]
        values = field.loc[(field.section == "T9") & (field.gate == gate), [*LAP_KEY, *cols]]
        view = view.merge(values.rename(columns={k: k+"_"+gate for k in cols}), on=LAP_KEY,
                          validate="many_to_one", how="left")
    view["exposure"] = pd.cut(view.gap_s_20, [-np.inf, 1., CLEAR_AIR_S, np.inf], right=False,
                              labels=["under_1s", "1_to_2s", "at_least_2s"])
    for name, column in (("bin77", "error_77_kph"), ("lap", "lap_error_s")):
        view[name+"_rank"] = view[column].abs().groupby(view["mode"]).rank(method="first", ascending=False)
    return view


def match_laps(view):
    """Pair close approaches with the nearest tyre age in the same driver, stint and compound."""
    rows = []
    groups = ["mode", "driver_number", "stint_number", "compound"]
    for _, sub in view.groupby(groups):
        far = sub[sub.gap_s_20 >= CLEAR_AIR_S]
        if far.empty:
            continue
        for close in sub[sub.gap_s_20 < CLEAR_AIR_S].itertuples():
            clear = far.assign(delta=(far.tyre_age-close.tyre_age).abs()).sort_values(["delta", "lap_number"]).iloc[0]
            rows.append(dict(mode=close.mode, driver=close.driver, driver_number=close.driver_number,
                             stint_number=close.stint_number, compound=close.compound, close_lap=close.lap_number,
                             clear_lap=clear.lap_number, age_diff=close.tyre_age-clear.tyre_age,
                             ahead=close.ahead_20, close_gap_s=close.gap_s_20, clear_gap_s=clear.gap_s_20,
                             phase_match=close.phase == clear.phase, brake_delta_s=close.brake_s-clear.brake_s,
                             late_brake_delta_s=close.late_brake_s-clear.late_brake_s,
                             late_throttle_delta_pp=close.late_throttle_pct-clear.late_throttle_pct,
                             **{f"{label}{i}_delta_kph": getattr(close, f"{prefix}_{i}_kph")
                                -clear[f"{prefix}_{i}_kph"] for i in (20, 40, 60, 77)
                                for label, prefix in (("speed", "observed"), ("signed", "error"))},
                             abs77_delta_kph=abs(close.error_77_kph)-abs(clear.error_77_kph),
                             abs_lap_delta_s=abs(close.lap_error_s)-abs(clear.lap_error_s)))
    return pd.DataFrame(rows)


def paired_ranges(matches):
    """Cluster resampling keeps repeated clear comparators in the same driver block."""
    rows = []
    for mode, group in matches.groupby("mode"):
        for metric in [name for name in group if "_delta_" in name]:
            valid = group.dropna(subset=[metric])
            if valid.empty:
                continue
            drivers = valid.groupby("driver_number")[metric].agg(["sum", "count"])
            i = np.random.default_rng(0).integers(len(drivers), size=(10000, len(drivers)))
            boot = drivers["sum"].to_numpy()[i].sum(axis=1)/drivers["count"].to_numpy()[i].sum(axis=1)
            lo, hi = np.quantile(boot, [.025, .975])
            rows.append(dict(mode=mode, pairs=len(valid), drivers=len(drivers), metric=metric,
                             delta=valid[metric].mean(), lower=lo, upper=hi))
    return pd.DataFrame(rows)


def review_errors(detail, section, field, controls):
    """Locate nearby traffic during the largest bin 77 and whole-lap discrepancies."""
    data = annotate(detail, field, controls)
    pairs = match_laps(data)
    sections = section.merge(section_exposure(field), on=[*LAP_KEY, "section"], validate="many_to_one")
    keys = ["mode", *LAP_KEY]
    clocks = sections.merge(data[[*keys, "lap_error_s"]], on=keys, validate="many_to_one")
    clocks["contribution"] = clocks.error_s*np.sign(clocks.lap_error_s)
    leading = clocks.sort_values("contribution", ascending=False).drop_duplicates(keys)
    cols = ["section", "error_s", "gate", "ahead", "gap_s", "near_share", "behind_s", "supported"]
    data = data.merge(leading[[*keys, *cols]].rename(columns={c: "largest_"+c for c in cols}),
                      on=keys, validate="one_to_one")
    data["abs77"] = data.error_77_kph.abs()
    data["abs_lap"] = data.lap_error_s.abs()
    stats = data.groupby(["mode", "exposure"], observed=True).agg(
        laps=("driver", "size"), drivers=("driver", "nunique"), bin77_mae=("abs77", "mean"),
        bin77_bias=("error_77_kph", "mean"), lap_mae_s=("abs_lap", "mean"),
        mean_brake_s=("brake_s", "mean"), top10_77=("bin77_rank", lambda x: (x <= 10).sum()),
        top10_lap=("lap_rank", lambda x: (x <= 10).sum())).reset_index()
    cases = data[(data.bin77_rank <= 10) | (data.lap_rank <= 10)]
    keep = ["mode", "driver", "lap_number", "phase", "compound", "tyre_age", "bin77_rank", "lap_rank",
            "error_20_kph", "error_40_kph", "error_60_kph", "error_77_kph", "t9_error_s", "lap_error_s",
            "brake_s", "late_brake_s", "late_throttle_pct", "late_samples",
            "ahead_20", "gap_s_20", "ahead_m_20", "gap_s_40", "ahead_apex", "gap_s_apex", "ahead_77", "gap_s_77",
            "behind_20", "behind_s_20", "behind_77", "behind_s_77", *["largest_"+c for c in cols]]
    return dict(cases=cases[keep].sort_values(["mode", "bin77_rank"]), exposure=stats, matches=pairs,
                paired_traffic=paired_ranges(pairs), section_traffic=sections)
