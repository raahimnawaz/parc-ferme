# S6 whole-stint forecasts at Barcelona and Spielberg

Hamilton's fourth stint is the first S6 forecast test. He had already run a set of Hards. At his lap 41 stop,
both models had 670 green laps from the field to train on. The forecast covers race laps 42–61. Lap 42 was the
out-lap. The score uses the 19 remaining laps, all on the same set.

The fitted slowdown was **1.44 s per 20 race laps**. The full S6 solver came within **0.02 s** of that change.
Anchoring its tyre curve to the race-pace forecast gave the lowest lap-time error on this stint.

| Forecast at the stop | Pace change across 20 race laps | Median absolute lap-time error |
|---|---:|---:|
| Combined pace and S6 | +1.42 s | 0.17 s |
| S6, full lap solver | +1.42 s | 0.39 s |
| S6, local lap-time sensitivities | +1.73 s | 0.54 s |
| Race pace, same on-track gaps | +1.65 s | 0.25 s |
| Race pace, usual standings gaps | +1.74 s | 0.29 s |

Each 20-lap prediction is fixed at the stop. Its pace change is the slope through all 20 forecast lap times
multiplied by 19 lap intervals. The separate observed-span score fits both trends on the same eligible laps
and multiplies each slope by the distance between the first and last observed laps. It requires three observations.
The 20-lap comparison requires at least ten observations, one of the first two laps and the last lap.
Lap-time error includes any error in the predicted starting pace.

For example, Albon's third Barcelona stint had three eligible laps spanning two intervals. His observed
change was +0.036 s over that span. The combined forecast predicted +0.156 s and pace alone predicted
+0.199 s. The solver also issued a +1.605 s forecast for 20 laps, for which this stint supplies no score.

Run the experiment against the ingested session with the following command.

```sh
.venv/bin/parc-ferme tyres 11307 --driver HAM --stint 4
```

The command writes the 20 forecasts and eligible observations to `reports/11307/s6_HAM_stint_4.csv`.
The companion JSON includes training counts, lap-time errors, fitted wear, traffic contrasts and the
calibration and audit results for each compound and traffic band. The experimental command writes local reports.

## Forecast at the stop

The forecast matches the reported first lap on the new set to a unique pit visit on the preceding lap.
A missing or ambiguous match makes the forecast unavailable. For training and scoring, an unmatched pit visit
or reported tyre transition ends the last confirmed set. Tyre history resumes at the next confirmed change.
The pit timestamp is the cutoff for every driver. Completed lap times, prior pit stops, weather, fuel telemetry,
corner speeds, track reconstruction and gap readings all use that cutoff. Compound and age at fitting are known.
Both forecasts average future traffic over Hamilton's pre-stop history. The observed gaps and lap times in the
CSV enter only the score.

The grip fit estimates wear by compound and a track-evolution slope on either side of lap 15. Each car/compound
combination gets a partially pooled wear rate. Each stint gets its own offset and wear-rate adjustment, with
variances estimated by restricted maximum likelihood. A new set starts with its car/compound estimate.
The pace forecast converts changes in effective grip and fuel into seconds using the fitted lap simulator's
local sensitivities. A second rollout runs the full lap solver on all 20 laps, anchored to the first forecast.
That rollout assumes 70 kg of fuel at race start and uses the pre-stop fuel-burn estimate. Its purpose is to
check how the nonlinear solver changes the predicted pace loss.

The race-pace comparison uses the existing sector model, refitted to exactly the same laps. Both models get the
same on-track gaps. The combined forecast starts at the sector model's prediction for the first lap on the set
and adds the full S6 solver's change from that lap. Both inputs are available at service time. For reference
the CSV also carries the sector model using its usual standings-gap input.

## Traffic and the held-out stint

The standings feed records zero for the leader. On this stint, the existing minimum-interval calculation put
Hamilton in the under-one-second band on all 19 scored laps. Timing each car's passage through the same lifted
corners gives 3 laps with a gap under 1 s, 1 lap with a minimum gap of 1–2 s and 15 with at least 2 s.
This measures exposure at the sampled corners. Position dropouts can hide a nearby car.

S6 estimates the effect of following at each corner from speed after accounting for the corner's downforce share.
The timing model fits the remaining traffic cost after subtracting the simulated aero contribution. The combined
pre-stop estimates were +0.07 s in the closest band and −0.09 s in the next. The corresponding race-pace
estimates were +0.47 s and +0.19 s. The held-out lap times gave +0.25 s and +0.45 s after fitting a linear
age trend, with only one observation in the second band. That is insufficient evidence for a Barcelona
downforce-loss percentage.

## Paired synthetic bench

