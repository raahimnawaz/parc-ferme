# Barcelona braking and corner predictions after the S1 correction

The continuous hybrid completed a Barcelona lap on all three racing lines. It improved the whole-lap time and six of the eleven section times. QSS predicted the Turn 2 entry speed, minimum speed and corner time more accurately on every draw and both holdouts.

## What the comparison holds fixed

The experiment uses the S1 arc-length correction and the field-car fit on revision `4d00eb3`. Seeds 0, 1 and 2 change the line search's sweep order. Each draw fits the car using training laps only. The solvers share that draw's line, weather, geometry, fuel assumption and timing gates. The two-track fit uses the same 11 × 11 grid, local refinement and per-candidate energy-neutral deployment calculation as the point mass. The corrected training reference measures 4,612.2 m. The three searched racing lines measure 4,547.4–4,552.8 m.

Main's pit-log reconciliation gives 542 training laps, 279 unseen-driver laps and 214 reserved final-stint laps. The earlier checkpoint assigned 523, 279 and 204. To compare T2 with that experiment, we kept its archived lap IDs only when their split still agreed and every draw had valid telemetry. This retains 255 of the original 258 timed driver laps and 176 of 184 timed final-stint laps. The full-lap and individual section tests use the same rule with the original assigned IDs and each section's own telemetry requirements. The T1 braking test needs continuous speed, position and pedal measurements. Each lap contributes once to its holdout on each draw. Tables average the three draw scores with equal weight. The draws describe sensitivity to line choice on one race.

## Corner-speed fit

The training telemetry identifies nine distinct, grip-limited apexes. T1 and T2 share one low-speed point in this fit. The separate T2 timing window below keeps its own physical gates. Each entry in the table is the mean across draws of the RMS error over nine held-out corner medians, in km/h.

| Calibration | Unseen drivers | Final stints |
|---|---:|---:|
| Point mass from the final line search | 6.259 | 7.938 |
| Two-track with that car's parameters | 8.578 | 10.607 |
| Point mass refitted on the final line | 5.504 | 7.102 |
| Two-track refitted on the same final line | 5.579 | 7.113 |

Comparing the refitted two-track car with the original point mass gives an apparent improvement on two of three lines. Giving both envelopes the same final-line refit removes that advantage. The matched zero-load-transfer force and lap tests pass. The held-out accuracy gate for adopting the two-track envelope remains open. [Held-out scores by draw](barcelona-paired/s2.csv)

We also repeated the roadmap comparison on its exact eight full-field lines, using the page sweep order and seeds 1–7. The original point mass reproduced 8.425 ± 0.392 km/h (mean and sample standard deviation). Two-track with those parameters missed by 9.960 km/h on average. Refitting on each final line gave 7.882 km/h for the point mass and 7.848 km/h for two-track. Two-track led on six of eight draws, with a mean advantage of 0.034 km/h in sample. This small advantage did not carry through to the held-out comparison above. [Full-field results for all nine corners and eight draws](barcelona-paired/full-field-corners.csv)

## Turn 2

The T2 gates are the original reference-window fractions projected as physical points from the training reference onto each drawn line. Their spacing on the racing lines is about 107 m. All models use these gates to read both their predicted trajectory and held-out telemetry.

**Fixed-boundary controller check.** With QSS entry and exit speeds imposed, MPCC matched the QSS clock within 0.062% on draw 1 and 0.095% on draw 2 at both tested resolutions. Freeing the time objective on those draws shortened the simulated corner by about 0.05 s and increased its held-out time error. Their minimum speeds sat at the imposed entry gate. On draw 0 the native solver reported infeasibility and the refined solver reached its iteration limit. Retaining the entry state, track edges, exit position and tangent but maximising exit speed gave 186.87 and 186.86 km/h on the two meshes against the required 188.42 km/h. That diagnostic is a local optimisation. Draw 0 failed the fixed-boundary test and contributes no free-MPCC score for that test. [Parity checks](barcelona-paired/parity.csv) · [Fixed-boundary scores](barcelona-paired/fixed_turn2.csv)

**Predicted T2 entry.** Upstream MPCC starts before T1 braking, inherits the modelled approach state and predicts entry into T2. The continuous hybrid chooses both T2 boundary speeds over the lap. QSS here uses the same refitted two-track car. Entries are mean absolute errors against individual laps.

| Holdout | Model | Entry speed (km/h) | Minimum speed (km/h) | Time (s) |
|---|---|---:|---:|---:|
| Unseen drivers | QSS | 8.60 | 8.70 | 0.383 |
| | Upstream MPCC | 14.50 | 14.89 | 0.461 |
| | Continuous hybrid | 14.82 | 15.22 | 0.459 |
| Final stints | QSS | 5.96 | 6.44 | 0.368 |
| | Upstream MPCC | 12.07 | 12.98 | 0.446 |
| | Continuous hybrid | 12.42 | 13.32 | 0.444 |

Held-out median entry speeds were 124.5 and 127.8 km/h. QSS predicted 132.3–133.5 km/h, upstream MPCC 137.7–140.9 and the hybrid 139.3–140.1. Moving the local MPCC start 150 m earlier on the 2 m mesh changed entry by less than 0.02 km/h on each draw. The pre-S1 checkpoint's QSS prediction was 152.5 km/h. Geometry, fitting, stint reconciliation and gate projection changed together, so the difference between revisions cannot isolate a single cause. [T2 results by draw](barcelona-paired/turn2.csv)

## Turn 1 braking from measured approach speed

Both models start at the measured speed of each lap at the nearest QSS node to 505 m, between 504.1 and 505.9 m across draws. The remaining states and energy plan come from training. QSS runs forward and backward on an open section. The hybrid replans every 80 m with 240 m of lookahead. Both carry the predicted speed to the apex learned from the training laps, 30 m past the T1 map marker at 833.3–833.6 m. The held-out speed at that apex is used only for scoring.

