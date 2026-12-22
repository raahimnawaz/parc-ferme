# Barcelona FP2 | T8 exit power, T9 pedals and traffic

**The biggest gain in these 55 laps was on the approach.** With the saved energy
correction in place, extra T8 power cut mean absolute speed error at bin 20 by 29.5%. Predicting
pedals alone gave the smallest errors at bin 77 and over the whole lap. Those two gains are
small and uncertain. The new schedules remain experimental.

## What changed on the same laps

The reference is the [saved braking-probability forecast](barcelona-t9-stint.md). We ran ten
additional full-lap simulations per lap, or 550 solves across the later FP2 sample. Every driver
history completed. We audited state continuity, mass, grip and the energy and section clocks.
All numbers in the tables are mean absolute errors. Speed columns are in km/h. The T9 speed
column weights the 100 bins equally.

| With the saved energy correction | Bin 20 | Bin 40 | Bin 77 | T9 speed | T9 time (ms) | Lap time (s) |
|---|---:|---:|---:|---:|---:|---:|
| Saved forecast | 4.701 | 6.058 | 5.185 | 5.172 | 103.84 | 0.9110 |
| Extra power leaving T8 | 3.314 | 6.012 | 5.222 | 4.827 | 103.95 | 0.9209 |
| Predicted T9 pedals | 4.701 | 6.058 | **5.080** | 5.055 | **103.82** | **0.9002** |
| Power and pedals | 3.314 | 6.012 | 5.105 | **4.726** | 104.09 | 0.9071 |
| Power, pedals and forecast traffic | 3.314 | 6.011 | 5.099 | 4.731 | 104.09 | 0.9081 |

* **Pedals alone** reduced bin 77 error by 0.105 km/h (2.0%) on average, improving 31/55 laps.
  Lap MAE fell 10.8 ms (1.2%), improving 37/55. Resampling 17 drivers with replacement 10,000
  times gave 95% ranges for the changes of −0.327 to +0.073 km/h and −27.1 to +1.4 ms.
  Both include zero. For 33 laps from stints absent from the action fit, bin 77 MAE increased
  from 4.273 to 4.309 km/h. The gain at bin 77 does not carry across that split.
* **Power and pedals** cut average T9 speed MAE by 8.6% and improved 43/55 laps. The 95%
  range for the change was −0.59 to −0.28 km/h. The gain at bin 77 was only 0.080 km/h
  and the T9 clock got 0.25 ms worse. Better speed accuracy can coexist with poorer timing
  because the signs of errors vary and the solver can change path length.
* **Forecast traffic** added a 0.006 km/h improvement at 77 and increased lap MAE by 1.0 ms
  relative to the combined run. The ranges for both include zero. For the 21 laps in close
  traffic, bin 77 MAE went from 6.09 to 6.04 km/h. For the 34 clear laps it went from 4.50
  to 4.52 km/h.
* A simple historical speed profile and recent lap times scored 5.500 km/h at 77 and
  0.9860 s per lap. Both the saved forecast and the new additive variants beat this reference.
  Repeated use of these same 55 laps makes the comparisons exploratory.

![Driver-resampled changes in T9 speed and whole-lap timing](barcelona-paired/fp2-approach-changes.png)

### What happens if the new controls replace the energy correction?

The first experiment let the optimiser choose all speeds. The extra tests above retained
the saved correction after this first experiment exposed a regression.

