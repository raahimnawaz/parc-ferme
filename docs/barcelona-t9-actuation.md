# Barcelona FP2 | Turn 9 braking, sideslip and traffic

**The combined changes reduced simulated sideslip without improving the speed or lap-time forecast.**
The clearest remaining pattern was an overestimate of speed when following closely. On all 13 laps
with less than a second ahead at section 20 the forecast was too fast at section 77. Keep the
current defaults and use these changes for experiments.

## What the six trials changed

We ran 330 new full laps, six versions of the same 55 one-lap-ahead forecasts from 12 June 2026.
The sample covers 17 drivers and nine teams, with 29 medium and 26 soft laps. The action model
used 28 earlier laps. These are retrospective FP2 comparisons. The car, tyre fit and guide
use Sunday data, stint eligibility is known in hindsight and the later Friday laps have been
used in previous tests. A fresh session is needed to assess generalisation.

Errors below are mean absolute errors (MAE). Negative changes mean improved accuracy. Changes
are paired against the previous pedal forecast, calculated before rounding. Section 77 is the
centre of the 77th of 100 equal intervals through T9. Speeds at 20 and 40 are at their downstream
edges. The 12 m simulation grid and sparse telemetry require interpolation between samples.

| Trial | MAE at 77 (km/h) | Change (km/h) | Lap MAE (s) | Change (ms) | Laps improved at 77 / on time |
|---|---:|---:|---:|---:|---:|
| Previous pedal forecast | 5.080 | — | 0.90019 | — | — |
| Throttle release | 5.077 | −0.003 | 0.90388 | +3.70 | 27 / 18 |
| Torque decay | 5.071 | −0.009 | 0.89991 | −0.28 | 25 / 30 |
| Regeneration | 5.068 | −0.012 | 0.90021 | +0.02 | 28 / 33 |
| Mechanical braking | 5.075 | −0.005 | 0.90008 | −0.10 | 24 / 22 |
| Sideslip limit | 5.118 | +0.039 | 0.90365 | +3.46 | 24 / 25 |
| All five | 5.125 | +0.045 | 0.90449 | +4.30 | 29 / 18 |

Each 95% interval for these changes includes zero. For all five together it spans −0.041 to
+0.143 km/h at 77 and −0.20 to +10.22 ms per lap. The mean signed error for the combined
model was +2.36 km/h at 77 and −0.571 s per lap. The model ran 4.15 km/h too fast on the
38 braking laps and 1.64 km/h too slow on the 17 lift laps at 77.

![Paired section 77 changes and speed errors by observed gap ahead](barcelona-paired/fp2-actuation-trials.png)

### Why a different force balance produced a similar forecast

The existing energy target kept the mean absolute speed errors at about 4.70 km/h at 20 and
6.06 km/h at 40 across all six trials. The optimiser could still change how it lost energy.
In sections 21–40 the mean of each lap's peak absolute body sideslip fell from **6.06° to
4.40°** with the combined model, and steering fell from 7.24° to 5.40°. The largest sideslip
in that window fell from 10.38° to 5.00°. The estimated loss from projecting tyre forces along
the direction of travel fell from 93.9 to 77.5 kJ. Torque decay alone made the simulated
sideslip larger, with a mean peak of 7.37°.

| Average work in 21–40 (kJ) | Drive | Braking | Motor absorption | Mechanical brakes | Battery gain |
|---|---:|---:|---:|---:|---:|
| Previous pedal forecast | 135.49 | 28.44 | 21.75 | 6.69 | 18.49 |
| Regeneration alone | 134.58 | 33.37 | 19.93 | 13.45 | 16.94 |
| All five | 114.70 | 24.19 | 13.40 | 10.79 | 11.39 |

The explicit recovery limit can **reduce** recovered energy because the control already
harvests available rear braking. Battery gain is 85% of motor absorption and is included
in the motor figure. Neither steering nor sideslip is independently measured here.

## Where the biggest misses happened

