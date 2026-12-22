"""Forecast T9 braking and throttle to bin 77 and field headways from lap start."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import lsq_linear

from ..core.track import Registration
from ..laps import LAP_KEY
from ..models.pace import CLEAR_AIR_S
from ..session import Session
from ..sim.stint_state import CarState
from ..telemetry import moving_fixes
from .barcelona_fp2 import FP2
from .driver_lines import fit_car, prepare
from .sensors import t9_edges
from .turn9_actions import target_profile
from .turn9_approach import DEST
from .turn9_controls import key, overlap, prepare_job
from .turn9_stint import KNOWN, STINT, audit_transition, solve, trace_path
from .turn9_tyres import forecast_inputs

OUT = STINT/"closing"
MODES = ("late", "traffic", "both")
CONTROL = "keep_pedal"


def locate(frame, start, length, *, robust=False):
    """Advance a moving opponent to the cutoff using only supported fixes strictly before it."""
    j = frame.date.searchsorted(start)
    if j < 2:
        return None
    recent = frame.iloc[max(j-5, 0):j]
    age = (start-recent.date.iloc[-1]).total_seconds()
    dt = np.diff((recent.date-start).dt.total_seconds())
    ds = np.diff(np.unwrap(recent.s, period=length))
    if age > .8 or abs(recent.offset.iloc[-1]) > 14. or not 0 < dt[-1] <= .8:
        return None
    valid = (dt > 0) & (dt <= .8) & (ds > 5*dt) & (ds < 110*dt)
    if valid[-1]:
        velocity = ds[valid].sum()/dt[valid].sum()
        return (recent.s.iloc[-1]+velocity*age) % length, velocity, age
    if not robust or len(recent) < 4 or np.any((dt <= 0.) | (dt > .8)) or abs(recent.offset).max() > 14.:
        return None
    # A single short feed interval can imply impossible speed. Estimate motion from the
    # median of pairwise slopes across recent fixes and reject inconsistent straight-line fits.
    t = (recent.date-start).dt.total_seconds().to_numpy()
    s = np.unwrap(recent.s, period=length)
    a, b = np.triu_indices(len(t), 1)
    velocity = np.median((s[b]-s[a])/(t[b]-t[a]))
    position = np.median(s-velocity*t)
    if not 5. < velocity < 110. or np.max(abs(s-(position+velocity*t))) > 15.:
        return None
    return position % length, velocity, age


def field_profiles(hist, i):
    """Shrink each rival's three latest completed speed traces toward recent field pace."""
    valid = (hist.finish < hist.start[i]-1.) & (hist.start < hist.start[i])
    prior = hist.controls[valid, 0]
    drivers = hist.driver[valid]
    pooled = np.nanmedian(prior[-30:], axis=0)
    good = np.isfinite(pooled)
    nodes = np.arange(len(pooled))
    pooled = np.interp(nodes, nodes[good], pooled[good], period=len(nodes))
    result = {None: gaussian_filter1d(pooled, 2., mode="wrap")}
    for number in np.unique(drivers):
        recent = prior[drivers == number][-3:]
        speed = (pooled+np.nansum(recent, axis=0))/(1.+np.isfinite(recent).sum(axis=0))
        result[number] = gaussian_filter1d(speed, 2., mode="wrap")
    return result


def progress_clock(stations, speed):
    """Arrival time from the line at each station of a free-running speed forecast."""
    if np.any(np.diff(stations) <= 0) or not np.isfinite(speed).all() or np.any(speed <= 0):
        raise ValueError("invalid approach profile")
    return np.r_[0., np.cumsum(2.*np.diff(stations)/(speed[1:]+speed[:-1]))]


