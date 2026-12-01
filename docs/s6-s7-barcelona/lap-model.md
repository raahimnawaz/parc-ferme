# Barcelona race-lap model on held-out drivers and stints

The follow-up measured where the simulator gained time and repeated this holdout after correcting the path. [Section breakdown and revised model](lap-time-budget.md)

Adding tyre age to the team-fitted lap sim improved both absolute race pace and its change over a stint. The braking update improved estimated wheel work. The combined model still ran about two seconds per lap too fast and made the original Hamilton lap less accurate.

| Mean absolute error | Six held-out drivers | 14 held-out final stints |
|---|---:|---:|
| Nominal sim, full lap | 8.596 s | 7.888 s |
| Current team-fitted sim, full lap | 2.747 s | 2.909 s |
| Tyre update alone, full lap | 2.468 s | 2.236 s |
| Braking update alone, full lap | 2.753 s | 2.922 s |
| Combined model, full lap | **2.468 s** | **2.230 s** |
| Current → combined, early-to-late lap-time change | 1.413 → **0.590 s** | 2.029 → **0.662 s** |
| Current → combined, brake-work error outside S7 bounds | 0.163 → **0.138 MJ** | 0.157 → **0.130 MJ** |

The lap-time improvement averaged 0.278 s across 282 held-out-driver laps and 0.679 s across 223 held-out-stint laps. Five of the six drivers improved. Eight of the 14 final stints improved. Giving each driver or held-out stint equal weight reduced the average gain to 0.234 s and 0.311 s respectively. The remaining mean fast bias was 2.468 s and 2.230 s.

![Measured and simulated early-to-late changes on each of 26 Barcelona tyre sets](lap-model.png)

## Where the gain came from

**Tyres.** The team-fitted sim predicted the median lap would get faster as fuel burned. On the six held-out drivers the observed median lap got 1.093 s slower from the first third to the last third of a set. The current sim predicted −0.368 s and the combined model predicted +1.242 s. On the eligible held-out final stints the corresponding values were +1.522, −0.599 and +1.867 s. These comparisons require three green laps in each third, leaving 17 and nine sets.

Turn 10’s early-to-late time-change error fell from 0.113 to 0.061 s on held-out drivers and from 0.123 to 0.059 s on held-out stints. Turns 5 and 12 also improved on this measure in both groups. The model recovered some of Turn 10’s entry slowdown. It overestimated the median exit slowdown by 0.065 s on the driver holdout and 0.037 s on the stint holdout. Absolute Turn 10 traversal error rose from 0.103 to 0.116 s and from 0.125 to 0.167 s. Turn 6, the comparison corner with little measured wear effect, also had worse absolute traversal times in both groups.

The gains concentrated on Hard tyres. For the held-out drivers, lap-time error fell from 2.81 to 2.41 s on Hard, rose from 2.91 to 2.93 s on Medium, and rose from 1.59 to 1.79 s on Soft. On the held-out final stints, Hard improved from 3.12 to 2.26 s and Medium from 2.63 to 2.19 s. Soft worsened from 1.74 to 2.05 s. The two Soft samples contained only 20 and 16 laps.

**Braking.** The combined model reduced error against the measured work intervals across 708 windows for held-out drivers and 570 windows for final stints. Turn 10 improved from 0.159 to 0.119 MJ and from 0.150 to 0.141 MJ. Turn 7 on held-out drivers was nearly unchanged at 0.130 versus 0.131 MJ. An estimate inside its S7 interval contributes zero error. An estimate outside contributes its distance to the nearest bound. This scores total wheel work during the sampled brake application. Actual friction work and recovery are unobserved.

On the same lap, Turn 10’s measured lower bound exceeded Turn 7’s upper bound on 183 of 188 matched driver-holdout laps and 151 of 154 stint-holdout laps. The old sim already captured this ordering. Across pairs with a decisive measured order, the current and combined models got 185/185 and 180/185 correct on held-out drivers, then 150/153 and 149/153 on held-out stints. The smaller energy errors came with a slight loss of ordering accuracy.

**Hamilton’s reference lap.** Lap 44 was a held-out observation on two-lap-old Hards, with 28.0 kg fuel assumed. Hamilton ran 80.122 s. The current team sim ran 79.475 s and the combined sim ran 78.556 s. The fresh-tyre adjustment increased the error on this lap from 0.647 to 1.566 s.

## What was fitted

The racing line, field grip and downforce, team corrections and both new parameters were fitted using 523 laps on 37 sets from 16 drivers. Geometry and S3 team fits used the existing pipeline. The nominal comparison ran the usual nominal car at 20 kg on its training-built racing line and produced 75.141 s. The stronger **current** control used the existing QSS solver with training-fitted team cars. All four fitted variants shared the same line, weather, team inputs and fuel schedule of 70 kg at the start, falling by 0.976 kg per completed lap. They used the air density calculated from session weather and calculated the energy-neutral deployment threshold independently for each simulated lap. Actual fuel, traffic, strategy and battery deployment were unavailable as prediction inputs.

- The S6 fit used changes in measured gate-to-gate time at Turns 5, 10 and 12. For each corner and set, simulated sensitivity to fuel and grip converted the fuel-adjusted first-to-last-third difference into a grip slope. The median across corners and then across 32 qualifying training sets gave a **0.294% log-grip loss per lap**, relative to the training median tyre age of eight laps. The model uses one rate across dry compounds. Training tyre ages covered 1–24 laps. The oldest test sets reached ages 27 and 30.
- The S7 fit selected **90% longitudinal braking utilisation**, shared across all corners and tyre ages. Ten candidates from 55% to 100% were compared against intact S7 wheel-work intervals at Turns 1, 7 and 10. The training loss averaged across sets within each corner and weighted the three corners equally. The training grid used three representative fuel loads. Scoring used the exact assumed load on each lap. The braking update applies the motor cap at the DC side after the assumed 85% wheel-to-DC efficiency. The fitted utilisation is a solver parameter and the telemetry does not identify brake pressure or disc temperature.
- Both updates change the distance-domain speed trace. An observed lap time or an early lap from the test set is never used to anchor a prediction. Brake-window endpoints and phase gates enter only when scoring the already-simulated lap at matching track positions.

## Holdout design and reproduction

Seed 7407 selected six drivers from the alphabetically sorted field before fitting. Every eligible set for Antonelli, Alonso, Gasly, Hamilton, Hülkenberg and Lindblad was withheld. Of the remaining 16 drivers, the last eligible set was withheld for each of the 14 with multiple sets. The two tests are disjoint. Pit visits confirm set boundaries. Pit laps, lap one and neutralised laps are excluded. The 107% slow-lap cut uses each training driver's median and the pooled training median for an unseen driver.

The preceding field study had already used this Barcelona race to identify the corner patterns. These numbers test whether fitted parameters transfer within the same race. They cover one grouped split, and training includes other cars racing at the same time as the held-out drivers. Race-to-race transfer and predictions issued live before a pit stop require separate evaluation.

Run from the repository root with session 11307 ingested.

```sh
.venv/bin/parc-ferme barca-backtest
.venv/bin/parc-ferme barca-lap --driver HAM --lap-number 44 --tyre-age 2 --model s6-s7
.venv/bin/python docs/s6-s7-barcelona/plot_lap_backtest.py
```

The backtest writes the split manifest, training coefficients, frozen racing line and car setup, per-lap and per-corner predictions, braking intervals, grouped errors and stint changes to `reports/11307/lap_backtest/`. The replay command accepts an explicit `--fuel` override and `--trace` CSV path.