| Without the saved energy correction | Bin 20 | Bin 40 | Bin 77 | T9 speed | T9 time (ms) | Lap time (s) |
|---|---:|---:|---:|---:|---:|---:|
| Matched dynamics control | 4.701 | 6.495 | 5.651 | 5.437 | 110.03 | 0.9196 |
| Extra power leaving T8 | 3.314 | 6.470 | 5.686 | 5.116 | 111.36 | 0.9279 |
| Reallocate existing power | 3.370 | 6.486 | 5.692 | 5.136 | 111.06 | 0.9182 |
| Predicted T9 pedals | 6.117 | 6.453 | 5.592 | 5.541 | 110.90 | 0.9131 |
| Power and pedals | 5.642 | 6.428 | 5.644 | 5.379 | 112.20 | 0.9235 |
| Power, pedals and forecast traffic | 5.772 | 6.183 | 5.657 | 5.361 | 112.06 | 0.9242 |
| Replay with recorded pedals | 5.137 | 4.929 | 5.618 | 4.967 | 108.75 | 0.9218 |

The last row is a diagnostic. It supplies the pedal timing and throttle from the target lap.
All other rows use predicted controls.

### Why this is still experimental

On the 38 braking laps, retaining the energy correction while adding both interventions
raised the mean peak simulated steering angle in bins 21–40 from **2.49° to 8.69°** and
the corresponding body sideslip from **3.85° to 7.43°**. Energy loss from how steering
and sideslip project the axle forces onto the velocity direction rose from **56 to 113 kJ**.
The optimiser had to reconcile extra drive with fixed energy targets. These larger angles
may be compensating for errors in the pedal or tyre model. A better speed score cannot
validate the motion without independent measurements.

Keep the existing default. The next test should resolve the handover from throttle to brake
and compare the implied slip and steering with independent observations. Freeze any revised
settings before evaluating a fresh stint or session.

The [follow-up on brake response, sideslip and traffic](barcelona-t9-actuation.md) tests
five changes separately and together against the predicted pedal forecast. It also checks
the cars nearby and the recorded pedals through bin 77 on the largest misses.

## How we forecast one lap

A forecast starts at the timing line. Completed laps supply a speed, throttle and brake profile
at each station. Similar tyre ages and the same compound get more weight. The driver's own history
is combined with two equivalent observations from the field. The median of up to three recent lap
times supplies a soft lap-time target. Each of the 55 evaluation laps has at least one earlier
personal lap. Older test laps can enter the next history once complete. The fitted action model
remains fixed.