The following figures use the **combined model**. The recorded gap is measured at the end of
section 20. All 20 gaps under two seconds were consistent with the car being ahead when we
checked both cars' positions at the same instant. The previous report and the `close` rows in
`scores.csv` use the corner marker, which gives 21 close laps. The earlier gate allows us to
look at traffic before the braking window.

| Gap ahead at 20 | Laps | MAE at 77 (km/h) | Bias at 77 (km/h) | Lap MAE (s) | Among 10 largest misses at 77 |
|---|---:|---:|---:|---:|---:|
| Under 1 s | 13 | 6.91 | +6.91 | 1.233 | 5 |
| 1 to under 2 s | 7 | 5.55 | +1.73 | 1.244 | 2 |
| At least 2 s | 35 | 4.38 | +0.79 | 0.714 | 3 |

All ten largest absolute errors at 77 were overestimates on braking laps. The previous pedal
forecast has the same count of seven close laps in its ten largest misses. Its average bias
under one second was +6.86 km/h. The pattern was already present before these changes.

### Four examples from the telemetry

Each speed error is forecast minus observed in km/h. The brake columns show seconds with
the brake flag on before and after the end of section 40, through the centre of 77.

| Driver and lap | Car ahead at 20 | Gap at 20 → 77 (s) | Error at 20 | At 40 | At 60 | At 77 | Early / late brake (s) |
|---|---|---:|---:|---:|---:|---:|---:|
| Gasly 22 | Pérez | 0.635 → 0.843 | −4.21 | +3.01 | +14.07 | +18.53 | 0.666 / 1.294 |
| Hadjar 26 | Colapinto | 0.134 → 0.149 | −2.07 | +8.85 | +14.73 | +13.16 | 0.681 / 0.000 |
| Pérez 25 | Ocon | 7.938 → 7.898 | −0.54 | −0.27 | +8.45 | +12.38 | 0.278 / 0.523 |
| Sainz 21 | Verstappen | 4.126 → 4.188 | −5.51 | +5.68 | +5.97 | +11.23 | 0.599 / 0.160 |

* Gasly's other medium lap 20 in the same stint had 3.845 s ahead. The brake flag in 21–40
  was active for 0.674 s that lap, almost identical to lap 22. From 40 to 77 it was active for
  only 0.366 s. On lap 22 the extra 0.93 s of flag time coincided with 12.1 percentage points
  less average throttle and a measured speed 19.61 km/h lower at 77.
* Hadjar was about 9 m behind Colapinto at 20. His speed miss had already grown substantially
  by 40. The flag was off after that point through 77, with mean throttle of only 14.8%.
* Pérez had Hadjar 0.463 s **behind** at 20 and 0.256 s behind at 77. The forecast got the
  speed at 40 within 0.27 km/h, then ran too fast while the measured car continued braking and used little throttle.
  Sainz had over four seconds on either side at both gates. A close car ahead cannot explain
  either case.

### How traffic relates to the speed error

For 18 matched comparisons from 11 drivers, the table gives close minus clearer laps.
The forecast change is the measured change plus the difference in signed forecast errors.

| Section | Measured speed change (km/h) | Forecast speed change (km/h) | Difference in bias (km/h) |
|---|---:|---:|---:|
| 20 | −1.06 | +0.02 | +1.08 |
| 40 | −5.72 | +0.03 | +5.75 |
| 60 | −5.45 | −0.34 | +5.11 |
| 77 | −5.45 | −0.47 | +4.98 |

Most of the average separation developed from 20 to 40. The brake flag was active an extra
0.143 s in that window on close laps (95% range +0.022 to +0.291 s). On the 14 pairs where
both laps had the same brake or lift classification the difference was only 0.024 s, yet the
observed speed at 77 was still 6.74 km/h lower on close laps. This suggests the brake or lift
choice alone misses aspects of how the driver slows down.

