# Where the Barcelona sim gained two seconds

Hamilton ran lap 44 in **80.122 s**. The team-fitted sim predicted 79.475 s and the previous S6/S7 sim predicted 78.556 s. On the S6/S7 trace, T1–T3 alone supplied **0.962 s** of the spurious gain. T5–T9 supplied another **1.089 s**. Hamilton took 0.568 s back on the opening and back straights combined. All 11 intervals on his lap had supported position crossings and sum to the official lap time.

The revised model ran **80.585 s**, 0.463 s slow. Its absolute error fell by 1.103 s against S6/S7 and by 0.184 s against the team-fitted sim. Across the same 505 held-out laps, the sim's mean speed advantage fell from **2.363 to 0.255 s per lap**.

![Time gained and lost around Hamilton's lap 44 and across the held-out field](lap-time-budget.png)

## Hamilton and the field

Each value below is observed time minus simulated time. Positive values mean the sim was faster. Field values are contributions to the mean over all 505 laps. If a position gap prevents timing a section, its contribution is carried in the unallocated row. This preserves the full-lap total without assigning the missing time to a particular corner.

| Section | HAM 44, S6/S7 | HAM 44, revised | Field, S6/S7 | Field, revised |
|---|---:|---:|---:|---:|
| Start to T1 braking | −0.303 | −0.209 | −0.412 | −0.327 |
| T1–T3 | +0.962 | −0.306 | +1.126 | −0.025 |
| Approach to T4 | +0.073 | +0.102 | −0.020 | +0.014 |
| T4 | −0.230 | −0.339 | +0.081 | −0.026 |
| T5–T6 | +0.379 | −0.014 | +0.467 | +0.056 |
| T7–T8 | +0.388 | −0.121 | +0.565 | +0.020 |
| T9 | +0.322 | +0.186 | +0.234 | +0.056 |
| Back straight | −0.265 | −0.209 | −0.155 | −0.105 |
| T10–T12 | +0.059 | −0.213 | +0.285 | +0.015 |
| T13–T14 | +0.225 | +0.653 | +0.113 | +0.597 |
| Run to finish | −0.043 | +0.007 | −0.054 | +0.002 |
| Unallocated | 0.000 | 0.000 | +0.133 | −0.022 |
| **Full lap, seconds** | **+1.566** | **−0.463** | **+2.363** | **+0.255** |

The field had supported timings on all 11 sections for 382 laps. Each section had coverage on 454–492 laps. A gate requires a unique forward crossing between position samples at most 0.8 s apart. The start and finish use the official lap clock. Distance integration uses the feed's car-speed channel and independently rejects gaps over 0.8 s. Two sections on Hamilton's lap, including T1–T3, lacked continuous speed coverage for a path-length estimate. Their elapsed times were still measurable.

## What changed inside the sim

A weighted average of the two previous Hamilton predictions would still have been fast. The training comparison retained **95% of the S6 tyre-age effect**, with the 90% S7 braking utilisation and DC recovery cap. The weight minimised early-to-late lap-change error over training stints, then scaled the log-grip change inside the solver. The shape of the ageing curve helped predict stint pace. Blending alone barely moved the absolute lap.

The speed traces also showed that the simulated path was short. Between each pair of fixed position gates, I integrated car speed over time, took the median within each training set, then the median across sets. That raised the modelled distance from **4,567.5 to 4,622.7 m**. The largest addition was about 26 m through T10–T12. T1–T3 gained 12.5 m. The solver now uses the measured segment distances for acceleration, braking, grade and energy as well as time.

Distance explained part of the gap. I fitted one smoothly interpolated curvature multiplier per corner to the remaining training-section time and corner minimum-speed errors after accounting for team, fuel and tyre age. The largest increases in effective curvature were about 30% at T2 and 31% at T8. These parameters describe the corner demand seen by the point-mass model. Telemetry alone cannot separate a different driving line from grip utilisation or race management.

| Model stage | HAM 44 prediction | Held-out driver lap MAE | Held-out stint lap MAE |
|---|---:|---:|---:|
| Original team-fitted sim | 79.475 s | 2.747 s | 2.909 s |
| Previous S6/S7 | 78.556 s | 2.468 s | 2.230 s |
| Trained tyre blend with S7 brakes | 78.602 s | 2.483 s | 2.264 s |
| Blend and measured distances | 79.659 s | 1.408 s | 1.239 s |
| **Revised, with corner-speed fit** | **80.585 s** | **0.828 s** | **1.025 s** |

Path length added 1.057 s to Hamilton's prediction after blending. The effective curvature fit added another 0.927 s. Those are controlled changes to the simulator. They do not identify how much Hamilton personally changed line or grip in each corner.

## Held-out checks and remaining errors

The rerun used the same 523 training laps, 282 laps from six held-out drivers and 223 laps from 14 held-out final stints. The lap manifest matched the previous run byte for byte. Every previous model's lap, corner, braking-window and stint-change prediction reproduced to numerical precision. The revised model reduced lap MAE for **all six drivers and all 14 final stints** compared with S6/S7. Mean signed error remained 0.345 s fast on the drivers and 0.143 s fast on the final stints. This is a repeat comparison on one Barcelona race. Hamilton’s lap served as a diagnostic example, and all numerical parameters came from the training laps.

| Mean absolute error | Unseen drivers, S6/S7 → revised | Final stints, S6/S7 → revised |
|---|---:|---:|
| Early-to-late full-lap change | 0.590 → 0.590 s | 0.662 → 0.693 s |
| T10 traversal time | 0.116 → 0.095 s | 0.167 → 0.128 s |
| T5 traversal time | 0.109 → 0.209 s | 0.088 → 0.243 s |
| T12 traversal time | 0.111 → 0.265 s | 0.148 → 0.338 s |
| Brake work outside the S7 bounds | 0.138 → 0.152 MJ | 0.130 → 0.137 MJ |

**T13–T14 is the largest remaining source of excess speed.** The revised model gained 0.653 s there on Hamilton and 0.597 s per held-out lap across the field. Errors with opposite signs elsewhere partially cancel it. Whole-lap accuracy also improved more than the individual T5 and T12 gate times. The measured brake-work magnitudes got slightly worse, although the model recovered the decisive T10-versus-T7 work ordering on 185/185 matched driver-holdout laps and 151/153 matched stint-holdout laps.

## Which race conditions changed the result?

Each run starts from the same revised path. For the weather checks, the other weather inputs stay at their session medians. A positive time change means the simulated Hamilton lap got slower.

| Single change | HAM 44 change (s) | Unseen driver lap error (s) | Final stint lap error (s) |
|---|---:|---:|---:|
| Revised path baseline | 0.000 | 0.828 | 1.025 |
| Air temperature | −0.044 | 0.819 | 1.012 |
| Air pressure | 0.000 | 0.829 | 1.026 |
| Humidity | −0.003 | 0.829 | 1.024 |
| All weather inputs | −0.041 | 0.820 | 1.012 |
| Corner traffic | −0.195 | 0.823 | 0.967 |
| Within-lap fuel burn | −0.024 | 0.833 | 1.018 |
| Deployment power limit | −0.027 | 0.832 | 1.021 |
| Rear-axle recovery limit | +0.705 | 0.888 | 1.402 |
| Front-disc cooling | 0.000 | 0.828 | 1.025 |
| All changes together | +0.432 | 0.889 | 1.262 |

Restricting regeneration to the rear share cut Hamilton’s modelled harvest from 5.490 to 3.648 MJ in isolation. The lap-neutral deployment strategy consequently supplied less electrical acceleration. Hamilton was clear at all 14 corners, so traffic made his lap quicker relative to the original calibration’s training reference. Cooling tracks disc heat without a fitted fade law, which accounts for its zero timing effect.

The training laps put the previous race sim roughly 0.50 s slow from the timing line to T1 braking and 0.23 s slow on the back straight (median section errors). A first fit varied straight-mode drag and braking utilisation together. It reduced timing error but increased final-stint brake-work error to 0.146 MJ and was discarded. The published fit retains every braking segment's entry speed, exit speed and wheel work. Within powered straight-mode runs it solves forward under traction, existing drive power and electrical limits, then limits speed to what can coast back to the required boundary. Surplus recovery can be curtailed to preserve the original lap-end battery balance.

The 523 training laps selected 0.56 m² from nine effective powered-straight drag areas between 0.48 and 0.80 m². It is a shared calibration parameter. Actual team drag, engine maps and deployment schedules remain unresolved. This is a repeated development comparison on the same Barcelona race.

| Outcome | Previous race | Corrected race |
|---|---:|---:|
| Hamilton lap 44, observed 80.122 s | 81.017 s | 80.645 s |
| Lap MAE, 282 driver holdout laps | 0.889 s | 0.824 s |
| Lap MAE, 223 final-stint holdout laps | 1.262 s | 1.081 s |
| Brake-work interval error, 708 driver windows | 0.1448 MJ | 0.1448 MJ |
| Brake-work interval error, 570 final-stint windows | 0.1274 MJ | 0.1274 MJ |

The backtest writes every isolated prediction to `condition_laps.csv`, the comparison to `condition_summary.csv`, and the training selection to `training_race_fit.csv`. The default `barca-lap` runs the corrected replay. Use `--model race` for the previous race replay or `--model fixed` for the revised path.

## Held-out final-stint pace

The corrected physical replay adds a median 0.143 s over the revised path on the 223 final-stint laps. Some section errors cancel on the lap clock. The corrected replay is 0.503 s fast through T13–T14 and 0.178 s slow down the back straight on average. The revised path was 0.638 s fast and 0.129 s slow in those sections. The path model won on whole-lap MAE, while the corrected replay already tracked early-to-late changes more closely.

The new expected lap time adds a training-fitted correction to the corrected replay. The regularised regression fits the difference between official and physical lap time on 523 training laps, using tyre age, compound, opening versus post-stop running, race progress and driver. For a new driver the individual terms are zero. Age and race-progress adjustments stop growing at their training limits. Inputs to the base replay still include observed corner traffic, so the estimate is conditional on those gaps. Individual tyre temperatures, tyre management and deployment commands are unobserved. The clock correction describes how cars paced these laps. The physical trace supplies section times, speed, energy and braking.

| Mean absolute error | Revised path | Corrected race | Expected pace |
|---|---:|---:|---:|
| 282 laps of six held-out drivers | 0.828 s | 0.824 s | 0.691 s |
| Early-to-late change on 17 of their sets | 0.590 s | 0.728 s | 0.433 s |
| 223 laps on 14 held-out final sets | 1.025 s | 1.081 s | 0.819 s |
| Early-to-late change on nine final sets | 0.693 s | 0.655 s | 0.569 s |

Four of nine final-set changes improved versus the corrected race replay. Lawson’s hard-set change moved from 2.016 to 1.165 s against 0.683 s measured. Colapinto moved from 2.018 to 1.136 s against 0.439 s. Leclerc went the other way, from 1.453 to 0.889 s against 1.926 s. Final-set change uses the last-third median minus the first-third median, with at least three green laps in each. The shared physical brake-work error was 0.1448 MJ on 708 driver windows and 0.1274 MJ on 570 final-stint windows.

Within training, withholding the last available earlier set for one driver at a time reduced change error from 0.859 to 0.475 s. Withholding all those sets simultaneously increased it from 0.859 to 1.119 s. The latter leaves fewer examples of post-stop running. These checks refit the pace layer conditional on the full training physics. The published external holdouts are the original development benchmark from this race.

The backtest writes the frozen pace coefficients to `stint_pace.json`, internal grouped checks to `training_pace.csv`, individual pace predictions to `lap_predictions.csv` and matched changes to `stint_changes.csv`. The largest physical section timing errors are T13–T14 (0.503 s MAE) and the start to T1 braking (0.443 s). The largest section change errors are T1–T3 (0.153 s) and T5–T6 (0.122 s). `final_sections.csv` gives both rankings and the recorded speeds and pedal shares for supported gate passages. Timing gates can still be supported when speed or pedals are missing.

## Race-control and straight-line revision

The tables above describe earlier releases. Barcelona race control used “VSC DEPLOYED” twice, on leader
laps 41 and 63. The current filter intersects each driver's timed lap with deployment through the
track-wide green or clear signal. “VSC ENDING” leaves the restriction in force. As a result, 3 of the
previously scored 282 unseen-driver laps and 19 of the 223 final-stint laps drop out. All 523 training
laps and the driver and stint assignments match release `9bc83a4`. Hamilton's lap 44 is fully green.

The preceding straight solver accelerated and then coasted to meet local speed caps, producing repeated
zero-drive segments on the main straight. The revised solver applies a smooth kinetic-energy gain over
each continuous powered section, including a run across the finish line. It reduces the amplitude for
the whole run until it fits grip and power limits, preserves the endpoint speeds and avoids reversing
an existing acceleration. The drag fit and whole-lap pace correction use only training laps.
The accelerator chart displays the recorded pedal. A separate simulated series reports wheel demand
as a percentage of available power. That quantity can fall while the recorded pedal stays fully open.

The previous release's held-out physics and pace clocks are frozen in `bench/barcelona_9bc83a4.csv`.
The backtest joins them by driver number, lap, stint and assignment, then recomputes all four clocks
on the surviving 279 driver laps and 204 final-stint laps, including early-to-late thirds. Open
**Tyres & brakes → Previous release on the same green laps** in the debrief for the comparison.

## Reproduce

With session 11307 ingested, the frozen-model replay and comparison run from the repository root.

```sh
.venv/bin/parc-ferme barca-backtest
.venv/bin/parc-ferme barca-lap --driver HAM --lap-number 44 --tyre-age 2
.venv/bin/parc-ferme barca-lap --driver HAM --lap-number 44 --tyre-age 2 --model s6-s7
.venv/bin/python docs/s6-s7-barcelona/lap_time_budget.py
```

The backtest writes the shared predictions, section gate coordinates, fitted lengths and curvature factors to `reports/11307/lap_backtest/`. The budget script writes `time_budget.csv` there and regenerates the figure. In a replay trace, `distance` identifies the original map position for matching telemetry. `driven_distance_m` and `path_step_m` give the corrected travel distance.
