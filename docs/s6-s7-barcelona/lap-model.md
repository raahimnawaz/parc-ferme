# Barcelona race-lap model on held-out drivers and stints

This page records the 12-03 build (`099b240`). [Re-measured on the S1 track](#re-measured-on-the-s1-track) gives the current values.

The follow-up measured where the simulator gained time and repeated this holdout after correcting the path. [Section breakdown and revised model](lap-time-budget.md)

Adding tyre age to the team-fitted lap sim improved both absolute race pace and its change over a stint. The braking update improved estimated wheel work. The combined model still ran about two seconds per lap too fast and made the original Hamilton lap less accurate.

| Mean absolute error | Six held-out drivers | 14 held-out final stints |
|---|---:|---:|
| Nominal sim, full lap | 8.555 s | 7.547 s |
| Current team-fitted sim, full lap | 2.691 s | 2.568 s |
| Tyre update alone, full lap | 2.414 s | 1.870 s |
| Braking update alone, full lap | 2.697 s | 2.582 s |
| Combined model, full lap | **2.414 s** | **1.863 s** |
| Current → combined, early-to-late lap-time change | 1.418 → **0.576 s** | 2.027 → **0.479 s** |
| Current → combined, brake-work error outside S7 bounds | 0.164 → **0.139 MJ** | 0.154 → **0.128 MJ** |

The lap-time improvement averaged 0.278 s across 279 held-out-driver laps and 0.705 s across 204 held-out-stint laps. Five of the six drivers improved. Eight of the 14 final stints improved. Giving each driver or held-out stint equal weight reduced the average gain to 0.235 s and 0.307 s respectively. The remaining mean fast bias was 2.414 s and 1.863 s.

![Measured and simulated early-to-late changes on each of 26 Barcelona tyre sets](lap-model.png)

## Where the gain came from

**Tyres.** The team-fitted sim predicted the median lap would get faster as fuel burned. On the six held-out drivers the observed median lap got 1.093 s slower from the first third to the last third of a set. The current sim predicted −0.368 s and the combined model predicted +1.242 s. On the eligible held-out final stints the corresponding values were +1.531, −0.580 and +1.787 s. These comparisons require three green laps in each third, leaving 17 and nine sets.

Turn 10’s early-to-late time-change error fell from 0.117 to 0.059 s on held-out drivers and from 0.123 to 0.049 s on held-out stints. Turns 5 and 12 also improved on this measure in both groups. The model recovered some of Turn 10’s entry slowdown. It overestimated the median exit slowdown by 0.073 s on the driver holdout and 0.059 s on the stint holdout. Absolute Turn 10 traversal error rose from 0.103 to 0.116 s and from 0.121 to 0.165 s. Turn 6, the comparison corner with little measured wear effect, also had worse absolute traversal times in both groups.

The gains concentrated on Hard tyres. For the held-out drivers, lap-time error fell from 2.74 to 2.33 s on Hard, rose from 2.91 to 2.93 s on Medium, and rose from 1.59 to 1.79 s on Soft. On the held-out final stints, Hard improved from 2.79 to 1.91 s and Medium from 2.29 to 1.88 s. Soft worsened from 0.93 to 1.29 s. The two Soft samples contained only 20 and 12 laps.

**Braking.** The combined model reduced error against the measured work intervals across 700 windows for held-out drivers and 519 windows for final stints. Turn 10 improved from 0.160 to 0.120 MJ and from 0.152 to 0.144 MJ. Turn 7 on held-out drivers was unchanged at 0.132 MJ. An estimate inside its S7 interval contributes zero error. An estimate outside contributes its distance to the nearest bound. This scores total wheel work during the sampled brake application. Actual friction work and recovery are unobserved.

On the same lap, Turn 10’s measured lower bound exceeded Turn 7’s upper bound on 180 of 185 matched driver-holdout laps and 135 of 138 stint-holdout laps. The old sim already captured this ordering. Across pairs with a decisive measured order, the current and combined models got 182/182 and 177/182 correct on held-out drivers, then 134/137 and 133/137 on held-out stints. The smaller energy errors came with a slight loss of ordering accuracy.

**Hamilton’s reference lap.** Lap 44 was a held-out observation on two-lap-old Hards, with 28.0 kg fuel assumed. Hamilton ran 80.122 s. The current team sim ran 79.475 s and the combined sim ran 78.556 s. The fresh-tyre adjustment increased the error on this lap from 0.647 to 1.566 s.

## What was fitted

The racing line, field grip and downforce, team corrections and both new parameters were fitted using 523 laps on 37 sets from 16 drivers. Geometry and S3 team fits used the existing pipeline. The nominal comparison ran the usual nominal car at 20 kg on its training-built racing line and produced 75.141 s. The stronger **current** control used the existing QSS solver with training-fitted team cars. All four fitted variants shared the same line, weather, team inputs and fuel schedule of 70 kg at the start, falling by 0.976 kg per completed lap. They used the air density calculated from session weather and calculated the energy-neutral deployment threshold independently for each simulated lap. Actual fuel, traffic, strategy and battery deployment were unavailable as prediction inputs.

- The S6 fit used changes in measured gate-to-gate time at Turns 5, 10 and 12. For each corner and set, simulated sensitivity to fuel and grip converted the fuel-adjusted first-to-last-third difference into a grip slope. The median across corners and then across 32 qualifying training sets gave a **0.294% log-grip loss per lap**, relative to the training median tyre age of eight laps. The model uses one rate across dry compounds. Training tyre ages covered 1–24 laps. The oldest test sets reached ages 27 and 30.
- The S7 fit selected **90% longitudinal braking utilisation**, shared across all corners and tyre ages. Ten candidates from 55% to 100% were compared against intact S7 wheel-work intervals at Turns 1, 7 and 10. The training loss averaged across sets within each corner and weighted the three corners equally. The training grid used three representative fuel loads. Scoring used the exact assumed load on each lap. The braking update applies the motor cap at the DC side after the assumed 85% wheel-to-DC efficiency. The fitted utilisation is a solver parameter and the telemetry does not identify brake pressure or disc temperature.
- Both updates change the distance-domain speed trace. An observed lap time or an early lap from the test set is never used to anchor a prediction. Brake-window endpoints and phase gates enter only when scoring the already-simulated lap at matching track positions.

## Holdout design and reproduction

Seed 7407 selected six drivers from the alphabetically sorted field before fitting. Every eligible set for Antonelli, Alonso, Gasly, Hamilton, Hülkenberg and Lindblad was withheld. Of the remaining 16 drivers, the last eligible set was withheld for each of the 14 with multiple sets. The two tests are disjoint. Pit visits confirm set boundaries. Pit laps, lap one and neutralised laps are excluded, including every lap that overlaps a virtual safety car period. The 107% slow-lap cut uses each training driver's median and the pooled training median for an unseen driver.

The preceding field study had already used this Barcelona race to identify the corner patterns. These numbers test whether fitted parameters transfer within the same race. They cover one grouped split, and training includes other cars racing at the same time as the held-out drivers. Race-to-race transfer and predictions issued live before a pit stop require separate evaluation.

Run from the repository root with session 11307 ingested.

```sh
.venv/bin/parc-ferme barca-backtest
.venv/bin/parc-ferme barca-lap --driver HAM --lap-number 44 --tyre-age 2 --model s6-s7
.venv/bin/python docs/s6-s7-barcelona/plot_lap_backtest.py
```

The backtest writes the split manifest, training coefficients, frozen racing line and car setup, per-lap and per-corner predictions, braking intervals, grouped errors and stint changes to `reports/11307/lap_backtest/`. The replay command accepts an explicit `--fuel` override and `--trace` CSV path.

## Re-measured on the S1 track

The numbers above are the 12-03 build (`099b240`). Rerun on `fb162fe`, just before S1 measured distance along the smoothed path, and on S1 (`57df205`), each over eight line-search draws, the team-fitted models run far faster than they did. The first and second figures in a cell are the six unseen drivers and the 14 final stints.

| Mean absolute error | 12-03 page | Before S1 | S1 |
|---|---:|---:|---:|
| Nominal sim, full lap | 8.555 / 7.547 s | 8.87–9.31 / 7.89–8.33 s | 9.67–10.04 / 8.68–9.06 s |
| Current team-fitted sim, full lap | 2.691 / 2.568 s | 6.40–8.48 / 6.05–8.29 s | 5.82–6.39 / 5.39–5.98 s |
| Combined model, full lap | 2.414 / 1.863 s | 6.04–7.93 / 5.36–7.39 s | 5.68–6.13 / 4.93–5.38 s |
| Combined model, early-to-late lap-time change | 0.576 / 0.479 s | 0.47–0.54 / 0.41–0.43 s | 0.44–0.46 / 0.43–0.46 s |
| Combined model, brake work outside the S7 bounds | 0.139 / 0.128 MJ | 0.12–0.14 / 0.11–0.12 MJ | 0.13–0.14 / 0.11–0.13 MJ |

The combined model now runs 5.7–6.1 s fast on the unseen drivers, against 2.4 s on this page. It still tracks the early-to-late change better than the current sim (1.22–1.24 / 1.81–1.84 s with S1), and the revised path still beats it on every driver and final stint. The revised path's numbers, and why they moved, are in [Re-measured on the S1 track](lap-time-budget.md#re-measured-on-the-s1-track).