The late brake flag lasted 0.130 s longer on average (range +0.019 to +0.254 s).
Only 10 of 18 pairs showed longer braking after 40, with a median increase of 0.006 s.
Gasly lap 22 and Ocon lap 22 contributed most of the net increase. Late throttle averaged
2.87 percentage points lower, with a range from −7.05 to +1.74 points. The feed supplies
five to eight new pedal samples in that window per lap. The timing estimates hold each
flag until the next sample, so small differences are well below the sampling interval.

The 95% range for the extra **signed** error at 77 was +2.56 to +7.65 km/h. For the extra
**absolute** error it was −0.66 to +4.97 km/h around a mean of +1.88 km/h. Average lap MAE
rose by 0.524 s on these pairs (range +0.166 to +0.943 s). These are associations with traffic.
Subtracting a fixed speed or time from every following car would risk making some laps worse.

### Across the lap

The start to T1 braking had the largest average section MAE at 0.579 s, with simulated arrival
too late. T10–T12 averaged 0.419 s absolute error and ran 0.414 s too fast. T9 itself averaged
0.104 s absolute error. The signs matter because the errors partly cancel over a lap.

On the ten largest lap-time misses the largest measured contribution in the direction of the
miss came from T10–T12 five times, T1–T3 three times and T7–T8 twice. Eight of the ten had
a car less than two seconds ahead at most available markers in that section. Two of the ten
have only nine of eleven section clocks. On the largest miss, Gasly lap 27, the model was
3.14 s too fast overall. Of that, 0.80 s came from T7–T8, where Hadjar was within two seconds
at all ten markers. On Sainz lap 21 the largest miss came from T10–T12 with over four seconds
clear ahead throughout the sampled markers.

**Next experiment.** Predict the gap and closing speed at T9 from the field at lap start.
Use them to forecast the energy loss to 40 and when braking ends and throttle returns from
40 to 77. Test those two changes independently on fresh stints, including clear laps. Report
forecast gap accuracy separately. Using the measured gap would give the model advance knowledge.

The [late pedal and traffic forecast experiment](barcelona-t9-follow.md) tests this next
step with the same laps and separate results for traffic and clear air.

## What the trials change

The matched control is the [previous best pedal forecast](barcelona-t9-approach.md), called
`keep_pedal`. The experiment uses the same earlier-lap brake or lift forecast, phase timing,
driver pace, team-specific parameters, fuel allowance, battery plan, tyre heat and wear and
dynamic roll in every run. Each driver has a separate simulated history. The T8 power change
and the previous lap-start traffic adjustment are off throughout. Actual field positions are
used only to investigate residuals after the forecasts have been made.

The saved energy correction uses the simulation's own speed at bin 20 and the expected
kinetic energy change through bin 40. This keeps the two speeds close to the previous forecast
by construction. The trajectory, steering, force distribution, speed at bin 77 and lap time
are free to change. Soft targets let the optimiser balance competing demands. These tests
measure incremental effects given that constraint. The five contributions need not add up.

| Trial | Model change |
|---|---|
| Release | Replace the abrupt throttle cut with a linear ramp ending at the predicted release. The ramp lasts 240 ms, the median interior sampling interval of earlier laps. |
| Decay | Apply a first-order response with a 100 ms time constant to the positive drive request. This models torque persistence at the wheels at a given speed. |
| Regeneration | Request up to 60 kW of lift-off recovery, or 40% of braking demand if larger, within motor limits. Regeneration offsets brake demand before assigning friction. |
| Mechanical | Give hydraulic demand a 60 ms response in both directions and guide the front axle toward 60% of the residual braking request. |
| Sideslip | Limit absolute body sideslip to 5° at T9 entry through bin 40, then relax to 7.5° by bin 50 through 77. Blend into the ordinary bounds outside this zone. |
| All five | Use the same settings together in one continuous solve. |

The throttle ramp is a sensitivity assumption based on sampling cadence. The time constants,
regeneration schedule, brake split and sideslip bounds are experimental. The 5° limit encloses
all 28 calibration laps' simulated peaks in 21–40. The feed has throttle and a binary brake
flag. We have no independent brake pressure, motor torque, charge or body sideslip channels.