Each layout has 100 calibration races and 100 disjoint audit races. One uses the observed Barcelona stops. The
other moves the first stops by up to eight laps. Pairing preserves the tyre, track, driver and observation draws.
The generator varies wear within and between cars, track evolution, fuel burn, traffic and corner commitment.
It models missed apexes and rounded speeds at the corner-minimum level. Track registration and the timing of the
location feed are outside this bench.

With the observed stops, the two-slope track model's mean absolute wear errors were 0.020 percentage points/lap
on Hard and 0.028 on Medium. A single linear track trend gave 0.019 and 0.057 respectively. Staggering the stops
gave 0.019 and 0.030 for the two-slope model. The pre-stop Hard estimate from the real race was 0.271% grip
loss per lap. These recovery errors are conditional on the generator's track and tyre behaviours.

Each S6 forecast has a separate 95% interval for the 20-lap pace change, using the finite-sample 95th
percentile of absolute calibration errors. The linearised interval covered 98/100 independent audit stints in
both stop layouts. The full solver covered 98/100 with observed stops and 99/100 with staggered stops.
At Barcelona the full solver's interval was −0.39 to +3.24 s and the linearised forecast's
interval was −0.08 to +3.54 s. Both allow a flat pace trend as well as the observed slowdown. A single real
stint can test the point forecast, while assessing real-race coverage requires additional held-out stints.

## Walk-forward test on the rest of Barcelona

The test attempted all 45 post-stop stints from the 20 other drivers who stopped. S6 produced a matched
forecast for **28 stints from 18 drivers, covering 375 eligible laps**. At 16 first stops the models
lacked independent wear variation or sufficient driver, compound or corner-speed data. Bearman's third
set was also unavailable because its reported start disagreed with the pit log. The exclusion list is part of the report.

At each pit timestamp the test rebuilds the circuit, car, fuel and tyre fits from completed laps and
telemetry available by then. The selected compound and its initial age are supplied at the stop.
S6 and the sector pace model see identical training laps and on-track traffic inputs. Each forecast runs
20 race laps. Scoring ends at the next stop or the driver's last eligible lap, whichever comes first.
The standings-gap version of the existing pace model is also scored on the same rows.

| Forecast | Median absolute lap error, 375 laps | Median absolute 20-lap pace-change error, 13 stints |
|---|---:|---:|
| Combined pace and S6 | 0.537 s | 0.692 s |
| S6 full solver | 0.746 s | 0.692 s |
| Race pace, same physical gaps | 0.530 s | 2.199 s |
| Race pace, usual standings gaps | 0.535 s | 1.665 s |
| S6 with rank-conditioned traffic | 0.728 s | 0.692 s |
| Race pace with rank-conditioned traffic | 0.550 s | 2.199 s |

The combined model's lower median 20-lap error comes from large improvements on a few stints. On a
paired comparison it predicted the change more closely on 5 of 13 stints, and the median difference
favoured pace alone by 0.084 s. Across the 19 stints with at least ten scored laps, measuring change
only over the observed span gave median errors of 0.46 s for the combined forecast and 1.20 s for pace.
The combined model improved individual lap timing on 12 of 28 stints.
These are real-race point forecasts. The synthetic intervals calibrated for Hamilton's stop apply to his test.

### Race position and physical traffic

The original S6 forecast uses a driver's pre-stop average traffic exposure. The comparison variant selects
their past laps in the position group recorded at the stop (P1, P2–5, P6–10 or P11+). It uses the field
in that group if the driver has no such laps. Every scored stop here had driver-specific history.
The position used is the last published classification at service time. The estimate holds expected
exposure fixed during the forecast. Pit-exit order, future catches and overtakes are unknown at that point.

Across all 1,052 green laps, using all cars' passages at 13 lifted corners, the leader spent 38 of 52
whole-lap leads clear by at least two seconds at every measured corner (73%). On ten of those laps
another car crossed at least one corner less than a second ahead. Cars starting behind the leader
were clear on 404 of 1,000 laps (40%). These observed gaps are a retrospective check. Future gaps
and classification changes never enter a stop-time forecast.

Hamilton's last stop was the only stop with P1 still recorded at service time. He had just two qualifying
pre-stop green laps starting P1. Using those laps increased his estimated clear-lap share from 31% to
50%. He actually ran clear on 15 of the 19 scored laps (79%). His S6 median lap error went from
0.39 s to 0.44 s with the rank adjustment. His result is separate from the other-driver comparison.

In clean air the car has its normal aerodynamic drag. Following a car affects the fitted corner
downforce and the empirical traffic time cost. The S6 stint solver uses nominal straight-line drag
and has no explicit slipstream benefit, car-following speed limit or lead-management decision.

Run the following command to reproduce the field comparison and the retrospective traffic counts.

```sh
.venv/bin/parc-ferme tyre-backtest 11307 --exclude-driver HAM
```

The local report directory contains `s6_field_without_HAM_summary.csv`, `s6_field_without_HAM_stops.csv`,
`s6_field_without_HAM_laps.csv` and `traffic_by_position.csv`.

