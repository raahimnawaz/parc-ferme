# Why the Barcelona hybrid carries too much speed through T1–T2

**Cause, found 2026-12-23: the model's road is in the wrong place.** The rest of this page predates that and compares paths without knowing which one stays on the track.

`track.transfer_widths` lays the road's full width around the timing feed's line, as if that line were the road's centre. It isn't. Against the [surveyed centre](barcelona-banking.md) the feed runs outside, inside, outside through the corners, up to 7.3 m from the centre of a road about 11 m wide. The line search then cuts each corner a second time. At T1's apex the model's line is 8.3 m from the true centre, so it is off the track and its corner is too wide.

Checks that don't use corner speeds:

| | Model now | Road in its surveyed place | Feed line |
|---|---|---|---|
| Lap with the car over the true track edge | 37% | 4% | 6% |
| Line shorter than the measured driven distance, seven sections | 77 m | 38 m | 13 m |

**Moving the road is not enough alone.** It takes T1 from +9.5 to −4.3 km/h, but T14 becomes 25 km/h too slow. The too-wide line had been hiding two missing effects. T14 sits in a dip that presses the car down, T3 and T9 go over crests, and most corners are banked. With all three, over eight draws and with grip refitted on each scored line:

| RMS corner-speed miss [km/h] | Unseen drivers | Final stints | Draws better than now |
|---|---|---|---|
| Model now | 6.40 | 8.14 | |
| Road moved | 10.03 | 10.73 | 0 and 0 of 8 |
| Road moved, dips | 5.56 | 6.82 | 7 and 8 of 8 |
| Road moved, dips and banking | **5.40** | **6.48** | 7 and 8 of 8 |

| Miss on unseen drivers [km/h] | T1 | T3 | T4 | T5 | T7 | T9 | T10 | T12 | T14 |
|---|---|---|---|---|---|---|---|---|---|
| Model now | +9.5 | −1.8 | −4.5 | −5.3 | +4.9 | −1.4 | −3.7 | −6.8 | −10.3 |
| All three | −0.4 | −0.5 | +3.8 | −4.3 | −5.9 | +0.1 | −2.8 | +6.5 | −11.5 |

**Later the same day, on white lines measured from an aerial photo, this gain did not hold:** 8.44 and 9.47 km/h ([test and slice breakdown](barcelona-road.md)). The road centre used here was about 1 m off. The cause of T1's error stands: it goes from +9.5 to −3.1 km/h.

What limits this result:

- The combination was chosen after seeing T14 fail, so these held-out laps are no longer untouched. Another circuit is the clean test.
- Without the last grip refit, the three together only tie the model now (6.70 against 6.69 km/h, 4 of 8 draws).
- On unseen drivers nearly all the gain is T1 itself: without it the miss goes from 5.80 to 5.69 km/h. On final stints the other corners gain too, 8.14 to 6.79.
- Banking's own share is not established. Added to the moved road and dips, it wins 3 of 8 draws on unseen drivers and 6 of 8 on final stints.
- T14 is still 11.5 km/h too slow, and T7 and T12 miss by about 6.
- The model can now use the measured road, off by default. The same code places the road at every circuit, but the size of the error elsewhere is not measured. The width database could supply the centre there, though its fit to the feed is up to 39 m out where Barcelona was rebuilt, so that fit has to be fixed first.

[Every draw and corner](barcelona-road-position.csv)

## Earlier investigation

On the 315 previously scored braking laps, the hybrid and QSS are near the same speed roughly 55 m before the apex. By 35 m before it the free-path hybrid is about 10 km/h faster than QSS on unseen drivers. A controlled change to where the hybrid can drive reproduces most of its extra apex speed. Both solvers also brake late on approach. Moving that brake mark has a different effect from changing the path through the turn.

The braking comparisons use 189 unseen-driver laps and 126 reserved final-stint laps, each on the same three training-derived lines. Every controller receives that lap's measured speed before braking. Figures are means across the three draws, with equal weight per lap within each holdout. This is a follow-up on the existing holdouts. The 431-lap T2 clock check below retains the larger timing cohort from the original study. [Original experiment and lap selection](barcelona-paired-draws.md)

![Signed speed error through braking and turn-in on each holdout](barcelona-paired/t1-error-profile.png)

## Which change moves the apex speed?

