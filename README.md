# parc-ferme

[![CI](https://github.com/raahimnawaz/parc-ferme/actions/workflows/ci.yml/badge.svg)](https://github.com/raahimnawaz/parc-ferme/actions/workflows/ci.yml)

**Live: [raahimnawaz.github.io/parc-ferme](https://raahimnawaz.github.io/parc-ferme/)**

Post-session engineering debriefs for 2026 Formula 1, worked out from public timing data by physics models that
are checked against what the cars actually did. The end goal is to simulate a race before it runs.

> **Builds on** [engine-map-pinn](https://github.com/raahimnawaz/engine-map-pinn), whose track model and lap simulator are ported here and extended for 2026. [vehicle-dynamics-estimation](https://github.com/raahimnawaz/vehicle-dynamics-estimation) (tyres and brakes) and [apex-forecast](https://github.com/raahimnawaz/apex-forecast) (race strategy and the Bayesian forecast) are planned to join.

Every estimate carries an uncertainty and the check it passed. A model is first run on synthetic races with known
answers, and a number goes on the page only if its 95% intervals hold the truth at least 90% of the time there.
What the data can't separate is reported as "not resolved".

## Progress

The 2026 Barcelona and Austrian Grands Prix (rounds 7 and 8) are ingested and pass every gating data check.
Barcelona has a published debrief. Spielberg is used so far to test the tyre forecast.

| | Model | Status | Where it stands |
|---|---|---|---|
| S1 | Track | Built | 2026 layout from the timing feed (1,035 green laps at Barcelona), with elevation and surveyed widths where they match |
| S2 | 2026 car, lap sim and racing line | Built | Quasi-steady point mass and [experimental two-track grip envelope](docs/s2-barcelona.md), with a [minimum-time racing line](docs/racing-line-benchmark.md) |
| S3 | Effective grip | Built | Slow- and fast-corner grip per team, to 0.3–1.9 points. Splitting tyre grip from downforce needs more circuits (only Audi stands out) |
| | Race pace | Built | Per car and sector, with tyres, fuel and traffic taken out; intervals hold the truth 93–95% of the time on the bench |
| S4 | Energy, battery and drag | Not resolved at one circuit | The median 95% interval on a car's drag area is 0.60 m² wide, because battery use trades off against drag |
| S5 | Fuel and acceleration | Built | 0.976 kg per typical green lap; fuel interval covers 280 of 299 audit laps |
| S6 | Tyres and whole-stint forecast | Early-stop and corner-phase backtest | The original S6 intervals held 12 of 14 real Barcelona stints. A pooled fit extends the comparison to first stops before lap 17 |
| S7 | Brakes | Barcelona braking windows published | Work at the wheels and a friction range per sampled window, across a lap or stint. Brake load index not built |
| S9 | Race simulation | Planned | [Roadmap](#roadmap) step 7 |
| S10 | Anomaly detection | Planned | [Roadmap](#roadmap) step 8 |
| S12 | Per-corner learned correction | Idea | Only if it wins on circuits it hasn't seen |

Aero CFD (S8) and vision channels from onboard video (S11) are side projects outside the debrief. They join only if
they narrow an interval on the bench.

## What it has found so far

**Grip.** Mercedes and Ferrari had the most cornering grip at Barcelona, relative to the mean team: +4.9 ± 1.0% and
+4.1 ± 1.2% in slow corners, +3.7 ± 1.4% and +3.9 ± 0.9% in fast ones. Cadillac had the least in fast corners
(−4.2 ± 0.6%). Comparing every team with the field at the same corner cancels the corner radius, which the feed can't
show.

**Race pace.** Hamilton won by 19.6 s, but his pace and Russell's can't be told apart: Russell +0.03 ± 0.17 s a lap.
Running within 1 s of the car ahead cost 0.19 ± 0.05 s a lap.

**Drag.** It can't be measured from 2026 straights at Barcelona. Full-throttle acceleration falls from 7.4 to
2.3 m/s² between 250 and 295 km/h as teams cut deployment, and that trades off against drag one for one. Linking the
battery from lap to lap, bounding drag above the MGU-K's 345 km/h cutoff and comparing cars with the same engine
were each tried, and none resolved it. Teammates' estimates disagree more than those of teams sharing an engine do.

**Tyres.** Each forecast is made at the pit stop from data available by then, and predicts 20 race laps.

| | Hamilton's last Barcelona stint | Barcelona, other drivers | Spielberg, all drivers |
|---|---:|---:|---:|
| Stints and laps scored | 1 and 19 | 28 and 359 | 33 and 546 |
| Lap-time error, pace alone | 0.18 s | 0.491 s | 0.789 s |
| Lap-time error, pace and tyres combined | 0.19 s | 0.485 s | 0.834 s |
| Slowdown error over 20 laps, pace alone | 0.16 s | 0.421 s | 0.915 s |
| Slowdown error over 20 laps, combined | 0.01 s | 0.361 s | 0.908 s |
| Stints where combined predicted the slowdown better | 1 of 1 | 6 of 13 | 12 of 24 |
| Stints whose slowdown fell inside the 95% interval | 1 of 1 | 11 of 13 | 17 of 24 |

Errors are medians, and both forecasts get the same on-track gaps. At Barcelona the combined forecast has the lower
median slowdown error but predicted the slowdown better on only 6 of 13 stints, and its lap-time error matches pace
alone. Each 95% interval is fixed at the stop, and they are wide: Hamilton's ran from −0.26 to +3.14 s around a
measured +1.44 s. At Barcelona they held 12 of 14 slowdowns, both misses within half a standard error of the edge.
Fourteen stints can't tell 95% from 80% coverage, and only one is a first stop, because the original fit is unavailable
for all 16 first stops before lap 17 in that comparison. At Spielberg, where the first stops came later, the intervals
held 6 of 12 first-stop slowdowns.

The experimental pooled fit issued all 21 forecasts for first replacements before lap 17 across both races.
Its 95% intervals held all 10 of those stints with enough timing to score the full 20 laps. Adding corner phases
reduced slowdown error in 39 of 51 paired stints, with a change in median error under 0.01 s at each circuit.
[Early-stop and corner-phase backtest](docs/s6-whole-stint.md#early-stops-and-the-corner-phase-comparison)

**Braking.** On his lap 44 Hamilton's car shed 1.60–1.72 MJ at the wheels into Turn 10, of which friction took
0.66–1.72 MJ under the stated braking assumptions. The range is wide because the feed doesn't show how much the MGU-K recovered.

**Lap sim.** The fitted field car misses corner minimum speeds by 12 km/h rms, with a pattern: too fast in the second
half of sequences and at the blind Turn 9, too slow in the section rebuilt since the width survey. Roadmap steps 2
and 4 go after it.

The detail is in [the Barcelona analysis](docs/barcelona-analysis.md), [limits and identifiability](docs/limits.md),
[the whole-stint forecasts](docs/s6-whole-stint.md) and [the Barcelona braking notes](docs/s7-barcelona/README.md).

Barcelona’s revised path combines tyre age and braking with measured section distances and corner speeds. On 483 held-out green laps, its mean absolute error was 0.78 s for unseen drivers and 0.73 s for final stints. [Hamilton lap 44 and the field comparison](docs/s6-s7-barcelona/lap-time-budget.md)

The race-conditions replay adds corner gaps, lap-start air temperature, pressure and humidity, fuel burn within the lap and a rear-axle recovery limit. It also tracks front-disc heat. On the same 279 held-out driver laps and 204 held-out final-stint laps, lap-time error was 0.847 s and 1.035 s. Brake-work error fell from 0.153 to 0.146 MJ and from 0.135 to 0.125 MJ. The replay assumes a 55% front braking share and a 500 m cooling half-distance. The front-disc trace shows a repeated lap in thermal equilibrium. The corrected race replay fits effective drag only on powered straights and holds the braking boundaries fixed. Lap-time error fell to 0.800 s and 0.909 s, with the same braking-work estimates. All three replays and the one-condition-at-a-time results are available in the Barcelona debrief.

## Roadmap

The lap simulator tests changes to fuel, grip, drag and deployment. The goal is to use those same physics to
predict an unseen circuit. At Barcelona, the quasi-steady-state (QSS) model sets the tyre-force limits on a
reconstructed line with distance, curvature and elevation. The energy solver chooses speed, engine power,
electric deployment, recovery and braking while keeping battery charge within bounds and returning it to its
starting value. Summing each segment's distance divided by its average speed gives lap time. The reference lap
assumes 35 kg of fuel and eight-lap-old tyres. The race replay uses an assumed 70 kg starting fuel load, fuel burn
and age-dependent grip. Actual fuel loads, battery traces, engine maps, wing settings, tyre temperatures and
exact tow exposure remain uncertain. [Barcelona model and assumptions](docs/barcelona-optimal-energy.md)

```mermaid
flowchart LR
    A[Public telemetry] --> B[Car, tyre and energy estimates<br/>S1–S7]
    B --> C[Car vector per team<br/>across circuits]
    C --> D[Hybrid lap model<br/>quasi-steady + MPCC]
    D --> E[Monte Carlo race<br/>S9]
    D -. pace and tyre inputs .-> F[apex-forecast<br/>Bayesian strength model]
    F -. driver and team strength .-> E
    E --> G[Published forecast,<br/>scored after the race]
```

| | Step | What it does | It counts when |
|---|---|---|---|
| 1 | [Tyres (S6), backtested](docs/s6-whole-stint.md) | Both pooled variants covered all 10 measurable early-stop slowdowns across Barcelona and Spielberg | More early stops are needed to assess 95% coverage |
| 2 | [S2 grip envelope, tested at Barcelona](docs/s2-barcelona.md) | Four-wheel, load-sensitive tyres and rear drive. Refitting grip and aero reduced the error across 13 corners on both holdouts | Matched zero-transfer benchmark passes. T2 remains the largest held-out miss |
| 3 | [Energy-optimal lap, tested at Barcelona](docs/barcelona-optimal-energy.md) | QSS grip and a charge-neutral CasADi/IPOPT solve. Whole-lap deployment gained 0.275–0.335 s in simulation against the speed-gated policy | The observed per-car battery/drag split remains unresolved across spatial meshes |
| 4 | [Barcelona hybrid lap and T2 entry, tested](docs/barcelona-hybrid-lap.md) | The controller drives all 11 sections continuously. Starting before T1 braking gives a T2 entry near 158 km/h, against measured medians of 127–129 km/h | QSS leads on all three T2 errors and on total lap time. Test T1 braking onset and deceleration on the training laps before revisiting the holdouts |
| 5 | More circuits | Freeze the Barcelona scoring rules and run the comparison at Spielberg for its debrief. Then add circuits with different corner speeds, high-speed straights and heavy braking. Mexico City or Las Vegas retries the drag bound | Score straight-line transfer at Spielberg and test whether the added circuits narrow the tyre-grip and downforce split |
| 6 | Car vector | Estimate mechanical grip and relative drag per team across comparable setups. Allow wing level and deployment strategy to vary by weekend within shared constraints | Predict a circuit left out of calibration and beat the straight-line baselines below |
| 7 | Monte Carlo race (S9) | Safety cars, pit losses, starts, overtakes and strategy on top of the pace model, with a lap-by-lap replay of the strategy calls | Brier score on finishing positions, and real stops and undercuts |
| 8 | Brakes and anomalies (S7, S10) | Braking energy per zone, a brake load index, and laps that don't fit their own model | Brembo's corner ranking, race control and retirements |
| 9 | **Forward simulation** | Sample each team's car from its uncertainty and drive the next circuit before it runs | Published before the race, scored after |

### Drag and battery validation across circuits

On 1,690 held-out Barcelona full-throttle windows, allowing both drag and deployment to vary by car reduced
exit-speed error by 0.239 km/h on the 24 m grid and 0.016 km/h on the 12 m grid. Local speed history achieved
1.983 km/h mean absolute error by capturing repeatable patterns whose causes are still unknown. On 133 matched
driver-laps, predicting equal times across four straights gave 0.239 s mean absolute error. The two physics
fits gave 0.247 s and 0.249 s. Barcelona leaves the shares of observed error attributable to drag, deployment
and other model assumptions unresolved. A charge-neutral lap also misses a push lap funded by energy saved
on a preceding lap. [Held-out results and per-car breakdown](docs/barcelona-optimal-energy.md#held-out-predictions)

Freeze the fit and scoring before testing on another circuit. Compare exit-speed error against the shared
drag-and-deployment model and matched straight-time error against equal times. Keep local speed history as a
benchmark where prior laps at that circuit are available. High-speed straights give more leverage on drag,
heavy braking changes recovery opportunities, and multiple straights test how a car allocates energy. Start
with relative drag across comparable setups. In the same-engine benchmark, a true 5% drag difference was
detected 48% of the time after 15 simulated circuits and 80% after about 40, assuming relative drag stayed
fixed. [Same-engine benchmark](docs/limits.md#drag-against-same-engine-cars-measured-not-resolved-at-barcelona)

The quadratic drag law gives force as ½ × air density × airspeed² × drag area. The current lap model uses
ground speed as a proxy for airspeed and a fixed drag area within each aero mode. This assumes still air and
an instantaneous aero response within the mode. The equation itself allows drag area to vary with setup.
At 300 km/h in still air at 1.2 kg/m³, reducing drag area by 0.05 m² saves about 17 kW at the wheels. Extra
deployment could produce the same acceleration at that instant. [Drag equation](https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/drag-equation/)

The deferred S8 study would use a 38-million-cell CFD model of a generic 2026 regulation car. Integrate
pressure and skin-friction forces over the car for a reference setup, then repeat across wing levels,
active-aero modes, front and rear ride heights, and yaw angles. Store drag and downforce together for each
condition so the lap simulator can interpolate both. A wing change that explains acceleration on a straight
should also give plausible corner speeds with the downforce predicted for that setup.

For each CFD setup, plot the achieved wall y+ (dimensionless first-cell distance) separately on the
underfloor, diffuser and wing surfaces. Report the area fraction outside the intended range for the chosen
wall treatment and where those patches occur. For representative setups, run coarse, medium and fine meshes
with the same geometry, flow conditions, wall treatment and force averaging. Refine the near-wall layers
and the floor gap and wing regions. Record total drag and downforce on each mesh and their absolute and
percentage changes between refinements. Compare those changes with the setup differences the map is meant
to distinguish. Flag differences comparable to mesh sensitivity as unresolved.

Carry uncertainty about how well the generic car represents each team. Compare the fixed-coefficient model
and the aero map on a circuit held out of calibration, scoring corner speeds alongside straight-line timing.
Adopt the map if it narrows calibrated drag intervals on the bench and improves held-out straight-line prediction.

### Plugging into apex-forecast

[apex-forecast](https://github.com/raahimnawaz/apex-forecast) infers driver skill and team strength from finishing
orders with a Bayesian rank-ordered logit. It has no physical model of the car at the next circuit, which is what
this simulator can supply. None of this is built yet.

| From the simulator | Into apex-forecast |
|---|---|
| Sampled lap-time gap per car at the next circuit | A circuit-specific pace term beside each team's random walk, with a fitted weight, so it can shrink to zero |
| Tyre wear per compound predicted for that circuit | Its pit-strategy layer. That layer was built and didn't improve the forecast (RPS 0.1028 against 0.1026), because it had to use a season-average tyre profile |
| Finishing-position probabilities from the race simulation | Scored beside its own forecast |

Both projects learn from the same races, so the sampled gaps aren't independent evidence. The link ships only if it
improves apex-forecast's walk-forward ranked probability score.

## The debrief site

`parc-ferme debrief` builds a telemetry workstation for a session in the manner of the tools teams use (ATLAS,
MoTeC): channels against distance, with the detail a click away. It goes into `_site/` from one JSON document
(`debrief.json`, published beside the page) that records every number, check and channel and the code version.

| Workspace | |
|---|---|
| Lap analysis | Any two cars' fastest or typical laps against distance: speed, time gap, throttle, brake, gear and engine speed, under a strip of sectors, corners and straight-mode zones. A track map coloured by who was faster in each of 25 mini-sectors, the lap summary in timing-screen colours, and a reference cursor that measures any stretch. The sim overlay shows speed, controls and energy. Barcelona uses the revised replay for car A’s lap, with measured lap-start weather, observed corner gaps, declining fuel mass, rear regeneration and front brake-disc heat. |
| Profiles (Barcelona) | Measured corner and straight time differences for 11 teams and 22 drivers. Open a team for all eleven sections, matched and unrestricted teammate comparisons, relative grip and downforce estimates. |
| Tyres & brakes (Barcelona) | Held-out lap accuracy, Hamilton lap 44 by section, and field patterns. Select a driver and stint to compare corner phases with a traffic filter. Inspect each lap’s wheel and friction work under declining or fixed fuel. |
| Race pace | Time lost per lap to the fastest car, sector by sector, and the cost of running in traffic. |
| Car model | The sim car's parameters, where each comes from (rules, measured, fitted or nominal) and the lap-time effect of +1% on each; cornering grip by team. |
| Fuel & acceleration | Select a driver's full race, tyre stint or custom lap range to see cumulative fuel and lap-average burn rate. Open a lap for one-second rates, the mass-only time gain and signed acceleration. Dark dashed G curves join short gaps, constrained by the measured speed change. |
| Model health | Data checks, interval coverage for grip and race pace, and whether the session resolves each quantity, drag included. The Energy and drag card compares independent and linked laps, with bench coverage and exit-speed error on held-out blocks. |

The page is static HTML, CSS and JavaScript. Traces are drawn with [uPlot](https://github.com/leeoniya/uPlot)
(MIT), loaded from a pinned CDN build with an integrity hash. `parc-ferme publish` pushes the site to the `gh-pages`
branch, which GitHub Pages serves. It refuses if the code or any page isn't built from a commit. Rebuilding after
each session isn't automated yet. Another circuit needs its straight-mode zones, a source of track widths and a name
in `debrief/build.py`.

## Quick start

```bash
uv venv --python 3.12 && uv pip install -e ".[dev]"
.venv/bin/parc-ferme ingest 11307     # 2026 Barcelona GP race, from OpenF1
.venv/bin/parc-ferme check 11307      # data checks + warm-up analyses, written to reports/11307/
.venv/bin/parc-ferme sim 11307        # nominal 2026 car on the minimum-time line vs Hamilton's best lap
.venv/bin/parc-ferme grip 11307       # S3: grip per team, the fitted field car, driven distance per section
.venv/bin/parc-ferme energy 11307     # S4 diagnostic: conditional wheel power over straight-line windows
.venv/bin/parc-ferme energy 11307 --fit  # linked battery histories, paired intervals and block-held-out speeds
.venv/bin/parc-ferme bench --energy-only # calibrate and audit the S4 fits on the same blind cars
.venv/bin/parc-ferme bench --state-only  # S5 fuel-map and acceleration coverage on blind laps
.venv/bin/parc-ferme tyres 11307 --driver HAM --stint 4  # S6: forecast one stint at the stop and score it
.venv/bin/parc-ferme tyre-phases 11307 --driver HAM --stint 4  # measured phases and early/late stint comparison
.venv/bin/parc-ferme tyre-backtest 11315  # S6 against race pace at every stop (Spielberg, ingested first)
.venv/bin/parc-ferme tyre-phase-backtest 11307 --workers 4  # early stops and the paired corner-phase comparison
.venv/bin/parc-ferme brakes 11307 --driver HAM --lap 44  # S7 braking work by measured corner window
.venv/bin/parc-ferme brakes 11307 --driver HAM --stint 4  # S7 windows across a confirmed set
.venv/bin/parc-ferme bench            # S5, S4, grip and race-pace interval studies
.venv/bin/parc-ferme debrief 11307    # the session's workstation, built into _site/ (refused if a gating check fails)
.venv/bin/parc-ferme site             # rebuild _site/ from every debrief already built
.venv/bin/parc-ferme publish          # rebuild _site/ and push it to gh-pages (GitHub Pages)
.venv/bin/python -m pytest
```

`check` exits non-zero if any gating check fails, and `debrief` won't build a page for a session that fails one.
Preview the site with `python -m http.server -d _site`.

## Data

| Source | Used for |
|---|---|
| [OpenF1](https://openf1.org) | Laps, sectors, speed traps, stints, pit stops, race control, weather, intervals, results, and car data and positions at about 4 Hz. No login. |
| Circuit info (the F1 timing feed's companion service) | Corner numbers and positions, marshal sectors, pit loss, track outline. |
| [TUMFTM racetrack-database](https://github.com/TUMFTM/racetrack-database) | Track centreline and width. LGPL-3.0; downloaded at ingest, not redistributed. |
| [Jolpica](https://github.com/jolpica/jolpica-f1) | Official classification, grid after penalties, retirement reasons. |

Everything is cached under `data/` (not committed) so a session loads offline after one ingest.

## Data checks

| Check | What it guards against |
|---|---|
| `drivers` | Missing cars or results without a driver entry. |
| `lap_count` | The winner's timed laps disagree with the classified race distance. |
| `sectors_sum_to_lap` | Sector times that don't add up to the lap time. |
| `stints_contiguous` | Tyre stints with gaps or overlaps, which would corrupt tyre age. |
| `pit_stops_match_stints` | Pit entries that don't line up with tyre changes. |
| `car_data_rate` | Telemetry that is too sparse or has long dropouts. |
| `lap_distance` | Speed integrated over each fastest lap must match the circuit length. |
| `speed_scale` | The speed channel must agree with speed from the position feed on straights within 1%. |
| `centreline_matches_layout` | The centreline file must be the layout actually raced. |
| `results_match_official` | OpenF1's classification must match the official one. |
| `green_laps`, `degradation_fits` | Enough clean racing laps, and tyre wear fits that are finite and tight. |

## Layout

Under `src/parc_ferme/`, `core/` defines the track and car, `sim/` computes the racing line and simulated lap,
and `models/` estimates race quantities from telemetry. The `bench/` package checks the models against synthetic
data. The `debrief/` and `site/` packages build the session report. Run `.venv/bin/parc-ferme --help` for the
current command list.

Track geometry and the lap sim are ported from [engine-map-pinn](https://github.com/raahimnawaz/engine-map-pinn)
and extended for 2026.

## License

MIT
