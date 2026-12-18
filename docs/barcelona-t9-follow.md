# Barcelona FP2 | Predicting traffic and late braking at Turn 9

**The lap-start traffic forecast helped most in traffic.** It cut mean absolute error (MAE)
at section 77 by 0.771 km/h (12.2%) and lap-time MAE by 16.9 ms (1.4%) for laps with a car
less than two seconds ahead at section 20. The late pedal model added little. Leave the default
forecast unchanged until the result has been checked on another stint or session.

These are paired full-lap simulations of 55 Barcelona FP2 laps from 12 June 2026, covering
17 drivers and nine teams on 29 medium and 26 soft laps. The [previous pedal model](barcelona-t9-approach.md)
is the control. As in the [traffic audit](barcelona-t9-actuation.md), we group laps by the **measured**
gap at the end of section 20, before the first braking window. Traffic and clear air refer
to the T9 approach. A clear approach can still include a car behind or traffic elsewhere.

## Original comparison

The forecast is made at the timing line. We ran 165 new full laps across the three variants.
The table gives absolute errors, so lower is better. Lap times are in seconds. The timing
score uses the entire simulated lap against its measured clock.

| Trial | Traffic 77 (km/h) | Traffic lap (s) | Clear 77 (km/h) | Clear lap (s) | All 77 (km/h) | All lap (s) |
|---|---:|---:|---:|---:|---:|---:|
| Previous pedals | 6.338 | 1.22780 | 4.361 | 0.71298 | 5.080 | 0.90019 |
| Late pedals | 6.134 | 1.22946 | 4.470 | 0.71388 | 5.075 | 0.90136 |
| Traffic | **5.567** | **1.21089** | **4.321** | 0.71344 | **4.774** | **0.89433** |
| Both | 5.668 | 1.21394 | 4.493 | 0.71466 | 4.920 | 0.89622 |

The changes below are candidate MAE minus control MAE, computed before rounding. We resampled
whole drivers with replacement 10,000 times, keeping their laps paired. The 95% ranges describe
variation across drivers in this cohort. They do not account for trying multiple models on these laps.

| Group | Trial | Change at 77 and 95% range (km/h) | Change over lap and 95% range (ms) |
|---|---|---:|---:|
| Traffic, 20 laps | Late pedals | −0.204 [−0.707, +0.238] | +1.7 [−4.4, +9.9] |
| | Traffic | −0.771 [−1.555, −0.073] | −16.9 [−27.7, −6.7] |
| | Both | −0.671 [−1.885, +0.492] | −13.9 [−28.1, −0.4] |
| Clear, 35 laps | Late pedals | +0.109 [−0.315, +0.542] | +0.9 [−1.3, +3.2] |
| | Traffic | −0.040 [−0.506, +0.401] | +0.5 [−6.8, +7.1] |
| | Both | +0.132 [−0.572, +0.785] | +1.7 [−5.6, +8.2] |

![Paired speed and time errors by traffic group](barcelona-paired/fp2-follow-changes.png)

The traffic-only intervention improved 15 of 20 speed forecasts and 17 of 20 lap-time
forecasts in traffic. It reduced average signed speed error at 40 from +2.30 to +0.25 km/h,
but a +3.59 km/h overestimate remained at 77. The combined model reduced the average signed
error there to +2.91 km/h. It also pushed some predictions too low, increasing absolute error
relative to traffic alone. The paired difference between these two versions is uncertain.

### When did the traffic correction work?

A traffic call means a forecast probability of at least 50%. The solver uses all the
scenarios, including those below this threshold. This breakdown uses the traffic-only trial.

| Observed and forecast state | Laps | MAE at 77 before → after (km/h) | Lap MAE before → after (s) |
|---|---:|---:|---:|
| Correctly flagged traffic | 12 | 7.19 → 5.92 | 1.323 → 1.297 |
| Missed traffic | 8 | 5.06 → 5.04 | 1.085 → 1.082 |
| False alarms | 7 | 4.47 → 4.77 | 0.658 → 0.661 |
| Correctly flagged clear air | 28 | 4.33 → 4.21 | 0.727 → 0.726 |

### Why the extended pedal prediction struggled

We forecast a probability of braking and a throttle fraction in each of sections 41–77.
The estimated brake time uses the observed residence time of each bin as a scoring weight
for both forecast probability and the observed flag. These estimates use bin centres and
whole bins. The previous audit integrated held samples up to the centre of 77, so the
last few hundredths of a second can differ. The feed provides a binary brake flag.

