# S6 whole-stint forecasts at Barcelona and Spielberg

Hamilton's fourth stint is the first S6 forecast test. He had already run a set of Hards. At his lap 41 stop,
both models had 664 green laps from the field to train on. The forecast covers race laps 42–61. Lap 42 was the
out-lap. The score uses the 19 remaining laps, all on the same set.

The fitted slowdown was **1.44 s per 20 race laps**. The full S6 solver came within **0.01 s** of that change.
On lap times the full solver, the combined forecast and race pace on the same gaps were within 0.01 s of each other.

| Forecast at the stop | Pace change across 20 race laps | Median absolute lap-time error |
|---|---:|---:|
| Combined pace and S6 | +1.44 s | 0.19 s |
| S6, full lap solver | +1.44 s | 0.18 s |
| S6, local lap-time sensitivities | +1.73 s | 0.23 s |
| Race pace, same on-track gaps | +1.61 s | 0.18 s |
| Race pace, usual standings gaps | +1.66 s | 0.20 s |

Each 20-lap prediction is fixed at the stop. Its pace change is the slope through all 20 forecast lap times
multiplied by 19 lap intervals. The separate observed-span score fits both trends on the same eligible laps
and multiplies each slope by the distance between the first and last observed laps. It requires three observations.
The 20-lap comparison requires at least ten observations, one of the first two laps and the last lap.
Lap-time error includes any error in the predicted starting pace.

For example, Albon's third Barcelona stint had three eligible laps spanning two intervals. His observed
change was +0.036 s over that span. The combined forecast predicted +0.141 s and pace alone predicted
+0.199 s. The solver also issued a +1.454 s forecast for 20 laps, for which this stint supplies no score.

Run the experiment against the ingested session with the following command.

```sh
.venv/bin/parc-ferme tyres 11307 --driver HAM --stint 4
```

The command writes the 20 forecasts and eligible observations to `reports/11307/s6_HAM_stint_4.csv`.
The companion JSON includes training counts, lap-time errors, fitted wear, traffic contrasts and the
calibration and audit results for each compound and traffic band. The experimental command writes local reports.

## Barcelona pit-exit forecast in Tyres & brakes

The dashboard issues a separate green-pace forecast through scheduled lap 66 at each confirmed exit.
Select a replacement tyre set to see its forecast, provisional lap-time band, recorded flying laps and
expected versus observed corner traffic. The chart ends at the recorded set boundary. The prediction
receives no future stop, neutralisation, lap time or traffic reading.

The position at exit defines a gate on the circuit outline. The most recent supported passage of
another active car through the same point supplies the rejoin gap, including lapped traffic.
Recent pace for that car, when available in training, estimates the closing rate. Persistence comes
from consecutive earlier training laps. The weight given to rejoin traffic comes from turn-one gaps
and whole-lap exposure on earlier training laps, updated as earlier training exits accumulate.
Whole-lap exposure is the mean of `max(0, 1 − gap / 2 s)` over at least seven timed turns.

Both traffic options share a robust, regularised lap-time fit. It pools compound wear slopes and team
and driver pace, with a nominal race-progress fuel benefit of 0.03 s/lap as a prior. This lets it issue
early forecasts before the separate whole-stint S6 solver can identify tyre wear. The baseline carries
forward the driver's earlier mean traffic exposure. Driver and final-set assignments match the Barcelona
lap benchmark. No held-out driver or final-set lap time enters a pace fit. The band uses the 90th
percentile of earlier leave-one-driver-out timing errors at each exit.

| Held-out sample | Scored laps | Usual traffic MAE | Rejoin MAE | Usual / rejoin slowdown MAE |
|---|---:|---:|---:|---:|
| Drivers after a stop | 196 | 1.258 s | 1.266 s | 0.605 / 0.577 s on 11 sets |
| Final stints | 204 | 0.781 s | 0.786 s | 0.376 / 0.397 s on 9 sets |
| First replacement set before lap 17 | 72 | 1.616 s | 1.621 s | 0.917 / 0.915 s on 4 sets |