The car uses team grip and downforce estimates, known tyre compound and age, and the latest weather.
Each run carries its own estimated fuel, charge, tyre temperatures and wear through each driver's
stint, with [assumptions for garage visits and gaps](barcelona-t9-stint.md#what-carries-between-laps).
The continuous MPCC solver chooses a feasible path and speed with dynamic roll, power, tyre, track
and energy constraints. Each lap closes on its own initial speed. It does not carry the exact finish
velocity from the previous lap.

The [side chat plan](barcelona-t9-integration-plan.md) proposed separating the approach, timing,
force and traffic questions. This test follows that design. The saved forecast (`predicted`)
sets the simulated kinetic energy change through bins 21–40 using a braking probability. The
matched control (`state`) runs the same dynamics without those energy gates. The first comparison starts
from the control's numerical solution and leaves speeds at bins 20, 40 and 77 free. After
inspecting those results we ran a second comparison (`keep_` modes). It takes the predicted
bin 20 speed and uncorrected work from the matching simulation with or without extra T8
power, then adds the saved probability-based work correction. When adding the traffic features
we hold that historical correction fixed, so traffic changes only the pedal schedule.
Both comparisons leave bin 77 free. No adjustment is fitted to bin 77 or to the later laps. The other experiments on T10–T12 and the finish line
are switched off.

This is a retrospective test on 28 earlier and 55 later Barcelona FP2 flying laps. The test has
17 drivers across nine teams, with 29 medium and 26 soft laps. The cutoff was 15:47:30 UTC.
Six laps spanning the cutoff were excluded from calibration and scoring. The cohort and eligible
stints were selected retrospectively. The car, tyre fit and guide use Sunday data, so the results
cannot establish performance in live Friday use or transfer to another event.

## Why the model loses speed on the T8 exit

At 2,625 m on the reference, about 38 m beyond T8's marker, the control is 0.76 km/h fast on
average. At the start of T9's 100-bin window it is 1.92 km/h slow. By the downstream edge of
bin 20 it is 4.38 km/h slow. The mean at 2,625 m hides a split. Laps that later brake are
2.37 km/h fast there, and laps that lift are already 2.54 km/h slow. Three braking laps lack
speed support at 2,625 m.

* **Model constraint.** Over these 112 m the engine spends 92.6% of simulated time at or above
  399 of its 400 kW maximum. Electrical deployment drops from 75.3 kJ before the T9 gate to
  13.0 kJ in bins 1–20. Around 2,695 m the reference speed used to schedule the motor passes
  the 71.03 m/s threshold. The simulated car is slower than that reference, but the existing
  policy still cuts deployment.
* **Tyre check.** Reconstructing both axle forces from the solved yaw acceleration, load
  transfer and grip schedules gives peak rear usage of 81% over the 112 m. Neither axle
  reaches 99% there. Through bins 41–77 the front axle instead averages 96% and spends
  31% of the simulated time at 99% or higher. These are limits inside the model.
* **Intervention.** On earlier laps we computed the shortfall in kinetic energy gain at a
  common 803 kg and divided by 95% driveline efficiency. The median was 60.83 kJ. We spread this
  allowance by the control's segment times over the approach. One run uses available starting
  charge. Another moves the same amount from elsewhere, holding total planned deployment fixed.
  Both use the explicit allowance while retaining motor power limits.
* **What it changed.** The extra-charge run increased electrical work from 88.3 to 147.2 kJ,
  but decreased combustion work from 748.4 to 725.0 kJ. Wheel drive work rose by 33.7 kJ.
  The kinetic gain shortfall on 52 supported laps fell from 72.9 to 41.8 kJ. This establishes
  a constraint in our simulation. The actual battery map, drag and path are still uncertain.

## When and how hard drivers brake

There are 13 braking, 13 lift and two full-power training laps. Ridge logistic regression
predicts braking from historical brake fraction, throttle and speed. The traffic version adds
two lap-start features. Each action has its own set of earlier examples, weighted by feature
similarity with double weight for the same driver. Conditional means and spreads cover the
throttle release, first brake mark, time pressed inside bins 21–40 and effective force. The solver
uses the more probable action at a 50% threshold, one schedule per forecast. A lift gets zero
drive after release. A brake schedule applies negative net wheel force during the predicted pulse.
The effort target is soft with a 2 kN scale, weighted by the fraction of each solver step inside
the window. The solver may depart from it to meet other objectives and physical constraints.

The public brake flag reports on or off. For intensity we estimate the loss in kinetic energy
during flagged intervals, subtract modelled road resistance and losses from steering and tyre
slip, then divide by simulated distance and floor at zero. The resulting kN value is a proxy
for net braking. Its error shares information with the speed measurements and cannot validate
brake pressure independently. The replay uses measured pedal timing and throttle but keeps the
forecast brake magnitude.

| Brake case | Onset after bin 20 | Duration inside window | Effective force |
|---|---:|---:|---:|
| Earlier braking laps, mean | 28.35 m | 0.393 s | 1.71 kN |
| Later braking laps, mean | 21.97 m | 0.521 s | 2.44 kN |
| Traffic model's brake scenario, mean | 28.50 m | 0.397 s | 1.75 kN |
| Error using the earlier mean, MAE | 9.75 m | 0.175 s | 1.56 kN |
| Error using the traffic model, MAE | 10.00 m | 0.175 s | 1.52 kN |

The table evaluates the brake scenario on all 38 braking laps, including the eight where the
classifier chose lift. For the 30 correctly detected events, onset MAE was 9.93 m. Across all 55
laps, assigning zero duration to predicted lifts gives 0.195 s duration MAE. The conditional
estimates stayed close to the early field averages. The small sample offered little evidence
for differences between drivers in how long they held the pedal.

### What the optimiser actually did

For the combined traffic forecast without the energy correction, only 27 of the 38 recorded
braking laps exceed 0.1 g of net wheel retardation in this window. Over those 38 laps the
mean simulated braking time is 0.257 s including zeros. The measured pedal flag lasts 0.521 s.
The two definitions differ. Net wheel force, pedal activation and brake pressure are distinct
quantities.

The biggest issue in the new schedule is **drive before the brake mark**. On the braking laps
it produces 147 kJ of positive work in 21–40, up from 57 kJ with the saved forecast. Negative
work also increases, from 7 to 24 kJ, but the extra drive dominates. The simulated kinetic
energy loss shortfall grows from 63 to 125 kJ. In the same comparison the average speed
error on braking laps at bin 40 goes from +0.97 to +4.42 km/h. By bin 77 it goes from +4.25
to +5.26 km/h.

Replaying the recorded pedal schedule reduces the bin 40 MAE across all laps from 6.18
to 4.93 km/h. By bin 77 that advantage has narrowed to 0.04 km/h. Timing alone is insufficient.
A useful next comparison would separate throttle release, actual torque decay and braking,
then test whether the late speed profile pulls different simulated entries back together.
The front axle's high utilisation is another possible contributor. This test cannot identify
either effect as the sole cause.

## What traffic adds

We take the last two moving fixes for each other car strictly before lap start, reject stale
fixes, and estimate its lead using the target driver's historical speed profile. A short correction
for closing speed allows slower cars ahead to lose some of that lead. We sample 512 arrival
scenarios with timing spread proportional to the remaining time to T9, bounded between 0.4 and
2 seconds. The action forecast sees the probability of a car within two seconds ahead and
a closing speed weighted by that probability. It never receives that lap's actual gap.
This is a local prediction of traffic at T9. It cannot represent interactive overtaking,
future pit exits or unexpected changes of pace.

Only 3/28 earlier laps had close traffic, compared with 21/55 later. At a 50% threshold the
traffic model detected 4 of 21 close encounters and raised two false alarms. Its Brier score
for closeness was 0.216 against 0.311 for the constant training frequency. Drivers braked on
18/21 close laps and 20/34 clear laps. Including forecast traffic raised correct pedal choices
from 42 to 43 of 55 but worsened braking probability error (Brier score 0.130 to 0.140, lower
is better). Measured traffic and recorded actions enter the breakdowns only after prediction.

## Reproduce

Start with the [100-bin section experiment](barcelona-section-trials.md#reproduce) and its
saved observations and control traces. Run the following from the repository root.

```sh
.venv/bin/python -m parc_ferme.bench.turn9_approach --workers 5 --plot
```

Use `--resume` for incomplete runs with unchanged inputs or `--score-only` to audit the
stored trajectories. The command writes under `reports/11301/driver-lines/seed-0-12m/tyres/stint/approach/`.
The 12 m solver grid is coarser than the 2.72 m T9 bins. Nearby bins share interpolated
measurements. Speed at 20 and 40 uses the downstream edge, and 77 uses its centre.

[Scores and driver splits](barcelona-paired/fp2-approach-scores.csv) ·
[Paired changes](barcelona-paired/fp2-approach-changes.csv) ·
[100 bins](barcelona-paired/fp2-approach-profiles.csv) ·
[Lap errors and energy](barcelona-paired/fp2-approach-laps.csv) ·
[Track sections](barcelona-paired/fp2-approach-sections.csv) ·
[Axle grip](barcelona-paired/fp2-approach-grip.csv) ·
[T8 work](barcelona-paired/fp2-approach-power.csv) ·
[Action forecasts](barcelona-paired/fp2-approach-actions.csv) ·
[Control scores](barcelona-paired/fp2-approach-controls.csv) ·
[Traffic scenarios](barcelona-paired/fp2-approach-traffic.csv)