Commands are averaged over the covered part of each 12 m solver interval using the original
state trajectory as a time reference. The actuation changes apply to bins 21–40, so a pulse
can be truncated by the end of that window. A single signed wheel demand avoids simultaneous
net propulsion and braking. The base simulator already harvests available rear braking. The
regeneration test adds an explicit request and limit. We account for actual mechanical work
as front braking plus rear braking left over after motor absorption. Stored energy equals
absorbed energy times regeneration efficiency, with motor, headroom and lap limits enforced.
The brake demand split and the actual solved work can differ.

## How to read the traffic evidence

For each car we interpolate forward crossings of 116 positions using all 22 cars' recorded
fixes. Each timing section gets ten regular markers. T9 also gets its entry, gates 20 and 40,
the corner marker, centre of bin 77 and exit. Gaps use the preceding and following cars to
pass each station. We check the preceding car's position at the moment the subject crosses.
This helps distinguish a car ahead from one following closely.

We skip intervals over 0.8 seconds, implausible jumps, very slow motion and fixes more than
14 m from the reference. This screen cannot reliably identify every pit-lane movement.
At T9 the newly interpolated gap at the corner marker agrees within 0.03 seconds with the
earlier timing-based gap. The two checks use the same underlying feed. Position noise,
missing fixes and lagged pedal flags limit precision.

We rank the ten largest absolute speed errors at bin 77 and the ten largest absolute lap
errors separately, for every trial. For lap errors the report identifies the timed section
with the largest contribution in the direction of the overall miss. Its closest passing gap
and fraction of supported markers under two seconds describe local traffic. Opposing section
errors can cancel. All 55 laps have a full-lap clock, and 48 have all eleven section clocks.

Close means less than two seconds ahead at the end of bin 20, before the tested braking
window. Each close lap is paired to the nearest tyre age among clearer laps from that
driver, stint and compound. Comparators may be reused. The ranges resample complete drivers
10,000 times. No speed error is used to choose a match. Fuel, tyre preparation, intended pace,
other traffic and track evolution can still differ. A time gap alone cannot establish cause.

## Reproduction

Run the [previous pedal trials](barcelona-t9-approach.md#reproduce), then run

```sh
.venv/bin/python -m parc_ferme.bench.turn9_actuation --workers 5 --plot
```

Use `--resume` only for unchanged inputs and settings or `--score-only` for stored trajectories.
The upstream Sunday fit can warn that median path length is unavailable between some anchors.
That descriptive distance table is separate from the corner speed fit. All 440 scored traces
(including two existing reference models) have complete section 77 and lap-time scores.
Detailed traces, grip checks and absolute positions along the circuit are under
`reports/11301/driver-lines/seed-0-12m/tyres/stint/actuation/`.

[Forecasts by driver and phase](barcelona-paired/fp2-actuation-scores.csv) ·
[Paired changes](barcelona-paired/fp2-actuation-comparisons.csv) ·
[Timing and braking work](barcelona-paired/fp2-actuation-laps.csv) ·
[100-bin profiles](barcelona-paired/fp2-actuation-bins.csv) ·
[Ranked traffic cases](barcelona-paired/fp2-actuation-cases.csv) ·
[Measured passages](barcelona-paired/fp2-actuation-field.csv) ·
[Recorded pedal windows](barcelona-paired/fp2-actuation-pedals.csv) ·
[Traffic groups](barcelona-paired/fp2-actuation-exposure.csv) ·
[Matched laps](barcelona-paired/fp2-actuation-matches.csv) ·
[Matched differences](barcelona-paired/fp2-actuation-paired_traffic.csv) ·
[Traffic by lap and section](barcelona-paired/fp2-actuation-section_traffic.csv) ·
[Section results](barcelona-paired/fp2-actuation-sections.csv)
