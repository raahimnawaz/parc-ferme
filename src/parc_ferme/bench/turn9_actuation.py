"""T9 actuator and sideslip trials on the same 55 driver forecasts."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import pandas as pd

from ..sim.stint_state import CarState
from .driver_lines import fit_car
from .sensors import t9_edges
from .turn9_actions import target_profile
from .turn9_approach import DEST
from .turn9_controls import key, prepare_job
from .turn9_stint import KNOWN, STINT, audit_transition, solve, trace_path
from .turn9_tyres import forecast_inputs

OUT = STINT/"actuation"
TRIALS = ("release", "decay", "regen", "friction", "slip", "all")
CONTROL = "keep_pedal"
RELEASE_S = .240  # median interior sampling interval on earlier laps, used as a sensitivity
TORQUE_S = .100
PRESSURE_S = .060
COAST_KW = 60.
FRONT_SHARE = .60


def throttle(t, off, ramp, lag):
    """Unit command ending at off, then a first-order torque response with unit initial value."""
    if ramp < 0. or lag < 0.:
        raise ValueError("negative time constant")
    t = np.asarray(t)
    if not ramp:
        command = (t < off).astype(float)
        return command, np.exp(-np.maximum(t-off, 0.)/lag) if lag else command
    elapsed = np.clip(t-off+ramp, 0., ramp)
    command = 1.-elapsed/ramp
    if not lag:
        return command, command
    response = command-lag/ramp*np.expm1(-elapsed/lag)
    return command, response*np.exp(-np.maximum(t-off, 0.)/lag)


def pressure(t, onset, duration, tau):
    """Response to a rectangular brake command, including the decay after release."""
    if duration < 0 or tau < 0:
        raise ValueError("invalid brake pulse")
    elapsed = np.maximum(t-onset, 0.)
    if not tau:
        return ((t >= onset) & (elapsed < duration)).astype(float)
    return -np.expm1(-np.minimum(elapsed, duration)/tau)*np.exp(-np.maximum(elapsed-duration, 0.)/tau)


def actuation(seed, edges, car, plan, mode):
    """Integrate separate commands over the portion of each MPCC step in bins 21–40."""
    if mode not in (*TRIALS, CONTROL):
        raise ValueError("unrecognised trial")
    active = set(TRIALS[:-1]) if mode == "all" else {mode}
    a, b = edges[[20, 40]]
    s = seed.ref_m.to_numpy()
    force, cover = target_profile(plan, seed, edges, car)
    result = dict(target_kn=force, effort_weight=cover)
    if "slip" in active:
        # 5 degrees encloses all 28 earlier 21–40 peaks. Relax toward the T9 apex.
        bounds = np.interp(s, [edges[0]-30., edges[0], b, edges[50], edges[77], edges[-1]],
                           [.45, np.deg2rad(5.), np.deg2rad(5.), np.deg2rad(7.5), np.deg2rad(7.5), .45])
        result["beta_cap_rad"] = bounds
    if mode in ("slip", CONTROL):
        return result
    clock = np.r_[0., seed.dt_s.to_numpy()[:-1].cumsum()]
    action = plan["choice"]
    off = np.interp(a+plan[action+"_off_m"], s, clock)
    onset = np.interp(a+plan["brake_onset_m"], s, clock)
    duration = plan["brake_duration_s"] if action == "brake" else 0.
    idx = np.flatnonzero(cover > 0)
    left, right = np.maximum(s[idx], a), np.minimum(s[idx+1], b)
    station = left[:, None]+(right-left)[:, None]*(np.arange(128)+.5)/128
    t = np.interp(station, s, clock)
    cmd, delivered = throttle(t, off, RELEASE_S if "release" in active else 0.,
                              TORQUE_S if "decay" in active else 0.)
    speed = seed.speed_ms.to_numpy()
    v = .5*(speed[idx]+speed[idx+1])[:, None]
    drive = car.driveline_eff*car.ice_w/1000/v
    pedal = plan["brake_force_kn"]*pressure(t, onset, duration, 0.)
    # Reserve the nominal rear share for regeneration. Friction supplies the balance.
    # Coast harvesting replaces part of the brake request if both occur at the same time.
    regen = np.zeros_like(t)
    if "regen" in active:
        regen = np.minimum(car.mguk_w/1000/v, np.maximum(COAST_KW*(1.-delivered)/v, (1.-FRONT_SHARE)*pedal))
    hydraulic = np.maximum(0., pedal-regen)
    if "friction" in active:
        effective = plan["brake_force_kn"]*pressure(t, onset, duration, PRESSURE_S)
        residual = np.maximum(0., plan["brake_force_kn"]-regen)
        hydraulic = effective*residual/max(1.e-9, plan["brake_force_kn"])
    # Preserve the original step-integrated schedule exactly when a component is unchanged.
    change = drive*(delivered-(t < off))-hydraulic-regen+pedal
    force[idx] += change.mean(axis=1)
    braking = np.maximum(-force[idx], 0.)
    if "regen" in active or "friction" in active:
        request = np.zeros_like(force)
        # Mechanical-only uses the normal rear recovery policy. A specified regen request
        # goes to the rear first. Friction braking then uses the nominal axle split.
        rear = np.minimum(regen.mean(axis=1), braking)
        request[idx] = -FRONT_SHARE*(braking-rear)
        result["front_effort_kn"] = request
        if "regen" in active:
            cap = np.full_like(force, car.mguk_w/1000)
            cap[idx] = (1.-cover[idx])*cap[idx]+cover[idx]*rear*v[:, 0]
            result["regen_limit_kw"] = cap
    for name, values in (("throttle_request", cmd), ("drive_response", delivered),
                         ("regen_request_kn", regen), ("friction_request_kn", hydraulic)):
        series = np.zeros_like(force)
        series[idx] = values.mean(axis=1)
        result[name] = series
    return result


def driver_run(job):
    model, car, grid, records, inputs, mode = job
    edges = t9_edges(model)
    previous = None
    for lap in records.itertuples():
        start = CarState.start(lap, previous, initial_kg=35., initial_mj=car.rules["power_unit"]["energy_store_mj"]/2)
        seed = pd.read_parquet(trace_path(lap, "state"))
        history, plan, correction = inputs[key(lap)]
        targets = actuation(seed, edges, car, plan, mode)
        local = grid.assign(**targets)
        tr = solve(lap, model, car, local, start, history, seed, correction)
        previous = audit_transition(lap, tr, previous, car)
        if "beta_cap_rad" in targets and (np.abs(tr.beta_rad) > targets["beta_cap_rad"]+1.e-6).any():
            raise ValueError("sideslip exceeds limit")
        tr.assign(**targets).to_parquet(OUT/f"{key(lap)}-{mode}.parquet", index=False)
        print("Solved", mode, key(lap), flush=True)


def run(model, car, laps, workers, resume=False, modes=TRIALS):
    OUT.mkdir(parents=True, exist_ok=True)
    grid, idx = prepare_job(model, car)
    field = laps[laps.split == "test"]
    histories = forecast_inputs(model, grid, idx, field)
    plans = {key(r): r._asdict() for r in pd.read_csv(DEST/"plans.csv").query("mode == 'both'").itertuples()}
    corrections = {key(r): r.predicted for r in pd.read_csv(STINT/"actions.csv").itertuples()}
    jobs = []
    for _, records in field[KNOWN].groupby("driver_number"):
        records = records.sort_values("lap_number")
        keys = [key(lap) for lap in records.itertuples()]
        inputs = {k: (histories[k], plans[k], corrections[k]) for k in keys}
        for mode in modes:
            if resume and all((OUT/f"{k}-{mode}.parquet").is_file() for k in keys):
                continue
            jobs.append((model, car, grid, records, inputs, mode))
    failed = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(driver_run, job): job for job in sorted(jobs, key=lambda j: -len(j[3]))}
        for task in as_completed(pending):
            job = pending[task]
            try:
                task.result()
            except (ValueError, RuntimeError, AssertionError) as exc:
                failed.append((job[-1], job[3].driver.iloc[0]))
                print("Failed", failed[-1], str(exc)[-500:], flush=True)
    if failed:
        raise RuntimeError(f"failed histories: {failed}")


def main():
    from .turn9_actuation_scores import plot, score

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume", action="store_true", help="reuse complete histories with identical inputs")
    parser.add_argument("--score-only", action="store_true")
    parser.add_argument("--plot", action="store_true")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    model, car = fit_car(0)
    laps = pd.read_csv(STINT/"inputs.csv", parse_dates=["date_start"])
    if not args.score_only:
        run(model, car, laps, args.workers, args.resume)
    files = score(model, car, laps)
    if args.plot:
        plot(files)


if __name__ == "__main__":
    main()