Telemetry brackets brake onset between the last pedal-off and first sustained pedal-on sample. We score the bracket midpoint. Each model declares onset at the first two consecutive segments with wheel braking above 0.1 g. Deceleration is the average rate of speed loss between the downward crossings of 280 and 180 km/h. All three metrics were supported on the same 189 unseen-driver laps and 126 final-stint laps on every draw.

| Holdout | Model | Brake-onset MAE (m) | Deceleration MAE (m/s²) | Apex-speed MAE (km/h) |
|---|---|---:|---:|---:|
| Unseen drivers | QSS | 24.73 | 2.44 | 9.26 |
| | Hybrid | 24.94 | 2.76 | 16.01 |
| Final stints | QSS | 21.26 | 1.85 | 7.18 |
| | Hybrid | 21.41 | 2.06 | 14.15 |

The average of the draw medians puts measured onset at 649.5 m for unseen drivers and 653.3 m for final stints. QSS began braking at 672.6 m and the hybrid at 673.3 m. The median telemetry bracket was about 24 m wide. On each draw, both models started braking beyond the *end* of the observed bracket on a majority of the matched laps. The small difference between solvers is below the resolution of that comparison.

The observed deceleration medians were 25.72 and 27.33 m/s². QSS predicted 27.75 m/s² and the hybrid 28.18 m/s². Both reached 180 km/h farther down the road than telemetry. At the apex, the measured medians were 125.1 and 128.1 km/h. QSS carried 134.6 km/h and the hybrid 141.7 km/h. Supplying the measured approach speed reduced braking-location error, but changed hybrid apex MAE by only about 0.025 km/h and QSS apex MAE by less than 0.001 km/h. Approach speed alone cannot explain the residual. The experiment shows late braking and excess speed through the complex. It leaves the contributions of the local line, the assumed car and the driver's braking policy unresolved. [Braking scores, including nominal-speed controls](barcelona-paired/braking.csv)

The primary T1 replay uses a 4 m mesh. Across five input speeds per draw, refining to 2 m or 1 m changed apex speed by at most 0.59 km/h and the band deceleration by at most 0.10 m/s². On draw 0 the 2 m mesh moved the first sustained braking threshold by up to 17.86 m. The 1 m and 4 m onset locations agreed within 3.25 m across all three draws. The onset ranking between controllers is unresolved at this resolution. [Braking mesh checks](barcelona-paired/braking-mesh.csv)

## Full lap and section map

The full-lap test needs one periodic optimisation per car and line on each of three meshes (12, 4 and 2 m), followed by a rolling replay. The finest solve used 2,282–2,289 distance intervals. One representative prediction per draw is scored against every eligible measured lap. In the separate T1 test, each lap supplies its own approach speed. The periodic solver and replay closed their vehicle and battery states on all three lines. The replay used 42–46% of the QSS segment energy allowance, deployed 2.14–2.16 MJ per lap and stayed within a 0.51–0.60 MJ charge swing. Its 4 m and 2 m periodic lap times differed by at most 0.03 s.

| Holdout | Common laps | QSS lap MAE (s) | Hybrid lap MAE (s) |
|---|---:|---:|---:|
| Unseen drivers | 279 | 5.17 | 3.86 |
| Final stints | 195 | 4.06 | 2.75 |

Both simulations ran faster than the measured median lap. The hybrid added about 1.31 s to the QSS lap and lowered lap-time MAE by about 1.31 s on both holdouts. Its largest section improvement was T5–T6, about 0.39 s on both groups. Its T1–T3 time error rose by about 0.02 s and its back-straight error rose by 0.07–0.13 s. Changes in the battery allowance and transient dynamics both contribute to the full-lap comparison. [Lap scores](barcelona-paired/laps.csv) · [All eleven sections by draw](barcelona-paired/sections.csv)

![Barcelona circuit with the change in absolute time error through all eleven sections](barcelona-paired/section-map.png)

## Turn 9 on FP2 long runs

**A tight bend in the public reference drives the 138 km/h QSS prediction.** Its peak curvature is 0.01538 per metre (65.0 m radius), 38 m past the T9 marker. The searched lines peak 24–26 m past the marker at 0.00892–0.00937 per metre (106.8–112.1 m radius). With the same fitted tyres and aero, the two-track lateral speed limit at the public peak averages 138.2 km/h. The open-section solver reaches that limit on all three fits. At 203 km/h the public peak would demand about 5.0 g of lateral acceleration.

Both paths use the same measured speed at the approach gate on each lap. The original T9 section spans 2,682.4–2,954.2 m on the public reference. The searched path crosses the same physical gate planes and averages 268.9 m between them, against 271.8 m on the reference. Of the 125 FP2 long-run laps in the preceding comparison, 122 had supported gate times and 103 also had continuous supported speed through the section. These 103 include all 17 drivers and 21 stints. Mean approach speed was 218.1 km/h (185.3–226.3). The car, aero-zone schedule and deployment threshold are shared within each Sunday fit. QSS can accelerate or brake freely to a run-out 150 m past the exit. Telemetry at the exit is used only for scoring.

| Same 103 laps | Mean corner minimum (km/h) | Mean speed at 2,895.1 m (km/h) | Mean corner time (s) | Minimum-speed MAE (km/h) | Corner-time MAE (s) |
|---|---:|---:|---:|---:|---:|
| FP2 telemetry | 198.95 | 202.71 | 4.534 | — | — |
| QSS, public line | 137.95 | 137.96 | 5.238 | 61.00 | 0.704 |
| QSS, searched line | 196.07 | 196.28 | 4.336 | 8.03 | 0.211 |

The earlier 138 versus 203 km/h comparison was at one station on the full-lap plot. The measured minimum on each lap can occur elsewhere. The searched line was closer on minimum speed on **103/103 laps** and on corner time on **95/103**, averaging each lap’s absolute errors across the three fits. It still predicted the corner about 0.20 s fast on average. Some excess approach speed builds up before the searched car reaches the bend.