def forecast_field(lap, fixes, names, profiles, stations, ego, length, marker, *, robust=False):
    """Project nearby cars to T9, with correlated timing uncertainty and one leader per draw."""
    t = progress_clock(stations, ego)
    eta = np.interp(marker, stations, t)
    entry = np.interp(marker, stations, ego)
    rng = np.random.default_rng([lap.driver_number, lap.lap_number, 9])
    draws = 1024
    shared = rng.normal(0., .65, draws)
    candidates, gaps, closing = [], [], []
    for number, frame in sorted(fixes.items()):
        if number == lap.driver_number:
            continue
        latest = locate(frame, lap.date_start, length, robust=robust)
        if latest is None:
            continue
        here, speed, age = latest
        # Allow a car just behind to pass. Exclude opponents already beyond this turn.
        if here > length-450.:
            here -= length
        if not -450. <= here < marker:
            continue
        v = profiles.get(number, profiles[None])
        clock = progress_clock(stations, v)
        at = np.interp(marker, stations, clock)
        elapsed = np.interp(here, stations, clock) if here >= 0 else here/v[0]
        typical = np.interp(here % length, stations, v)
        # A local pace discrepancy decays over a few seconds, without extrapolating it a full lap.
        delay = 3.*np.clip(1.-speed/typical, -.3, .8)
        mean = eta-(at-elapsed+delay)
        uncertainty = np.clip(.014*(at-elapsed)+.4*abs(delay), .3, 1.7)
        gap = mean+shared+rng.normal(0., uncertainty, draws)
        # An attempted pass of an existing leader need not be complete at the corner.
        blocked = (here > 0.) & (gap < 0.) & (gap > -1.) & (rng.random(draws) < .5)
        gap[blocked] = .30
        relative = entry-np.interp(at+gap, clock, v)
        gaps.append(np.where(gap >= 0., gap, np.inf))
        closing.append(relative)
        candidates.append(dict(opponent=names[number], start_m=here, speed_ms=speed,
                               age_s=age, free_gap_s=mean, personal=number in profiles))
    summary = dict(eta_s=eta, candidates=len(candidates), p_close=0., predicted_ahead=None,
                   gap_s=np.nan, closing_ms=np.nan, expected_drop_ms=0.)
    if not candidates:
        return summary, candidates
    nearest = np.argmin(gaps, axis=0)
    gap = np.min(gaps, axis=0)
    approach = np.array(closing)[nearest, np.arange(draws)]
    ahead = np.isfinite(gap)
    near = gap < CLEAR_AIR_S
    # Remove one third of the positive closing speed for close encounters, capped at 4 m/s.
    summary.update(p_close=near.mean(), expected_drop_ms=np.mean(near*np.clip(approach/3., 0., 4.)))
    for j, row in enumerate(candidates):
        seen = ahead & (nearest == j)
        row.update(p_ahead=seen.mean(), p_close=(near & seen).mean(),
                   gap_s=np.median(gap[seen]) if seen.any() else np.nan,
                   closing_ms=np.median(approach[seen]) if seen.any() else np.nan)
    if ahead.any():
        best = max(candidates, key=lambda r: r["p_ahead"])
        summary.update(predicted_ahead=best["opponent"], gap_s=best["gap_s"], closing_ms=best["closing_ms"])
    return summary, candidates


def forecasts(model, session, grid, laps, hist, stations, answer, histories, *, robust=False):
    """Build the lap-start traffic file without using any target-lap crossings or control labels."""
    ref = model.reference
    loc = moving_fixes(session.location).sort_values("date").copy()
    along, loc["offset"] = Registration.identity().project(ref, loc.x, loc.y, feed=True)
    loc["s"] = ref.lap_distance(along)
    fixes = {n: part.drop_duplicates("date") for n, part in loc.groupby("driver_number")}
    names = session.drivers.set_index("driver_number").name_acronym.to_dict()
    marker = t9_edges(model)[20]
    rows, scenarios = [], []
    for lap in laps.merge(answer[[*LAP_KEY, "i"]], on=LAP_KEY, validate="one_to_one").itertuples():
        ego = np.interp(stations, grid.ref_m, histories[key(lap)][0][0], period=ref.length)
        base = field_profiles(hist, lap.i)
        summary, others = forecast_field(lap, fixes, names, base, stations, ego, ref.length, marker, robust=robust)
        info = dict(driver_number=lap.driver_number, lap_number=lap.lap_number, driver=lap.driver)
        rows.append(dict(**info, **summary))
        scenarios.extend(dict(**info, **row) for row in others)
    return pd.DataFrame(rows), pd.DataFrame(scenarios)


