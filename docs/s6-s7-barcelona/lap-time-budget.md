# Where the Barcelona sim gained two seconds

Hamilton ran lap 44 in **80.122 s**. The team-fitted sim predicted 79.475 s and the previous S6/S7 sim predicted 78.556 s. On the S6/S7 trace, T1–T3 alone supplied **0.962 s** of the spurious gain. T5–T9 supplied another **1.089 s**. Hamilton took 0.568 s back on the opening and back straights combined. All 11 intervals on his lap had supported position crossings and sum to the official lap time.

The revised model ran **80.585 s**, 0.463 s slow. Its absolute error fell by 1.103 s against S6/S7 and by 0.184 s against the team-fitted sim. Across 483 held-out green laps, the sim's mean speed advantage fell from **2.181 to 0.073 s per lap**.

![Time gained and lost around Hamilton's lap 44 and across the held-out field](lap-time-budget.png)

## Hamilton and the field

Each value below is observed time minus simulated time. Positive values mean the sim was faster. Field values are contributions to the mean over all 483 laps. If a position gap prevents timing a section, its contribution is carried in the unallocated row. This preserves the full-lap total without assigning the missing time to a particular corner.

| Section | HAM 44, S6/S7 | HAM 44, revised | Field, S6/S7 | Field, revised |
|---|---:|---:|---:|---:|
| Start to T1 braking | −0.303 | −0.209 | −0.468 | −0.383 |
| T1–T3 | +0.962 | −0.306 | +1.093 | −0.053 |
| Approach to T4 | +0.073 | +0.102 | −0.020 | +0.014 |
| T4 | −0.230 | −0.339 | +0.080 | −0.027 |
| T5–T6 | +0.379 | −0.014 | +0.468 | +0.058 |
| T7–T8 | +0.388 | −0.121 | +0.562 | +0.018 |
| T9 | +0.322 | +0.186 | +0.234 | +0.056 |
| Back straight | −0.265 | −0.209 | −0.152 | −0.103 |
| T10–T12 | +0.059 | −0.213 | +0.269 | −0.002 |
| T13–T14 | +0.225 | +0.653 | +0.055 | +0.540 |
| Run to finish | −0.043 | +0.007 | −0.078 | −0.022 |
| Unallocated | 0.000 | 0.000 | +0.139 | −0.023 |
| **Full lap, seconds** | **+1.566** | **−0.463** | **+2.181** | **+0.073** |

The field had supported timings on all 11 sections for 361 laps. Each section had coverage on 432–470 laps. A gate requires a unique forward crossing between position samples at most 0.8 s apart. The start and finish use the official lap clock. Distance integration uses the feed's car-speed channel and independently rejects gaps over 0.8 s. Two sections on Hamilton's lap, including T1–T3, lacked continuous speed coverage for a path-length estimate. Their elapsed times were still measurable.

## What changed inside the sim

A weighted average of the two previous Hamilton predictions would still have been fast. The training comparison retained **95% of the S6 tyre-age effect**, with the 90% S7 braking utilisation and DC recovery cap. The weight minimised early-to-late lap-change error over training stints, then scaled the log-grip change inside the solver. The shape of the ageing curve helped predict stint pace. Blending alone barely moved the absolute lap.

The speed traces also showed that the simulated path was short. Between each pair of fixed position gates, I integrated car speed over time, took the median within each training set, then the median across sets. That raised the modelled distance from **4,567.5 to 4,622.7 m**. The largest addition was about 26 m through T10–T12. T1–T3 gained 12.5 m. The solver now uses the measured segment distances for acceleration, braking, grade and energy as well as time.

Distance explained part of the gap. I fitted one smoothly interpolated curvature multiplier per corner to the remaining training-section time and corner minimum-speed errors after accounting for team, fuel and tyre age. The largest increases in effective curvature were about 30% at T2 and 31% at T8. These parameters describe the corner demand seen by the point-mass model. Telemetry alone cannot separate a different driving line from grip utilisation or race management.

| Model stage | HAM 44 prediction | Held-out driver lap MAE | Held-out stint lap MAE |
|---|---:|---:|---:|
| Original team-fitted sim | 79.475 s | 2.691 s | 2.568 s |
| Previous S6/S7 | 78.556 s | 2.414 s | 1.863 s |
| Trained tyre blend with S7 brakes | 78.602 s | 2.428 s | 1.899 s |
| Blend and measured distances | 79.659 s | 1.353 s | 0.880 s |
| **Revised, with corner-speed fit** | **80.585 s** | **0.778 s** | **0.726 s** |

Path length added 1.057 s to Hamilton's prediction after blending. The effective curvature fit added another 0.927 s. Those are controlled changes to the simulator. They do not identify how much Hamilton personally changed line or grip in each corner.

## Held-out checks and remaining errors

The rerun used the same 523 training laps, 279 green laps from six held-out drivers and 204 from 14 held-out final stints. The revised model reduced lap MAE for **all six drivers and 13 of the 14 final stints** compared with S6/S7. Bortoleto's six-lap final set was the exception. Mean signed error was 0.289 s fast on the drivers and 0.224 s slow on the final stints. This is a repeat comparison on one Barcelona race. Hamilton’s lap served as a diagnostic example, and all numerical parameters came from the training laps.

| Mean absolute error | Unseen drivers, S6/S7 → revised | Final stints, S6/S7 → revised |
|---|---:|---:|
| Early-to-late full-lap change | 0.576 → 0.577 s | 0.479 → 0.494 s |
| T10 traversal time | 0.116 → 0.096 s | 0.165 → 0.125 s |
| T5 traversal time | 0.108 → 0.210 s | 0.087 → 0.242 s |
| T12 traversal time | 0.110 → 0.266 s | 0.146 → 0.340 s |
| Brake work outside the S7 bounds | 0.139 → 0.153 MJ | 0.128 → 0.135 MJ |

**T13–T14 is the largest remaining source of excess speed.** The revised model gained 0.653 s there on Hamilton and 0.540 s per held-out lap across the field. Errors with opposite signs elsewhere partially cancel it. Whole-lap accuracy also improved more than the individual T5 and T12 gate times. The measured brake-work magnitudes got slightly worse, although the model recovered the decisive T10-versus-T7 work ordering on 182/182 matched driver-holdout laps and 135/137 matched stint-holdout laps.

## Which race conditions changed the result?

Each run starts from the same revised path. For the weather checks, the other weather inputs stay at their session medians. A positive time change means the simulated Hamilton lap got slower.

| Single change | HAM 44 change (s) | Unseen driver lap error (s) | Final stint lap error (s) |
|---|---:|---:|---:|
| Revised path baseline | 0.000 | 0.778 | 0.726 |
| Air temperature | −0.044 | 0.769 | 0.711 |
| Air pressure | 0.000 | 0.779 | 0.728 |
| Humidity | −0.003 | 0.779 | 0.725 |
| All weather inputs | −0.041 | 0.770 | 0.711 |
| Corner traffic | −0.195 | 0.774 | 0.663 |
| Within-lap fuel burn | −0.024 | 0.782 | 0.718 |
| Deployment power limit | −0.027 | 0.782 | 0.721 |
| Rear-axle recovery limit | +0.705 | 0.846 | 1.192 |
| Front-disc cooling | 0.000 | 0.778 | 0.726 |
| All changes together | +0.432 | 0.847 | 1.035 |

Restricting regeneration to the rear share cut Hamilton’s modelled harvest from 5.490 to 3.648 MJ in isolation. The lap-neutral deployment strategy consequently supplied less electrical acceleration. Hamilton was clear at all 14 corners, so traffic made his lap quicker relative to the original calibration’s training reference. Cooling tracks disc heat without a fitted fade law, which accounts for its zero timing effect.

The training laps put the previous race sim roughly 0.50 s slow from the timing line to T1 braking and 0.23 s slow on the back straight (median section errors). A first fit varied straight-mode drag and braking utilisation together. It reduced timing error but increased final-stint brake-work error to 0.146 MJ on the earlier 223-lap holdout and was discarded. The published fit retains every braking segment's entry speed, exit speed and wheel work. Along each uninterrupted full-throttle straight-mode run, including one across the finish line, it applies a smooth kinetic-energy gain within grip, traction, power and deployment limits. The gain keeps both endpoint speeds and avoids reversing an existing acceleration. One amplitude governs the whole run, so the most constrained point sets the gain for all of it. Surplus recovery can be curtailed to preserve the original lap-end battery balance.

The 523 training laps selected 0.48 m², the lowest of nine effective powered-straight drag areas between 0.48 and 0.80 m². Training lap error was still falling at that edge, to 0.588 s, and the replay there still ran 0.168 s slow on average, so the grid limit set the value. It is a shared calibration parameter. Actual team drag, engine maps and deployment schedules remain unresolved. This is a repeated development comparison on the same Barcelona race.

| Outcome | Previous race | Corrected race |
|---|---:|---:|
| Hamilton lap 44, observed 80.122 s | 81.017 s | 80.828 s |
| Lap MAE, 279 driver holdout laps | 0.847 s | 0.800 s |
| Lap MAE, 204 final-stint holdout laps | 1.035 s | 0.909 s |
| Brake-work interval error, 700 driver windows | 0.1456 MJ | 0.1456 MJ |
| Brake-work interval error, 519 final-stint windows | 0.1249 MJ | 0.1249 MJ |

The backtest writes every isolated prediction to `condition_laps.csv`, the comparison to `condition_summary.csv`, and the training selection to `training_race_fit.csv`. The default `barca-lap` runs the corrected replay. Use `--model race` for the previous race replay or `--model fixed` for the revised path.

## Held-out final-stint pace

The corrected physical replay adds a median 0.303 s over the revised path on the 204 final-stint laps. Some section errors cancel on the lap clock. On average the corrected replay is 0.387 s fast through T13–T14, 0.432 s slow from the line to T1 braking and 0.208 s slow down the back straight. The revised path was 0.526 s fast, 0.414 s slow and 0.125 s slow in those sections. The path model won on whole-lap MAE, while the corrected replay tracked early-to-late changes on these sets slightly more closely.

The new expected lap time adds a training-fitted correction to the corrected replay. The regularised regression fits the difference between official and physical lap time on 523 training laps, using tyre age, compound, opening versus post-stop running, race progress and driver. For a new driver the individual terms are zero. Age and race-progress adjustments stop growing at their training limits. Inputs to the base replay still include observed corner traffic, so the estimate is conditional on those gaps. Individual tyre temperatures, tyre management and deployment commands are unobserved. The clock correction describes how cars paced these laps. The physical trace supplies section times, speed, energy and braking.

| Mean absolute error | Revised path | Corrected race | Expected pace |
|---|---:|---:|---:|
| 279 laps of six held-out drivers | 0.778 s | 0.800 s | 0.631 s |
| Early-to-late change on 17 of their sets | 0.577 s | 0.708 s | 0.442 s |
| 204 laps on 14 held-out final sets | 0.726 s | 0.909 s | 0.486 s |
| Early-to-late change on nine final sets | 0.494 s | 0.469 s | 0.531 s |

Four of nine final-set changes improved versus the corrected race replay. Lawson’s hard-set change moved from 1.942 to 1.222 s against 0.780 s measured. Colapinto moved from 1.817 to 1.078 s against 0.910 s. Leclerc went the other way, from 1.447 to 0.895 s against 1.926 s. The correction also pulled Norris and Piastri down to 0.814 and 1.032 s against 1.472 and 1.657 s measured, where the corrected replay had both within 0.06 s. On these nine sets, expected pace tracked change less closely than either physical model. Final-set change uses the last-third median minus the first-third median, with at least three green laps in each. The shared physical brake-work error was 0.1456 MJ on 700 driver windows and 0.1249 MJ on 519 final-stint windows.

Within training, withholding the last available earlier set for one driver at a time reduced change error from 0.855 to 0.479 s. Withholding all those sets simultaneously increased it from 0.855 to 1.141 s. The latter leaves fewer examples of post-stop running. These checks refit the pace layer conditional on the full training physics. The published external holdouts are the original development benchmark from this race.

The backtest writes the frozen pace coefficients to `stint_pace.json`, internal grouped checks to `training_pace.csv`, individual pace predictions to `lap_predictions.csv` and matched changes to `stint_changes.csv`. The largest physical section timing errors are the start to T1 braking (0.444 s MAE) and T13–T14 (0.387 s). The largest section change errors are T1–T3 (0.129 s) and T5–T6 (0.123 s). `final_sections.csv` gives both rankings and the recorded speeds and pedal shares for supported gate passages. Timing gates can still be supported when speed or pedals are missing.

## Race-control and straight-line revision

The tables above use the current release. Barcelona race control used “VSC DEPLOYED” twice, on leader
laps 41 and 63. The filter intersects each driver's timed lap with deployment through the track-wide
green or clear signal. “VSC ENDING” leaves the restriction in force. As a result, 3 of the 282
unseen-driver laps and 19 of the 223 final-stint laps scored by release `9bc83a4` drop out. All 523
training laps and the driver and stint assignments match that release. Hamilton's lap 44 is fully green.
On the surviving laps, every model through the previous race replay gives the same lap times as that release.

The `9bc83a4` straight solver accelerated and then coasted to meet local speed caps, producing repeated
zero-drive segments on the main straight. The smooth replacement described above is slower at the same
drag area. At 0.56 m², the area that release selected, it runs 0.209 s slow on the training laps
against 0.014 s before. The drag fit and whole-lap pace correction use only training laps.
The accelerator chart displays the recorded pedal. A separate simulated series reports wheel demand
as a percentage of available power. That quantity can fall while the recorded pedal stays fully open.

The previous release's held-out physics and pace clocks are frozen in `bench/barcelona_9bc83a4.csv`.
The backtest joins them by driver number, lap, stint and assignment, then recomputes all four clocks
on the surviving laps, including early-to-late thirds. Sets whose boundaries the pit log has since
moved have no frozen clock (Bearman's final set), so all four clocks leave them out.

| Mean absolute error on the same green laps | Physical replay, `9bc83a4` → current | Expected pace, `9bc83a4` → current |
|---|---:|---:|
| 279 laps of six held-out drivers | 0.777 → 0.800 s | 0.639 → 0.631 s |
| Early-to-late change on 17 of their sets | 0.718 → 0.708 s | 0.436 → 0.442 s |
| 204 laps on 14 held-out final sets | 0.810 → 0.909 s | 0.486 → 0.486 s |
| Early-to-late change on nine final sets | 0.467 → 0.469 s | 0.524 → 0.531 s |

The physical replay's mean signed error moved from 0.114 to 0.276 s slow on the driver laps and from
0.460 to 0.630 s slow on the final-stint laps. The pace correction absorbs that offset, and expected
pace stays within 0.01 s of the previous release on every row. Open **Tyres & brakes → Previous
release on the same green laps** in the debrief for the comparison.

## Reproduce

With session 11307 ingested, the frozen-model replay and comparison run from the repository root.

```sh
.venv/bin/parc-ferme barca-backtest
.venv/bin/parc-ferme barca-lap --driver HAM --lap-number 44 --tyre-age 2
.venv/bin/parc-ferme barca-lap --driver HAM --lap-number 44 --tyre-age 2 --model s6-s7
.venv/bin/python docs/s6-s7-barcelona/lap_time_budget.py
```

The backtest writes the shared predictions, section gate coordinates, fitted lengths and curvature factors to `reports/11307/lap_backtest/`. The budget script writes `time_budget.csv` there and regenerates the figure. In a replay trace, `distance` identifies the original map position for matching telemetry. `driven_distance_m` and `path_step_m` give the corrected travel distance.