![Matched-entry Barcelona T9 speeds and the curvature of the public and searched paths](barcelona-paired/fp2-t9.png)

**Curvature-only replay.** Keeping the public arc length, grade, car, energy policy and entry speeds and replacing only its curvature profile with the searched one raised the minimum from 137.95 to **196.02 km/h** and shortened the clock from 5.238 to **4.386 s**. Putting the public curvature on the searched geometry gave **137.98 km/h**. A narrower intervention blended in searched curvature over the first 15 m after the T9 marker and kept it through the exit. It restored **196.24 km/h at the quoted station**, while the earlier public bend around 2,780 m became the limiting feature, leaving a section minimum of **187.82 km/h** and a clock of **4.658 s**.

Rebuilding the same timing-feed map independently from all 125 FP2 laps with the standard 40 m smoothing window produced a 66.0 m peak radius. Doubling that window gave 76.8 m. This shows the tight bend repeats in the public positions and its inferred radius depends on smoothing. The public feed cannot resolve a driver’s actual lateral path. An independently measured trajectory through the 2,780 m and 2,892 m curvature peaks would test the remaining interpretation. Repeating the direct replays on each path’s native mesh changed minimum speed by at most 0.08 km/h and section time by at most 0.007 s. [Per-draw geometry and replay scores](barcelona-paired/fp2-t9-scores.csv) · [Measured and predicted values by lap](barcelona-paired/fp2-t9-laps.csv)

### Full lap with the searched line through T9

On the same 103 FP2 laps, using the searched path through T9 with 50 m joins brought **both T9 time and full-lap time closer on 84 laps**. T9 time alone improved on 101. Each of the three Sunday car fits lowered both mean absolute errors. The all-public run reproduced the earlier FP2 full-lap benchmark.

| Same 103 laps | Mean T9 time (s) | Mean lap time (s) | T9 mean absolute error (s) | Lap mean absolute error (s) |
|---|---:|---:|---:|---:|
| FP2 telemetry | 4.534 | 83.260 | — | — |
| QSS, public throughout | 5.201 | 85.074 | 0.667 | 2.194 |
| QSS, searched through T9, 50 m joins | 4.885 | 84.743 | 0.375 | 2.014 |
| Sensitivity, 40 m joins | 5.397 | 85.451 | 0.863 | 2.477 |
| Sensitivity, 60 m joins | 4.618 | 84.377 | 0.193 | 1.808 |

Both ends of each join sit within the original T9 timing gates. In the primary run, the first and last 50 m connect the paths smoothly in position, heading and curvature, leaving 172 m on the searched line between them. The public coordinates and curvature stay fixed everywhere outside T9. QSS drives a continuous lap for each fit and path, with the same 35 kg fuel assumption and active-aero zones. It predicts its own T9 entry speed and balances battery deployment against harvest for the complete lap. Each prediction is scored against the same individual telemetry laps. Lap win counts compare each lap's absolute errors averaged over the three fits.

The primary change shortened T9 by 0.316 s and the whole lap by 0.332 s on average. Rebuilding the same joins with the public line as both endpoints and interior shortened T9 by only 0.011 s and the lap by 0.022 s. Including all 122 laps with both timing gates gave 95 wins on both clocks. Across all 125 laps with a lap time, full-lap mean absolute error fell from 2.123 to 1.959 s.

The remaining speed error points to the return to the public line. With 50 m joins, all three fits reached their minimum at 2,922 m, 32 m before the T9 exit. Mean minimum speed rose from 138 to 158 km/h, against 199 km/h measured. The shorter 40 m joins worsened both timing errors. The 60 m joins improved both further on this sample. An independent lateral trace through the exit would test which return path the drivers actually took. [Paired timing scores](barcelona-paired/fp2-t9-full-lap-scores.csv) · [Predictions and battery balance by fit](barcelona-paired/fp2-t9-full-lap-draws.csv)

### Continuous driver lines in FP2

The driver-line experiment uses the optimised line around the whole circuit. T9 has timing gates only.
The full-lap MPCC chooses a continuous trajectory with periodic speed, lateral position, heading, sideslip,
yaw rate and steer angle. Both solvers include longitudinal and lateral wheel load transfer. The model has
no dynamic suspension roll angle. Every MPCC run uses the same 35% share of each QSS segment's deployment
allowance, with a separate check of rear recovery and battery closure. An additional track-width check
samples the lateral path every 0.5 m using the velocity direction at each solver node.

These are conditional replays with the seed 0 Sunday training fit, 35 kg of fuel and a maximum mesh spacing of
12 m. We use 93 of the 103 FP2 laps above. Ten had no earlier eligible lap for that driver. Historical speed
changes, throttle and braking come from completed green FP2 laps before the test lap started. The previous
laps receive more weight for similar tyre ages and compounds. The individual prediction adds the driver's
own history with shrinkage toward the field. Traffic matching uses the observed gap to the car ahead at the
approach and marker of each turn, so those runs require the test lap's traffic conditions. Target speeds,
pedals and elapsed times are reserved for scoring. This is a retrospective test on one circuit and line draw.

| Mean absolute error | Lap (s) | T9 (s) | T9 entry (km/h) | T9 minimum (km/h) |
|---|---:|---:|---:|---:|
| Optimised QSS | 5.030 | 0.335 | 33.45 | 8.32 |
| MPCC without pace history | 3.478 | 0.267 | 11.12 | 9.20 |
| Field history with traffic | 1.656 | 0.161 | 3.82 | 8.31 |
| Driver history without traffic | 1.598 | 0.147 | 3.33 | 7.36 |
| Driver history with traffic | 1.588 | 0.147 | 3.32 | 7.35 |

