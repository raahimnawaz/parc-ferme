# State-based brake release and throttle pickup at T1 and T7–T8

**Keep QSS as the reference.** Predicted brake release reduced T1 timing error by 51 ms for unseen drivers and 41 ms for final stints relative to the previous dynamic controller. It still trailed mapped QSS by 30 and 39 ms. At T7 the car was already travelling too slowly to infer a reliable release point from its simulated speed.

![Change in timing error relative to mapped QSS for MPCC and three state feedback variants](barcelona-paired/state-pedals.png)

## Timing results

All pairs show **unseen drivers / held-out final stints**. Entries are mean absolute timing errors in milliseconds. Lower is better. The primary comparison isolates the switch timing from assumptions about the power associated with a given pedal position.

| Controller | T1 | T7–T8 | Lap with T1 changed | Lap with T7–T8 changed | Lap with both changed |
|---|---:|---:|---:|---:|---:|
| QSS, production speed rule | 114.9 / 135.4 | 167.3 / 130.5 | 903.4 / 756.1 | 903.4 / 756.1 | 903.4 / 756.1 |
| QSS, S9 deployment map | 113.8 / 133.7 | 229.1 / 238.6 | 888.0 / 1,018.0 | 888.0 / 1,018.0 | 888.0 / 1,018.0 |
| MPCC, original pulse | 195.0 / 214.3 | 410.2 / 410.0 | 926.4 / 1,154.1 | 935.0 / 1,199.2 | 1,002.3 / 1,345.2 |
| MPCC, release alone | 143.8 / 173.1 | 402.8 / 419.4 | 903.2 / 1,107.6 | 932.2 / 1,205.2 | 962.4 / 1,302.5 |
| MPCC, pickup alone | 211.2 / 251.8 | 439.2 / 438.5 | 935.2 / 1,213.2 | 948.5 / 1,239.4 | 1,037.9 / 1,447.7 |
| MPCC, both switches | 182.6 / 228.3 | 422.7 / 431.7 | 920.8 / 1,188.9 | 944.7 / 1,237.7 | 1,010.4 / 1,420.8 |

The mapped QSS lap is the common starting point for all MPCC runs. With both switches active at both corners the lap error rose by 122.5 / 402.9 ms against that baseline. Approximate paired 95% intervals were −112.9 to +321.8 ms and +334.0 to +480.1 ms. The unseen-driver lap result is uncertain. Even the best dynamic variant, brake release alone, increased lap error by 74.4 / 284.5 ms against mapped QSS. Versus original MPCC, that variant saved 39.9 / 42.7 ms over the lap. The paired intervals for those savings were −8.8 to +91.1 ms and +15.2 to +75.0 ms.

[Matched errors, changes, coverage and intervals](barcelona-paired/state-timing-scores.csv) · [Signed errors](barcelona-paired/state-timing-bias.csv)

## How the driver model works

The test uses Barcelona Sunday race 11307. Both controllers run on the first frozen racing-line draw from the [circuit study](barcelona-s9-circuit.md). They forecast driver actions conditionally on the existing team car, estimated fuel, tyre age, observed traffic and weather. The model has no steering, pressure or battery measurements. Each turn has its own coefficients. This tests held-out drivers and stints within Barcelona.

The 542 training laps provide binary brake switches and throttle samples. For T1, 491 training laps supply a supported brake-off midpoint and 484 supply throttle pickup. The counts at T7 are 447 and 442. Pickup is the first upward crossing of 10% throttle after sustained brake application. A gap longer than 0.8 seconds cannot establish a switch. The midpoint of the two bracketing samples is an estimate.

Two regularised logistic models estimate the probability that each switch has occurred. They use signed distance from the apex divided by speed, speed squared divided by available tyre acceleration, current and 25 m preview curvature weighted by that quantity, grip and mass. The same features are evaluated at every candidate speed inside the dynamic optimisation. The onset, lift and initial pulse shape come from the existing training-only driver fit rebuilt for each corner. The predicted pulse duration still sets the development of brake demand. The release model controls when that demand fades. No new arm uses a fixed bin for either switch.

- **Release alone** removes the nominal end gate. The probability of remaining on the brake weights the remaining force and how closely the solver follows it.
- **Pickup alone** penalises positive wheel force before predicted pickup and negative wheel force afterwards. MPCC chooses the magnitude under the tyre and power constraints.
- **Both** apply these terms together. They are soft requests, so the realised wheel force can differ from the predicted pedal state. Event scores use the first upward 50% crossing of the fitted probability.

## What went wrong

### T1

The combined controller improved the entry-third speed MAE from 13.5 / 14.2 to 10.4 / 12.5 km/h. Exit-third MAE grew from 4.8 / 5.9 to 10.0 / 12.5 km/h. This late deficit costs more time per metre at lower speed. Throttle pickup was reasonably located but the force penalty still slowed the recovery.

We also tested a learned throttle fraction as a direct fraction of available power. The original MPCC applied an estimated 161.5 kJ of positive wheel work near T1, averaged over all laps. That fell to 77.4 kJ with the throttle fraction alone. Applying both release and that throttle target gave T1 MAEs of 205.3 / 248.9 ms. Removing the direct power assumption reduced them to 182.6 / 228.3 ms. **The timing-only comparison was a follow-up after seeing the first results.** It still lost to QSS. The change went the other way at T7–T8, where the direct power target with both predictors gave 395.3 / 407.3 ms.

