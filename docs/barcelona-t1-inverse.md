# Barcelona T1 braking energy and timing

**Keep the simulator default.** MPCC with observed switches reduced the speed error in bins 11–40 by 23% for unseen drivers and 28% on final stints. It then lost more than 100 ms near the apex and exit. Brake release shape was the most useful change to the dynamic controller. The [circuit-wide S9 comparison](barcelona-s9-circuit.md) uses different, longer timing sections.

The [T1 exit investigation](barcelona-t1-exit.md) tests traffic, closing speed, horizon length, deployment and the transition from braking to acceleration.

## How much changed

These are paired mean absolute errors on the first Barcelona Sunday line. Each cell shows unseen drivers / held-out final stints. The baseline for the four-way comparison is the [QSS replay with forecast driver controls](barcelona-t1-actions.md). The original map without its added pedal controller is shown for context. The 215 unseen-driver and 159 final-stint laps include all 20 drivers and require both observed switches, a supported throttle release, a T1 gate clock and all 100 speed bins. Every dynamic arm solved on all 374 laps.

| Replay | Bins 11–40 km/h | T1 km/h | T1 ms | Lap ms |
|---|---:|---:|---:|---:|
| S9 map alone | 11.62 / 14.10 | 8.54 / 9.24 | 102.5 / 118.0 | 888.3 / 1,018.2 |
| QSS, predicted timing | 11.68 / 14.35 | 8.54 / 9.67 | 109.4 / 128.9 | 890.7 / 1,024.4 |
| QSS, observed timing | 12.14 / 14.76 | 9.12 / 10.18 | 146.7 / 152.4 | 902.1 / 1,041.5 |
| MPCC, predicted timing | 9.64 / 10.08 | 9.80 / 10.36 | 185.4 / 202.6 | 925.8 / 1,156.9 |
| MPCC, observed timing | 9.01 / 10.36 | 9.50 / 10.51 | 190.3 / 211.7 | 921.0 / 1,159.3 |

The full-lap clock is the QSS lap with the approach to T1 through early T2 replaced by the dynamic solution. The window begins about 340 m before the apex and ends about 90 m after it. The new solution matches entry and exit speed, rejoins the reference direction and returns the same net electrical energy. The time change includes the parts of the window outside the T1 gates. The rest of the lap follows the S9 map. Actual weather and traffic conditions enter both models. Only the driver actions are forecast. These experiments use held-out Barcelona laps that have informed other development.

## Why a better speed estimate produced a worse time

The T1 clock runs from 150 m before the apex to halfway between T1 and T2. Time is the sum of distance divided by speed. Losing 5 km/h at 130 km/h costs much more per metre than gaining 5 km/h at 300 km/h saves. Speed MAE also discards direction, whereas signed timing errors can cancel across the lap.

The table gives the mean **signed change in simulated elapsed time** versus predicted QSS, in milliseconds. Each row adds to its signed lap change before rounding. The differences in absolute error above need not add up this way.

| MPCC replay | 1–10 | 11–40 | 41–70 | 71–100 | Outside T1 |
|---|---:|---:|---:|---:|---:|
| Predicted | +3.8 / +6.9 | −17.6 / −18.7 | −0.8 / +1.8 | +121.4 / +100.4 | +78.9 / +78.3 |
| Observed | +6.8 / +7.1 | −9.5 / −16.1 | +3.3 / +2.4 | +111.2 / +103.4 | +89.1 / +69.2 |
| Predicted with release taper | +2.4 / +5.4 | −17.4 / −19.5 | +10.9 / +5.8 | +19.5 / +12.7 | +49.4 / +60.7 |
| All changes with observed timing | +3.3 / +2.9 | −19.5 / −30.2 | +20.1 / +17.7 | +58.4 / +60.2 | +48.7 / +32.8 |

[Signed changes by bin group](barcelona-paired/t1-hybrid-time.csv) · [All matched scores](barcelona-paired/t1-hybrid.csv)

A separate [eight-line clock audit](barcelona-paired/t1-clock.csv) found a measurement mismatch. Integrating the model's 100 speeds over its fitted distance reproduced its QSS T1 clock within 0.25 / 0.26 ms MAE. Doing that with the measured speeds missed the position-gate clock by 80.7 / 66.6 ms MAE. The signed difference was −29.6 / −48.9 ms. Using the uncorrected line distance gave 145.1 / 138.9 ms MAE. Rescaling each lap to the distance from integrating speed over its actual gate times brought this down to 36.3 / 37.9 ms. That last check uses the answer and is diagnostic only. It indicates sensitivity to distance and alignment. It cannot separate timing noise, speed interpolation and real path-length variation. None of those measurement discrepancies can explain away a change between simulations scored against the same clock.

## Where the energy loss goes wrong

On the first line, bins 11–40 cover roughly 673–730 m after the start. Each bin spans about 1.89 m on the reference. The feed is much sparser than this grid. Interpolating more bins does not add measurements.

For the eight reference lines, estimate translational kinetic energy lost as ½ mass × (entry speed² − exit speed²), with speeds in m/s interpolated to bin edges. Subtract estimated aerodynamic, rolling and grade work over the fitted steps to infer net retarding work at the wheels. The calculation uses the model's near-apex mass, weather and corner aero assumptions for both traces. It cannot uniquely divide that work into hydraulic braking, regeneration, engine braking and any simultaneous drive.

