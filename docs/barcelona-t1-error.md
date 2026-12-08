# Why the Barcelona hybrid carries too much speed through T1–T2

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

With public data alone, freeze the training-rate rule and compare it to both QSS and the training-median baseline on a fresh session. Report per-driver results as well as the pooled MAE. Keep QSS as the reference for Barcelona and retain the full-lap hybrid result separately.

## Reproduce

Run each seed after preparing the paired benchmark and common lap IDs. [Benchmark commands](barcelona-paired-draws.md#reproduce)

```sh
for seed in 0 1 2; do
  .venv/bin/parc-ferme barca-t1-diagnosis --seed "$seed"
done
```

Each seed writes its training calibration, per-lap braking tests, alternative-line predictions, corridor solves and integrated T2 clocks to `reports/11307/paired_draws/seed-<seed>/diagnosis/`. Identical approach speeds share a solver call. The scores preserve each lap's individual telemetry and split.