| Experiment | Unseen drivers, apex MAE (km/h) | Final stints, apex MAE (km/h) |
|---|---:|---:|
| QSS with the original braking limit | 9.26 | 7.17 |
| QSS with an earlier brake mark learned from training | 9.26 | 7.17 |
| QSS matched to each held-out lap's actual brake mark | 9.26 | 7.17 |
| Dynamic hybrid with free lateral position | 15.99 | 14.13 |
| Same hybrid within ±2 cm of the QSS line through T1 | 9.42 | 7.35 |

**Brake onset.** Varying the fraction of available tyre force used for braking from 71% to 78% across the three draws matched the median training onset. This moved held-out brake-onset MAE from 24.7 to 12.4 m for unseen drivers and from 21.3 to 13.3 m for final stints. A separate diagnostic selected the braking fraction independently for each held-out lap to match its measured onset. It reached the midpoint of the telemetry bracket within 1.0 and 1.2 m mean absolute error. The QSS apex speed was identical to the original prediction on every lap in both experiments. The earlier brake mark changes how the car reaches the turn. The QSS forward and backward passes converge again on the corner-speed envelope.

**Lateral path.** The control and intervention use the same dynamic bicycle, grip, weather, deployment allowance, entry state, terminal state and objective. Each solve runs from the upstream speed gate to about 230 m past the apex. Only the allowed lateral displacement changes, between 65 m before and 40 m after the apex. The free controller uses a mean peak displacement of 0.33 m there. Constraining it to ±0.02 m lowered apex speed by **6.8 km/h** on both holdouts. T2 entry MAE fell from **14.68 to 7.99 km/h** and **12.43 to 5.57 km/h**. T2 time MAE fell from **0.456 to 0.404 s** and **0.437 to 0.385 s**.

This local test uses a single horizon to hold the endpoints identical across the two paths. Its free-path apex speed differed from the earlier rolling hybrid by only 0.07 km/h on average. All 315 laps were scored in both conditions on every draw. Repeating five approach speeds per draw at 2 m instead of 4 m spacing changed apex predictions by at most 0.48 km/h for the free and ±2 cm cases. The intermediate ±10 cm case had up to 1.99 km/h mesh sensitivity. The narrow bound is an experimental control. Public positions are snapped to a common line and cannot establish which lateral path the real driver took.

## Where the speed error accumulates

At the downward crossing of 180 km/h, every trace has the same speed. The remaining **distance** to the fixed apex and the **net speed loss per metre** therefore account for the entire signed apex-speed error. The effective deceleration over this interval includes braking, throttle, drag, road grade and any acceleration before the scoring gate. The pedal channel is binary.

| Model and holdout | Error from reaching 180 km/h late (km/h) | Error from subsequent net deceleration (km/h) | Mean signed apex error (km/h) |
|---|---:|---:|---:|
| QSS, unseen drivers | +6.69 | +2.27 | +8.97 |
| Hybrid, unseen drivers | +5.86 | +10.15 | +16.01 |
| QSS, final stints | +4.73 | +2.37 | +7.10 |
| Hybrid, final stints | +4.08 | +10.07 | +14.15 |

The hybrid lost speed at an effective **6.75 m/s²** between 180 km/h and the apex. QSS gave **7.84 m/s²**, and telemetry gave **8.16–8.19 m/s²**. The hybrid reached 180 km/h at a slightly better location than QSS. Its extra apex error appeared after that crossing.

For each lap let L be the remaining projected distance in metres, v the apex speed in m/s and a = (50² − v²)/(2L). The calculation splits the difference in aL into the difference in L times the mean of the two rates, and the difference in a times the mean of the two distances. Converting both terms to signed km/h gives the table, with rounding. This identity localises the error. The path intervention above tests a mechanism that can produce it. From 180 km/h to the apex, speed integrated over time exceeds distance on the projected line by a median 4.2–4.4 m. That measurement discrepancy limits the interpretation of the inferred deceleration.

## What remains in the shared QSS baseline

Changing the reference path can reverse the bias with the car held fixed. Driving the training feed's reference path between the same physical gates gave a QSS mean signed apex error of **−4.4 km/h** for unseen drivers and **−6.3 km/h** for final stints. The searched line gave **+9.0 and +7.1 km/h**, respectively. The minimum-curvature line was close to the searched line on average. Car parameters, approach speed and downstream speed cap were fixed. Each path supplies its own arc length, curvature and grade. The feed reference is a sensitivity test because the measured line across the road is unknown.