With the same traffic information, driver history improved T9 time on 65/93 laps and full-lap time
on 48/93. On 20 laps within 1.5 s of another car at the T9 marker, adding traffic to the driver history
reduced T9 minimum-speed error from 10.89 to 9.73 km/h. On the other 73 it rose from 6.39 to 6.70 km/h.
The driver and traffic replay still averaged 1.50 s fast per lap. Better speed and time estimates alone
cannot establish which line the drivers actually took.

Run both experiments in order after ingesting Barcelona sessions 11307 and 11301.

```sh
.venv/bin/python -m parc_ferme.bench.driver_lines --seed 0 --spacing 12 --workers 4
.venv/bin/python -m parc_ferme.bench.reconstruction --seed 0 --spacing 12 --workers 4
```

The first writes predictions, paired scores and section clocks under
`reports/11301/driver-lines/seed-0-12m/`. The second writes simulated trials, the brake-channel checks
and `trajectories.csv` under its `mhe/` subdirectory. `distance` is distance along the optimised guide.
`ref_m` gives the corresponding station on the public map. Positive `offset_m` is left of the guide.

### Moving horizon reconstruction

The estimator uses the previous prediction as its starting path. It minimises disagreement with speed,
speed changes and pedal observations, lateral departure from the starting path and steering rate.
Each 480 m window commits roughly 240 m and hands all six vehicle states to the next window. There is
no forced return to the guide. Road position places measurements along the circuit. The public position
feed supplies no direct lateral measurements. A same-car closing speed over 80 m and the gap ahead relax
the lateral penalty in traffic. They cannot identify which side a driver chose.

The car fit stays fixed. Each FP2 lap's tyre adjustment uses only earlier completed laps, with compound,
age and driver effects on low-speed corner minima. Seven of the 17 held-out laps reached the lower
bound of the log-grip adjustment (−0.04). This proxy can confound driver pace and tyre grip. Pit and
neutralised laps are excluded. The experiment does not model restarts or race incidents.

**Known trajectories.** The forward simulator generated 24 laps with random hidden line and speed preferences,
using the same dynamics as the estimator. Synthetic sensors sampled at 4 Hz with speed quantisation,
speed noise and longitudinal position noise. The first 12 trials calibrated a nominal 90% simultaneous
band from the maximum absolute error per lap. On the other 12 the starting line's mean absolute lateral
error was 0.491 m. Reconstruction reduced it to 0.486 m, with a mean worst error of 1.85 m per lap.
All 12 paths fell inside the ±2.66 m band. The sample is small and the band is wide. The exported
`synthetic_low_m` and `synthetic_high_m` apply that scale to real estimates, widening it in traffic.
They have no verified coverage on real cars.

**Held-out brake channel.** We repeated the last eligible lap of each driver with the brake channel
hidden throughout. The estimated net wheel force predicted braking at a threshold of 0.1 g.
Over 5,329 supported raw brake readings, including transitions, F1 was 0.881 against 0.924 from the
earlier-lap pedal history. On intervals with stable binary readings the corresponding distance-weighted
scores were 0.968 and 0.989. The full-input estimates moved just 5.3 cm from the starting path on average
over solver nodes. The brake check tests the inferred controls. Validating lateral accuracy on real laps
still requires synchronised independent position or calibrated camera observations.

### Which measurements locate a car across the track?

We replayed the same 24 synthetic trajectories and verified each lateral truth against the first run.
The first 12 calibrate separate whole-lap uncertainty bands. The next 12 measure distance-weighted
mean absolute error (MAE). The shared car model includes left/right load transfer, sideslip, yaw and
steering. It has no sprung-body roll state. The road-wheel angle and yaw rate come from the simulated
state. The signed lateral acceleration at the centre of gravity comes from the body force balance.
These are hypothetical measurements. Feeding a controller's own predictions back into it would supply
no independent evidence about a real driver.

We kept the 4 Hz speed and pedal samples fixed. For each extra channel we sampled the simulated
midpoint series at 20 Hz with 1 m longitudinal registration noise, then interpolated to the same
simulation mesh. We assumed independent Gaussian sensor noise of 0.10° at the road wheel, 0.5°/s
in yaw rate and 0.20 m/s² in lateral acceleration. The robust residual scales were 0.25°, 1°/s and
0.60 m/s² respectively. Each subset saw the same noisy readings. The simulator and estimator share
equations and parameters, which makes this a favourable test.

| Added measurements | Lap MAE (cm) | Reduction vs speed and pedals | T9 MAE (cm) |
|---|---:|---:|---:|
| None | 48.62 | — | 36.95 |
| Steering | 43.65 | 10.2% | 32.39 |
| Yaw rate | 37.13 | 23.6% | 28.31 |
| Lateral acceleration | 32.64 | 32.9% | 26.26 |
| Steering + yaw | 35.52 | 26.9% | 25.53 |
| Steering + lateral acceleration | 31.20 | 35.8% | 23.72 |
| Yaw + lateral acceleration | 30.79 | 36.7% | 23.89 |
| All three | 29.50 | 39.3% | 21.64 |

All seven additions improved all 12 test laps. The original estimator already used the change in
kinetic energy per kg per metre through its speed-squared residual. Nearby paths can have comparable
speed histories. The motion measurements help constrain curvature, while a lateral fix locates
the path across the road.

Increasing the lateral prior scale from 0.55 m to 1.65 m reduces its quadratic weight ninefold.
Alone this reduced MAE to 47.47 cm. With all three sensors it reached 20.47 cm. A synthetic lateral
reading with 20 cm standard deviation at the start and at the node nearest each 100 m marker reduced
that to 10.62 cm, or 10.67 cm excluding all measured nodes. With the same fixes and relaxed prior,
omitting the three sensors gave 29.78 cm. These figures assume known marker locations and no common
measurement bias. The relaxed penalty and position fixes are experimental options only.

