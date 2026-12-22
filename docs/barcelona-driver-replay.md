# Barcelona driver-input replay

**Keep the forecast defaults unchanged.** The new replay followed recorded speed more closely on 42 of 55 practice laps. It improved the lap clock on 13. No lap had every supported section within 0.3 s. This makes the replay useful for diagnosing the car’s response to inputs. It has yet to demonstrate the accuracy needed to replace the existing forecast.

## What the driver and car models do

The 55 later FP2 laps cover 17 drivers and nine teams. The first 28 FP2 laps supply wheel-effort examples. Each example estimates longitudinal wheel force from change in squared speed over simulated path distance plus road resistance. This is an approximation to net tyre effort. The conversion to total wheel torque assumes a 0.35 m rolling radius. Pressure, wheel-by-wheel torque and the hydraulic share of retardation remain unknown.

For each test lap, public positions place recorded throttle, brake flag and gear on a shared reference. Only lap boundaries use the published duration to select input samples. The solver receives neither the lap’s speed and RPM nor its clock or section times as targets. It uses completed-lap pace and matches earlier examples at each station using throttle, brake and gear. Force requests are soft, with less weight where support is weak. The solver enforces a 0.1 g net retardation threshold on fully supported constant brake states, using the mass at each interval. Transition intervals remain free. Six readings across COL 24, COL 27 and VER 31 had values of 104. Affected intervals fall back to history. Recorded commands covered 95.7% of grid nodes.

The two-track quasi-steady model supplies the optimised guide and energy plan. A full-lap MPCC solve chooses steering and lateral offsets on a 12 m mesh. It enforces the dynamic bicycle equations, tyre-force limits, roll, load transfer, energy and track constraints. Fuel, battery and tyre histories propagate between eligible laps. At the timing line the kinematic state closes periodically. This is a constrained reconstruction with uncertain wheel forces. It does not drive an open-loop vehicle solely from pedal readings.

The comparison uses the [lap-start traffic forecast](barcelona-t9-follow.md) and identical lap IDs. Replay also changes the speed prior, removes the prior lap-time penalty and removes the T9-specific work intervention. It answers how the whole mode compares. An isolated claim about the effect of any individual change would require a matched ablation. The car and tyre fit and guide use Sunday data, and these Friday laps have supported earlier experiments. This is a retrospective test on one circuit.

## Results

| Mean absolute error | Forecast | Replay |
|---|---:|---:|
| Lap time | 0.894 s | 1.010 s |
| Speed across 17,111 original samples | 7.653 km/h | 7.335 km/h |
| Speed under braking | 7.820 km/h | 7.180 km/h |
| Speed at ≥95% throttle without braking | 10.283 km/h | 9.984 km/h |
| T9 time | 101.9 ms | 117.4 ms |
| Sum of absolute section errors on 48 complete laps | 2.722 s | 2.639 s |

The forecast delivered over 0.1 kN of positive wheel effort on 45 of 2,413 supported braking steps. Replay had zero such violations by construction. Removing the six speed readings with invalid pedal codes from both scores gives 7.641 and 7.323 km/h. Resampling the 17 drivers together with all their laps 10,000 times gave a 95% range of −0.463 to −0.195 km/h for the change in lap-weighted speed error and +0.049 to +0.179 s for the change in lap-time error.

On the 48 complete laps, opposing section errors cancelled 1.827 s per lap in the forecast and 1.650 s in replay, calculated as the sum of absolute section errors minus the absolute lap error. The reduction in cancellation exceeded the improvement in the sections. Signed whole-lap bias was nearly unchanged across all 55 laps at −0.549 versus −0.546 s.

| Region | Timed laps | Forecast absolute error | Replay absolute error | Replay signed error |
|---|---:|---:|---:|---:|
| Start to T1 braking | 54 | 0.579 s | 0.579 s | +0.579 s |
| T1–T3 | 54 | 0.343 s | 0.352 s | −0.330 s |
| T7–T8 | 55 | 0.311 s | 0.277 s | −0.277 s |
| T9 | 55 | 0.102 s | 0.117 s | −0.014 s |
| T10–T12 | 53 | 0.419 s | 0.393 s | −0.386 s |

