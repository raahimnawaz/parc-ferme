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

## Next test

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