Without a start fix, the first node inherits the prior's offset. A 2.034 m error there on calibration
lap 4 set the entire band for several variants. With the relaxed prior and all sensors, adding only
the start measurement reduced the radius from 2.034 to 1.316 m. Adding the later fixes reduced it to
0.699 m, but just 9 of 12 complete test laps fit inside that nominal 90% band.

We froze the settings and the radii, then generated 24 new paths (trials 24–47).

| Fresh test | Lap MAE (cm) | MAE excluding every fix (cm) | Band radius (m) | Whole laps covered |
|---|---:|---:|---:|---:|
| Speed and pedals | 47.59 | 47.53 | 2.659 | 20/24 |
| All three motion sensors and relaxed prior | 21.06 | 21.03 | 2.034 | 24/24 |
| Same plus start and 100 m fixes | 11.03 | 11.10 | 0.699 | 19/24 |

All five misses in the final row occurred between position fixes. Two were in the first 100 m.
The largest error reached 0.828 m. The small mean error does not justify 90% whole-lap coverage
at this radius. The band is calibrated from only 12 maxima.

**Can the reconstruction distinguish two lines?** We compared all 276 pairs of fresh paths at the
same distance along the optimised guide, weighting by interval length. For an illustrative 0.50 m
separation, a detection must reach that distance and identify the correct side. The original
estimator never resolved a half-metre gap in this sample. All three sensors with the relaxed prior
resolved 67.6% of true gaps, rising to 84.3% with lateral fixes. In the latter case 91.2% of detections
were correct. Of true gaps below 0.50 m, 8.0% were flagged incorrectly. These are point estimates
on paired synthetic paths. The pairs share underlying laps and each lap shares the same starting
profile. Real driver positions still need independent validation.

![Lateral errors in 100 sections of simulated Turn 9](barcelona-paired/synthetic-t9-lateral.png)

[All paired scores](barcelona-paired/synthetic-sensor-scores.csv) ·
[Synthetic lateral errors by bin](barcelona-paired/synthetic-t9-lateral.csv) ·
[Fresh test laps](barcelona-paired/synthetic-sensor-confirmation.csv) ·
[Line separation at three thresholds](barcelona-paired/synthetic-separation.csv)

### Working backwards from Turn 9

The 100 equal bins span public stations 2,682.44–2,954.21 m. We kept the driver-and-traffic
predictions fixed and used the location feed to interpolate crossing times. Of 93 assigned laps,
89 had support through the whole section, spanning 17 drivers and 1,537 speed samples. The remaining
four lacked supported crossings or speed intervals. A typical lap has only 17 interior speed readings,
and simulation steps reach 12 m. The bins localise broad features. They cannot resolve 100 independent
changes in a driver's inputs. All errors below compare observations with forward predictions.

![Speed and kinetic energy errors by station in real Barcelona FP2](barcelona-paired/fp2-t9-energy.png)

The largest error in the rate of kinetic energy loss is near bin 29 (2,759–2,761 m).
Bins 21–30 average 150 kW of absolute error. The speed discrepancy builds later and reaches
8.0 km/h in bin 77 (2,889–2,892 m). Over bins 71–80 the simulation runs 6.43 km/h fast with a
7.86 km/h MAE. Scoring just the 164 raw speed samples in this region gives an 8.01 km/h MAE.
The simulation crosses T9 85 ms early on average on these laps.

For each lap we found the largest peak-to-subsequent-trough drop in translational kinetic energy
using an assumed fixed 803 kg. Its average start and end were 2,751 and 2,864 m from telemetry,
compared with 2,750 and 2,861 m in the simulation. Telemetry implies a drop of 497 kJ over
1.90 s against a simulated 385 kJ over 1.83 s. The mean of individual loss rates is 262 vs
211 kW. Sampling the simulated speed at the observed stations gives 376 kJ. The estimated net
loss includes all forces and cannot separate braking, regeneration, drag, grade or tyre losses.
It exceeds the simulated drop on 82 of 89 laps. The shortfall averages 142 kJ on the 57 laps with
a brake flag and 59 kJ on the 32 without one. That association does not identify a brake fault.

We then withheld the interior locations, excluding the fixes that bracket either timing gate.
Each score averages the absolute station differences within each lap, then takes an equal-weight
mean across laps. The 1,373 interior fixes test progress along the reference. The feed cannot
validate a lateral trajectory.

| Backwards estimator | Timing anchors | Along-track MAE (m) |
|---|---|---:|
| Simulated clock | Exit | 5.64 |
| Integrate measured speed backwards along the simulated path | Exit | 3.26 |
| Also fit the simulated kinetic energy change and rate | Exit | 4.48 |
| Constant progress | Both | 3.71 |
| Speed integral scaled to both gates | Both | 3.12 |

The energy fit stretched the remaining distance by a single factor from 0.95 to 1.05 in steps of
0.001. It minimised the sum of mean squared deviations in specific kinetic energy relative to the exit
and its time derivative, each divided by the corresponding observed mean square. The fit reached a
bound on 20 laps. The speed integral alone beat the simulation clock on 68 laps. Matching the model's
energy curve improved on that integral on just 30. Energy is derived from speed and supplies no extra
sensor channel. The estimated loss amplitude is the first issue to address before using the simulated
curve to place the car.

[All 100 bins](barcelona-paired/fp2-t9-energy.csv) · [Per-lap energy and station errors](barcelona-paired/fp2-t9-backwards.csv)

After the two full-lap commands above, reproduce the sensor study and the independent FP2 check with

```sh
.venv/bin/python -m parc_ferme.bench.sensors --workers 4
.venv/bin/python -m parc_ferme.bench.turn9_energy
```

