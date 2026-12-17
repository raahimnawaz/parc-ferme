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
| S1 | Track | Built | 2026 layout from the timing feed (1,035 green laps at Barcelona), with elevation and surveyed widths where they match, and distance measured along the smoothed path |
| S2 | 2026 car, lap sim and racing line | Built | FIA 2026 rules, quasi-steady point mass at 0.3 ms per lap, minimum-time line search in [11.5 s, was 18.2 s](docs/racing-line-benchmark.md) that holds its line under a 1e-5 change to the car |
| S3 | Effective grip | Built | Slow- and fast-corner grip per team, to 0.5–2.0 and 0.5–2.5 points, including the uncertainty in the field car's downforce. Splitting tyre grip from downforce needs more circuits (only Audi stands out) |
| | Race pace | Built | Per car and sector, with tyres, fuel and traffic taken out; intervals hold the truth 93–95% of the time on the bench |
| S4 | Energy, battery and drag | Not resolved at one circuit | The median 95% interval on a car's drag area is 0.60 m² wide, because battery use trades off against drag |
| S5 | Fuel and acceleration | Built | 0.976 kg per typical green lap; fuel interval covers 280 of 299 audit laps |
| S6 | Tyres and whole-stint forecast | Barcelona corner phases published | Tested at two circuits with mixed results (below). Its 95% intervals held 13 of 14 real Barcelona stints. The separate experimental pooled fit covers early stops, but since S1 it holds only 6 of Barcelona's 8 early slowdowns. Barcelona stint reports measure entry, minimum speed and exit |
| S7 | Brakes | Barcelona braking windows published | Work at the wheels and a friction range per sampled window, across a lap or stint. The brake load index is S14 |
| S8–S10 | Hybrid lap model | In progress | g-g-v envelope, energy-optimal lap and MPCC corners. The first paired tests are in and none meets its test yet; see the [roadmap](#roadmap) |
| S11–S12 | More circuits and the car vector | Planned | [Roadmap](#roadmap) |
| S13 | Race simulation | Planned | [Roadmap](#roadmap) |
| S14 | Brake load index and anomalies | Planned | [Roadmap](#roadmap) |
| S15 | Forward simulation | End goal | [Roadmap](#roadmap) |

Aero CFD, vision channels from onboard video and a per-corner learned correction are side projects off the S1–S15
path. The first two join only if they narrow an interval on the bench, the correction only if it wins on circuits it
hasn't seen.

## What it has found so far

**Grip.** Mercedes and Ferrari had the most cornering grip at Barcelona, relative to the mean team: +5.3 ± 1.2% and
+4.0 ± 1.5% in slow corners, +7.0 ± 1.9% and +6.3 ± 1.9% in fast ones. Cadillac had the least in fast corners
(−6.4 ± 2.1%). Comparing every team with the field at the same corner cancels the corner radius, which the feed can't
show. Much of the fast-corner uncertainty is the field car's downforce, which nine corner speeds missed by 8 km/h
leave loose. Across eight line-search draws no team's fast-corner figure moved by a full point.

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
| Lap-time error, pace alone | 0.19 s | 0.494 s | 0.789 s |
| Lap-time error, pace and tyres combined | 0.24 s | 0.513 s | 0.834 s |
| Slowdown error over 20 laps, pace alone | 0.18 s | 0.420 s | 0.915 s |
| Slowdown error over 20 laps, combined | 0.35 s | 0.440 s | 0.908 s |
| Stints where combined predicted the slowdown better | 0 of 1 | 4 of 13 | 12 of 24 |
| Stints whose slowdown fell inside the 95% interval | 1 of 1 | 12 of 13 | 17 of 24 |

Errors are medians, and both forecasts get the same on-track gaps. At Barcelona the combined forecast no longer beats
pace alone: its median slowdown error is 0.440 s against 0.420 s, it predicted the slowdown better on 4 of 13 stints,
and its lap-time error is higher. Before S1 measured distance along the smoothed path it had the lower median
slowdown error (0.371 s against 0.421 s) but predicted only 6 of 13 stints better. For Hamilton it forecasts +1.79 s
against a measured +1.44 s, and pace alone +1.62 s; it had already moved from +1.44 s on 12-02 to +1.84 s before S1.
Each 95% interval is fixed at the stop, and they are wide: Hamilton's ran from +0.09 to +3.49 s (−0.18 to +3.85 s
before S1). At Barcelona they held 13 of 14 slowdowns (12 before S1); the one miss, Sainz's third set, lay 0.67
standard errors below the edge. Fourteen stints can't tell 95% from 80% coverage, and only one is a first stop,
because the forecast is unavailable for all 16 first stops before lap 17. At Spielberg, where the first stops came
later, they held 6 of 12 first-stop slowdowns; the Spielberg column was not re-run after S1. The page's separate
pit-exit forecast does cover the early Barcelona stops, but it has no synthetic bench yet, so its band is marked
unbenched.

The experimental pooled fit issued all 21 forecasts for first replacements before lap 17 across both races.
Re-run at Barcelona after S1, its 95% intervals held 6 of the 8 stints with enough timing to score the full 20
laps (7 with corner phases), down from all 8, and its early lap-time error rose from 0.94 to 1.29 s, against
1.42 s for pace alone. S1 alone moved it: undoing S1 on the same code returns Piastri's and Lawson's first-stop
forecasts to their earlier values. The corner speeds it reads didn't change. Before S1 the track built from the
roughly 200–260 laps before an early stop ran 13–18% long, the line searched on it took the fast corners too
tight, and the field car fitted there carried about twice the downforce, which damped the forecast. S1's numbers
are the right ones, and they show both forecasts reading more than twice the real early slowdown (median 2.96 s
pooled and 3.23 s for pace alone, against 1.34 s). Each fresh set loses pace fast for about 9 laps and then
levels off, and both forecasts carry that opening slope in a straight line across all 20 laps. Letting the
tyre-age term flatten once cuts the median early miss on those 8 from 1.6–1.9 s to 0.4–0.6 s, a diagnostic not
yet applied: this race suggested it, so another race should confirm it. Corner phases reduced slowdown error in
16 of 22 paired Barcelona stints and the median error by 0.04 s. Spielberg (26 of 29, under 0.01 s) was measured
before S1 and not re-run.
[Early-stop and corner-phase backtest](docs/s6-whole-stint.md#early-stops-and-the-corner-phase-comparison)

**Braking.** On his lap 44 Hamilton's car shed 1.60–1.72 MJ at the wheels into Turn 10, of which friction took
0.66–1.72 MJ under the stated braking assumptions. The range is wide because the feed doesn't show how much the MGU-K recovered.

**Lap sim.** The fitted field car misses corner minimum speeds by 8.0 km/h rms, over the nine corners whose windows
sit on the field's own apex. The line search stops short of the fastest line, at a point its sweep order sets, so the
line and everything fitted on it is one draw. Over eight sweep orders the misfit ran from 8.0 to 9.1 km/h (mean 8.4)
and the field car's ClA from 1.6 to 2.4 m². On every draw the sim is too fast at Turn 1 (+12 ± 2 km/h) and too slow
at Turn 14 (−21 ± 1 km/h) and at Turns 5 and 12 (−3 and −4 km/h, standard deviation at most 1.6). Turn 9 moves most
with the line (+4 ± 3 km/h); the other four stay within 5 km/h. Until S1 measured distance along the smoothed path,
the track's distance ran 1.5% long on these laps and 4.9% on the backtest's training laps; over the same eight draws
the misfit was 9.2 ± 0.8 km/h, ClA 2.5–3.8 m², and Turns 3, 9 and 14 changed sign with the line. A 1e-5 change to the
car doesn't move the line (S2 in the roadmap). S8 and S10 go after the misfit.

The detail is in [the Barcelona analysis](docs/barcelona-analysis.md), [limits and identifiability](docs/limits.md),
[the whole-stint forecasts](docs/s6-whole-stint.md) and [the Barcelona braking notes](docs/s7-barcelona/README.md).

Barcelona’s revised path combines tyre age and braking with measured section distances and corner speeds. On 493 held-out green laps, its mean absolute error was 1.22 s for unseen drivers and 0.68 s for final stints (1.22–1.39 s and 0.68–0.73 s over eight line-search draws, against 0.83–1.37 s and 0.69–0.99 s before S1 measured distance along the smoothed path). No term in it is fitted to the lap clock, and it runs 1.04–1.30 s fast on the unseen drivers. Before S1, how fast it ran depended on the draw: the field car, fitted on a training-lap track whose distance ran 4.9% long, took 3.3–5.3 m² of ClA, and the draws with more downforce came closer. With S1 every draw lands within 0.26 s of the others; the closer draws had rested on that error. [Why the error rose, and when the path became fast](docs/s6-s7-barcelona/lap-time-budget.md#re-measured-on-the-s1-track). [Hamilton lap 44 and the field comparison](docs/s6-s7-barcelona/lap-time-budget.md)

The race-conditions replay adds corner gaps, lap-start air temperature, pressure and humidity, fuel burn within the lap and a rear-axle recovery limit. It also tracks front-disc heat. On the same 279 held-out driver laps and 214 held-out final-stint laps, lap-time error was 0.886 s and 0.860 s on the first draw (0.89–0.92 s and 0.76–0.86 s over eight draws, against 0.82–1.07 s and 0.67–1.38 s before the S1 change; the unseen-driver mean was 0.90 s both times). Brake-work error fell from the revised path's 0.162 and 0.149 MJ to 0.152 and 0.142 MJ. Over the eight draws every brake-work error here and in the revised path was 0.12–0.18 MJ, against 0.16–0.23 MJ before the S1 change. The replay assumes a 55% front braking share and a 500 m cooling half-distance. The front-disc trace shows a repeated lap in thermal equilibrium. The corrected race replay changes effective drag only on powered straights and holds the braking boundaries fixed, but it picks that drag by whole-lap error on the training laps, so the drag absorbs errors from the rest of the lap. It picks 0.80 m², the top of its grid and the car's own straight-mode drag, on every draw since S1 (one draw before S1 picked the bottom, 0.48 m²), and its errors then equal the race-conditions replay's. Picked on the three timed straights instead, on the first draw, it goes to the bottom of the grid. Neither end measures drag. The sim deploys the MGU-K only below about 236 km/h, so it spends no battery energy on the main straight: on 120 unseen-driver laps of that draw the replay crosses the line at 282 km/h against the drivers' 301 km/h and loses 0.53 s by Turn 1 braking. It spends the energy on corner exits instead, 0.58 MJ through Turns 13–14, where it runs 0.48 s fast and the drivers are at full throttle 41% of the time. Where to spend the battery is the energy-optimal lap's question (S9), and the drag fit waits for the CFD surrogate. All three replays and the one-condition-at-a-time results are available in the Barcelona debrief.

## Roadmap

The next stage (S8–S10) replaces the point-mass lap with a hybrid. A quasi-steady solve plans the whole lap (line, speed and
battery use), and a model predictive contouring controller (MPCC) re-drives each corner with a dynamic car to price
what the quasi-steady solve can't see.

The lap simulator tests changes to fuel, grip, drag and deployment. The goal is to use those same physics to
predict an unseen circuit. At Barcelona, the quasi-steady-state (QSS) model sets the tyre-force limits on a
reconstructed line with distance, curvature and elevation. The energy solver (S9) chooses speed, engine power,
electric deployment, recovery and braking while keeping battery charge within bounds and returning it to its
starting value. Summing each segment's distance divided by its average speed gives lap time. The reference lap
assumes 35 kg of fuel and eight-lap-old tyres. The race replay uses an assumed 70 kg starting fuel load, fuel burn
and age-dependent grip. Actual fuel loads, battery traces, engine maps, wing settings, tyre temperatures and
exact tow exposure remain uncertain. [Barcelona model and assumptions](docs/barcelona-optimal-energy.md)

```mermaid
flowchart LR
    A[Public telemetry] --> B[Car, tyre and energy estimates<br/>S1–S7]
    B --> C[Car vector per team<br/>across circuits<br/>S11–S12]
    C --> D[Hybrid lap model<br/>quasi-steady + MPCC<br/>S8–S10]
    D --> E[Monte Carlo race<br/>S13]
    D -. pace and tyre inputs .-> F[apex-forecast<br/>Bayesian strength model]
    F -. driver and team strength .-> E
    E --> G[Published forecast,<br/>scored after the race<br/>S15]
```

Models and roadmap steps share one numbering, S1 to S15, in build order.

| | Step | What it does | It counts when |
|---|---|---|---|
| S2 | Reproducible racing line, **done** | A 1e-5 change in grip moved the Barcelona line 3.2 m and the lap 170 ms. The MGU-K added its full 350 kW in one step below the deploy threshold v*, so lap time jumped whenever a speed sample crossed it. Deployment now ends where the speed crosses v*, and v* is placed exactly, so lap time moves smoothly with the car (0.1–0.4 ms for a 1e-5 change). The field-car fit also depended on where it started, with two basins on the training laps. It now scans a fixed grid and refines the best car, so its answer depends only on the line and the targets. The search still stops short of the fastest line, at a point its sweep order sets. At 1e-4 a few of its accept decisions flip and the line moves: up to 3.0 m, with 95% of it within 0.4 m, for the field car fitted then (19,808 decisions), and up to 0.76 m, 95% within 0.15 m, for the page's field car once S1 measured distance along the smoothed path. So a seed draws the order, and line-dependent numbers are given over draws. Tried and dropped, measured before that S1 change: fading deployment over v* ± 1 m/s (took the grip bench out of calibration; ± 0.1 m/s left the line moving 0.5 m); searching on until no step helps (0.17 s faster at Barcelona for 6.7 times the time); the best of several draws (moved 1.8 m at 1e-4); a gradient polish (moved 0.3 m at 1e-5); refitting the car on each new line until it settles (seven rounds moved ClA between 2.5 and 3.6 m²) | The same car gives the same line, within 1 cm, after a 1e-5 change to the car, and the grip bench stays calibrated. Met: 0.0 m at Barcelona and on the test rectangle, before and after the S1 change, and the bench passes with the field car's error carried in |
| S6 | **Finish tyres, next** | Decide whether both forecasts get a tyre-age term that can flatten once. Its intervals held 13 of 14 real Barcelona stints. An experimental pooled fit forecasts the first stops before lap 17. Re-run after S1, it held 6 of Barcelona's 8 such slowdowns with full timing (7 with corner phases, 8 of 8 before S1). Its earlier lead rested on the pre-S1 line: at the early stops it took the fast corners too tight, so the field car fitted on it carried about twice the downforce and damped the forecast. On S1's track its median forecast on those 8 is 2.96 s and pace alone's 3.23 s, against 1.34 s measured: each fresh set loses pace fast for about 9 laps and then levels off, and both forecasts carry that opening slope across all 20 laps. A tyre-age term that can flatten once cuts the median early miss from +1.58 to +0.42 s pooled and from +1.87 to +0.60 s for pace alone (a diagnostic; this race suggested it, so another race should confirm it). Phases cut its median slowdown error by 0.04 s and helped on 16 of 22 paired stints ([backtest and traces](docs/s6-whole-stint.md#early-stops-and-the-corner-phase-comparison)) | Intervals cover real held-out stints, then it joins the page |
| S8 | [g-g-v envelope, paired test](docs/barcelona-paired-draws.md#corner-speed-fit) | Two-track car with Pacejka tyres and load transfer in place of the point mass | It matches the point mass exactly with load transfer off, and lowers the corner misfit against the point mass on the same lines, over several line-search draws (point mass: 8.4 ± 0.4 km/h over eight draws) |
| S9 | Energy-optimal lap | Battery charge as a state in the lap solve (CasADi/IPOPT). Drag is then fitted jointly with one energy price per lap, assuming teams deploy near-optimally | Drag is recovered on bench cars with hidden strategies |
| S10 | [MPCC and hybrid, paired test](docs/barcelona-paired-draws.md#turn-2) | A dynamic bicycle with Pacejka tyres through each corner, priced by the whole-lap solve. The hybrid completed all eleven Barcelona sections on three training-derived lines | It reproduces the quasi-steady corner times on the same envelope, then lowers the misfit in the same paired comparison |
| S11 | More circuits | Freeze the Barcelona scoring rules and run the comparison at Spielberg for its debrief. Then add circuits with different corner speeds, high-speed straights and heavy braking. Mexico City or Las Vegas retries the drag bound | The tyre and downforce split resolves |
| S12 | Car vector | Mechanical grip per team, an aero map along the wing range and a wing level per circuit, predicted for circuits not yet run, with relative drag across comparable setups and deployment strategy free to vary by weekend | It predicts a circuit left out of the fit and beats the straight-line baselines below |
| S13 | Monte Carlo race | Safety cars, pit losses, starts, overtakes and strategy on top of the pace model, with a lap-by-lap replay of the strategy calls | Brier score on finishing positions, and real stops and undercuts |
| S14 | Brake load index and anomalies | Braking energy per zone and a brake load index on S7's windows, and laps that don't fit their own model | Brembo's corner ranking, race control and retirements |
| S15 | **Forward simulation** | Sample each team's car from its uncertainty and drive the next circuit before it runs | Published before the race, scored after |

**Barcelona T1–T2.** Keep QSS as the reference. On the same public line and measured approach speeds, QSS beat the hybrid on T2 time and all three speeds on each of 21 additional FP2 stints (125 matched laps). With the earlier ±0.10 m corridor, the hybrid gained 17 ms in mean time accuracy but lost speed accuracy on every stint. Traffic splitting preserved the pooled result. The next attribution test requires independent lateral position and brake pressure. [Stint and traffic results](docs/barcelona-t1-error.md#other-fp2-long-runs)

**Barcelona T9.** At the same measured approach speeds, replacing the public line’s curvature alone raised the QSS minimum from 138 to 196 km/h. The measured minimum averaged 199 km/h across 103 FP2 laps. [Curvature, speed and corner time](docs/barcelona-paired-draws.md#turn-9-on-fp2-long-runs)

On a continuous QSS lap, 50 m joins inside T9 connected the searched line to the public line used everywhere else. T9 and full-lap time both moved closer to telemetry on 84 of the same 103 laps. Shortening the joins to 40 m reversed the average gain. [Full-lap comparison](docs/barcelona-paired-draws.md#full-lap-with-the-searched-line-through-t9)

### Drag and battery validation across circuits

On 1,690 held-out Barcelona full-throttle windows, allowing both drag and deployment to vary by car reduced
exit-speed error by 0.239 km/h on the 24 m grid and 0.016 km/h on the 12 m grid. Local speed history achieved
1.983 km/h mean absolute error by capturing repeatable patterns whose causes are still unknown. On 133 matched
driver-laps, predicting equal times across four straights gave 0.239 s mean absolute error. The two physics
fits gave 0.247 s and 0.249 s. Barcelona leaves the shares of observed error attributable to drag, deployment
and other model assumptions unresolved. A charge-neutral lap also misses a push lap funded by energy saved
on a preceding lap. These figures come from the pre-S1 checkpoint. [Held-out results and per-car breakdown](docs/barcelona-optimal-energy.md#held-out-predictions)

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

The paused aero CFD side project would use a 38-million-cell CFD model of a generic 2026 regulation car. Integrate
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
