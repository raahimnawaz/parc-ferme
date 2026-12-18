# Barcelona T1 • Driver controls across 100 sections

**Keep the current simulator default.** Predicted lift, regeneration and mechanical braking reduced speed error at the T1 entry gate by 4.07 km/h on unseen drivers and by 1.59 km/h on final stints. Corner time error grew by 4.21 ms and 7.40 ms respectively. The new controller improved the start of braking but left the car too slow through much of the corner.

![Signed and absolute speed errors from the T1 braking gate through the apex to the midpoint before T2](barcelona-paired/t1-action-bins.png)

## Where speed diverges

We kept the [S9 Sunday race replay](barcelona-s9-factors.md) and its T1 time interval. Bin 1 starts 150 m before the T1 apex. Bin 100 ends halfway between the T1 and T2 apex stations. Each bin spans roughly 1.9 m. The apex lies around bin 80. We compare each driver's simulated speed at each bin centre with supported interpolations of observed speed. The sampling interval is much wider than a bin. Adjacent values share telemetry samples and the sign changes below are approximate.

- On unseen drivers, the combined model arrived 10.21 km/h fast on average across bins 1–10. Mean speed bias became negative in bin 18. Across bins 31–40 the car was 4.45 km/h slow. The largest absolute error was 16.37 km/h in bin 1.
- On final stints, the bias changed sign in bin 11. Bins 21–30 were 10.02 km/h slow. The largest absolute error was 13.96 km/h in bin 27, roughly 100 m before the apex.
- With all three mechanisms active, T1 timing error rose on 172 of 254 unseen-driver laps and 148 of 193 final-stint laps with timing on at least one draw. Restricting to laps with all 100 speeds on every draw kept the same direction of change in speed error, −0.20 and +0.20 km/h.

[All 100 bins with coverage](barcelona-paired/t1-actions-bins.csv) · [Lap counts and full-coverage comparison](barcelona-paired/t1-actions-by_lap.csv)

## Physical controls

The reference is the unchanged S9 deployment map from the previous experiment. These tests enable additional driver commands one at a time and in combination. The underlying simulator already uses regenerative and friction braking to respect the QSS speed limit. A disabled switch leaves that underlying controller in place.

The tables give mean absolute errors. Gate and bin speeds are in km/h and clocks in milliseconds. The speed score averages supported absolute errors within each lap before averaging laps. The two sets are 279 laps from six unseen drivers and 214 different laps from 14 drivers' last stints.

| Active commands | Unseen gate | Unseen bins | Unseen T1 | Unseen lap | Stint gate | Stint bins | Stint T1 | Stint lap |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| S9 map | 20.92 | 9.04 | 113.15 | 878.69 | 15.82 | 9.50 | 129.86 | 928.05 |
| Lift | 18.03 | 8.90 | 113.18 | 877.62 | 14.40 | 9.45 | 130.01 | 929.09 |
| Regen | 20.00 | 8.97 | 113.03 | 881.27 | 15.90 | 9.49 | 129.86 | 894.80 |
| Mechanical | 19.34 | 8.94 | 113.54 | 888.90 | 15.25 | 9.49 | 130.31 | 1037.49 |
| Lift + regen | 17.45 | 8.83 | 113.10 | 881.65 | 14.45 | 9.44 | 130.01 | 894.82 |
| Lift + mechanical | 16.78 | 8.78 | 113.56 | 888.41 | 13.71 | 9.42 | 130.49 | 1038.65 |
| Regen + mechanical | 19.26 | 9.02 | 117.62 | 880.75 | 15.73 | 9.78 | 137.07 | 934.65 |
| All three | 16.85 | 8.82 | 117.36 | 879.91 | 14.23 | 9.72 | 137.25 | 934.55 |

**Whole-lap effect.** All three together raised lap error by 1.22 ms on unseen drivers, with an approximate paired 95% interval from −1.98 to +3.37 ms. On last stints the increase was 6.51 ms, with an interval of +4.88 to +8.34 ms. The biggest gain on final stints was regen alone at −33.25 ms, with an interval from −44.35 to −19.98 ms. Its unseen-driver result was +2.58 ms with a wide interval. T1 timing hardly changed. On final stints, simulated recovery over the approach and corner increased from 0.677 to 0.790 MJ. The lap solver redistributed the extra deployment around the circuit. These simulations cannot establish the real driver's recovery power.

## How well did we predict the brake pulse?

The 542 training laps supplied a different number of usable observations for each target. On the first draw the training set had 520 bracketed brake onsets and 491 complete pulses. The driver model used lap-start fuel estimates, tyre age and compound, driver and team indicators, plus T14 traffic from the preceding lap where available. A separate ridge regression for each target shrinks sparse driver and team effects toward the field. Target clipping, centring, normalisation, medians and the ten-part deceleration shape come from training laps only. The underlying race replay still conditions on measured weather and corner traffic, so this is a conditional replay.