The results are in the `sensors/` and `t9/` subdirectories of `reports/11301/driver-lines/seed-0-12m/`.
In the sensor tables, `base` uses speed and pedals, `weak` relaxes the lateral prior, `all` adds
the three motion channels, `fix` adds observations every 100 m and `start` initialises the first offset
from a noisy observation. In the FP2 table, positive `bias_kph` means the simulation is fast, negative
`dt_ms` means it takes less time, and positive `observed_loss_kj` means the car slows down.

### Does braking in sections 21–40 explain the speed error at 77?

We use the simulator to reconstruct the forces and energy changes that could explain a driver's
speed, then check whether the inferred behaviour helps predict a later part of the lap. This is a
conditional replay. It uses the test lap's early pedals and observed traffic. The section 77 speed is
reserved for scoring. The earlier scan of all 89 laps identified the diagnostic window and section
77, so independent replication still needs a new session.

Twenty-eight laps finished by 15:47:30 UTC, six straddled that cutoff and 55 started after it.
We fit two straight lines on the earlier laps using the residual between observed and original
simulated net kinetic energy loss from 2,736.8 to 2,791.1 m. We use a common 803 kg reference to
compare speeds. The force audit uses the changing segment mass. The 13 braking laps gave an extra
141.94 kW times seconds on the brake minus 6.07 kJ. The 13 reduced-throttle laps without braking
gave 204.28 kW times seconds below 95% throttle minus 98.59 kJ. Two other laps stayed at power.
Each reading holds to the next one or the end of section 40, whichever comes first. A brake flag
takes precedence. There were only about three readings per window. Exact pedal timing and brake
pressure are unresolved.

On 38 later braking laps the original simulation lost 141 kJ against 232 kJ inferred from speed.
On the other 17 laps it lost 110 kJ against 92 kJ. Eleven of those 17 reached zero throttle.
The history supplied to the optimiser already smoothed the difference between regimes, targeting
164 and 133 kJ respectively. With fuel, grip and roll enabled the simulation produced positive
net wheel effort above 0.1 kN during 8.33 of 19.79 seconds with a measured brake flag. This is a
control mismatch in the simulation. The data cannot determine the actual brake torque or the split
between regeneration and friction braking.

The local intervention holds the model's own speed at the start of section 21 and constrains its
change in squared speed to the end of 40 using the fitted additional work. The solver then tries to
return to the old pace target. On braking laps it removes 68 kJ more in sections 21–40 but 68 kJ
less between there and 77. The second intervention applies the same specific energy change to the
pace target, preserving its subsequent energy increments to the end of T9. It tapers the change over
the next 150 m. The simulated speed at 77 remains free.

![Speed error through Turn 9 by pedal regime](barcelona-paired/fp2-t9-controls.png)

| Full-lap replay | Section 40 MAE (km/h) | Section 77 MAE (km/h) | T9 MAE (s) | Lap MAE (s) |
|---|---:|---:|---:|---:|
| Original driver and traffic model | 5.97 | 8.38 | 0.140 | 1.612 |
| Declining fuel mass | 5.97 | 8.30 | 0.140 | 1.665 |
| Also adjust effective grip | 5.89 | 7.54 | 0.133 | 1.502 |
| Also include dynamic roll (baseline) | 5.89 | 7.54 | 0.133 | 1.502 |
| Baseline with local correction | 3.92 | 7.52 | 0.121 | 1.488 |
| Carry the correction through T9 | 3.92 | 4.97 | 0.098 | 1.440 |
| Baseline without T9 deployment | 5.87 | 8.41 | 0.131 | 1.482 |
| Baseline with combustion energy cap | 6.43 | 6.24 | 0.126 | 1.157 |
| Cap and carry together | 5.44 | 4.94 | 0.104 | 1.119 |

Carrying the change reduced section 77 MAE on 35/38 braking laps (9.26 to 5.63 km/h) and
10/17 lift laps (3.69 to 3.50 km/h). On the 33 laps from driver stints absent from the correction
fit, the overall change was 5.89 to 3.79 km/h. Adding the fuel cap to the carry run improved
braking laps to 5.08 km/h and worsened lift laps to 4.64 km/h. The combined lap remained 0.87 s
fast on average. A small overall speed bias masks opposite errors on the two groups.

#### Which car, tyres and fuel?

* The 17 drivers share the field car fitted on the Sunday training split. Each replay has its own
  earlier FP2 pace and pedal history, gap information, tyre age and compound. There are 29 medium
  laps at ages 11–21 and 26 soft laps at ages 4–13. The four hard laps in the 89-lap sample were
  earlier. Driver and tyre effects overlap.
* The grip multiplier estimates age, compound and driver effects from earlier slow-corner minima
  at T5, T10 and T12. Its mean was 0.968 for mediums and 1.018 for softs. Twenty of 55 estimates
  hit a log-grip bound of ±0.04. This single adjustment per lap is a proxy. The separate S6
  mixed-effects wear forecast, tyre temperatures, physical tread loss and brake-disc heat are
  outside this replay.
* A linear roll angle and rate model feeds transient wheel loads into the tyre equations. Assumptions
  are 320 kg m² inertia, 300 kNm/rad stiffness, 0.7 damping ratio and 75% suspended moment. We solve the
  constant-moment response per segment and transfer the remaining angular impulse to the wheels.
  Baseline peak absolute roll through T9 averaged 0.94°. The change in mean section 77 error was below
  0.001 km/h on this mesh. We have no measured suspension parameters for these cars.
* FP2 refuelling is unknown. Each stint starts at an assumed 35 kg of fuel above a 768 kg base.
  The RPM and throttle fuel model supplies prior completed flying-lap burns. Gaps and out laps use
  the previous average, falling back to 0.976 kg. The forecast burn is apportioned by historical
  throttle and time, giving 790–801 kg at T9. The running mass follows that forecast throughout
  the solve. It is not updated from private fuel-flow measurements.