Across the field all 17 early stops received a forecast. Bottas completed only the out-lap on that set,
leaving 16 early stops with a green lap to score. The early held-out row is a subset of the main
comparison. The remaining 83 of the 279 driver-holdout laps were on starting tyres. The provisional
band covered 59/72 early held-out laps, 177/196 post-stop driver laps and 197/204 final-stint laps.
The rejoin estimate improved the drivers' early-to-late trend, while usual traffic remained slightly
closer on absolute lap times in each group.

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
pre-stop estimates were +0.17 s in the closest band and −0.04 s in the next. The corresponding race-pace
estimates were +0.45 s and +0.18 s. The held-out lap times gave +0.25 s and +0.45 s after fitting a linear
age trend, with only one observation in the second band. That is insufficient evidence for a Barcelona
downforce-loss percentage.

## Paired synthetic bench

Each layout has 100 calibration races and 100 disjoint audit races. One uses the observed Barcelona stops. The
other moves the first stops by up to eight laps. Pairing preserves the tyre, track, driver and observation draws.
The generator varies wear within and between cars, track evolution, fuel burn, traffic and corner commitment.
It models missed apexes and rounded speeds at the corner-minimum level. Track registration and the timing of the
location feed are outside this bench.

With the observed stops, the two-slope track model's mean absolute wear errors were 0.020 percentage points/lap
on Hard and 0.027 on Medium. A single linear track trend gave 0.019 and 0.055 respectively. Staggering the stops
gave 0.019 and 0.027 for the two-slope model. The pre-stop Hard estimate from the real race was 0.300% grip
loss per lap. These recovery errors are conditional on the generator's track and tyre behaviours.