def late_fit(train, observations, edges):
    """Fit effective wheel effort from training-bin energy loss and simulated resistance."""
    if not train.split.eq("train").all() or not observations.split.eq("train").all():
        raise ValueError("calibration requires training laps only")
    bins = observations.query("section == 'T9' and 41 <= bin <= 77").sort_values("bin").groupby(LAP_KEY)
    patterns, rows = [], []
    for lap in train.itertuples():
        obs = bins.get_group((lap.driver_number, lap.lap_number))
        if not np.array_equal(obs.bin, np.arange(41, 78)):
            raise ValueError("missing late training bins")
        tr = pd.read_parquet(trace_path(lap, "train"))
        s, v = tr.ref_m.to_numpy(), tr.speed_ms.to_numpy()
        path = .5*(v[1:]+v[:-1])*tr.dt_s.to_numpy()[:-1]
        mass = tr.mass_kg.to_numpy()[:-1]
        resistance = tr.net_kn.to_numpy()[:-1]*path-.0005*mass*np.diff(v**2)
        brake = obs.brake.to_numpy()
        throttle = obs.throttle.to_numpy()/100.
        patterns.append(np.stack([brake, throttle, throttle*(1.-brake)]))
        for a, b in ((40, 50), (50, 60), (60, 70), (70, 77)):
            w = overlap(s, edges[a], edges[b])
            dist = w@path
            sl = slice(a-40, b-40)
            # The observed bin file uses an 803 kg reference for kinetic energy.
            loss = obs.observed_loss_kj.to_numpy()[sl].sum()*np.average(mass, weights=w)/803.
            rows.append([1., -brake[sl].mean(), (throttle*(1.-brake))[sl].mean(), (w@resistance-loss)/dist])
    samples = np.array(rows)
    if not np.isfinite(samples).all():
        raise ValueError("unsupported pedal or energy data")
    fit = lsq_linear(samples[:, :3], samples[:, 3], bounds=([-2., 0., 0.], [2., 8., 9.]))
    if not fit.success:
        raise ValueError("late wheel effort fit failed")
    return np.array(patterns), fit.x


def late_profile(lap, train, patterns, probability, prior, centres, grid, length):
    """Mix earlier brake and lift continuations with the driver's completed-lap pedal history."""
    weights = np.exp(-np.abs(train.tyre_age.to_numpy()-lap.tyre_age)/6.)
    weights *= np.where(train.compound == lap.compound, 1., .5)
    weights *= np.where(train.driver_number == lap.driver_number, 2., 1.)
    brake = train.phase.eq("brake").to_numpy()
    prediction = np.zeros_like(patterns[0])
    for mask, prob in ((brake, probability), (~brake, 1.-probability)):
        prediction += prob*np.average(patterns[mask], axis=0, weights=weights[mask])
    throttle, flag = [np.interp(centres, grid.ref_m, a, period=length) for a in prior[1:]]
    personal = np.stack([flag, throttle, throttle*(1.-flag)])
    return .5*(prediction+personal)


def targets(seed, edges, force, coverage, late, drop_ms, correction):
    """Add traffic work before 40 and combine late effort on shared, partly covered grid steps."""
    s = seed.ref_m.to_numpy()
    mass = np.interp(edges[[20, 40]].mean(), s, seed.mass_kg)
    squared = np.interp(edges[40], s, seed.speed_ms**2)-2000*correction/mass
    if not 0 <= drop_ms < np.sqrt(squared):
        raise ValueError("invalid traffic speed adjustment")
    work = .0005*mass*(squared-(np.sqrt(squared)-drop_ms)**2) if drop_ms else 0.
    effort = (force-work/(edges[40]-edges[20]))*coverage
    total = coverage.copy()
    if late is not None:
        if np.shape(late) != (37,) or not np.isfinite(late).all():
            raise ValueError("expected one wheel effort for each of bins 41 to 77")
        shares = np.array([overlap(s, edges[j], edges[j+1]) for j in range(40, 77)])
        total[:-1] += shares.sum(axis=0)
        effort[:-1] += late@shares
    if np.any(total > 1.+1.e-8):
        raise ValueError("overlapping pedal windows")
    goal = np.divide(effort, total, out=np.zeros_like(total), where=total > 0)
    return goal, np.clip(total, 0., 1.), correction+work



