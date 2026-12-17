# S6 whole-stint forecasts at Barcelona and Spielberg

The Barcelona numbers on this page were re-measured on 2026-12-07, after S1 started measuring distance along the
smoothed path. The page's earlier figures came from the 12-02 build (`4fe2a12`). Where a number moved enough to
change the reading, the value just before S1 (`fb162fe`) is given too. The Spielberg numbers were not re-run.

Hamilton's fourth stint is the first S6 forecast test. He had already run a set of Hards. At his lap 41 stop,
both models had 664 green laps from the field to train on. The forecast covers race laps 42–61. Lap 42 was the
out-lap. The score uses the 19 remaining laps, all on the same set.

The fitted slowdown was **1.44 s per 20 race laps**. The full S6 solver predicted **1.79 s, 0.35 s too steep**,
and race pace on the same gaps 1.62 s. On lap times race pace (0.19 s) and the full solver (0.20 s) were close,
and the combined forecast was worse (0.24 s). On the 12-02 build the solver had come within 0.01 s of the
slowdown; it had already moved to 1.84 s, with a 0.13 s lap error, before S1 measured distance along the
smoothed path.

| Forecast at the stop | Pace change across 20 race laps | Median absolute lap-time error |
|---|---:|---:|
| Combined pace and S6 | +1.79 s | 0.24 s |
| S6, full lap solver | +1.79 s | 0.20 s |
| S6, local lap-time sensitivities | +1.89 s | 0.28 s |
| Race pace, same on-track gaps | +1.62 s | 0.19 s |
| Race pace, usual standings gaps | +1.66 s | 0.20 s |

Each 20-lap prediction is fixed at the stop. Its pace change is the slope through all 20 forecast lap times
multiplied by 19 lap intervals. The separate observed-span score fits both trends on the same eligible laps
and multiplies each slope by the distance between the first and last observed laps. It requires three observations.
The 20-lap comparison requires at least ten observations, one of the first two laps and the last lap.
Lap-time error includes any error in the predicted starting pace.

For example, Albon's third Barcelona stint had three eligible laps spanning two intervals. His observed change
was +0.036 s over that span. The combined forecast predicted +0.194 s and pace alone predicted +0.200 s. The
solver also issued a +1.893 s forecast for 20 laps, for which this stint supplies no score.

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
expected versus observed corner traffic. The chart ends at the set boundary on the pit-log timeline. The prediction
receives no future stop, neutralisation, lap time or traffic reading.

The position at exit defines a gate on the circuit outline. The most recent supported passage of
another active car through the same point supplies the rejoin gap, including lapped traffic.
Recent pace for that car, when available in training, estimates the closing rate. A car that catches the
one ahead is taken to pass it, after which usual traffic resumes. Persistence comes
from consecutive earlier training laps. The weight given to rejoin traffic comes from turn-one gaps
and whole-lap exposure on earlier training laps, updated as earlier training exits accumulate.
Whole-lap exposure is the mean of `max(0, 1 − gap / 2 s)` over at least seven timed turns.

Both traffic options share a robust, regularised lap-time fit. It pools compound wear slopes and team
and driver pace, with a nominal race-progress fuel benefit of 0.03 s/lap as a prior. This lets it issue
early forecasts before the separate whole-stint S6 solver can identify tyre wear. The baseline carries
forward the driver's earlier mean traffic exposure and is the forecast the chart draws by default. Driver
and final-set assignments match the Barcelona lap benchmark, with set boundaries from the pit log. No held-out
driver or final-set lap time enters a pace fit. No synthetic bench covers this forecast yet. Its provisional
band combines the 90th percentiles of earlier leave-one-driver-out timing errors and of those errors' trends
per lap at each exit, so it widens with laps since exit.

| Held-out sample | Scored laps | Usual traffic MAE | Rejoin MAE | Usual / rejoin slowdown MAE |
|---|---:|---:|---:|---:|
| Drivers after a stop | 196 | 1.267 s | 1.267 s | 0.610 / 0.624 s on 11 sets |
| Final stints | 214 | 0.782 s | 0.784 s | 0.307 / 0.312 s on 9 sets |
| First replacement set before lap 17 | 72 | 1.616 s | 1.613 s | 0.917 / 0.921 s on 4 sets |

