"""Paired Barcelona MPCC replays using S3 team fits, the S6 wear model and transient tyre temperatures."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ..laps import LAP_KEY
from ..models import grip, tyres
from ..models.track_traffic import corner_gaps
from ..session import Session
from ..sim.barcelona import BACKTEST_DIR, BURN_KG_PER_LAP, RACE, load_setup
from ..sim.barcelona_backtest import split_laps
from ..sim.driver_line import solve_tyre_lap
from ..sim.roll import Roll
from ..sim.tyre_state import Tyres, TyreState
from ..telemetry import placed_samples
from .barcelona_fp2 import FP2, eligible_stints
from .driver_lines import fit_car, prepare
from .sensors import FOLDER, t9_edges
from .turn9_controls import (
    OUT,
    PACE,
    carry_work,
    engine_work,
    fit_correction,
    gate_target,
    key,
    mass_profile,
    prediction,
    prepare_job,
    prior,
    shaft_mj_per_kg,
    warm_start,
    wheel_balance,
)

RESULTS = FOLDER/"tyres"
BASE_MODES = ("team", "wear", "predict")
HEAT_MODES = ("thermal", "forward", "coupled", "forecast")
FORECAST_MODES = ("predict", "forward", "forecast")
COUPLED_MODES = ("coupled", "forecast")
MODES = BASE_MODES + HEAT_MODES


def train_wear(model, car):
    """S6 response on the same Sunday training split and reference as the two-track seed."""
    session = Session(RACE)
    train = split_laps(session).query("split == 'train'")
    samples = placed_samples(session.car_data, session.location, train, model.reference)
    minima = grip.grip_limited(grip.corner_minima(samples, model.corner_fraction))
    speeds = minima.groupby("corner").v.median()
    aero = grip.aero_share(speeds, car.mu, car.cla_corner, car.mass, car.rho)
    shares = pd.Series(aero, index=speeds.index)
    markers = {n: model.corner_fraction[n] for n in shares.index}
    gaps = corner_gaps(session.location, train, model.reference, markers)
    minima = minima.merge(gaps, on=[*LAP_KEY, "corner"], how="left", validate="one_to_one")
    panel, _ = tyres.lap_grip(train, minima, shares, BURN_KG_PER_LAP/car.mass)
    return tyres.fit_wear(panel), panel


def tyre_terms(wear, panel, laps):
    """Only the compound, age and car-by-compound slope enter. S3 supplies the car level."""
    def terms(rows):
        start = len(wear.drivers)
        levels = dict(zip(wear.compounds, np.r_[0., wear.beta[start:start+len(wear.compounds)-1]], strict=True))
        slopes = dict(zip(wear.sets, wear.random[:len(wear.sets)], strict=True))
        rate = rows.compound.map(wear.wear_rates()).to_numpy()
        if not np.isfinite(rate).all():
            raise ValueError("S6 has no observations for this compound")
        matches = [(r.driver, r.compound) for r in rows.itertuples()]
        rate = rate-np.array([slopes.get(pair, 0.) for pair in matches])
        return rows.compound.map(levels).to_numpy(), rate, [pair in slopes for pair in matches]

    levels, rates, _ = terms(panel)
    centre = np.median(levels-rates*panel.tyre_age.to_numpy())
    levels, rates, personal = terms(laps)
    return laps.assign(wear_rate=rates, log_fresh=levels-centre, personal_wear=personal)


def inputs(model, car):
    raw = pd.read_csv(OUT/"inputs.csv", parse_dates=["date_start"])
    wear, panel = train_wear(model, car)
    test = lap_inputs(raw.loc[raw.split == "test"].copy(), wear, panel)
    RESULTS.mkdir(exist_ok=True)
    test.to_csv(RESULTS/"inputs.csv", index=False)
    panel.to_csv(RESULTS/"training.csv", index=False)
    print(len(panel), "training laps", wear.wear_rates(), flush=True)
    return test, fit_correction(raw)


def lap_inputs(laps, wear, panel, *, require_time=True):
    test = tyre_terms(wear, panel, laps)
    calibration, _, _ = load_setup(BACKTEST_DIR/"setup.npz")
    team = np.array([calibration.teams[name] for name in test.team_name])
    test["team_mu"], test["team_cla"] = np.exp(team.T/100)
    session = Session(FP2)
    history, _ = eligible_stints(session)
    history["finish"] = history.date_start+pd.to_timedelta(history.lap_time, unit="s")
    prior_times, counts = [], []
    for lap in test.itertuples():
        previous = history[(history.driver_number == lap.driver_number) & (history.finish <= lap.date_start)]
        if previous.empty and require_time:
            raise ValueError("driver has no completed laps")
        recent = previous.sort_values("finish").tail(3)
        prior_times.append(recent.lap_time.median() if len(recent) else np.nan)
        counts.append(len(previous))
    test["previous_s"], test["history_n"] = prior_times, counts
    weather = session.weather[["date", "track_temperature", "air_temperature"]].sort_values("date")
    test["date_start"] = test.date_start.dt.as_unit(weather.date.dt.unit)
    test = pd.merge_asof(test.sort_values("date_start"), weather, left_on="date_start", right_on="date",
                         direction="backward")
    if test[["track_temperature", "air_temperature"]].isna().any().any():
        raise ValueError("no prior track weather")
    return test


def initial_state(lap, previous, state):
    if (previous is not None and previous.driver_number == lap.driver_number
            and previous.stint_number == lap.stint_number and previous.compound == lap.compound
            and lap.lap_number == previous.lap_number+1 and lap.tyre_age == previous.tyre_age+1):
        return state
    return TyreState()


def parameters(car, lap, mode, state):
    if mode not in MODES or (mode in HEAT_MODES and state is None):
        raise ValueError("invalid simulation mode or missing tyre state")
    vehicle = replace(car, mu=car.mu*lap.team_mu, cla_corner=car.cla_corner*lap.team_cla)
    if mode == "team":
        return vehicle, None
    return vehicle, Tyres(lap.tyre_age, lap.log_fresh, lap.wear_rate, lap.air_temperature,
                          lap.track_temperature, state if mode in HEAT_MODES else None,
                          wear_per_10c=1.25 if mode in COUPLED_MODES else 1.)


def simulate_one(lap, model, car, grid, idx, rates, state, mode, forward=None):
    local = grid.copy()
    vehicle, rubber = parameters(car, lap, mode, state)
    edges = t9_edges(model)
    gates = edges[[20, 40]]
    if mode in FORECAST_MODES:
        pace, budget = forward
        work, previous = None, None
        local["electric_budget_kj"] = budget
    else:
        # Retain precisely the electrical allowance and intervention used by 'combined'.
        base = pd.read_parquet(OUT/f"{key(lap)}-budget.parquet")
        warm = pd.read_parquet(OUT/f"{key(lap)}-combined.parquet")
        previous = warm_start(warm)
        pace = prior(lap)[PACE].to_numpy().T[:, idx]
        local["electric_budget_kj"] = np.minimum(local.electric_budget_kj, base.deployed_mj*1000)
    local["mass_kg"] = mass_profile(local, vehicle, lap, pace, 35.)
    if mode not in FORECAST_MODES:
        distance = base.ref_m.to_numpy()
        mass = np.interp(gates.mean(), distance, local.mass_kg)
        extra = np.polyval(rates[lap.phase], getattr(lap, lap.phase+"_s"))
        work = gate_target(distance, base.speed_ms.to_numpy(), gates, extra, mass)
        pace = carry_work(pace, distance, edges, extra, mass)
    seed = None
    if mode in HEAT_MODES:
        source = "predict" if mode in FORECAST_MODES else "wear"
        seed = pd.read_parquet(RESULTS/f"{key(lap)}-{source}.parquet")
        previous = warm_start(seed)
    tr = solve_tyre_lap(local, vehicle, model.line, rubber, previous, seed=seed, pace=pace, roll_model=Roll(),
                        work_target=work, balance_recovery=True, ice_budget_mj=lap.forecast_kg*shaft_mj_per_kg(vehicle),
                        prior_lap_s=lap.previous_s)
    tr["mass_kg"] = local.mass_kg
    tr["ref_m"] = prediction(tr, model.reference, gates)[2][0]
    tr["net_kn"] = tr.front_kn+tr.rear_kn
    tr["electric_budget_kj"] = local.electric_budget_kj
    tr["fuel_kg"] = 35.-lap.spent_kg-np.r_[0., engine_work(tr, vehicle).cumsum()]/shaft_mj_per_kg(vehicle)
    if tr.fuel_kg.iloc[-1] < tr.fuel_kg.iloc[0]-lap.forecast_kg-1e-5:
        raise ValueError("fuel budget exceeded")
    tr.to_parquet(RESULTS/f"{key(lap)}-{mode}.parquet", index=False)
    return tr


def sequences(test):
    """Separate continuous runs so different jobs cannot leak state across cars or missing laps."""
    for _, stint in test.groupby(["driver_number", "stint_number"]):
        ordered = stint.sort_values("lap_number")
        cuts = ordered.lap_number.diff().ne(1) | ordered.tyre_age.diff().ne(1) | ordered.compound.ne(
            ordered.compound.shift())
        for _, group in ordered.groupby(cuts.cumsum()):
            yield [SimpleNamespace(**row) for row in group.to_dict("records")]


def forecast_inputs(model, grid, idx, test):
    hist, stations, answer, _, _, _ = prepare(Session(FP2), model)
    lookup = answer.set_index(LAP_KEY)["i"]
    # A common QSS-based allowance for the entire field. No target-lap gap or
    # pedal enters the prior, energy policy, warm start or intervention.
    unconditioned = pd.read_parquet(FOLDER/"mpcc.parquet").deployed_mj.to_numpy()
    budget = np.r_[.7*unconditioned[idx[:-1]]*1000, 0.]
    features = {}
    for lap in test.itertuples():
        i = lookup.loc[(lap.driver_number, lap.lap_number)]
        pace = hist.prior(i, individual=True, traffic=False)
        features[key(lap)] = (np.array([np.interp(grid.ref_m, stations, values, period=model.reference.length)
                                         for values in pace]), budget)
    return features


def batch(job):
    laps, model, car, grid, idx, rates, mode, features = job
    previous, final = None, None
    for lap in laps:
        start = initial_state(lap, previous, final)
        tr = simulate_one(lap, model, car, grid, idx, rates, start, mode, features.get(key(lap)))
        if mode in HEAT_MODES:
            final = TyreState.final(tr)
            previous = lap
        print("Solved", mode, key(lap), flush=True)


def run(model, car, test, rates, workers, modes=MODES):
    if set(modes).intersection(BASE_MODES) and set(modes).intersection(HEAT_MODES):
        run(model, car, test, rates, workers, [m for m in modes if m in BASE_MODES])
        run(model, car, test, rates, workers, [m for m in modes if m in HEAT_MODES])
        return
    grid, idx = prepare_job(model, car)
    features = forecast_inputs(model, grid, idx, test) if set(modes).intersection(FORECAST_MODES) else {}
    jobs = []
    for laps in sorted(sequences(test), key=len, reverse=True):
        for mode in modes:
            subset = {key(lap): features[key(lap)] for lap in laps} if mode in FORECAST_MODES else {}
            jobs.append((laps, model, car, grid, idx, rates, mode, subset))
    failed = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(batch, job): job for job in jobs}
        for task in as_completed(pending):
            try:
                task.result()
            except (ValueError, RuntimeError) as exc:
                job = pending[task]
                error = job[6], [key(lap) for lap in job[0]]
                failed.append(error)
                print("Failed", error, exc, flush=True)
    if failed:
        raise RuntimeError(f"Unresolved replay sequences: {failed}")


def score_lap(model, car, lap, mode, reference, first):
    folder = OUT if mode == "combined" else RESULTS
    tr = pd.read_parquet(folder/f"{key(lap)}-{mode}.parquet")
    edges = t9_edges(model)
    gates = np.r_[edges[0], .5*(edges[76]+edges[77]), edges[-1]]
    t, v, _ = prediction(tr, model.reference, gates)
    audit = wheel_balance(tr, edges, lap.intervals)
    engine = engine_work(tr, car)
    cap = lap.forecast_kg*shaft_mj_per_kg(car)
    if (engine.sum() > cap+1e-5 or abs(audit["lap_deploy_mj"]-audit["lap_recovery_mj"]) > 1e-6
            or audit["soc_span_mj"] > car.rules["power_unit"]["energy_store_mj"]+1e-6
            or (tr.deployed_mj*1000 > tr.electric_budget_kj+1e-3).any()):
        raise ValueError("fuel or battery audit failed")
    output = dict(mode=mode, driver=lap.driver, driver_number=lap.driver_number, team=lap.team_name,
                  lap_number=lap.lap_number, stint=lap.stint_number, compound=lap.compound, tyre_age=lap.tyre_age,
                  phase=lap.phase, prior_lap_s=lap.previous_s, observed_s=lap.lap_time, lap_s=tr.dt_s.sum(),
                  lap_error_s=tr.dt_s.sum()-lap.lap_time, t9_error_s=t[-1]-t[0]-reference,
                  error_77_kph=3.6*v[1]-lap.observed_77_kph, fuel_kg=engine.sum()/shaft_mj_per_kg(car),
                  deployment_mj=audit["lap_deploy_mj"], charge_span_mj=audit["soc_span_mj"],
                  peak_roll_deg=audit["peak_roll_deg"])
    if mode != "combined":
        output.update(team_mu=car.mu*lap.team_mu, team_cla=car.cla_corner*lap.team_cla)
        # Track the discrepancy between the mass forecast used in the equations
        # and the actual burn implied by the simulated engine demand.
        mid_fuel = .5*(tr.fuel_kg.to_numpy()[:-1]+tr.fuel_kg.to_numpy()[1:])
        output["max_mass_gap_kg"] = np.max(abs(tr.mass_kg.to_numpy()[:-1]-car.rules["mass"]["minimum_kg"]-mid_fuel))
    if mode in ("wear", "predict", *HEAT_MODES):
        output.update(log_wear_per_lap=lap.wear_rate, personal_wear=lap.personal_wear,
                      entry_factor=np.exp(lap.log_fresh-lap.wear_rate*lap.tyre_age))
        np.testing.assert_allclose(tr.tyre_age_laps.iloc[[0, -1]], [lap.tyre_age, lap.tyre_age+1])
    end = None
    if mode in HEAT_MODES:
        for name, value in vars(first).items():
            np.testing.assert_allclose(tr[name].iloc[0], value, atol=1e-7)
        _, rubber = parameters(car, lap, mode, first)
        for name, expected in rubber.advance(tr, tr.mass_kg).items():
            np.testing.assert_allclose(tr[name], expected, atol=1e-8)
        end = TyreState.final(tr)
        output.update(passes=tr.passes.iloc[0], grip_residual=tr.grip_residual.iloc[0],
                      air_c=lap.air_temperature, track_c=lap.track_temperature,
                      front_disc_peak_mj=tr.front_disc_heat_mj.max())
        for axle in ("front", "rear"):
            for layer in ("surface", "core"):
                name = f"{axle}_{layer}_c"
                output[name] = np.interp(gates[1], tr.ref_m, tr[name])
                output[name+"_max"] = tr[name].max()
            grip_name = axle+"_grip_scale"
            np.testing.assert_allclose(tr[grip_name], tr["used_"+grip_name], rtol=0., atol=.001)
            output[axle+"_t9_grip_scale"] = np.interp(gates[1], tr.ref_m, tr[grip_name])
            output[axle+"_effective_laps"] = 1.+tr[axle+"_extra_age_laps"].diff().sum()
    return output, end


def score(model, car, test, modes=MODES):
    observed = pd.read_csv(FOLDER/"t9/per-lap.csv").set_index(LAP_KEY).observed_s
    grid, idx = prepare_job(model, car)
    history = forecast_inputs(model, grid, idx, test)
    station = t9_edges(model)[76:78].mean()
    rows = []
    for sequence in sequences(test):
        for mode in ("combined", *modes):
            previous, final = None, None
            for lap in sequence:
                first = initial_state(lap, previous, final)
                row, final = score_lap(model, car, lap, mode, observed.loc[(lap.driver_number, lap.lap_number)], first)
                row["continued"] = previous is not None
                row["observed_77_kph"] = lap.observed_77_kph
                row["prior_77_kph"] = 3.6*np.interp(station, grid.ref_m, history[key(lap)][0][0],
                                                     period=model.reference.length)
                rows.append(row)
                previous = lap
    details = pd.DataFrame(rows)
    if len(details) != (len(modes)+1)*len(test) or details.duplicated([*LAP_KEY, "mode"]).any():
        raise ValueError("incomplete paired design")
    details.to_csv(RESULTS/"laps.csv", index=False)
    metrics = []
    baseline = details.loc[details["mode"] == "combined"].copy()
    baseline["lap_error_s"] = baseline.prior_lap_s-baseline.observed_s
    baseline["error_77_kph"] = baseline.prior_77_kph-baseline.observed_77_kph
    baseline["t9_error_s"] = np.nan
    for mode, runs in [("history", baseline), *details.groupby("mode", sort=False)]:
        for label, sub in [("all", runs), *runs.groupby("compound"), *runs.groupby("phase"),
                           ("continued", runs[runs.continued])]:
            metrics.append(dict(mode=mode, group=label, laps=len(sub), drivers=sub.driver.nunique(),
                                lap_mae_s=sub.lap_error_s.abs().mean(), lap_bias_s=sub.lap_error_s.mean(),
                                t9_mae_s=sub.t9_error_s.abs().mean(), mae_77_kph=sub.error_77_kph.abs().mean(),
                                bias_77_kph=sub.error_77_kph.mean()))
    result = pd.DataFrame(metrics)
    result.to_csv(RESULTS/"scores.csv", index=False)
    print(result[result.group == "all"].round(4).to_string(index=False))
    return details, result


def plot_stint(model):
    """Four consecutive soft-tyre laps in the temperature-dependent wear scenario."""
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(3, 1, figsize=(11, 7), sharex=True, height_ratios=[1.25, 1, 1])
    fig.subplots_adjust(left=.105, right=.98, top=.84, bottom=.10, hspace=.26)
    fig.suptitle("How temperature and wear change through four laps", x=.105, y=.98,
                 fontsize=17, ha="left", fontweight="bold")
    fig.text(.105, .895, "Barcelona FP2    /    Russell    /    Soft tyres    /    Simulated with "
             "temperature-dependent wear    /    Grey bands mark Turn 9", color="#334455", fontsize=10)
    colours = {"front": "#126991", "rear": "#bd4b16"}
    gates = t9_edges(model)[[0, -1]]
    for lap in range(23, 27):
        tr = pd.read_parquet(RESULTS/f"63-{lap}-forecast.parquet")
        x = lap+tr.distance/tr.distance.iloc[-1]
        t9 = np.interp(gates, tr.ref_m, x)
        for ax in axes:
            ax.axvspan(*t9, color="#e2e7eb", zorder=0)
        for axle, colour in colours.items():
            axes[0].plot(x, tr[axle+"_surface_c"], color=colour, lw=1.6, label=axle.title() if lap == 23 else None)
            axes[1].plot(x, tr.tyre_age_laps+tr[axle+"_extra_age_laps"], color=colour, lw=1.7)
            axes[2].plot(x[:-1], 100*(tr[axle+"_grip_scale"][:-1]-1), color=colour, lw=1.6)
    axes[1].plot([23, 27], [4., 8.], "--", lw=1.3, color="#435366", label="Reported age + distance")
    axes[0].legend(frameon=False, loc="upper left", ncol=2, bbox_to_anchor=(0., 1.2))
    axes[1].legend(frameon=False, loc="upper left")
    for ax, label in zip(axes, ("Surface (°C)", "Effective age\n(laps)", "Grip vs team\nbaseline (%)"), strict=True):
        ax.set_ylabel(label)
        ax.set_axisbelow(True)
        ax.grid(color="#dce1e7", lw=.7)
        ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
        ax.tick_params(length=0, pad=6)
    axes[-1].set_xlim(23., 27.)
    axes[-1].set_xticks(range(23, 28), ["Lap 23", "Lap 24", "Lap 25", "Lap 26", "Finish"])
    fig.savefig(RESULTS/"stint.png", dpi=160)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--score-only", action="store_true")
    parser.add_argument("--plot", action="store_true", help="draw simulated tyre states across four laps")
    args = parser.parse_args()
    model, car = fit_car(0)
    test, rates = inputs(model, car)
    if not args.score_only:
        run(model, car, test, rates, args.workers)
    score(model, car, test)
    if args.plot:
        plot_stint(model)


if __name__ == "__main__":
    main()