Each S6 forecast has a separate 95% interval for the 20-lap pace change, using the finite-sample 95th
percentile of absolute calibration errors. The linearised interval covered 98/100 independent audit stints with
the observed stops and 96/100 with staggered stops. The full solver's interval covered the same counts.
At Barcelona the full solver's interval was −0.26 to +3.14 s and the linearised forecast's
interval was +0.06 to +3.40 s. The full solver's interval allows a flat pace trend as well as the observed
slowdown. A synthetic race the forecast cannot fit counts as an unbounded error, so it widens the interval
instead of dropping out. [Interval coverage on real stints](#interval-coverage-on-real-stints) scores these
intervals on every real stint observed across all 20 laps.

## Walk-forward test on the rest of Barcelona

The test attempted all 45 post-stop stints from the 20 other drivers who stopped. S6 produced a matched
forecast for **28 stints from 18 drivers, covering 359 eligible laps**. At 16 first stops the models
lacked independent wear variation or sufficient driver, compound or corner-speed data. Bearman's third
set was also unavailable because its reported start disagreed with the pit log. The exclusion list is part of the report.

At each pit timestamp the test rebuilds the circuit, car, fuel and tyre fits from completed laps and
telemetry available by then. The selected compound and its initial age are supplied at the stop.
S6 and the sector pace model see identical training laps and on-track traffic inputs. Each forecast runs
20 race laps. Scoring ends at the next stop or the driver's last eligible lap, whichever comes first.
The standings-gap version of the existing pace model is also scored on the same rows.

| Forecast | Median absolute lap error, 359 laps | Median absolute 20-lap pace-change error, 13 stints |
|---|---:|---:|
| Combined pace and S6 | 0.485 s | 0.361 s |
| S6 full solver | 0.550 s | 0.361 s |
| Race pace, same physical gaps | 0.491 s | 0.421 s |
| Race pace, usual standings gaps | 0.486 s | 0.430 s |
| S6 with rank-conditioned traffic | 0.541 s | 0.361 s |
| Race pace with rank-conditioned traffic | 0.530 s | 0.421 s |

The combined model's lower median 20-lap error is not a paired win. It predicted the change more closely
on 6 of 13 stints, and the median paired difference favoured pace alone by 0.017 s. Across the 19 stints
with at least ten scored laps, measuring change only over the observed span gave median errors of 0.34 s
for the combined forecast and 0.45 s for pace. The combined model improved individual lap timing on 14 of
28 stints. [Interval coverage on real stints](#interval-coverage-on-real-stints) scores each forecast's 95% interval.

### Race position and physical traffic

The original S6 forecast uses a driver's pre-stop average traffic exposure. The comparison variant selects
their past laps in the position group recorded at the stop (P1, P2–5, P6–10 or P11+). It uses the field
in that group if the driver has no such laps. Every scored stop here had driver-specific history.
The position used is the last published classification at service time. The estimate holds expected
exposure fixed during the forecast. Pit-exit order, future catches and overtakes are unknown at that point.

Across all 1,035 green laps, using all cars' passages at 13 lifted corners, the leader spent 38 of 52
whole-lap leads clear by at least two seconds at every measured corner (73%). On 11 of those laps
another car crossed at least one corner less than a second ahead. Cars starting behind the leader
were clear on 396 of 983 laps (40%). These observed gaps are a retrospective check. Future gaps
and classification changes never enter a stop-time forecast.

Hamilton's last stop was the only stop with P1 still recorded at service time. He had just two qualifying
pre-stop green laps starting P1. Using those laps increased his estimated clear-lap share from 31% to
50%. He actually ran clear on 15 of the 19 scored laps (79%). His S6 median lap error went from
0.18 s to 0.19 s with the rank adjustment. His result is separate from the other-driver comparison.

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

The combined forecast scored **546 held-out laps across 33 stints and 18 drivers**. Of the 8 unavailable
stops, three lacked prior observations for the driver or compound and three had too little variation between
slow and fast corners to estimate the effect of following a car. One could not separate tyre wear from track
evolution, and one had too few complete corner records for the driver.

| Forecast at the stop | Median absolute lap-time error, 546 laps | Median absolute 20-lap slowdown error, 24 stints |
|---|---:|---:|
| Race pace, same physical gaps | 0.789 s | 0.915 s |
| Combined pace and S6 | 0.834 s | 0.908 s |
| S6 full solver | 0.749 s | 0.908 s |
| Race pace, usual standings gaps | 0.725 s | 0.901 s |

The race-pace model on standings gaps had the lowest median error on both measures. The combined model
improved lap-time accuracy on 20 of 33 stints. It predicted the 20-lap change more closely on 12 of 24
qualifying stints from 15 drivers, an even split. Across the observed span of all 33 stints, the median
slowdown errors were 0.955 s combined and 0.998 s for pace alone. The two S6 forecasts share the same tyre
curve, so anchoring to pace changes absolute timing only.

Bortoleto's first stop exposed an unstable pace forecast. The pre-stop fit had 47 coefficient columns
and rank 46. All 15 of his training laps were on Softs, and he switched to Mediums. Pace alone predicted
a 34.2 s starting lap and a 744.6 s lap at the end of the horizon. The combined forecast inherited the same starting time. The table
includes the failed predictions. Removing that stint as a sensitivity check gives 0.752 s combined versus
0.744 s pace-alone median lap error across 530 laps. The combined forecast then predicts the slowdown more
closely on 11 of 23 full horizons, with median errors of 0.820 s combined and 0.777 s pace alone.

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

## Interval coverage on real stints

With `--bench-races`, every walk-forward stop also gets the 95% interval that `parc-ferme tyres` would issue
there. The full solver on the two-slope track model is calibrated on that many synthetic races built from the
stop's training laps, and audited on as many more. The interval is fixed at the stop. Only stints eligible for
the 20-lap comparison can test it, and the observed slowdown is the slope through their laps multiplied by 19.

| Barcelona | Stints observed across 20 laps | Interval held the slowdown | Median half-width |
|---|---:|---:|---:|
| Hamilton's last stint | 1 | 1 | 1.70 s |
| Other drivers | 13 | 11 | 1.63 s |

With 100 races per split, the intervals held **12 of 14** observed Barcelona slowdowns. That is consistent
with 95% coverage, which leaves a 15% chance of 12 or fewer. But 14 stints cannot tell 95% from 80% coverage,
which leaves a 45% chance of 12 or more. The synthetic audits at the same stops held a median 96 of 100 stints.
The two misses, Sainz's and Lawson's third sets, slowed 2.1 s and 1.8 s less than forecast. Their laps
scattered 0.76 s and 1.12 s around their own trends, among the four largest of the 14, and each observed
slowdown lay within half a standard error of the interval's edge. At Hamilton's stop the bench does not
understate that scatter: 40 synthetic stints scatter a median 0.32 s around their trends, the real one 0.22 s.

The Barcelona sample has one first stop. All 16 first stops on sets started at laps 12–16 are unavailable,
12 of them because the pre-stop laps cannot separate tyre wear from track evolution, which the fit models with
a breakpoint at lap 15. Of the four sets started at laps 17–23, only Leclerc's was observed across 20 laps,
and its interval is ±6.27 s wide. Coverage at Barcelona's first stops is untested.

At Spielberg, 16 of the 20 first stops came on laps 18–25 and got a forecast. There the intervals held 6 of
the 12 first-stop slowdowns observed across 20 laps, against 11 of 12 at later stops, 17 of 24 in all. Nine
of those twelve first-stop forecasts predicted a gain, and all twelve cars slowed, by 0.02–1.09 s. At Norris's
and Colapinto's first stops the Hard wear rate fitted before the stop was negative, worth a gain of 1.1 s and
1.4 s over 20 laps, and the track slope after lap 15 rested on six and five laps. The synthetic audits at the
twelve stops held a median 96 of 100 stints, so the bench's tyre and track behaviour does not produce this
failure. Across both circuits the intervals held 29 of 38 slowdowns (76%). Widening each interval by the
noise in its stint's observed slowdown, 1.96 standard errors in quadrature, still leaves 33 of 38 (87%), with
all five remaining misses at Spielberg.

To reproduce the coverage, run the following commands. Each took about 25 minutes with four workers while
both ran at once.

```sh
.venv/bin/parc-ferme tyre-backtest 11307 --exclude-driver HAM --bench-races 100 --workers 4
.venv/bin/parc-ferme tyre-backtest 11315 --bench-races 100 --workers 4
```

The stop-level CSVs then add each interval, its synthetic audit coverage and whether it held.

## Early stops and the corner-phase comparison

The comparison issues the same 20-lap horizon at every confirmed stop. It scores four forecasts from the
same stop-time telemetry: the regularised lap-time pace model, the original S6 fit and rollout, a pooled
grip fit, and that same pooled fit with measured corner phases. The pooled fits share the first-lap estimate
from the pace model. Both shrink compound wear toward the field slope and the two track slopes toward zero.
On a compound the field has yet to run, the forecast uses the common wear slope. Early pace can be forecast
under these assumptions while the separate contributions of tyre wear and track change remain uncertain.

The phase run measures fixed gates around lifted corners on completed laps. Entry and exit times contribute
in proportion to their typical durations to reduce sensitivity to the speed-minimum sample. Relative times
are converted to a grip proxy within each driver and corner, with the same fuel and dirty-air correction as
the speed observations. The proxy receives 25% weight on laps with timed splits at at least half the lifted
corners (minimum two). Elsewhere the pooled fit uses the corner speeds alone.

When the corner observations cannot resolve a local dirty-air correction, both pooled fits use a zero
local correction and retain the traffic term in the pace model. The synthetic tests still vary dirty-air
effects at those stops. The stop CSV flags when this fallback was used.

Every model sees the same synthetic races. The phase clock adds independent gate noise, an uncertain split
and missing passages, with the same underlying grip and traffic as the speed clock. The 95% interval for
pace change uses a separate calibration and audit split at each stop. A failed calibration fit contributes
infinite error. The reports count failures and unbounded intervals separately from finite intervals that
cover the observed trend. Shorter stints can score lap times and the trend over their own observed span.

| First replacement sets before lap 17 | Barcelona | Spielberg |
|---|---:|---:|
| Pooled forecasts issued | 17/17 | 4/4 |
| Median lap-time error, pace alone | 1.419 s | 0.730 s |
| Median lap-time error, pooled grip | 0.943 s | 0.389 s |
| Median lap-time error, pooled grip with phases | 0.940 s | 0.376 s |
| Real 20-lap slowdowns held, either pooled interval | 8/8 | 2/2 |

The original S6 fit issued zero of these 21 early forecasts. The phase variant improved the 20-lap slowdown
estimate on 13 of 22 paired Barcelona stints and 26 of 29 Spielberg stints. The median absolute slowdown
error moved from 0.655 to 0.649 s at Barcelona and from 0.708 to 0.699 s at Spielberg. Median finite interval
width increased from 3.85 to 3.94 s and from 2.88 to 3.00 s, respectively. Pace alone had a 0.340 s median
slowdown error across the same 29 Spielberg stints. The 10 early stints with full-horizon timing provide
limited evidence about 95% coverage. Both pooled models remain experimental.

```sh
.venv/bin/parc-ferme tyre-phase-backtest 11307 --bench-races 100 --workers 4
.venv/bin/parc-ferme tyre-phase-backtest 11315 --bench-races 100 --workers 4
.venv/bin/parc-ferme debrief 11307
```

Each run writes lap, stop and summary CSVs with the `s6_phase_backtest` prefix. Rebuild the Barcelona debrief
to include both summaries in Tyres & brakes.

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