* The fuel audit subtracts motor deployment from positive rear shaft work. With 39.5 MJ/kg
  and a constant 48% conversion implied by 400 kW at 3,000 MJ/h, the baseline requires 1.101 kg.
  The central RPM and throttle estimate averaged 1.003 kg on 53 supported test laps. Baseline
  demand was inside the upper fuel scenarios on all 53. The cap uses the prior forecast averaging
  1.010 kg. It limits total combustion work while restricting each segment's deployment to the
  reference simulation. Sectional fuel distributions still differ. In the combined run T9 needed
  55.5 g against an estimated 51.9 g, while the back straight needed 82.5 g against 90.0 g.
* The periodic battery audit balances deployment against available rear-axle recovery. The combined
  run used 1.16 MJ per lap on average and required at most 0.52 MJ of charge swing in the 4 MJ store.
  No deployment occurred between the start of 21 and the centre of 77. Removing deployment across
  the entire turn also changes entry and exit decisions. These are feasible schedules, with no
  access to actual battery charge or team energy maps.

[Scores by pedal regime](barcelona-paired/fp2-t9-controls.csv) ·
[Car, stint, grip and signed section 77 errors](barcelona-paired/fp2-t9-cars.csv) ·
[Speed by bin](barcelona-paired/fp2-t9-control-profile.csv) ·
[Fuel and timing by section](barcelona-paired/fp2-t9-fuel.csv)

In the tables, `full` is the physics baseline, `corrected` changes only early work, `carry` changes
the downstream pace target too, `budget` applies the fuel cap alone and `combined` uses both.
After the Turn 9 energy command, run

```sh
.venv/bin/python -m parc_ferme.bench.turn9_controls --workers 5
```

### Team cars and tyre temperature on the same 55 laps

The **ideal lap** is a reference. The unconditioned full-lap MPCC takes 79.938 s with the field
car, a time objective, steering and line penalties and a fixed electrical policy. The optimised
line is a common guide. Each solve can change lateral offset, speed and steering around that guide.
The **forward model** uses earlier laps to predict one driver's next lap. The **conditional replay**
also uses that lap's traffic and the T9 pedal measurements through section 40. A separate **MHE
reconstruction** uses observed telemetry to infer the path taken. The times and speeds here test
the first two driver simulations. They cannot validate a driver's lateral position.

This is a retrospective transfer from the Sunday race training split to Friday practice, on one
track and one geometry draw. Even the forward mode uses a car fit that would have been unavailable
on Friday. For FP2 itself, driver history rolls forward only as laps finish. The forward solve
receives no current-lap speed, lap time, traffic, brake or throttle measurements. Tyre age and
compound are given, and weather comes from the last reading before the lap. The replay keeps
the earlier energy intervention and electrical allowance. The forward solver gets 70% of the
unconditioned MPCC deployment allowance at each station. Compare changes within each group.
Subtracting the two groups would mix pedal, traffic and electrical policy changes.

| Inputs and model | Lap MAE (s) | T9 MAE (s) | Section 77 MAE (km/h) |
|---|---:|---:|---:|
| Previous times and historical speed profile alone | 0.986 | — | 5.50 |
| Forward with S6 tyre wear | 0.940 | 0.111 | 5.75 |
| Forward with wear and thermal grip | 0.917 | 0.110 | 5.64 |
| Forward with thermal grip and heat-dependent wear rate | 0.919 | 0.110 | 5.65 |
| Earlier replay with field car and slow-corner proxy | 1.119 | 0.104 | 4.94 |
| Replay with team car and recent time, no direct wear term | 1.207 | 0.099 | 4.91 |
| Replay adding S6 wear | 0.903 | 0.097 | 4.41 |
| Replay with wear and thermal grip | 0.880 | 0.097 | 4.42 |
| Replay with thermal grip and heat-dependent wear rate | 0.882 | 0.097 | 4.42 |

**Where it helps.** S6 reduced absolute lap error on 42 of 55 replays and absolute section 77
error on 33. The earlier field-car proxy and team-only runs differ in several inputs. Treat the
change between them as a comparison of packages. For forward predictions, thermal grip reduced
lap MAE by 0.023 s. Resampling the 17 drivers with replacement, keeping each driver's laps
together, gave a 95% range for the change of −0.051 to +0.007 s (10,000 draws, seed 0). Changing
the wear rate with heat added 0.002 s of error. These small differences do not establish the
thermal parameters.

**Where it fails.** The forward model with heat-dependent wear still runs 0.592 s fast on average.
At section 77 it is 5.19 km/h fast on the 38 braking laps and 2.05 km/h slow on the 17 lift laps.
Even the historical speed profile alone has lower overall error there. The conditional replay
reduces the braking bias to +0.62 km/h but leaves −2.46 km/h on lift laps. The choice and duration
of the driver's input remain important.

#### What changes as the car moves

* **Team and driver.** The nine teams use the fitted S3 mechanical grip and corner downforce
  multipliers on the two-track car. The 17 drivers each get their own past speed and pedal
  profile, regularised toward the field, and a soft two-second-scale penalty around their median
  time from up to three earlier completed laps. First principles and many settings, including
  power and roll parameters, are shared. We have no measured individual setup sheets.
* **Wear.** The S6 training panel has 319 hard, 156 medium and 67 soft laps. Effective log-grip
  loss per lap is 0.00383, 0.00551 and 0.00656 respectively. Grip starts at the reported age
  and changes with distance. Only compound level and age terms transfer, centred on the median
  training effect. The driver intercept, old stint effects and race track evolution stay out.
  A driver-compound slope is available for 22 test laps, with negligible fitted variation.
  The others use the compound rate. No hard tyres appear in this test.