The next diagnostic should separate straight-line power, deployment and longitudinal registration. At high throttle the replay averaged 8.74 km/h slow. At the start through T1 braking, speed accounts for about +0.506 s and distance for +0.056 s on the 45 laps with distance support. T10–T12 shows the opposite pattern. The simulated path was 18.9 m shorter on average than speed integrated between gates on 40 laps. Timing registration, sensor offsets and geometry can all contribute. It would be premature to change the racing line by that amount.

## Position and uncertainty

There were 17,240 supported intervals, a median of 313 per lap. The median spacing was 12.94 m and the 10th to 90th percentile range was 6.32–24.01 m. Sample the continuous solution at each interval midpoint. The reported signed offset is in metres to the left of the optimised guide. Adjacent samples can fall within one solver step.

On Norris lap 19 near 2,854 m in T9, replay placed the car 0.52 m left of the guide and the forecast gave 0.26 m. Across all intervals the median absolute difference between the models was 0.19 m, with a maximum of 3.52 m. This is model sensitivity. No independent lateral truth is available. A calibrated probability distribution would require independent observations and validation of the assumed noise.

Hiding alternate fixes gave 8,370 eligible checks along the track. Linear time interpolation had 2.22 m mean absolute error. Interpolating by the integrated measured speed fraction between retained fixes scored 2.18 m. This separate diagnostic uses measured speed and never feeds back into the replay.

## Stint drift

Start a new run whenever the driver or stint changes or a lap is missing. The 55 FP2 laps gave 33 runs, only three of which reached four uninterrupted laps. Timing errors had the same sign on 16 of the 22 consecutive replay pairs. In the original paired FP2 comparison, carrying fuel and battery changed mean absolute lap error from 0.9193 to 0.9196 s under fixed deployment. That test supplies little evidence for a compounding fuel or battery error.

A separate Sunday calibrated race backtest provided 483 laps in 50 runs. For the same 24 runs with at least ten consecutive laps, absolute error per lap fluctuated while the accumulated clock gap grew.

| Lap within the run | Signed lap error | Absolute lap error | Absolute cumulative gap | Gap with live correction |
|---|---:|---:|---:|---:|
| 1 | +0.264 s | 0.727 s | 0.727 s | 0.727 s |
| 3 | +0.430 s | 0.757 s | 2.068 s | 1.504 s |
| 5 | +0.449 s | 0.842 s | 3.297 s | 1.985 s |
| 10 | +0.166 s | 0.831 s | 6.827 s | 3.280 s |

The timing adjustment subtracts the sum of earlier signed errors in the run divided by the number of earlier laps plus two. This tempers early corrections and leaves each first lap unchanged. On 433 race laps with a consecutive predecessor, absolute error fell from 0.820 to 0.503 s, improving 330 laps. On the 22 eligible FP2 replay laps it fell from 0.946 to 0.787 s, with a driver-resampled 95% change interval from −0.314 to +0.010 s. The practice result is uncertain. The adjustment requires completed timing information and changes only the reported clock. Validate it on another race before adopting it.

## Reproduction

Use the existing Barcelona session files, seed-zero fit, [stint benchmark](barcelona-t9-stint.md), [traffic traces](barcelona-t9-follow.md) and Sunday lap backtest. From the repository root run

```sh
.venv/bin/python -m parc_ferme.bench.driver_replay --workers 3
.venv/bin/python -m parc_ferme.bench.driver_replay --score-only
```

Use `--drivers NOR VER` to run individual histories. Only use `--resume` with identical input data, settings and code. The default run regenerates each trace. Traces and CSV diagnostics are under `reports/11301/driver-lines/seed-0-12m/tyres/stint/driver-input/`. The local interactive report is `index.html` in that directory. The scoring commands regenerate its underlying data.