| Group | Expected brake time | Observed brake time | Forecast throttle | Observed throttle |
|---|---:|---:|---:|---:|
| Traffic | 0.155 s | 0.346 s | 28.7% | 24.9% |
| Clear | 0.127 s | 0.173 s | 28.5% | 25.3% |

The average over possible driver actions smooths out unusually long braking. Five traffic
laps and three clear laps had over half a second of braking. No expected duration reached
that threshold. Gasly lap 22 illustrates the effect. The forecast identified Pérez ahead,
but expected only 0.14 s of braking after 40 against 1.32 s observed. The original error at
77 was +17.86 km/h, falling to +16.74 with traffic and +16.76 with both. Hadjar lap 26
improved from +13.09 to +8.73 with traffic and +8.36 with both.

## Follow-up after inspecting missed traffic

In five of the eight misses, two consecutive pre-start position fixes implied more than
110 m/s and the original filter discarded the eventual leader. Another car was outside the
14 m position corridor. Two were present in the forecast but their probabilities of being
close were below 50%.

We ran 110 more full laps for the two traffic variants using an alternative position filter.
When the last speed estimate is implausible, it uses the median slope between pairs of the
last four or five supported positions, then rejects the estimate if any position differs by
more than 15 m from the fitted motion. It still uses only fixes before lap start. This change
was motivated by errors on these same 55 laps, so treat the rerun as exploratory.

| Forecast check at section 20 | Original | With fallback |
|---|---:|---:|
| Detected encounters out of 20 | 12 | 14 |
| False alarms out of 35 | 7 | 8 |
| Correct identity out of 55 | 33 | 40 |
| Correct identity out of 20 in traffic | 13 | 17 |
| Probability error, Brier score | 0.203 | 0.156 |
| Gap MAE on all 20 traffic laps | 3.46 s | 1.59 s |
| Closing speed MAE on all 20 traffic laps | 6.24 m/s | 3.20 m/s |
| Gap MAE in traffic with correct identity | 0.57 s | 0.59 s |
| Closing speed MAE in traffic with correct identity | 2.60 m/s | 2.71 m/s |

All correct detections also identified the right rival. The main gain came from finding
more of the right cars. The sets of correctly identified rivals differ between runs.
Closing speed is the subject's speed minus that of the forecast leader at the instant the
subject reaches 20. For scoring we interpolate both cars' speed channels at that same
observed instant, using the actual preceding car. Comparing the speeds when each driver
crosses the same location separately would remove part of the closing caused by braking.

| Trial | Traffic 77 (km/h) | Traffic lap (s) | Clear 77 (km/h) | Clear lap (s) | All 77 (km/h) | All lap (s) |
|---|---:|---:|---:|---:|---:|---:|
| Previous pedals | 6.338 | 1.22780 | 4.361 | 0.71298 | 5.080 | 0.90019 |
| Late pedals | 6.134 | 1.22946 | 4.470 | 0.71388 | 5.075 | 0.90136 |
| Traffic with fallback | 5.350 | 1.20712 | 4.405 | 0.71216 | 4.749 | 0.89215 |
| Both with fallback | 5.503 | 1.21057 | 4.570 | 0.71353 | 4.909 | 0.89427 |

With the fallback, traffic alone reduced section 77 MAE in traffic by 0.988 km/h (15.6%).
The paired 95% interval for the reduction was 0.226 to 1.704 km/h. Lap MAE fell by 20.7 ms
(9.5 to 30.1 ms). In clear air speed MAE rose 0.044 km/h and lap MAE fell 0.8 ms. Both
clear-air intervals include zero. Across all laps the speed reduction was 0.331 km/h
(interval −0.078 to +0.725), and the lap reduction was 8.0 ms (+1.8 to +14.6).
The eight false alarms increased speed error,
averaging 5.50 km/h MAE against 4.87 in the control on those eight laps.

![Changes after checking noisy position data](barcelona-paired/fp2-follow-robust-changes.png)

## How the forecasts work

1. **Control.** Use the saved pedal and energy plan through 40, with historical driver pace,
   team parameters, weather, tyre state, fuel, battery and dynamic roll. Each variant carries
   state independently through a driver's laps. The experimental actuator and T8 power
   changes are off. All variants use the same continuous full-lap solver and track guide.