A second benchmark learned the earlier QSS brake mark and a single effective 180-to-apex deceleration from **401–402 supported training laps** per draw. Using QSS to predict the 180 km/h crossing, then applying that training rate over the remaining distance, gave apex MAE of **4.12 and 3.59 km/h**. Simply predicting the training median apex speed gave **4.50 and 5.24 km/h**. The more elaborate rule improved the mean for only two of six unseen drivers and eight of twelve final-stint drivers. This is a Barcelona-specific benchmark that uses historical corner speeds. It does not identify tyre grip or brake pressure.

**T2 corner time.** Across 255 unseen-driver and 176 final-stint laps, integrating measured speed between the two timing gates gives mean distances of **111.0 and 112.0 m**. The QSS path spans **107.4 m**. Splitting elapsed time into distance times seconds per metre gives about **0.09 and 0.11 s** of the hybrid's shortfall from distance, plus **0.37 and 0.33 s** from excess average speed. QSS has a similar distance term and speed terms of **0.30 and 0.26 s**. Speed integration and projected gate crossings use different feed channels, so these figures cannot establish the true driven distance. [Per-draw diagnostic results](barcelona-paired/t1-diagnosis.csv)

## Test that would distinguish path error from car or driver error

Record one fresh Barcelona stint with synchronised independent high-rate position and speed, steering angle, yaw rate, lateral acceleration, and brake pressure or wheel torque. Register position to the same physical gates and quantify lateral-position uncertainty relative to the roughly 0.33 m excursion tested here. Freeze the car, brake policy and forecasts before inspecting the new stint.

1. Replay the measured path with the original car and compare against its free-path replay from the same measured approach speed. Score the 180 km/h crossing, net deceleration from there, apex speed and T2 clock. If the excess disappears on the measured path, the chosen line explains it on that stint.
2. Hold that measured path fixed and replay the measured braking inputs. An additional reduction isolates a driver-input contribution, subject to the pressure-to-wheel-force calibration. Compare brake release and the longitudinal speed trace through the final 55 m.
3. If both measured path and inputs leave a repeatable speed error, compare measured yaw rate and lateral acceleration with the bicycle prediction. Those channels can test tyre-force or transient-response assumptions independently of the apex-speed target.

## Fresh Barcelona FP2 stint

