"""Barcelona green-lap pace frozen when a car leaves the pits."""

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from ..core import track
from ..laps import LAP_KEY, OUTLIER_FACTOR, TIMING_COLUMNS, reconcile_stints, thirds
from ..models import track_traffic
from ..models.state import max_travel_m
from ..telemetry import moving_fixes
from .race_conditions import exposure
from .stint import confirmed_laps, tyre_transitions

SET = ["driver_number", "stint_number"]
RACE_LAPS = 66


def location_series(location, reference):
    tree = cKDTree(np.c_[reference.x, reference.y])
    series = {}
    for number, fixes in moving_fixes(location).groupby("driver_number"):
        fixes = fixes.sort_values("date").drop_duplicates("date")
        lateral, idx = tree.query(fixes[["x", "y"]].to_numpy() / track.FEED_UNITS_PER_M)
        times = fixes.date.array.as_unit("ns").asi8 / 1e9
        series[number] = (times, reference.s[idx], lateral)
    return series


def rejoin_gap(series, number, cutoff, length):
    """Time since another active car passed the same along-track point. Read no fixes past exit."""
    now = cutoff.timestamp()
    if number not in series:
        return None, None
    t, s, lateral = series[number]
    end = t.searchsorted(now, side="right")
    if end < 2 or now-t[end-1] > 1.5 or lateral[end-1] > 35:
        return None, None
    gate = s[end-1]
    # Advance the last fix to the exit timestamp using the two most recent fixes.
    dt = t[end-1] - t[end-2]
    step = (gate - s[end-2] + length/2) % length - length/2
    if 0 < dt <= 1.5 and 0 <= step <= max_travel_m(dt):
        gate = (gate + step/dt*(now-t[end-1])) % length
    candidates = []
    for other, (t, s, lateral) in series.items():
        if other == number:
            continue
        lo, hi = t.searchsorted(now-100), t.searchsorted(now, side="right")
        if hi-lo < 2 or now-t[hi-1] > 1.5:
            continue
        ts, dist = t[lo:hi], s[lo:hi]
        dt = np.diff(ts)
        step = (np.diff(dist)+length/2) % length - length/2
        to_gate = (gate-dist[:-1]) % length
        crosses = ((to_gate <= step) & (dt > 0) & (dt <= 1.5) & (step > 5*dt)
                   & (step < max_travel_m(dt)) & (lateral[lo+1:hi] < 30))
        if crosses.any():
            i = np.flatnonzero(crosses)[-1]
            candidates.append((now-ts[i]-dt[i]*to_gate[i]/step[i], other))
    return min(candidates) if candidates else (None, None)


def design(rows, categories):
    age = rows.tyre_age.to_numpy()/10
    race = rows.lap_number.to_numpy()/10
    cols = [np.ones(len(rows)), age, race, rows.exposure.to_numpy()]
    penalty = [0., 2., 12., 2.]
    # Unseen compound, team or driver starts at the field estimate. Slopes use 10-lap units.
    for field, shrink in (("team", 2.), ("driver_number", 8.), ("compound", 6.)):
        for value in categories[field]:
            mask = rows[field].eq(value).to_numpy(float)
            cols.append(mask)
            penalty.append(shrink)
            if field == "compound":
                cols.append(mask*age)
                penalty.append(12.)
    return np.column_stack(cols), np.array(penalty)


def fit_pace(train):
    cats = {key: train[key].unique() for key in ("team", "driver_number", "compound")}
    x, penalties = design(train, cats)
    # Fuel/track and tyre-age trends are confounded before the first stops. Regularise
    # towards a nominal 0.03 s/lap fuel benefit with pooled tyre wear learnt from earlier laps.
    prior = np.zeros(x.shape[1])
    prior[2] = -.3
    y = train.lap_time.to_numpy()
    w = np.ones(len(y))
    for _ in range(4):
        coef = np.linalg.solve((x.T*w) @ x + np.diag(penalties), (x.T*w) @ y + penalties*prior)
        err = abs(y-x @ coef)
        scale = max(.15, 1.5*np.median(err))
        w = np.minimum(1., scale/np.maximum(err, .001))
    return cats, coef


def predict(model, rows):
    cats, coef = model
    return design(rows, cats)[0] @ coef