Across the field all 17 early stops received a forecast. Bottas completed only the out-lap on that set,
leaving 16 early stops with a green lap to score. The early held-out row is a subset of the main
comparison. The remaining 83 of the 279 driver-holdout laps were on starting tyres. The provisional
band covered 72/72 early held-out laps, 193/196 post-stop driver laps and 208/214 final-stint laps.
Traffic-exposure error was 0.224 with usual traffic and 0.212 with rejoin for drivers, 0.164 and 0.165
for final stints, and 0.215 and 0.204 for early held-out stops. The two traffic options differ by less
than 0.003 s on lap time in every group, which these samples cannot resolve.

Both forecasts run slow after early stops. On early held-out laps they averaged +1.62 s per lap slower
than recorded, from +1.28 s in the first five laps after the exit to +2.19 s after 20. The pace fit has
no term for the step onto a fresh set, and the laps before the first stops cannot identify one.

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
on Hard and 0.027 on Medium. A single linear track trend gave 0.019 and 0.057 respectively. Staggering the stops
gave 0.019 and 0.027 for the two-slope model. The pre-stop Hard estimate from the real race was 0.317% grip loss
per lap. These recovery errors are conditional on the generator's track and tyre behaviours.

Each S6 forecast has a separate 95% interval for the 20-lap pace change, using the finite-sample 95th percentile
of absolute calibration errors. The linearised interval covered 99/100 independent audit stints with the
observed stops and 96/100 with staggered stops, and the full solver's covered 99 and 97. At Barcelona the full
solver's interval was +0.09 to +3.49 s and the linearised forecast's interval was +0.23 to +3.56 s. The full
solver's interval now just excludes a flat pace trend; before S1 it ran from −0.18 to +3.85 s and allowed one. A
synthetic race the forecast cannot fit counts as an unbounded error, so it widens the interval instead of
dropping out. [Interval coverage on real stints](#interval-coverage-on-real-stints) scores these intervals on
every real stint observed across all 20 laps.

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
| Combined pace and S6 | 0.513 s | 0.440 s |
| S6 full solver | 0.558 s | 0.440 s |
| Race pace, same physical gaps | 0.494 s | 0.420 s |
| Race pace, usual standings gaps | 0.492 s | 0.429 s |
| S6 with rank-conditioned traffic | 0.558 s | 0.440 s |
| Race pace with rank-conditioned traffic | 0.526 s | 0.420 s |

Since S1 measured distance along the smoothed path, the combined model's median 20-lap error is higher than pace
alone's. It predicted the change more closely on 4 of 13 stints, and the median paired difference favoured pace
alone by 0.143 s. Before S1 it had the lower median, 0.371 s against 0.421 s, but that was not a paired win
either: it was closer on 6 of 13 stints, and the paired difference favoured pace by 0.024 s. Two stints changed
sides with S1: Russell's forecast moved from +1.27 to +1.63 s against a measured +1.29 s, and Gasly's from +1.30
to +1.16 s against +1.43 s, where it now loses by 0.006 s. The solver's 20-lap forecasts moved by 0.28 s on
average, in no common direction. Across the 19 stints with at least ten scored laps, measuring change only over
the observed span gave median errors of 0.40 s for the combined forecast and 0.45 s for pace (0.36 s and 0.45 s
before S1). The combined model improved individual lap timing on 14 of 28 stints (12 before S1). [Interval
coverage on real stints](#interval-coverage-on-real-stints) scores each forecast's 95% interval.

### Race position and physical traffic

The original S6 forecast uses a driver's pre-stop average traffic exposure. The comparison variant selects
their past laps in the position group recorded at the stop (P1, P2–5, P6–10 or P11+). It uses the field
in that group if the driver has no such laps. Every scored stop here had driver-specific history.
The position used is the last published classification at service time. The estimate holds expected
exposure fixed during the forecast. Pit-exit order, future catches and overtakes are unknown at that point.

Across all 1,035 green laps, using all cars' passages at 13 lifted corners, the leader spent 38 of 52 whole-lap
leads clear by at least two seconds at every measured corner (73%). On 10 of those laps another car crossed at
least one corner less than a second ahead. Cars starting behind the leader were clear on 396 of 983 laps (40%).
These observed gaps are a retrospective check. Future gaps and classification changes never enter a stop-time
forecast.

Hamilton's last stop was the only stop with P1 still recorded at service time. He had just two qualifying
pre-stop green laps starting P1. Using those laps increased his estimated clear-lap share from 31% to 50%. He
actually ran clear on 15 of the 19 scored laps (79%). His S6 median lap error went from 0.20 s to 0.24 s with
the rank adjustment (from 0.13 s to 0.18 s before S1). His result is separate from the other-driver comparison.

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
| Other drivers | 13 | 12 | 1.56 s |

With 100 races per split, the intervals held **13 of 14** observed Barcelona slowdowns (12 before S1). That is
consistent with 95% coverage, which leaves a 51% chance of 13 or fewer. But 14 stints cannot tell 95% from 80%
coverage, which leaves a 20% chance of 13 or more. The synthetic audits at the same stops held a median 95.5 of
100 stints (96 before S1). The one miss, Sainz's third set, slowed 2.1 s less than forecast. His laps scattered
0.76 s around their own trend, the fourth largest of the 14, and the observed slowdown lay 0.67 standard errors
below the interval's edge. Before S1 Lawson's third set also missed, by 0.03 standard errors. Its laps scatter
1.12 s, and its interval now runs from −0.36 to +2.77 s around a measured −0.16 s. At Hamilton's stop the bench
did not understate that scatter when last measured, before S1: 40 synthetic stints scattered a median 0.32 s
around their trends, the real one 0.22 s. That check was not re-run.

The Barcelona sample has one first stop. All 16 first stops on sets started at laps 12–16 are unavailable, 12 of
them because the pre-stop laps cannot separate tyre wear from track evolution, which the fit models with a
breakpoint at lap 15. Of the four sets started at laps 17–23, only Leclerc's was observed across 20 laps, and
its interval is ±6.00 s wide. S1 moved its forecast from +2.02 to +3.60 s against a measured +1.65 s, the
largest move of any stop. Coverage at Barcelona's first stops is untested.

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

Barcelona re-run on 16 December on main (d79c501), after S1 measured distance along the smoothed path; the
Spielberg column in that run is from 5 December, before S1. Both races were re-run on 17 December with the
tyre-age term that can flatten once: see the last part of this section.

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

| First replacement sets before lap 17 | Barcelona | Barcelona before S1 | Spielberg before S1 |
|---|---:|---:|---:|
| Pooled forecasts issued | 17/17 | 17/17 | 4/4 |
| Median lap-time error, pace alone | 1.422 s | 1.419 s | 0.730 s |
| Median lap-time error, pooled grip | 1.288 s | 0.943 s | 0.389 s |
| Median lap-time error, pooled grip with phases | 1.273 s | 0.940 s | 0.376 s |
| Median 20-lap slowdown error, pace alone | 1.872 s | 1.856 s | 1.756 s |
| Median 20-lap slowdown error, pooled grip | 1.583 s | 0.756 s | 0.590 s |
| Median 20-lap slowdown error, pooled grip with phases | 1.547 s | 0.746 s | 0.590 s |
| Real 20-lap slowdowns held, pooled grip | 6/8 | 8/8 | 2/2 |
| Real 20-lap slowdowns held, pooled grip with phases | 7/8 | 8/8 | 2/2 |

The original S6 fit issued zero of these 21 early forecasts. Over every stop, the phase variant improved the
20-lap slowdown estimate on 16 of 22 paired Barcelona stints (13 before S1) and 26 of 29 Spielberg stints. The
median absolute slowdown error moved from 0.734 to 0.697 s at Barcelona (0.655 to 0.649 s before S1) and from
0.708 to 0.699 s at Spielberg. Median finite interval width increased from 3.97 to 4.00 s at Barcelona (3.85
to 3.94 s before S1) and from 2.88 to 3.00 s at Spielberg. Over every Barcelona stop the pooled intervals held
18 of 22 real slowdowns and the phase intervals 19 (20 and 20 before S1). The original S6 fit's held 13 of
the 14 it could test (12 before S1). Pace alone had a 0.340 s median slowdown error across the same 29
Spielberg stints. The 10 early stints with full-horizon timing provide limited evidence about 95% coverage. Both pooled models remain experimental.

**S1 took away the pooled fit's lead at the early stops.** Every one of the 17 early Barcelona forecasts of the
20-lap slowdown rose, by 0.6–1.2 s, toward pace alone's. S1 did 94% of it. Undoing S1 alone on the same code (the
stint code as it reached main in c39a962) lowers the 17 forecasts by 0.36–1.25 s (median 0.80 s, 13.8 of the 14.7 s
summed rise). It returns Piastri's first-stop forecast from 2.98 to 1.75 s (1.76 s before S1) and Lawson's from
3.19 to 2.03 s (2.08 s), and moves Gasly's from 2.79 to 2.21 s (1.82 s). The commits between add −0.24 to +0.38 s a
stop.

The trace (16 December: Piastri's first stop with and without S1, then every stop) found that the corner speeds did
not move. Every corner's median minimum is within 2 km/h either way, and most laps' minima are identical. What
moved is the field car the pooled fit reads them through, fitted at each stop to those speeds on the line searched
there. Before S1, the track built from the laps before an early stop ran far more than 4.9% long: 5,194 m of s for
a 4,612 m path at Piastri's stop, and 12.6–17.7% long at the 17 early stops, each built from 198–264 laps (1.9–7.1%
at the later stops, built from 480–960). Its points lay 0.66–2.30 m apart but counted 2 m each, and were bunched
most through the fast corners: s ran 21–23% long through Turns 9, 11 and 13 and 2–7% through the slow ones. The
minimum-curvature solve sums squared differences between neighbouring points, which track curvature only when the
points are evenly spaced (read from the code), so it left the fast corners tight, and the line searched from it
kept them: 68, 60 and 92 m radius at Turns 3, 9 and 13, against 105, 111 and 122 m on S1's line, though the track's
own radii there agree within 7%. At the speeds drivers carried (186, 189 and 217 km/h) the old radii need 4.0, 4.7
and 4.1 g, and S1's 2.6, 2.5 and 3.0 g. Fitted on the old line, the field car took more grip and 50% more downforce
(mu 1.52 and ClA 6.21 m², against 1.45 and 4.07 m²) and still ran Turns 3 and 9 30 and 50 km/h slow: a 21.9 km/h
rms misfit, against 9.1 km/h with S1. Over the 17 early stops the old car's ClA was 4.7–9.0 m² (3.0–4.1 with S1)
and its misfit 15–28 km/h (6–10).

The pooled fit takes three things from that car: each corner's aero share w, whose weight 2(1−w) turns a change in
corner speed into a change in grip; the lap sim's lap-time change per unit of log grip; and the lap-time cost of a
kilogram of fuel. More downforce means larger shares, so the old cars cut the mean weight from 1.44 to 1.13
(medians over the early stops), and at Piastri's stop the old car's lap time also responded 27% less to grip (−32.8
against −45.2 s). Putting the old car's three inputs into the S1 fit accounts for all of the change at 16 early
stops (13.1 s against 12.6 s summed: the shares alone 6.5 s, the response 4.8 s and the fuel term 2.3 s, which
don't add exactly), while putting back the old corner minima raises the forecasts by 0.5 s summed. Hamilton's
lap-12 stop is left out of that sum, because before S1 it also counted Turn 6 as a lifted corner. Over all 47 stops
the change in the forecast follows how long the old track ran (correlation 0.90), and at the later stops it moved
by a median of 0.003 s. Where the sim measured each corner was not the cause: before S1 its windows sat up to 43 m
off the markers (within 9 m with S1), but centring them moved Piastri's forecast by 0.02 s.

So S1's numbers are the physically right ones, and the old early-stop lead was an artifact of the line, like the
revised path's closer pre-S1 draws. S1's line fits the corner speeds about as well as the page's field car does
(8.0–9.1 km/h over eight draws). On it the forecast barely depends on how the car splits its grip: with ClA moved
two standard errors either way and mu refitted, Piastri's stays within 2.86–3.16 s, because less downforce raises
the grip weight but lowers the lap-time response. No fix to S1 follows, and the old lead shouldn't be restored.
What the old car partly masked is that both forecasts read more than twice the real early slowdown: on the 8 stints
with full timing the median forecast is 2.96 s pooled (2.10 s with S1 undone) and 3.23 s for pace alone, against
1.34 s measured. Until that is fixed the pooled fit's early-stop forecasts shouldn't join the page.

**Both forecasts read over twice the early slowdown because each fresh set's fast early loss levels off.** The
trace (16 December, from the backtest's own inputs at all 47 stops) found that neither forecast misreads the laps
before the stop. Over the 17 early stops those laps rise a median 3.37 s within each driver, in the slowdown's own
units (the fitted slope over 19 laps). Pace alone fits 2.87 s of that and forecasts 3.22 s for the new set: its
tyre-age term gives 3.02 s, the hard tyre's own slope 0.18 s and the race-lap term 0.03 s. The corner speeds times
the sim's lap-time response, less the fuel burnt, give 2.68 s (2.44 s as fitted), so they see about four-fifths of
the rise, and the pooled fit forecasts 2.94 s: tyre terms 3.27 s, track terms 0.22 s and fuel −0.44 s (medians,
which don't add).

The rise doesn't carry over to the new set because it isn't a straight line. Each fresh set loses pace fast for
about 9 laps and then levels off. On the first sets (medium and soft from the start) lap times rise 1.57 s from age
1 to age 9, 0.20 s a lap (medians against each set's laps at ages 3–5), and then barely move: −0.01 s a lap within
driver over laps 10–16. On the hard sets the early stoppers put on they rise 1.05 s over ages 1–10, 0.12 s a lap,
and about 0.03 s a lap from there to age 20. The fast phase follows the set, not the race: over the same race laps
13–22 the 17 fresh second sets slowed 0.094 s a lap and the three first sets still running 0.051 s a lap. It isn't
traffic, since a driver's slope over laps 2–10 doesn't follow their gap to the car ahead (correlation 0.05 over 20
drivers), and it isn't the track, which held at 49–51 °C. At the start it ran at the same rate on all three
compounds over laps 2–12: hard 0.20 ± 0.04 s a lap (Alonso's and Stroll's 14 laps), medium 0.19 and soft 0.21.
Friday's FP2 long runs show the same shape on sets that were mostly already used: 0.30 s a lap over a run's first
nine laps, then −0.02 s a lap (7 runs; only 21 laps from the ninth on). A set heating up through its first laps
would behave like this, but the public feed carries no tyre temperatures, so that cause is an inference, not a
measurement.

Before an early stop 77–94% of the laps come from that fast phase, so a tyre-age term that is one straight line
takes its slope, and both forecasts carry it across all 19 laps of the new set. At the later stops the laps include
whole sets with their level phase, and a negative race-lap term (−0.87 s for pace alone and −0.86 s of track terms
pooled, medians over the 16 later stops onto hards) offsets part of the same steep age slope (3.08 s). That is why
the later forecasts miss by less: pooled +0.23 s and pace alone +0.53 s, medians over 13 timed stints.

A tyre-age term that may change slope once removes most of the early overshoot (a diagnostic on scratch copies, not
applied). With the break placed where each stop's own pre-stop laps fit best, searched over 4–12 laps, it lands at
9 laps at 16 of the 17 early stops for pace alone and at 15 for the pooled fit. The early median forecast then
falls from 3.22 to 2.01 s for pace alone and from 2.94 to 1.87 s pooled, and the median miss on the 8 timed early
stints from +1.87 to +0.60 s and from +1.58 to +0.42 s. Seven of the eight improve under both; Ocon's real 3.23 s
is now read 1.15 s low by pace alone and 1.27 s low pooled. At the 13 timed later stints it barely moves (pace
alone +0.53 to +0.46 s, pooled +0.23 to +0.24 s). Breaks fixed at 6, 8, 10 or 12 laps give early medians of
1.80–2.64 s. What remains early, about 0.4–0.6 s, fits the hard sets' gentler fast phase (0.12 against 0.20 s a
lap); that split is an estimate. Proposed fix, for the owner's go: give both forecasts this two-phase tyre-age
term, with its break chosen from the laps before each stop, in the S6 code and not in `pit_exit.design`, which the
live pit-exit forecast shares. The idea came from this race's own laps after the stops, so its 8 early stints can
check it but not choose it. FP2 is the only independent sign so far, and another race should confirm it before the
early-stop forecasts join the page.

**Applied on 17 December (726b9f8, merged in e1f3760), and stopped there with a known error.** Pace alone and both
pooled fits now split tyre age into two straight pieces that meet at a break (ridge 2 on each) and keep the break,
4–12 laps and below the oldest pre-stop tyre, that fits the laps before the stop best. `pit_exit.py` is untouched,
so the live pit-exit forecast doesn't change. Both races were re-run on that code with 100 bench races per split.

| Median signed 20-lap miss, straight line → two phases | Pace alone | Pooled |
|---|---:|---:|
| Barcelona, first stop before lap 17 (8 timed) | +1.87 → +0.60 s | +1.58 → +0.42 s |
| Barcelona, later stops (13) | +0.53 → +0.46 s | +0.23 → +0.24 s |
| Spielberg, first stop from lap 17 (12) | +0.64 → +0.44 s, 11 closer | −0.67 → −0.58 s, 10 closer |
| Spielberg, later stops (15) | +0.06 → −0.03 s, 8 closer | −0.18 → −0.31 s, 3 closer |
| Spielberg, first stop before lap 17 (2) | +1.81 → +1.89 s | +0.55 → +1.15 s |

At Barcelona both forecasts' 95% intervals now hold all 8 early slowdowns (6 of 8 with the straight line), at
median widths of 5.4 s for pace alone and 5.2 s pooled (4.8 and 4.7 s before). Over all 22 timed Barcelona stints
pace alone and pooled hold 20 (18 before) and phases 20 (19). At Spielberg pace alone holds 25 of 29, pooled 26
and phases 28; S6's own forecast holds 19 of 27 and misses 7 of the 12 first stops from lap 17. Spielberg backs
the term for pace alone at the first stops from lap 17. The pooled fit there takes the 4-lap edge of the break
range at every stop and misses the later stops by more. Corner phases cut the slowdown error in 15 of 22 paired
Barcelona stints (median 0.57 to 0.53 s) and 22 of 29 at Spielberg (0.52 to 0.42 s).

Known error: the synthetic bench (`bench/tyres.generate`) wears tyres in a straight line plus a saturating track
term, so its early stints bend the wrong way. There the straight-line forecasts read about 0.9 s low, where
Barcelona's real early stints read 1.6–1.9 s high, so the 95% intervals at early stops are calibrated on errors
the race doesn't make. A scratch run that drew the bend on the bench moved it the right way but not far enough:
the first stints before Barcelona's early stops rise 1.84 s in the race, 0.45 s on that bench and 0.23 s on the
current one. Nothing independent measures the track term.

One more try was allowed on 17 December, with its check fixed before any synthetic race was drawn. It kept the
bend (break 4–12 laps, later slope 0–1 times the opening one, drawn per race) and sized each compound's opening
slope from one of the meeting's FP2 long runs, converted to grip through each stop's lap-time response. Barcelona's
7 runs open at 0.13–0.71 s a lap (median 0.37), Spielberg's 8 at −0.67 to +0.46 s (median 0.19). The track term
and every other draw stayed as they were. For both forecasts, the race's median signed miss had to sit inside the
bench's 5–95% range for a median over the same timed stops (20 synthetic races per stop), at Barcelona's early
stops and at Spielberg's early stops and first stops from lap 17.

| Straight-line forecasts, median signed 20-lap miss | Pace alone | Pooled |
|---|---:|---:|
| Barcelona, first stop before lap 17 (8 timed): race | +1.87 s | +1.58 s |
| current bench | −1.06 s | −0.94 s |
| bench that draws the bend | −0.39 s | −0.25 s |
| FP2-sized bench, 5–95% range | −0.02 s (−1.02 to +1.51), outside | +0.11 s (−0.84 to +1.56), outside |
| Spielberg, first stop from lap 17 (12): race | +0.64 s | −0.67 s |
| FP2-sized bench, 5–95% range | −0.29 s (−1.24 to +0.29), outside | −0.35 s (−1.25 to +0.19), inside |
| Spielberg, first stop before lap 17 (2): race | +1.81 s | +0.55 s |
| FP2-sized bench, 5–95% range | +0.05 s (−7.55 to +6.45), inside | +0.04 s (−7.42 to +6.39), inside |

It failed, with 3 of 6 inside. On the FP2-sized bench the first stints before Barcelona's early stops rose 1.89 s
(median; 10–90% 0.45–5.18 s), against 1.84 s in the race, so its tyres wear like the race's over the first stint.
Yet its straight-line forecasts barely miss there: wear sized like the race's doesn't by itself produce the
overshoot. One Spielberg run (Ocon's hards) opens at −0.67 s a lap over 3 laps and was used as fitted, as fixed
beforehand. It widens Spielberg's bench, and Barcelona's failure doesn't involve it. The owner stopped there: the
bench stays as it is, and the page's tyre validation panel carries the note.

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