* **Temperature.** At each roughly 12 m interval, axle loads and slip work from the solved motion
  drive a front and rear surface and core heat balance. Cooling uses speed, air and track
  temperature. Front brake heat decays over a 500 m half-distance and supplies some core heat.
  The model assumes 2% longitudinal slip, 55% heat retention from slip and 3% transfer from
  released disc heat. Grip is multiplied by `exp(−0.00005 × (0.8 surface + 0.2 core − 95)²)`
  with temperatures in °C. The solver reapplies both axle schedules to lateral force and the
  combined braking and cornering limits until the largest grip multiplier discrepancy is below
  0.001. Every pass starts from the same initial state, so iteration cannot add extra wear.
* **Permanent effect.** The separate sensitivity test multiplies each axle's local rate of
  ageing by `1.25^((surface − 90)/10)`. The resulting equivalent age accumulates, even after
  the tyre cools. The 25% change per 10 °C is an assumption. S6 already reflects the average
  conditions of its training laps. Temperature and mechanical wear can overlap in that fit.
  We have no independent tyre temperatures or tread-depth measurements to separate them.
* **Between laps.** Surface and core temperatures, front disc heat and changes in effective age
  carry across 22 consecutive transitions. At the start of each of 33 sequences, including
  gaps and set changes, surface and core start at an assumed 90 °C and 85 °C, with zero excess
  disc heat. The reported age is retained. Fuel mass follows the previous-lap forecast within
  each lap. The separate audit of actual simulated combustion demand differed from that mass
  schedule by at most 0.036 kg. In the fully coupled forward run, mean fuel use was 1.010 kg,
  mean deployment was 1.14 MJ and peak charge swing was 0.407 MJ. Battery charge balances per
  lap. The model does not infer starting charge or a multi-lap deployment strategy. Dynamic roll
  changes wheel loads through every solve.

![Simulated front and rear temperatures, effective tyre age and grip on Russell's four soft laps](barcelona-paired/fp2-tyre-stint.png)

[Paired scores by compound, pedal and continuity](barcelona-paired/fp2-tyre-scores.csv) ·
[Individual laps, car parameters and simulated states](barcelona-paired/fp2-tyre-laps.csv)

In the files, `predict`, `forward` and `forecast` are the three forward variants in table order.
The replay variants are `combined`, `team`, `wear`, `thermal` and `coupled`. The last variant of
each group changes accumulated wear with heat. `history` compares the earlier median lap time
and the pre-solve speed profile, which has no independent T9 clock.

After the controls experiment above, run the following commands. The simulation command writes
the full traces under `reports/11301/driver-lines/seed-0-12m/tyres/`. Add `--score-only` to
recheck the stored trajectories and their energy and tyre balances without solving them again.

```sh
.venv/bin/parc-ferme barca-backtest
.venv/bin/python -m parc_ferme.bench.turn9_tyres --workers 5 --plot
```

### Carrying car state and predicting T9 braking

In the [paired stint experiment](barcelona-t9-stint.md), the new forward simulation carries
fuel, battery charge and tyre state between laps. Starting charge covered every planned
deployment. State alone barely changed the section 77 speed error. Forecasting the probability
of braking reduced MAE from 5.65 to 5.19 km/h and T9 time MAE from 110 to 104 ms. The report
also compares separate brake and lift profiles, breaks down the lap bias across all eleven
sections and scores the Sunday race separately.

The [100-bin section tests](barcelona-section-trials.md) place the sustained T9 entry
deficit on the exit of T8. Moving the T10–T12 guide toward the public reference cut
that section's timing MAE by 55.5%. Extra electrical deployment before the timing line
cut start-to-T1 MAE by 30.3%, but worsened whole-lap MAE when tried on its own.

## Next test

Test T8 exit acceleration separately from T9 pedal onset and duration. Check the apparent
distance shortfall through T10–T12 against independent track measurements. For line reconstruction,
withhold camera or trackside position measurements at some stations to score the lateral estimates.

The brake-onset and path tests are complete. Matching each measured brake mark left the QSS apex error unchanged. Constraining the hybrid to the QSS path lowered its apex speed by 6.8 km/h. A separate FP2 stint also favoured the public reference path. Adding the measured pedal timing to that path increased T2 time error. Independent position and brake pressure are still needed for attribution. [FP2 transfer test](barcelona-t1-error.md#fresh-barcelona-fp2-stint)

## Reproduce

Run from a checkout with Barcelona session 11307 ingested. Each seed fits the car once for the corner, lap and braking experiments.

```sh
for seed in 0 1 2; do
  .venv/bin/parc-ferme barca-paired --seed "$seed"
done
.venv/bin/parc-ferme barca-draw-scores 0 1 2
```

To reproduce the full-field roadmap comparison, run the published order and its seven alternate sweep orders.

```sh
.venv/bin/parc-ferme barca-field-draw
for seed in 1 2 3 4 5 6 7; do
  .venv/bin/parc-ferme barca-field-draw --seed "$seed"
done
```

The seed directories under `reports/11307/paired_draws/` contain individual lap predictions, controller trajectories, mesh checks and all currently eligible laps. The `common_laps/` directory contains scores on matched lap IDs and the exact T1 and T2 key lists. The frozen assignment is [archived with the benchmark](../src/parc_ferme/bench/barcelona_t2_holdout.csv).

For the T9 measured-entry comparison, ingest sessions 11307 and 11301 and run the three Sunday training fits from the checkout. The scoring step also renders the speed and curvature figure. Outputs are in `reports/11301/t9/`.

```sh
for seed in 0 1 2; do
  .venv/bin/python -m parc_ferme.bench.barcelona_t9 --seed "$seed"
done
.venv/bin/python -m parc_ferme.bench.barcelona_t9 --score
```

Run the continuous T9 path comparison on the same sessions. It writes per-fit clocks, speed traces and paired scores to `reports/11301/t9-full-lap/`.

```sh
for seed in 0 1 2; do
  .venv/bin/python -m parc_ferme.bench.barcelona_t9_lap --seed "$seed"
done
.venv/bin/python -m parc_ferme.bench.barcelona_t9_lap --score
```