def prior_band(train):
    """Provisional lap band from cross-driver errors available at this exit, without future gaps.

    Returns the 90th percentiles of the absolute error and of each driver's error trend per lap."""
    errors, trends = [], []
    for number, held in train.groupby("driver_number"):
        others = train[train.driver_number.ne(number)]
        if others.driver_number.nunique() < 2:
            continue
        error = held.lap_time-predict(fit_pace(others), held.assign(exposure=others.exposure.mean()))
        errors.extend(abs(error))
        if held.lap_number.nunique() >= 5:
            trends.append(abs(np.polyfit(held.lap_number, error, 1)[0]))
    if not errors:
        return None, 0.
    trend = float(np.quantile(trends, .9, method="higher")) if trends else 0.
    return float(np.quantile(errors, .9, method="higher")), trend


def traffic_memory(train):
    pairs = train.sort_values([*SET, "lap_number"]).copy()
    groups = pairs.groupby(SET)
    prior = groups.exposure.shift()
    adjacent = groups.lap_number.diff().eq(1)
    if adjacent.sum() < 3:
        return 0.
    corr = prior[adjacent].corr(pairs.loc[adjacent, "exposure"])
    return np.clip(corr, 0., .98) if np.isfinite(corr) else 0.


def traffic_weight(train, past_issues):
    """Transfer turn-one proximity to whole-lap exposure, then update from earlier training exits."""
    g = train.dropna(subset=["entry", "exposure"])
    grouped = g.groupby("driver_number")
    x = (g.entry-grouped.entry.transform("mean")).to_numpy()
    y = (g.exposure-grouped.exposure.transform("mean")).to_numpy()
    proxy = np.clip(np.dot(x, y)/max(np.dot(x, x), 1.), 0., 1.)
    if not past_issues:
        return proxy, 0
    prior = train.merge(pd.concat(past_issues, ignore_index=True), on=[*SET, "lap_number"], validate="one_to_one")
    # Each earlier exit gets one vote, even if its set ran many laps. Four equivalent
    # squared-exposure observations regularise the sparse opening stops towards the turn-one proxy.
    grouped = prior.assign(xx=prior.adjustment**2, xy=prior.adjustment*(prior.exposure-prior.usual)).groupby(SET)
    by_set = grouped[["xx", "xy"]].mean()
    return np.clip((4*proxy+by_set.xy.sum())/(4+by_set.xx.sum()), 0., 1.), len(by_set)


def completed_history(session, cutoff, available, observed):
    """An adjacent car's completed in-lap can precede its pit-log timestamp. Rebuild set labels as of exit."""
    completed = session.laps[available.le(cutoff)]
    last = completed.groupby("driver_number").lap_number.max()
    known = session.stints[session.stints.lap_start <= session.stints.driver_number.map(last)]
    pits = session.pit[session.pit.date.le(cutoff)]
    known, _ = reconcile_stints(known, pits, completed)
    sets = tyre_transitions(known, pits)
    control = session.race_control[session.race_control.date.le(cutoff)]
    rows = confirmed_laps(completed, sets, pits, control)
    rows = rows[(rows.lap_number > 1) & ~rows.pit_in & ~rows.pit_out & ~rows.neutralised].dropna(
        subset=["tyre_age", "compound"]).copy()
    rows["team"] = rows.driver_number.map(session.teams)
    rows["available"] = rows.date_start + pd.to_timedelta(rows.lap_time+1.5, unit="s")
    return rows.join(observed, on=LAP_KEY, validate="one_to_one")