2. **Late controls.** Learn brake and lift continuations from 28 earlier FP2 laps. Weight
   earlier laps by driver, compound and tyre age, then mix their profiles according to the
   early brake probability. Give this prediction and the driver's rolling historical pedal
   prior equal weight. Estimate net wheel effort from four subwindows of observed energy
   change and simulated resistance per training lap. The fit gives −0.022 kN coasting,
   −0.801 kN per unit of brake probability and +9.0 kN per unit of unbraked throttle.
   The throttle term reached its fit limit, a reason to treat it cautiously. Effort targets
   are soft and weighted by partial overlap with each solver interval.
3. **Traffic.** Advance moving rivals from the latest fixes strictly before the lap. Estimate
   travel times from the driver's historical profile and rivals' three most recent eligible
   completed profiles regularised toward field pace. Include nearby cars behind. Simulate
   1,024 arrival scenarios per lap with a shared 0.65 s timing spread plus individual
   uncertainty. For predicted passes within a second of an existing leader, half the draws
   keep that leader 0.30 s ahead. These are modelling assumptions. The reported leader is
   the most frequent, with its median predicted gap and relative speed when leading.
4. **Response.** For each scenario with a rival within two seconds, request a speed reduction
   at 40 of one third of positive closing speed, capped at 4 m/s. Average across all scenarios
   including clear ones. Convert that reduction to additional kinetic energy loss and spread
   the wheel effort over 21–40. The response is a test assumption with limited calibration
   data. Solved speed at 77, path and lap time remain free.
5. **Both.** Apply the same two changes in one solve. Traffic affects the car entering 41
   and subsequent dynamics. The late pedal probabilities themselves stay fixed to isolate
   the two changes. A useful next test is to estimate the probability of extended braking
   **conditional on the predicted encounter**, then validate on new stints.

The field forecast concerns T9. It does not simulate all rivals interacting for the full lap,
future pit exits or safety-car interruptions. Later laps can use newly completed personal
history. The test split, retrospective selection of green stints and use of a Sunday car,
tyre and guide fit on Friday data make this a backtest. The evaluation laps have been used
in previous experiments. The Sunday fit may warn about a missing path-length diagnostic
between anchors, which is separate from the speed fit. All scored laps have a valid clock
and section 77 measurement.

## Reproduce

Run the [actuator and field audit](barcelona-t9-actuation.md#reproduction) first, then use

```sh
.venv/bin/python -m parc_ferme.bench.turn9_follow --workers 6 --plot
.venv/bin/python -m parc_ferme.bench.turn9_follow --workers 6 --robust --plot
```

The second command reuses the identical control and late-only traces and checks that the
late plans match. Use `--score-only` to rescore saved runs or `--resume` for incomplete
histories with unchanged inputs. Detailed traces are under
`reports/11301/driver-lines/seed-0-12m/tyres/stint/closing/` and its `robust/` subdirectory.

[Predicted controls by bin](barcelona-paired/fp2-follow-controls.csv)

| Output | Original | Position fallback |
|---|---|---|
| MAE and signed errors | [CSV](barcelona-paired/fp2-follow-scores.csv) | [CSV](barcelona-paired/fp2-follow-robust-scores.csv) |
| Paired changes and intervals | [CSV](barcelona-paired/fp2-follow-changes.csv) | [CSV](barcelona-paired/fp2-follow-robust-changes.csv) |
| Predicted and observed traffic | [CSV](barcelona-paired/fp2-follow-encounters.csv) | [CSV](barcelona-paired/fp2-follow-robust-encounters.csv) |
| Rival scenarios | [CSV](barcelona-paired/fp2-follow-opponents.csv) | [CSV](barcelona-paired/fp2-follow-robust-opponents.csv) |
| Driver laps | [CSV](barcelona-paired/fp2-follow-laps.csv) | [CSV](barcelona-paired/fp2-follow-robust-laps.csv) |
| T9 sections 1–100 | [CSV](barcelona-paired/fp2-follow-bins.csv) | [CSV](barcelona-paired/fp2-follow-robust-bins.csv) |
| Lap sections | [CSV](barcelona-paired/fp2-follow-sections.csv) | [CSV](barcelona-paired/fp2-follow-robust-sections.csv) |