[Power-target scores](barcelona-paired/state-scores.csv) · [Signed errors](barcelona-paired/state-bias.csv) · [Event errors](barcelona-paired/state-events.csv) · [Speed check](barcelona-paired/state-power-audit.csv)

On the previous [374-lap T1 diagnostic](barcelona-t1-exit.md) the fixed bin 71 intervention gave 109.4 / 128.5 ms. On exactly those laps the new release predictor gave 133.0 / 158.7 ms and both predictors gave 171.0 / 216.0 ms. The previous QSS pedal model gave 109.4 / 128.9 ms. The hand-picked intervention remains a diagnostic because it uses the error location found on this circuit.

### T7–T8

With both predictors, the car entered the first third 35.0 / 30.2 km/h too slowly on average. The state model inferred that it was safe to release the brake about 18.8 / 14.0 m early. In the last third the mean absolute speed error improved from 10.6 / 7.9 to 5.3 / 5.5 km/h against mapped QSS. Speed MAE across all 100 bins also improved, from 19.4 / 16.1 to 17.2 / 15.1 km/h. The exit gains did not undo the entry time loss.

The next useful investigation is upstream of the release event. Check the T6 exit speed, longitudinal position alignment, braking onset and initial force against the T7 gate. The production QSS speed rule also outperformed the experimental deployment map here. Check that difference before tuning the switch model further.

## Independent pedal checks

Mean absolute errors in metres against measured switch midpoints on laps with supported observations. The training median gives a simple fixed-location reference. Speed substitution happens after lap scoring and never changes the controller results.

| Event | State model with both predictors | Training median | Error beyond the switch bracket |
|---|---:|---:|---:|
| T1 brake-off | 5.95 / 6.16 | 5.75 / 5.56 | 2.26 / 2.64 |
| T1 throttle pickup | 4.82 / 6.69 | 5.84 / 6.87 | 1.63 / 3.13 |
| T7 brake-off | 18.81 / 15.86 | 6.68 / 7.64 | 13.74 / 11.25 |
| T7 throttle pickup | 8.37 / 8.76 | 5.41 / 7.29 | 4.67 / 5.08 |

When measured speeds were available at the solver stations, we evaluated the frozen event model again with only the speed input changed. On that matched subset, T7 brake-off MAE fell from 18.90 / 15.89 m to **5.87 / 7.10 m**. This shows how much the state error moves the predicted release. The measured speed includes the driver's response, so this diagnostic cannot validate a forecast.

[Event bias and coverage](barcelona-paired/state-timing-events.csv) · [Measured-speed substitution](barcelona-paired/state-timing-audit.csv)

## Checks and reproduction

All 493 held-out laps completed, including 279 laps from six unseen drivers and 214 final-stint laps from 14 drivers. Independent position gates support 251 / 193 T1 times and 266 / 208 T7–T8 times. Complete 100-bin speed profiles cover 238 / 191 and 215 / 169 laps respectively. Entry and exit speed summaries use their own matched support over the first and last 33 bins. The confidence intervals use 5,000 resamples of whole drivers. These are exploratory comparisons on the same race that informed the model.

Each solution replaces a disjoint part of the original QSS lap. T1 retains the earlier 340 m approach, 90 m horizon after the apex, 0.20 m corridor and segment energy caps. T7–T8 uses a 220 m approach and 210 m horizon after the T7 apex, a 2 m corridor limited by track edges and flexible electrical timing within the same total energy allowance. In initial T7 checks, fixed per-segment energy and the narrow corridor made rejoining the accelerating QSS exit unreliable. We hold these choices constant across all arms within a corner. The T1 and T7–T8 comparisons include different physical boundaries.

Both windows match entry and exit speed and restore the original net charge. Whole-lap MAE uses the signed window changes added to each original lap before taking the absolute error. No measured switches, measured speeds or measured gate times enter the held-out force calculation. All 5,916 local solves completed. The largest single-window charge mismatch was below 0.000001 MJ. The sum of the two battery excursion ranges stayed below 4 MJ. The original T1 MPCC reproduced the older 374-lap clocks within 1 µs. Sideslip remains limited by an assumed 0.14 rad bound, which the original T1 MPCC reaches frequently.

Start from the [T1 control, inverse and release runs](barcelona-t1-exit.md#reproduce) and [S9 factorial outputs](barcelona-s9-factors.md#checks-and-reproduction). The two scoring commands read the saved controls and write separate reports under `transitions`. The optional source argument runs the measured-speed check.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
root=reports/11307
python -m parc_ferme.bench.corner_transitions "$root/s9-source" "$root"
python -m parc_ferme.bench.corner_transitions "$root/s9-source" "$root" --reuse --timing-only
python -m parc_ferme.bench.transition_scores "$root" --source "$root/s9-source"
python -m parc_ferme.bench.transition_scores "$root" --source "$root/s9-source" --timing-only
python -m pytest -q tests/test_corner_transitions.py
```