def issue(stop, history, train_sets, series, length, teams, acronyms, past_issues):
    # A crossing near the end of a lap may require a second location fix up to 1.5 s later.
    past = history[history.available <= stop.date].copy()
    train = past.merge(train_sets, on=SET, validate="many_to_one")
    typical = train.groupby("driver_number").lap_time.transform("median")
    train = train[train.lap_time.lt(OUTLIER_FACTOR*typical)].copy()
    if train.driver_number.nunique() < 3 or len(train) < 12 or not train.exposure.notna().any():
        return {"reason": "Too few completed training laps at pit exit."}
    driver = stop.driver_number
    first = int(stop.lap_start)
    offsets = np.arange(RACE_LAPS-first+1)
    own = past[past.driver_number.eq(driver)].exposure.dropna()
    usual = own.mean() if len(own) else train.exposure.mean()
    gap, ahead = rejoin_gap(series, driver, stop.date, length)
    train = train.assign(exposure=train.exposure.fillna(train.exposure.mean()))
    weight, prior_exits = traffic_weight(train, past_issues)
    model = fit_pace(train)
    future = pd.DataFrame(dict(lap_number=first+offsets, tyre_age=stop.tyre_age_at_start+offsets,
                               team=teams[driver], driver_number=driver, compound=stop.compound, exposure=usual))
    baseline = predict(model, future)
    expected = np.full(len(future), usual)
    if gap is not None:
        # A slower car ahead can be caught. Only its recent completed training laps can contribute pace.
        recent = train[train.driver_number.eq(ahead)].sort_values("available").tail(3)
        closing = 0. if recent.empty else (recent.lap_time.median()-baseline[0])
        projected_gap = gap - closing*offsets
        # A car that catches the one ahead is taken to pass it, after which usual traffic resumes.
        expected += np.where(projected_gap < 0, 0., traffic_memory(train)**offsets * (exposure(projected_gap)-usual))
    raw = predict(model, future.assign(exposure=expected))
    adjustment = expected-usual
    expected = usual + weight*adjustment
    forecast = predict(model, future.assign(exposure=expected))
    band, trend = prior_band(train)
    # The band widens with laps since exit by the spread of the drivers' error trends.
    radius = [None]*len(offsets) if band is None else np.hypot(band, trend*offsets).tolist()
    return dict(first=first, cutoff=stop.date.isoformat(), gap=gap, ahead=acronyms.get(ahead), usual=usual,
                training=len(train), last_training=train.available.max().isoformat(),
                weight=weight, prior_exits=prior_exits, radius=band, radius_trend=trend,
                compound_laps=int(train.compound.eq(stop.compound).sum()),
                laps={int(n): dict(pace=p, baseline=b, traffic=e, raw=u, adjustment=a, radius=r)
                      for n, p, b, e, u, a, r in
                      zip(future.lap_number, forecast, baseline, expected, raw, adjustment, radius, strict=True)})


def score(rows, total, sets):
    result = dict(eligible_laps=len(total), laps=len(rows), eligible_sets=len(sets),
                  sets=rows.groupby(SET).ngroups, changes=0)
    for name in ("pace", "baseline", "raw"):
        signed = rows[name]-rows.lap_time
        difference = signed.abs()
        changes = []
        for _, g in rows.groupby(SET):
            early, late = thirds(g.lap_number)
            if len(early) >= 3:
                delta = g[g.lap_number.isin(late)][[name, "lap_time"]].median()
                delta -= g[g.lap_number.isin(early)][[name, "lap_time"]].median()
                changes.append(abs(delta[name]-delta.lap_time))
        result[name] = dict(lap=difference.mean(), bias=signed.mean(), change=np.mean(changes) if changes else None)
        result["changes"] = len(changes)
    rows = rows.assign(inside=(rows.baseline-rows.lap_time).abs() <= rows.radius.astype(float),
                       rejoin_error=(rows.traffic-rows.observed).abs(), usual_error=(rows.usual-rows.observed).abs())
    bands = rows.dropna(subset=["radius"])
    result.update(band_laps=len(bands), in_band=int(bands.inside.sum()))
    with_traffic = rows.dropna(subset=["observed"])
    result.update(traffic_laps=len(with_traffic), traffic_error=with_traffic.rejoin_error.mean(),
                  history_error=with_traffic.usual_error.mean())
    since = pd.cut(rows.since, [0, 5, 10, 20, RACE_LAPS], labels=["1–5", "6–10", "11–20", "21+"])
    result["by_since"] = [dict(since=str(k), laps=len(g), in_band=int(g.inside.sum()),
                               band_laps=int(g.radius.notna().sum()), traffic_laps=int(g.observed.notna().sum()),
                               traffic_error=g.rejoin_error.mean(), history_error=g.usual_error.mean())
                          for k, g in rows.groupby(since, observed=True)]
    return result