| Mean absolute error | Unseen median | Unseen prediction | Stint median | Stint prediction |
|---|---:|---:|---:|---:|
| Throttle release, m | 23.60 | 23.43 | 16.35 | 13.64 |
| Brake onset, m | 13.61 | 12.53 | 12.86 | 10.85 |
| Duration, ms | 229.3 | 217.4 | 211.6 | 185.5 |
| Mean deceleration, m/s² | 0.993 | 0.974 | 1.181 | 0.915 |

The telemetry supplies throttle, a binary brake channel and speed. Release is the last drop below 95% throttle before the first sustained brake switch. The start and end times are midpoints between adjacent samples. The onset error beyond the sampled bracket was 4.36 m for unseen drivers and 2.93 m for final stints. The first draw's median training bracket was about 25 m. Mean speed loss per second measures net deceleration, which includes resistance and grade. It is only a proxy for intensity. Hydraulic pressure, torque and electrical recovery are unobserved.

### Holding the three mechanisms active

This second comparison keeps predicted lift and all three physical channels enabled. Start with the training medians for onset, duration and intensity. Replace only the named parameters with per-lap predictions. The final row is shared with the first comparison.

| Predicted parameters | Unseen T1 (ms) | Unseen lap (ms) | Stint T1 (ms) | Stint lap (ms) |
|---|---:|---:|---:|---:|
| Training medians | 117.43 | 877.89 | 137.17 | 926.85 |
| Onset | 126.29 | 888.97 | 163.13 | 958.82 |
| Duration | 119.59 | 877.30 | 132.23 | 922.92 |
| Intensity | 118.71 | 879.03 | 141.53 | 930.48 |
| Onset + duration | 116.94 | 878.91 | 134.67 | 932.76 |
| Onset + intensity | 130.66 | 892.71 | 178.05 | 970.29 |
| Duration + intensity | 119.56 | 877.76 | 133.68 | 924.47 |
| All three | 117.36 | 879.91 | 137.25 | 934.55 |

Predicted duration helped final-stint T1 timing by 4.94 ms relative to medians when switched alone. Changing onset while holding duration fixed worsened it by 25.96 ms. Switching both together improved it by 2.50 ms. The interaction matters because a later start with unchanged duration also moves the brake release later. A better estimate of each parameter independently does not guarantee a better integrated speed trace.

[Action errors by draw](barcelona-paired/t1-actions-forecasts.csv) · [Paired effects and intervals](barcelona-paired/t1-actions-paired.csv) · [Draw-level clocks including T9](barcelona-paired/t1-actions-draws.csv) · [Energy audit](barcelona-paired/t1-actions-energy.csv)

## Simulation and limits

- Throttle ramps down over 240 ms. Regeneration can harvest 60 kW at the wheels on a fully lifted coast and supply up to 45% of brake demand subject to the motor limit. A 60 ms first-order hydraulic response acts on the remaining requested force. These are modelling assumptions carried into the experiment. The components use the same deceleration request, corrected for drag, rolling resistance and grade.
- The forward pass advances actual simulated speed and time from upstream of the gate until the car rejoins the lap. It caps speed at the QSS braking and grip envelope for the current deployment multiplier. It never resets to measured speed. The extra commands can slow the car below that envelope, but cannot carry more speed where the envelope is already too restrictive. A useful next test is to let brake onset and release move together under a revised grip constraint, with measured approach speed used only in a separate diagnostic.
- Each trial solves for charge balance over the full lap. All 59,160 replays stayed below 1.54 MJ excursion and 0.000001 MJ charge mismatch. Four replays replaced at most 391 J of surplus electrical recovery with equivalent rear friction work at a discontinuous switch. The energy window starts 350 m before the apex and ends at the T1 exit gate. The timed T1 interval starts 150 m before the apex.
- All eight draws reproduced the previous map's lap, approach, T1 and T9 times within one microsecond and the entry speed within 0.000001 km/h. The fixed gate has 213–214 unseen-driver observations and 168 last-stint observations. T1 has 251–253 and 193 supported clocks. Bin speed coverage uses adjacent positioned car samples, separately from the timing gates. Apex speed in this test is interpolated from the two adjacent bin centres. All variants use identical measurement support.
- The results average eight line draws of the same 493 laps. The intervals resample whole drivers 5,000 times, keeping their repeated draws together. These exploratory comparisons reuse the Barcelona holdouts and have no multiple-comparison correction. No default changed.

## Reproduce

Use an ingested Barcelona race session 11307 and the [eight S9 backtests and matched map controls](barcelona-s9-t1.md#reproduce). From the source checkout run

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
root=reports/11307
python -m parc_ferme.bench.t1_controls "$root/s9-source" "$root/t1_deployment" "$root/t1_controls"
python -m pytest -q tests/test_t1_controls.py
```

Use `--score-only` to rebuild tables from the stored results. The optional `--reuse` flag reuses the local telemetry panel and deployment grids only when the original backtests are unchanged.