def build(model, car, grid, laps, hist, stations, answer, histories, *, robust=False):
    """Freeze both interventions before evaluation. Only training laps supply new pedal labels."""
    folder = OUT/"robust" if robust else OUT
    folder.mkdir(exist_ok=True, parents=True)
    edges = t9_edges(model)
    train = laps[laps.split == "train"]
    test = laps.loc[laps.split == "test", [*KNOWN, "date_start"]].copy()
    traffic, candidates = forecasts(model, Session(FP2), grid, test, hist, stations, answer, histories, robust=robust)
    observed = pd.read_parquet(STINT/"sections/observed.parquet", filters=[("split", "==", "train")])
    patterns, coefficients = late_fit(train, observed, edges)
    print("Late response (kN)", coefficients, flush=True)
    plans = pd.read_csv(DEST/"plans.csv").query("mode == 'both'")
    saved = pd.read_csv(STINT/"actions.csv", usecols=[*LAP_KEY, "predicted"])
    inputs = test.merge(traffic, on=[*LAP_KEY, "driver"], validate="one_to_one")
    inputs = inputs.merge(saved, on=LAP_KEY, validate="one_to_one").merge(plans, on=LAP_KEY, validate="one_to_one")
    if len(inputs) != len(test):
        raise ValueError("missing plans")
    centres = .5*(edges[40:77]+edges[41:78])
    data, profiles = {}, []
    for lap in inputs.itertuples():
        seed = pd.read_parquet(trace_path(lap, "state"))
        prior, _ = histories[key(lap)]
        flag, throttle, powered = late_profile(lap, train, patterns, lap.prob, prior, centres,
                                               grid, model.reference.length)
        late = coefficients[0]-coefficients[1]*flag+coefficients[2]*powered
        force, coverage = target_profile(lap._asdict(), seed, edges, car)
        profiles.append(pd.DataFrame(dict(driver_number=lap.driver_number, lap_number=lap.lap_number,
                                           bin=np.arange(41, 78), ref_m=centres, brake_probability=flag,
                                           throttle_pct=throttle*100., target_kn=late)))
        data[key(lap)] = {}
        for mode in MODES:
            drop = lap.expected_drop_ms if mode != "late" else 0.
            result = targets(seed, edges, force, coverage, late if mode != "traffic" else None, drop, lap.predicted)
            data[key(lap)][mode] = result
    traffic.to_csv(folder/"forecast.csv", index=False)
    candidates.to_csv(folder/"opponents.csv", index=False)
    pd.concat(profiles).to_csv(folder/"controls.csv", index=False)
    if robust and (folder/"controls.csv").read_bytes() != (OUT/"controls.csv").read_bytes():
        raise ValueError("late controls changed since the first trial")
    return data


def driver_run(job):
    """Carry separate tyre, fuel and charge histories for each driver and intervention."""
    model, car, grid, records, mode, plans, folder = job
    previous = None
    for lap in records.itertuples():
        start = CarState.start(lap, previous, initial_kg=35., initial_mj=car.rules["power_unit"]["energy_store_mj"]/2)
        seed = pd.read_parquet(trace_path(lap, "state"))
        history, (force, weight, correction) = plans[key(lap)]
        local = grid.assign(target_kn=force, effort_weight=weight)
        tr = solve(lap, model, car, local, start, history, seed, correction)
        previous = audit_transition(lap, tr, previous, car)
        tr.assign(target_kn=force, effort_weight=weight).to_parquet(folder/f"{key(lap)}-{mode}.parquet", index=False)
        print("Solved", mode, key(lap), flush=True)


def run(model, car, grid, laps, hist, stations, answer, histories, *, workers=5, resume=False, robust=False):
    folder = OUT/"robust" if robust else OUT
    data = build(model, car, grid, laps, hist, stations, answer, histories, robust=robust)
    jobs = []
    for _, records in laps.loc[laps.split == "test", KNOWN].groupby("driver_number"):
        records = records.sort_values("lap_number")
        for mode in (MODES[1:] if robust else MODES):
            plans = {key(row): (histories[key(row)], data[key(row)][mode]) for row in records.itertuples()}
            if resume and all((folder/f"{k}-{mode}.parquet").is_file() for k in plans):
                continue
            jobs.append((model, car, grid, records, mode, plans, folder))
    failures = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        work = {pool.submit(driver_run, job): job for job in sorted(jobs, key=lambda j: -len(j[3]))}
        for future in as_completed(work):
            job = work[future]
            try:
                future.result()
            except (ValueError, RuntimeError, AssertionError) as exc:
                failures.append((job[4], job[3].driver.iloc[0], str(exc)[-450:]))
                print("Failed", failures[-1], flush=True)
    if failures:
        raise RuntimeError(failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--resume", action="store_true", help="reuse complete histories with unchanged inputs")
    parser.add_argument("--score-only", action="store_true")
    parser.add_argument("--plot", action="store_true")
    parser.add_argument("--robust", action="store_true", help="repeat the two traffic arms with a position fallback")
    args = parser.parse_args()
    model, car = fit_car(0)
    laps = pd.read_csv(STINT/"inputs.csv", parse_dates=["date_start"])
    if not args.score_only:
        grid, idx = prepare_job(model, car)
        hist, stations, answer, *_ = prepare(Session(FP2), model)
        histories = forecast_inputs(model, grid, idx, laps)
        run(model, car, grid, laps, hist, stations, answer, histories, workers=args.workers,
            resume=args.resume, robust=args.robust)
    from .turn9_follow_scores import plot, score
    folder = OUT/"robust" if args.robust else OUT
    results = score(model, car, laps, folder)
    if args.plot:
        plot(results, folder)


if __name__ == "__main__":
    main()