def study(session, selected):
    stints, _ = reconcile_stints(session.stints, session.pit, session.laps)
    sets = tyre_transitions(stints, session.pit)
    train_sets = selected.loc[selected.split.eq("train"), SET].drop_duplicates()
    timed = session.laps.rename(columns=TIMING_COLUMNS).dropna(subset=["date_start", "lap_time"])
    timed = timed[[*LAP_KEY, "date_start", "lap_time"]].copy()
    # Fixed circuit outline is available before the race and independent of the held-out drivers.
    circuit = session.circuit
    ref = track.build(circuit.name, circuit.outline.x, circuit.outline.y)
    tree = cKDTree(np.c_[ref.x, ref.y])
    idx = tree.query(circuit.corners[["x_m", "y_m"]])[1]
    corners = dict(zip(circuit.corners.number, ref.s[idx]/ref.length, strict=True))
    gaps = track_traffic.corner_gaps(session.location, timed, ref, corners)
    exp = gaps.assign(exposure=exposure(gaps.corner_gap)).groupby(LAP_KEY).exposure.agg(["count", "mean"])
    observed = exp["mean"].where(exp["count"] >= len(corners)/2).rename("exposure").to_frame()
    entry = gaps.loc[gaps.corner.eq(1)].set_index(LAP_KEY).corner_gap
    observed["entry"] = exposure(entry)
    available = session.laps.date_start + pd.to_timedelta(session.laps.lap_duration+1.5, unit="s")
    series = location_series(session.location, ref)
    issued, scored, past_issues = {}, [], []
    training_keys = set(train_sets.itertuples(index=False, name=None))
    post = sets[sets.stint_number.gt(1)]
    for stop in post.sort_values("date").itertuples():
        number, stint = stop.driver_number, stop.stint_number
        if pd.isna(stop.date):
            item = {"reason": "The reported tyre change has no matching pit exit."}
        elif pd.isna(stop.compound) or pd.isna(stop.tyre_age_at_start):
            item = {"reason": "Compound or starting tyre age unavailable."}
        else:
            history = completed_history(session, stop.date, available, observed)
            item = issue(stop, history, train_sets, series, ref.length, session.teams, session.acronyms, past_issues)
        issued.setdefault(session.acronyms[number], {})[int(stint)] = item
        if "laps" not in item:
            continue
        if (number, stint) in training_keys:
            past_issues.append(pd.DataFrame(
                [{"driver_number": number, "stint_number": stint, "lap_number": n, "usual": item["usual"],
                  "adjustment": v["adjustment"]} for n, v in item["laps"].items()]))
        # Attach measurements only after issuing every forecast lap through the scheduled finish.
        actual = selected[selected.driver_number.eq(number) & selected.stint_number.eq(stint)].join(
            observed.exposure, on=LAP_KEY, validate="one_to_one")
        for r in actual.itertuples():
            point = item["laps"][int(r.lap_number)]
            point.update(actual=r.lap_time, observed=r.exposure)
            scored.append(dict(driver_number=number, stint_number=stint, lap_number=r.lap_number, split=r.split,
                               early=stint == 2 and stop.lap_start < 17, lap_time=r.lap_time,
                               since=r.lap_number-item["first"], usual=item["usual"], **point))
        # The stored display ends with the set on the pit-log timeline. No such boundary enters the issued forecasts.
        end = int(stop.lap_end)
        item["laps"] = {n: v for n, v in item["laps"].items() if n <= end}
    rows = pd.DataFrame(scored)
    scores = {}
    for split in ("driver", "stint"):
        total = selected[selected.split.eq(split)]
        eligible = total.loc[total.stint_number.gt(1), SET].drop_duplicates()
        scores[split] = score(rows[rows.split.eq(split)], total, eligible)
        scores[split]["opening"] = int(total.stint_number.eq(1).sum())
    early = post[post.stint_number.eq(2) & post.lap_start.lt(17)]
    early_laps = selected.merge(early[SET], on=SET, validate="many_to_one")
    scores["early_all"] = score(rows[rows.early], early_laps, early)
    held = early_laps[early_laps.split.ne("train")]
    scores["early_held"] = score(rows[rows.early & rows.split.ne("train")], held, held[SET].drop_duplicates())
    scores["early_all"]["issued"] = sum("laps" in issued[session.acronyms[r.driver_number]][int(r.stint_number)]
                                        for r in early.itertuples())
    return dict(sets=issued, scores=scores)