The Sunday training fits and three line-search draws were transferred to Barcelona FP2 on 12 June 2026. FP2 supplied 22 cars’ car-data and position streams. The public feed reports progress around the circuit and a binary brake channel. I found no public, synchronised driver trajectory and pressure trace for this stint. The FIA records that it checked rear brake pressure control at this event. Its scrutineering report provides no per-sample measurements for replay. [OpenF1 position](https://openf1.org/docs/#location) · [Car data](https://openf1.org/docs/#car-data) · [FP2 session](https://api.openf1.org/v1/sessions?session_key=11301) · [FIA scrutineering report](https://www.fia.com/system/files/decision-document/2026_barcelona-catalunya_grand_prix_-_race_scrutineering.pdf)

**Stint selection.** Rank tyre sets by the number of timed laps passing the existing green-lap filter, excluding the first and last lap of each set. Arvid Lindblad’s fifth set, on mediums, had the most eligible laps, 12–27 inclusive. No rain was recorded. A yellow during the stint applied to the pit lane. On laps 12, 21, 24 and 27 the position jump bracketing the approach gate exceeded the existing travel bound. All variants solved the remaining 12 laps on all three draws. Each received the same measured speed before T1 braking, 322–337 km/h. The sample mean was 121.92 km/h at the T1 apex gate and 2.767 s between the T2 gates.

| Model and inputs | T1 apex MAE (km/h) | T2 entry MAE (km/h) | T2 minimum MAE (km/h) | T2 time MAE (s) |
|---|---:|---:|---:|---:|
| QSS, searched line | 12.73 | 11.89 | 11.71 | 0.360 |
| Free-path hybrid | 19.75 | 18.82 | 18.89 | 0.439 |
| QSS, public reference path | 4.44 | 6.29 | 6.22 | 0.256 |
| Hybrid, public reference path | 5.08 | 7.21 | 7.13 | 0.238 |
| Same hybrid with recorded brake on/off | 5.07 | 7.27 | 7.20 | 0.282 |

Each entry is mean absolute prediction error on the same 12 laps, averaged across the three Sunday fits. The 36 model evaluations represent 12 observations. The T1 apex is a fixed training-derived speed gate, and the T2 minimum is the lowest speed over the entire scoring window. [Per-lap results and gate headways](barcelona-paired/fp2-stint.csv) · [Per-draw signed and absolute errors](barcelona-paired/fp2-scores.csv)

**Line choice.** The timing feed supplies a shared track shape. QSS starts with a minimum-curvature line and searches within the available track width for offsets that reduce simulated lap time. The free hybrid starts from that guide and chooses steering and lateral displacement under its tyre and vehicle constraints. For the path intervention, the hybrid followed a ±0.10 m corridor around the Sunday public reference from 75 m after the approach gate through the T2 exit. QSS followed the reference itself. FP2 car 41’s reported positions around the complex lay a median 0.04 m from the Sunday reference, consistent with the feeds sharing a map. This agreement measures map registration. Each driver’s physical line remains unknown.

**Brake timing.** After fixing the path, impose the pedal state on each mesh interval fully covered by consistent, supported samples. Brake-on requires net wheel braking of at least 0.1 g equivalent, the benchmark’s existing detection threshold. Brake-off permits coasting and smaller negative wheel force. The optimiser chooses force magnitude and brake balance. Transitions and unsupported samples leave the force free. Observed states covered a median 86% of the approach-to-exit distance. The extra input changed apex MAE by 0.006 km/h and increased T2 time MAE by 0.044 s. Time error grew on all 12 laps in all three draws. Signed mean T2 error went from 0.439 s fast on the free path to 0.237 s slow on the reference and 0.282 s slow with the pedal. Actual brake pressure, rear regeneration and wheel torques would test the force assumption directly.

**Boundary and mesh checks.** All local hybrid runs shared the upstream state except for the measured speed, downstream lateral states, objective, aero schedule, tyre parameters and segment electrical allowance. The original fixed downstream speed made the narrower path infeasible. All reported hybrid variants chose their own speed about 230 m beyond the apex. On draw 0, repeating the 12 laps at 2 m spacing gave path-only and pedal-conditioned apex MAEs of 5.32 and 5.42 km/h and T2 time MAEs of 0.263 and 0.291 s. The ordering of the hundredths-scale apex difference changes with the mesh. The time penalty persists.

**Traffic and battery.** Estimate headway from other cars’ supported crossings at the approach, T1 apex and T2 exit. Another car crossed at least one gate within the preceding 1.5 s on four laps. The free hybrid was 23.5 km/h fast at the apex on those four and 17.9 km/h fast on the other eight. Missed crossings, overtakes and the small sample limit attribution. Traffic changes the measured approach speed and brake timing used in the test. The solver has no wake, tow or opponent response. The hybrid’s segment deployment limits come from the race-fitted, charge-balanced whole-lap plan. Removing electrical deployment throughout the local pedal replay changed mean predicted T2 time by +0.001 s and mean apex speed by +0.012 km/h. Starting the test at measured approach speed absorbs earlier deployment effects. The feed provides no lap-specific state of charge or deployed power.

**Wider FP2 check.** Among tyre sets with at least four eligible laps, 137 laps across 18 drivers supported the same three-draw comparison. The Sunday rule that predicts the 180 km/h crossing and applies a learned late deceleration had 4.36 km/h apex MAE. The training-median apex gave 5.47 and searched-line QSS gave 7.78 km/h. The rule beat the training median for 15 of 18 drivers. On Lindblad’s scored stint the training median was best at 4.08 km/h, ahead of the rule at 4.87. These two empirical rules predict apex speed only. [Results by driver](barcelona-paired/fp2-drivers.csv)

Keep QSS on the same path as the hybrid control. On this stint, changing the assumed path improved both solvers, and the binary brake input did not improve both target metrics. A further test of the cause requires an independently measured trajectory and calibrated brake pressure or wheel torque on the same laps. Leave CFD for a later stage.

## Other FP2 long runs

**QSS had the smaller T2 time error and smaller errors for all three speeds on every one of the 21 other stints.** The comparison covers 17 drivers and 125 of 172 eligible laps. Each tyre set had at least four eligible interior laps before checking telemetry coverage. Every supported hybrid solve succeeded. Requiring the same lap to have usable telemetry and both predictions in all three Sunday fits left 3–10 scored laps per stint. Lindblad’s previously studied fifth stint is excluded.

Both models received the same measured speed at the same pre-braking gate on each lap. The public path supplies the same arc length, curvature and grade to both. The dynamic hybrid starts tangent to that path and holds zero lateral offset at every solver node through the T2 exit. It can recover onto its downstream guide after the exit. Each model retains its frozen Sunday power policy. The FP2 brake, throttle and traffic observations supply no control inputs to either forecast.

| Cohort | Laps | T2 time MAE, QSS → hybrid (s) | T1 apex MAE, QSS → hybrid (km/h) | T2 entry MAE, QSS → hybrid (km/h) | T2 minimum MAE, QSS → hybrid (km/h) |
|---|---:|---:|---:|---:|---:|
| All paired laps | 125 | 0.267 → 0.288 | 7.25 → 8.36 | 11.69 → 12.73 | 10.79 → 11.83 |
| Nearby car ahead | 34 | 0.212 → 0.229 | 5.60 → 6.35 | 9.02 → 9.92 | 8.22 → 9.11 |
| No nearby car observed | 90 | 0.288 → 0.309 | 7.86 → 9.09 | 12.69 → 13.78 | 11.74 → 12.84 |
| Traffic uncertain | 1 | 0.302 → 0.324 | 8.88 → 10.20 | 12.89 → 13.98 | 12.80 → 13.90 |

A lap counts as nearby when another car crossed the approach, apex or exit gate within the preceding 1.5 seconds in every draw, allowing the detecting gate to differ. Hamilton’s lap 25 changed classification across draws. It contributes to the overall score and the uncertain row. The “no nearby car observed” group depends on the available position fixes. These splits describe on-track conditions. Neither solver models a tow or wake.

### Stint-by-stint errors

Changes below are hybrid MAE minus QSS MAE. A positive value means QSS was closer. The test requires a smaller time MAE and no increase in any speed MAE, using unrounded scores. Lap counts show scored/eligible. A dash means that stint had no matched lap in the traffic subgroup.

| Driver and stint | Laps | Nearby laps | Δ T2 time (ms) | Δ time, nearby (ms) | Δ time, no nearby observed (ms) | Δ T1 apex (km/h) | Δ T2 entry (km/h) | Δ T2 minimum (km/h) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| ALB 4 | 3/8 | 1 | +7.4 | -22.2 | +22.1 | +0.14 | +0.37 | +0.37 |
| ANT 6 | 7/9 | 1 | +22.1 | +22.1 | +22.1 | +1.32 | +1.10 | +1.10 |
| BEA 5 | 7/10 | 0 | +22.1 | — | +22.1 | +1.32 | +1.10 | +1.10 |
| BOR 6 | 3/8 | 1 | +22.1 | +22.1 | +22.1 | +1.32 | +1.10 | +1.10 |
| COL 6 | 6/12 | 2 | +22.1 | +22.1 | +22.1 | +0.70 | +0.94 | +0.94 |
| GAS 6 | 10/11 | 2 | +20.8 | +22.1 | +20.4 | +0.77 | +1.10 | +1.10 |
| HAD 4 | 6/7 | 1 | +22.1 | +22.1 | +22.1 | +1.31 | +1.09 | +1.09 |
| HAD 5 | 4/4 | 4 | +22.1 | +22.1 | — | +0.37 | +0.91 | +0.91 |
| HAM 5 | 6/6 | 1 | +22.1 | +22.1 | +22.1 | +1.32 | +1.10 | +1.10 |
| HUL 5 | 8/8 | 4 | +22.1 | +22.1 | +22.1 | +1.32 | +1.10 | +1.10 |
| LEC 6 | 4/7 | 0 | +22.1 | — | +22.1 | +1.32 | +1.09 | +1.09 |
| NOR 4 | 8/9 | 3 | +22.1 | +22.1 | +22.1 | +0.99 | +1.00 | +1.00 |
| OCO 5 | 9/12 | 4 | +20.6 | +18.7 | +22.1 | +1.18 | +1.10 | +1.10 |
| PER 5 | 6/10 | 0 | +14.8 | — | +14.8 | +1.17 | +1.10 | +1.10 |
| PIA 5 | 6/7 | 2 | +14.4 | -1.0 | +22.1 | +0.88 | +0.73 | +0.73 |
| RUS 4 | 6/9 | 0 | +22.1 | — | +22.1 | +1.32 | +1.10 | +1.10 |
| RUS 5 | 4/4 | 1 | +22.1 | +22.1 | +22.1 | +1.32 | +1.10 | +1.10 |
| SAI 4 | 3/4 | 2 | +22.1 | +22.1 | +22.1 | +1.32 | +1.10 | +1.10 |
| SAI 5 | 7/8 | 2 | +13.9 | −<0.1 | +19.4 | +0.93 | +1.10 | +1.10 |
| VER 4 | 5/10 | 1 | +22.1 | +22.2 | +22.1 | +1.32 | +1.10 | +1.10 |
| VER 5 | 7/9 | 2 | +22.1 | +22.1 | +22.1 | +1.32 | +1.10 | +1.10 |

All 21 full-stint results also failed the joint test on each individual draw. Two small nearby subsets passed on the three-draw average. Albon’s fourth stint had one such lap, which passed on all three draws. Piastri’s fifth had two, with a 1 ms mean time improvement and speed-MAE changes below 0.002 km/h. None of its individual draws passed all four tests together. [All stint and traffic scores](barcelona-paired/fp2-other-stints.csv) · [Measured and predicted values by lap and draw](barcelona-paired/fp2-other-laps.csv)

**Why the earlier timing gain disappeared.** Repeating the original ±0.10 m corridor method on precisely these laps reduced mean T2 time MAE from 0.267 to 0.250 s. All 21 stints gained time accuracy and all 21 lost speed accuracy. Using the public line’s native geometry and pinning the car to it reversed the clock result. This comparison changes the allowed path, its numerical representation and the initial lateral state together. It cannot attribute the reversal to 10 cm of lateral freedom alone. Halving the hybrid mesh on draw 0 preserved both outcomes across all 21 stints. On the native public line the time MAE penalty was 23 ms at 4 m and 29 ms at 2 m. [Original corridor method by stint and traffic](barcelona-paired/fp2-other-corridor.csv)

**What the model misses.** Approach speeds spanned 300–354 km/h and observed T1 apex speeds spanned 109–139 km/h. Within any one frozen draw, hybrid apex predictions on the exact public line varied by less than 0.02 km/h across these laps. By T1 both solvers have largely lost sensitivity to the measured approach speed. Both predicted their T2 minimum at the entry gate. This explains why the entry- and minimum-speed error changes closely track one another. Keep QSS as the Barcelona benchmark. Independent lateral position and calibrated brake pressure or torque are still needed to separate driver behaviour from the model’s common speed limit.

## Reproduce

Run each seed after preparing the paired benchmark and common lap IDs. [Benchmark commands](barcelona-paired-draws.md#reproduce)

```sh
for seed in 0 1 2; do
  .venv/bin/parc-ferme barca-t1-diagnosis --seed "$seed"
done
```

Each seed writes its training calibration, per-lap braking tests, alternative-line predictions, corridor solves and integrated T2 clocks to `reports/11307/paired_draws/seed-<seed>/diagnosis/`. Identical approach speeds share a solver call. The scores preserve each lap's individual telemetry and split.


To repeat the FP2 transfer, first generate the three Sunday hybrid and diagnosis reports above, then run the following. The command fits the car on Sunday training laps. The scoring command intersects supported lap IDs across draws.

```sh
.venv/bin/parc-ferme ingest 11301
for seed in 0 1 2; do
  .venv/bin/python -m parc_ferme.bench.barcelona_fp2 --seed "$seed"
done
.venv/bin/python -m parc_ferme.bench.barcelona_fp2 --score
.venv/bin/python -m parc_ferme.bench.barcelona_fp2 --seed 0 --spacing 2
```

The individual assignments, solver statuses, score tables and mesh sensitivity outputs are in `reports/11301/transfer/`.

For the other FP2 stints, use the same archived Sunday guides. Omitting `--exact-line` reproduces the earlier corridor method on the same laps.

```sh
for seed in 0 1 2; do
  .venv/bin/python -m parc_ferme.bench.barcelona_fp2 --seed "$seed" --other-stints
  .venv/bin/python -m parc_ferme.bench.barcelona_fp2 --seed "$seed" --other-stints --exact-line
done
.venv/bin/python -m parc_ferme.bench.barcelona_fp2 --score --other-stints
.venv/bin/python -m parc_ferme.bench.barcelona_fp2 --score --other-stints --exact-line
.venv/bin/python -m parc_ferme.bench.barcelona_fp2 --seed 0 --spacing 2 --other-stints
.venv/bin/python -m parc_ferme.bench.barcelona_fp2 --seed 0 --spacing 2 --other-stints --exact-line
```

The two sets of reports are in `reports/11301/transfer/other-stints/` and its `exact-line/` subdirectory.
