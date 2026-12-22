# Barcelona S9 battery allocation on the approach to Turn 1

**Keep the existing speed rule as the control.** Moving battery deployment onto the straight cut the unseen-driver approach time error by 63%. It also sent cars to the braking gate too fast and made the final stints less accurate over a lap.

## Which simulation this tests

The [S9 energy solver](barcelona-optimal-energy.md) chooses how a representative car can spend its charge for minimum lap time. This experiment copies its deployment pattern into the **Sunday full-lap quasi-steady-state (QSS) race replay** for each team, fuel estimate and tyre age. The replay uses measured weather and traffic. It does not forecast the next lap or reconstruct the driver's steering, actual battery use or braking pressure.

The approach runs from the timing line to a fixed point 150 m before the T1 apex, about 654 m on the first line. Some drivers brake before that point. The [S10 T1–T2 investigation](barcelona-t1-error.md) starts from measured approach speed and compares braking and path models. The [Friday T9 benchmark](barcelona-t9-benchmark.md) has its own cohort and coordinates.

## Matched results

Mean absolute errors, averaged across eight racing-line draws. Each draw repeats the same 279 laps from unseen drivers and 214 laps from held-out final stints. The two holdouts are disjoint. A missing gate is omitted for both policies. Between 256 and 258 unseen-driver approaches and 196 final-stint approaches have measured times. The paired speeds cover 213–214 and 168 laps respectively.

| Measure | Unseen drivers, rule | Unseen drivers, map | Final stints, rule | Final stints, map |
|---|---:|---:|---:|---:|
| Timing-line speed (km/h) | 18.25 | 2.67 | 19.59 | 2.43 |
| Line to T1 gate (s) | 0.471 | 0.172 | 0.446 | 0.117 |
| Speed at T1 gate (km/h) | 12.92 | 20.92 | 9.16 | 15.82 |
| T1–T3 (s) | 0.234 | 0.275 | 0.191 | 0.303 |
| T9 (s) | 0.255 | 0.184 | 0.169 | 0.115 |
| Full lap (s) | 0.930 | 0.879 | 0.714 | 0.928 |

The simulated timing-line mean rose from 282.94 to 301.62 km/h against 301.20 measured. At the brake gate the mean rose from 321.44 to 333.75 km/h against 314.30. The approach time bias moved from 0.437 s slow to 0.065 s fast. This is why the approach clock alone gives an incomplete picture.

Before running, [the project card](https://github.com/users/raahimnawaz/projects/3/views/1?pane=issue&itemId=346665491) specified three checks on the unseen-driver split. The sum of absolute section biases improved from 1.666 to 1.560 s and the timing-line speed moved closer to the measured mean. The third check failed. Mean absolute bias grew by more than the control's signed bias range across lines in T1–T3, the approach to T4, T5–T6, T7–T8 and T10–T12. T7–T8 had the largest increase at 0.174 s. These ranges measure sensitivity to line choice. They are not confidence intervals.

[Per-draw scores](barcelona-paired/s9-t1-scores.csv) · [All eleven sections](barcelona-paired/s9-t1-sections.csv) · [Decision criteria](barcelona-paired/s9-t1-checks.csv)

## Where the late speed error appears

On the first draw, 33 unseen-driver laps had supported speed estimates across the [entire 100-interval approach](barcelona-paired/s9-t1-approach.csv). This smaller diagnostic sample keeps the same laps at every station. Interpolation between sparse telemetry samples limits the precision of onset estimates.

| Distance after line | Measured mean km/h | Rule | Map |
|---|---:|---:|---:|
| 0 m | 300.6 | 282.5 | 300.4 |
| 327 m | 330.1 | 307.7 | 330.1 |
| 458 m | 332.5 | 314.6 | 336.0 |
| 523 m | 331.8 | 317.6 | 338.2 |
| 588 m | 330.1 | 320.1 | 340.0 |
| 654 m | 311.5 | 320.9 | 332.8 |

The mapped mean first pulls persistently ahead just after halfway. By 523 m the excess is 6.4 km/h while the supported pedal samples still indicate full throttle. At about 588 m the mapped speed MAE overtakes the original rule's. Reduced throttle and then braking contribute to the late decline in observed speeds. The model already diverges earlier. Actual electrical power, engine power and drag remain confounded.

**Next S9 test.** Give the inverse solver synthetic cars with hidden deployment policies, including early taper, the speed rule and the optimal policy. Test whether it can recover known drag and distinguish those strategies, first with known engine power and air load and then with both hidden. On Sunday laps, score the final 300 m as well as the line, brake gate, all eleven sections and both lap holdouts. Keep these 493 laps for regression and reserve new data for independent validation. S10 still needs synchronised independent lateral position and brake pressure or torque.

The [follow-up experiment](barcelona-s9-factors.md) tested synthetic drag recovery and all combinations of early cut-off, reduced engine power and higher drag on the same race laps.

## What changed in the replay

For each line, the S9 solver built nine field-car maps on a 24 m grid at 6, 38 and 70 kg of fuel and tyre ages of 1, 15 and 30 laps, holding straight drag area at the race replay's 0.80 m². Only positive electrical duty transfers. Apply the speed and zone limits, interpolate by fuel and age, then scale each map to the QSS lap's own rear-axle recovery. Braking rules, path, team calibration, tyre wear, fuel burn, weather and traffic stay the same within a pair. The solver's optimal speed, engine commands and brake commands stay out of the replay.

The maps increased mean deployment from 0.001 to 0.431 MJ on the run to the line and from 0.0015 to 0.585 MJ on the approach. Each policy balances its own charge, so mean lap deployment also changed from 4.036 to 3.941 MJ for unseen drivers. This comparison cannot isolate timing at a fixed energy budget. Across all 7,888 replay outcomes, maximum battery excursion was 1.443 MJ within the 4 MJ store. Charge mismatch stayed below 0.000004 MJ. Every control lap and section clock matched the saved race replay within a microsecond.

## Reproduce

From a source checkout with session 11307 ingested, use the eight post-S1 backtest directories if available. Otherwise generate them in separate processes with the original search seeds. The output path below is disposable.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
source_dir=reports/11307/s9-source
for seed in none 1 2 3 4 5 6 7
do
    name=backtest
    if [ "$seed" != none ]; then name=backtest_$seed; fi
    python out/investigation-2026-12/base/measure.py backtest "$seed" "$source_dir/$name" || exit 1
done
python -m parc_ferme.bench.t1_deployment "$source_dir" reports/11307/t1_deployment --workers 4 --profile
```

Use `--score-only` with the existing output directory to regenerate summaries. The optional `--profile` needs the ingested session and repeats the first draw's policy solve and supported speed traces. A fresh line search or different solver version can change the numbers. The source directory must contain `backtest` and `backtest_1` through `backtest_7`, each with its own `setup.npz`, section geometry, race conditions, lap and section predictions.
