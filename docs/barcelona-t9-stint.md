# Barcelona T9 | Carrying car state and predicting the driver's action

On **55 later FP2 laps**, forecasting the driver's choice between braking and lifting cut the mean
absolute speed error at section 77 by **0.46 km/h (8.2%)** relative to the previous forward model.
Carrying fuel and charge alone had almost no effect under the fixed deployment plan. The biggest
lap-time discrepancies appeared elsewhere.

![Turn 9 speed errors and lap-time differences by track section](barcelona-paired/fp2-stint-errors.png)

## What the comparison measures

This extends the [team and tyre experiment](barcelona-paired-draws.md#team-cars-and-tyre-temperature-on-the-same-55-laps).
All rows share the same 55 lap IDs, 17 drivers, nine teams and 12 m mesh. Team grip, downforce,
tyre coefficients and the optimised guide come from Sunday training data. This use of Sunday
information makes the Friday comparison retrospective. Only completed laps update the driver
history. Test lap time, speed and pedals stay out of the forward objective. The final row supplies
the actual choice as a diagnostic.

| Full-lap MPCC run | Lap MAE (s) | T9 MAE (ms) | Section 77 MAE (km/h) |
|---|---:|---:|---:|
| Previous forward model (`forecast`) | 0.9193 | 110.0 | 5.649 |
| Carry fuel and battery and reconcile mass (`state`) | 0.9196 | 110.0 | 5.651 |
| Also apply the same mean work correction to every car (`pooled`) | 0.9199 | 110.1 | 5.665 |
| Use each driver's predicted braking probability (`predicted`) | **0.9110** | **103.8** | **5.185** |
| Reveal only the actual brake or lift label (`revealed`) | 0.9056 | 96.0 | 4.820 |

* The predicted variant improved section 77 on 37/55 laps and T9 time on 34/55. Resampling
  the 17 drivers with replacement, retaining all of each driver's laps, gave a 95% range of
  **0.12–0.83 km/h** for the speed improvement and **1.7–10.7 ms** for the T9 time improvement
  (10,000 draws, seed 0). These ranges concern this sample, with a single geometry and fitted model.
* Across all 100 T9 bins the mean absolute speed error fell from 5.44 to 5.17 km/h. The
  worst original bin was 38 at 6.67 km/h. The new peak was 6.26 km/h at bin 37.
  Bins interpolate sparse data and are strongly correlated.
* On 33 laps from driver stints absent from the pedal fit, section 77 MAE fell from 4.47 to
  4.27 km/h. For 19 laps from six drivers absent from that fit it fell from 4.45 to 4.24.
  In both groups, a driver's own completed FP2 laps can still inform the next prediction.
* The [history-only speed profile](barcelona-paired/fp2-tyre-scores.csv) scored 5.50 km/h.
  The earlier conditional replay with observed traffic, pedal duration and a different deployment
  policy scored 4.42. Only the comparison within the table holds the planned motor allocation fixed.

## Where the speed errors start

Values below are mean simulated speed minus measured speed, in km/h. Sections 20, 40 and 60
use their downstream gates. Section 77 uses its centre. The work window from the end of 20 to
the end of 40 covers about 54 m.

| Recorded action | Run | 20 | 40 | 60 | 77 |
|---|---|---:|---:|---:|---:|
| Brake, 38 laps | Original | −3.60 | +2.69 | +4.65 | +5.19 |
| Brake | Predicted | −3.60 | +0.97 | +3.24 | +4.25 |
| Lift, 17 laps | Original | −6.12 | −8.60 | −5.76 | −2.05 |
| Lift | Predicted | −6.12 | −7.99 | −5.23 | −1.65 |

On **braking laps**, the original model arrived a little slow, then removed 86.5 kJ too little
kinetic energy through 21–40. The next two intervals removed another 21.3 and 6.6 kJ too little.
The optimiser's soft pedal objective allowed it to coast or drive during the recorded brake
flag. It supplied 76.4 kJ of positive wheel work and just 0.02 kJ of braking in 21–40 on average.
Of the 19.79 s of recorded brake time, 4.16 s coincided with more than 0.1 kN of simulated drive
and none with more than 0.1 kN of simulated retardation. Predicting the action brought mean drive
work down to 56.9 kJ and braking work up to 6.9 kJ. A 63.5 kJ loss shortfall remains.

On **lift laps**, the original model was already 6.12 km/h slow by section 20. It removed
31.8 kJ too much through 21–40, then removed 45.8 and 47.1 kJ too little in the next intervals,
partly cancelling the early discrepancy. Predicting the action cut the excess loss to 23.5 kJ.
The approach into T9 still needs work. Revealing the actual label brought the mean lift bias
at 77 to −0.09 km/h while the braking bias remained +3.43 km/h.

Loss differences use the same 803 kg mass for speed comparisons. The separate wheel-work audit
uses each segment's actual simulated mass. No motor energy was deployed between 20 and 77 under
the fixed plan. The measurements cannot uniquely identify brake pressure, regeneration or the
exact line. The observed brake flag only establishes that the pedal was active.

## What carries between laps

Each car gets a separate chronological record. Its last accepted finish supplies the next start.
Repeated solver iterations start with the same record, so convergence passes never consume extra
fuel or double-count heat. In the predicted run, Russell's lap 23 ended with 33.048 kg and
2.492 MJ. Lap 24 started at exactly those simulated values.

* **Fuel.** Assume 35 kg per FP2 stint and subtract estimated use before the first scored lap.
  Positive rear shaft demand less electrical deployment gives combustion work. The solver uses
  18.96 MJ/kg of shaft work and repeats until its segment mass differs from implied mid-segment
  fuel by at most 5 g. The fuel allowance still comes from completed laps. A new FP2 stint
  permits a refill. The largest start difference from the old estimate was 0.218 kg.
* **Battery.** Assume 2 MJ initially in a 4 MJ store. Reserve the fixed segment plan against
  starting charge. Harvest actual simulated rear braking work in order, limited by regeneration
  efficiency, power, headroom and the lap cap. Store the surplus for the next lap. No car
  lacked charge for the planned 1.143 MJ, so the low-charge constraint never bound here.
  Different deployment strategies could have a different effect.
* **Tyres and gaps.** There are 37 same-stint transitions, including 22 consecutive pairs.
  Consecutive laps on the same set also carry surface and core heat, front disc heat and
  excess effective tyre age. For an unscored lap in the same run we subtract a historical
  fuel estimate, assume neutral charge change and restart the thermal scenario at the next
  reported tyre age. Charge is retained across a garage gap. None of these states are measured
  tank levels, battery readings or tyre temperatures.

## Predicting the driver's action

The 28 FP2 laps that finished by 15:47:30 UTC fit a ridge logistic model. Six laps crossing
the cutoff were excluded from calibration and scoring. The features are expected throttle and
brake fractions in 21–40 and expected speed at the entry gate, extracted from each driver's
earlier speed and pedal profile. The model never reads that lap's measured approach speed or
traffic. A recorded brake flag takes precedence over lifting. The two full-power training laps
count as no brake for classification and stay out of the brake/lift work fit.

It identified 31/38 braking laps and 11/17 lift laps, **42/55** in total against **38/55**
for always braking. The Brier score was 0.130. The simulator uses the probability itself.
Earlier laps required an additional 41.3 kJ of loss for braking and 44.1 kJ less loss for
lifting relative to their own state simulations. Weighting those changes by probability sets
the expected change in kinetic energy through 21–40. We hold the model's own section 20 speed,
carry the specific-energy correction into the pace prior through T9, and taper it over 150 m.
Section 77 speed stays free. This predicts an energy change, leaving brake pressure and the
exact timing of the pedal movement unresolved.

### What changes when we separate the two profiles?

The probability model above still uses a blended historical speed and pedal shape. Two
additional runs test that choice directly. Both use the same predicted label at a 50%
threshold and the same phase-specific work correction. Neither receives the actual action
on that lap.

* **Switch the work only** (`switch`). Select the full braking or lifting correction while
  keeping the original blended shape.
* **Switch the profile too** (`separate`). Use the median speed, throttle and brake profile
  from the 13 earlier laps in the selected class. Align the squared speed to the driver's
  historical pace at the gates after 20 and 40 before applying the same work correction.
  Introduce the selected profile over 21–40, use it fully through 77, then taper to the
  original driver history by the T9 exit.

These are follow-up comparisons on the same 55 laps. They cannot establish performance
on a new session. The class-specific shape is pooled across drivers because the sample
is too small to fit both actions independently for each car.

| Prediction method | Bin 77 MAE (km/h) | Mean over all 100 bins (km/h) | T9 MAE (ms) |
|---|---:|---:|---:|
| Original | 5.649 | 5.436 | 110.0 |
| Weight the work by braking probability | 5.185 | **5.172** | **103.8** |
| Switch the work only | **5.152** | 5.253 | 105.6 |
| Switch the work and the whole profile | 5.434 | 5.358 | 106.6 |

The predicted action helps. Replacing the driver's own speed and pedal shape with the class
median made section 77 MAE **0.283 km/h worse** than changing only the work (driver bootstrap
range +0.023 to +0.602 km/h). Just 23/55 laps benefited from that replacement. The two runs
were within 0.001 km/h of each other's mean bias at section 40 in both action groups. By
77 the brake bias moved from +4.05 to +4.62 km/h and the lift bias from −1.53 to −1.79.
The difference emerges after the energy gate. This comparison rules against replacing the
whole profile with these pooled shapes. Individual action profiles remain untested.

Prefer the probability-weighted version for T9 as a whole. Selecting one correction at the
50% threshold helps slightly at 77, but the 0.033 km/h difference is small relative to the
resampling range (−0.203 to +0.160 km/h for the change from weighting to switching).

## Why the original lap was 0.592 s fast

The original model loses time on the straights and gains more through corner complexes. Only
−0.018 s of the signed average comes from T9. A small signed error can hide substantial
absolute errors of opposite sign. All 55 laps have a T9 time and 48 have all eleven clocks.

| FP2 section | Timed laps | Signed time (s) | MAE (s) | Mean distance difference (m) |
|---|---:|---:|---:|---:|
| Start to T1 braking | 54 | +0.578 | 0.578 | +5.1 |
| T10–T12 | 53 | −0.416 | 0.422 | −24.5 |
| T1–T3 | 54 | −0.332 | 0.344 | −15.7 |
| T7–T8 | 55 | −0.307 | 0.307 | −9.5 |
| T4 | 51 | −0.240 | 0.245 | −9.7 |
| Back straight | 54 | +0.178 | 0.183 | +0.8 |

Distance is the integral of speed between registered timing gates. On 501 sections with
supported distance we price the distance discrepancy at the observed average speed and assign
the remaining time discrepancy to speed. Dividing total contributions by all 55 laps gives
−1.221 s from distance and +0.806 s from speed. Another −0.132 s comes from 88 sections
with only timing support and −0.045 s from missing section clocks, reconciling to −0.592 s.
The 10 laps with full distance coverage averaged 4,556 simulated metres against 4,625 inferred
metres. This is a reason to check geometry, speed calibration and registration independently.
It does not establish that drivers took an extra 69 m of racing line.

The [follow-up section tests](barcelona-section-trials.md) trace the T9 entry deficit
back through T7–T8 and test the two largest FP2 timing errors with changes to the
T10–T12 path and to battery deployment before the start line.

## Sunday race

The separately calibrated Sunday race backtest has **483 held-out laps** across the driver and
stint splits. These scores use its calibrated physics clock. The FP2 pedal experiment has
not been validated on Sunday.

| Race laps | Scored laps | Lap MAE (s) | Signed time (s) |
|---|---:|---:|---:|
| 1–22 | 118 | 0.734 | +0.040 |
| 23–44 | 133 | 0.852 | +0.162 |
| 45–66 | 232 | 0.899 | +0.773 |

The worst sections across both splits are **start to T1 braking** (0.457 s MAE, +0.434 s),
**T13–T14** (0.417 s, −0.417 s) and the **back straight** (0.208 s, +0.194 s). Those also
rank first through third on the held-out stint split alone. The field mix changes through the
race, so the late increase cannot be assigned to tyre ageing from this table.

## Reproduce

After running the [tyre comparison](barcelona-paired-draws.md#team-cars-and-tyre-temperature-on-the-same-55-laps)
and the Barcelona race backtest, run

```sh
.venv/bin/python -m parc_ferme.bench.turn9_stint --workers 5 --plot
```

Use `--score-only` to audit stored trajectories. The command writes traces under
`reports/11301/driver-lines/seed-0-12m/tyres/stint/`. The old periodic battery trace is relative
to its minimum. Only the carried variants have absolute simulated state of charge.

[Actions](barcelona-paired/fp2-stint-actions.csv) ·
[Scores](barcelona-paired/fp2-stint-scores.csv) ·
[Paired changes](barcelona-paired/fp2-stint-comparisons.csv) ·
[Lap states and energy](barcelona-paired/fp2-stint-laps.csv) ·
[100 bins](barcelona-paired/fp2-stint-profile.csv) ·
[All eleven sections](barcelona-paired/fp2-stint-sections.csv) ·
[Race splits](barcelona-paired/barcelona-race-sections.csv)