| Interval | Observed estimate, kJ | Predicted QSS, kJ | Excess, kJ |
|---|---:|---:|---:|
| 11–20 | 354 / 352 | 485 / 505 | +131 / +154 |
| 21–30 | 403 / 435 | 435 / 435 | +32 / 0 |
| 31–40 | 369 / 401 | 357 / 353 | −12 / −48 |
| 11–40 | 1,126 / 1,188 | 1,277 / 1,293 | +152 / +105 |

Kinetic loss alone was 1,318 / 1,394 kJ from the speed measurements versus 1,466 / 1,485 kJ in QSS. Most of the excess starts in **11–20**. The car is already carrying that deficit when the later braking rate eases. Observed switch timing reduced total excess wheel work to 117 / 91 kJ but also lowered entry speed. The QSS pedal calculation can slow the car below its existing corner envelope and cannot accelerate it above that envelope. Earlier braking can therefore compound the problem. This comparison does not establish actual driver pressure.

## When duration is known

After a completed lap the first sustained binary brake pulse is bracketed by four samples. The shortest possible duration runs from the first on sample to the last on sample. The longest spans the preceding off sample to the following off sample. We use their midpoint for replay. The mean width of that interval is 0.59 / 0.57 s, around midpoint durations of 2.84 / 2.75 s. The frozen model's duration MAE against the midpoint is 0.22 / 0.18 s. Forecasting remains necessary before the release or if a bracket is missing.

On the first line 419 of 493 held-out laps had all three switches supported. The 374 complete cases above also have every speed bin and a clock. Over all eight lines, substituting only observed duration changed T1 MAE from 106.2 / 121.4 to 113.4 / 145.1 ms. Substituting all three times gave 140.1 / 141.4 ms. Observed timing supplies throttle release, brake onset and duration. Pressure intensity remains a training prediction in every treatment. The estimator never reads held-out deceleration to set brake force.

## Five dynamic checks

Each individual change starts from predicted MPCC. This uses the spatial bicycle model from the Turn 2 controller with steering rate, sideslip, yaw, load-sensitive tyres and axle force circles. It solves once over the local horizon. The QSS speed trace seeds the optimisation and supplies the boundary and duty budgets. Inside the horizon the solver chooses speed freely subject to the dynamics. It tracks a soft net force request translated from a time pulse into distance, so actual optimised brake thresholds can differ from requested switch times. This compares two complete controller implementations. It cannot attribute every difference to yaw and sideslip alone.

| MPCC change | Bins 11–40 km/h | T1 km/h | T1 ms | Lap ms |
|---|---:|---:|---:|---:|
| Release taper | 9.69 / 9.92 | 8.35 / 8.64 | 116.4 / 129.1 | 894.7 / 1,074.7 |
| Dynamic pitch | 9.64 / 10.07 | 9.80 / 10.35 | 185.4 / 202.4 | 925.6 / 1,156.8 |
| Dynamic roll | 9.64 / 10.08 | 9.80 / 10.36 | 185.4 / 202.6 | 925.8 / 1,156.8 |
| Combined grip correction | 9.69 / 10.25 | 10.04 / 10.63 | 195.0 / 212.1 | 929.6 / 1,167.2 |
| Wider line choice | 9.82 / 7.78 | 10.00 / 9.79 | 172.1 / 199.8 | 918.7 / 1,146.6 |
| All five, predicted timing | 10.09 / 7.99 | 9.50 / 9.35 | 131.8 / 158.6 | 899.2 / 1,087.6 |
| All five, observed timing | 8.93 / 8.01 | 9.18 / 9.38 | 144.8 / 167.9 | 894.9 / 1,091.5 |

The release taper applies a cosine fade to the last 35% of the training pulse and renormalises its area. This reduced dynamic T1 error by 69.1 / 73.5 ms versus plain predicted MPCC. Against predicted QSS, T1 error was still 6.9 / 0.2 ms higher, and lap error 4.0 / 50.3 ms higher.

The other session's damped suspension step supplies roll transfer and an analogous pitch sensitivity. Assumed roll and pitch inertias are 320 and 1,100 kg m², stiffnesses 300 and 900 kNm/rad, damping ratio 0.7 and suspended share 0.75. The grip test reduces available lateral force as axle longitudinal utilisation rises. The line test widens the allowed offset from 0.20 to 2 m within track limits. The path varies per solve. Snapped public positions cannot establish the driver's actual lateral line.

The assumed 0.14 rad sideslip bound was reached in 354 of 374 plain predicted runs. A [0.10 rad check](barcelona-paired/t1-sideslip.csv) on a fixed 48-lap subset raised T1 MAE by 10.5 / 16.4 ms versus the same laps at 0.14 rad. A [finer mesh](barcelona-paired/t1-mesh.csv) of about 6 m versus 10 m on that subset changed the four dynamic arms' T1 MAEs by at most 7.6 ms. The force and slip assumptions still need independent validation. Maximum charge mismatch was below 0.000001 MJ and battery swing below 1.39 MJ in the primary dynamic runs.

## Reproduce

Use the [driver test inputs](barcelona-t1-actions.md) including the saved S9 maps, panels and results. The switch study rebuilds timing brackets from the original telemetry. The dynamic experiment uses draw zero by default. The two sample runs use the same fixed seed.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
root=reports/11307
python -m parc_ferme.bench.t1_inverse "$root/s9-source" "$root"
python -m parc_ferme.bench.t1_hybrid "$root/s9-source" "$root"
python -m parc_ferme.bench.t1_hybrid "$root/s9-source" "$root" --count 48 --stride 3
python -m parc_ferme.bench.t1_hybrid "$root/s9-source" "$root" --count 48 --beta-limit .10
python -m pytest -q tests/test_t1_inverse.py
```