## Second-circuit test at Spielberg

Spielberg was the next race on the 2026 calendar after Barcelona. All 41 tyre-set transitions matched the
pit log, all 149 weather observations were dry, and the session passed the required data checks.
The model used the Barcelona settings, including the lap-15 track-evolution breakpoint and the 70 kg starting
fuel assumption. It refitted the car and wear parameters at each Austrian stop using that race's history.
The test included every driver.

The combined forecast scored **491 held-out laps across 29 stints and 18 drivers**. Of the 12 unavailable
stops, eight had too little variation between slow and fast corners to estimate the effect of following a car.
Three lacked prior observations for the driver or compound, and one could not separate tyre wear from track evolution.

| Forecast at the stop | Median absolute lap-time error, 491 laps | Median absolute 20-lap slowdown error, 23 stints |
|---|---:|---:|
| Race pace, same physical gaps | 0.963 s | 1.865 s |
| Combined pace and S6 | 1.007 s | 1.062 s |
| S6 full solver | 0.754 s | 1.062 s |
| Race pace, usual standings gaps | 0.816 s | 1.653 s |

The combined model improved lap-time accuracy on 14 of 29 stints. It predicted the 20-lap change more
closely on **17 of 23** qualifying stints from 16 drivers, with a median paired improvement of **0.648 s**.
Across the observed span of all 29 stints, the median slowdown errors were 1.073 s combined and 1.767 s for
pace alone. The two S6 forecasts share the same tyre curve, so anchoring to pace changes absolute timing only.

Bortoleto's first stop exposed an unstable pace forecast. The pre-stop fit had 47 coefficient columns
and rank 46. All 15 of his training laps were on Softs, and he switched to Mediums. Pace alone predicted
a 34.2 s starting lap and a 744.6 s lap at the end of the horizon. The combined forecast inherited the same starting time. The table
includes the failed predictions. Removing that stint as a sensitivity check gives 0.936 s combined versus
0.883 s pace-alone median lap error across 475 laps. The combined forecast still wins on slowdown for
16 of 22 full horizons, with median errors of 1.046 s combined and 1.813 s pace alone.

The simulator used the 2026 race telemetry to reconstruct the driven line. Across all ten corner markers
the largest distance to that line was 3.1 m. The width survey matched 49% of the circuit, so the simulator used the
survey's median widths elsewhere. It represented the four straight-mode zones with the same corner-based
approximation used at Barcelona. [Formula 1 circuit guide](https://www.formula1.com/en/latest/article/circuit-guide-everything-you-need-to-know-about-the-red-bull-ring.76j6twpa7Be26Prj6fO90F)

To reproduce the comparison and its lap-level, stop-level and summary CSVs in `reports/11315/`, run

```sh
.venv/bin/parc-ferme ingest 11315
.venv/bin/parc-ferme check 11315
.venv/bin/parc-ferme tyre-backtest 11315
```

## Where lap time changed on Hamilton’s last Barcelona set

`parc-ferme tyre-phases 11307 --driver HAM --stint 4` produced 294 corner passages on 21 confirmed
green laps. Each corner has fixed timing gates up to 100 m before and after its marker, shortened at the
midpoint to a neighbouring corner. Positions come from the field’s reconstructed reference line. The
command interpolates gate crossings and rejects telemetry gaps over 0.8 s, backward progress and
ambiguous crossings. 260 passages supplied gate-to-gate times. For 162, the driver lifted and the
speed trace had a distinct interior minimum. Its sample time splits entry from exit. Tied adjacent
minimum samples use their midpoint. Window times remain available for sequences with no separate minimum.

The change CSV compares medians on the first seven and last seven eligible green laps, with at least
three readings per group for each metric. The lap-level CSV includes tyre age, measured traffic gap
at the corner, and a status for every passage. At Turn 10, six early and five late passages supplied
a split. Median corner time increased by 0.180 s, entry-to-minimum time increased by 0.222 s, minimum
speed fell 3 km/h, and minimum-to-exit time decreased by 0.013 s. Each column has its own median.
At Turn 8 the gate-to-gate median increased by 0.060 s, with no supported interior minimum in either group.

All eleven of Hamilton’s measured early and late Turn 10 passages had a recorded gap of at least
two seconds at that corner. Leclerc’s last Hard set provides a second comparison. His Turn 10 median
increased by 0.118 s across five early and six late timed passages. Four early and six late passages
supported the split, with median entry time down 0.107 s and exit time up 0.216 s. The feed samples
speed about four times a second, so the location of the sampled minimum can shift the split by a sample.

These are retrospective measurements of how the drivers used their sets, with fuel, traffic and track
conditions changing over the stint. The whole-stint forecast uses only information available at the stop.

[Barcelona field study across drivers and stints](s6-s7-barcelona/README.md)
