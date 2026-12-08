# Barcelona energy split

Are the revised path's fast-corner bias and its main-straight deficit one battery-allocation error? This page records the tests on branch `energy-split` in order. Every figure is measured on the S1 track, and estimates are marked as such. Line-dependent figures are given over the eight line-search draws (the page's sweep order and seeds 1–7). Draw 0 is the page's.

## Starting point

The revised path and the race-conditions replay both deploy the MGU-K only below a threshold speed v*, set so that each lap spends what it harvests. They differ in what they harvest. The revised path recovers energy from all of the car's braking. The race replay recovers only the rear axle's share, the axle the MGU-K drives, with the 55% front braking share it assumes.

| Draw 0, first 120 unseen-driver laps | Revised path | Race-conditions replay | Drivers |
|---|---:|---:|---:|
| Harvested and deployed per lap | 6.31 MJ (5.78–6.71) | 4.00 MJ (3.80–4.20) | |
| v*, median (range) | 270 km/h (256–289) | 236 km/h (232–244) | |
| Deployed from the line to Turn 1 braking | 0.00 MJ | 0.00 MJ | |
| Deployed on the approach to Turn 4 and the run to the finish | 0.20 MJ | 0.00 MJ | |
| Deployed through Turns 13–14 | 1.32 MJ | 0.58 MJ | |
| Speed at the line | 293 km/h | 282 km/h | 301 km/h |
| Time error, line to Turn 1 braking | +0.39 s | +0.53 s | |
| Time error, Turns 13–14 | −0.63 s | −0.48 s | |

Through Turns 13–14 the drivers are at full throttle only 41% of the time. Over the eight draws:

| Mean signed error, unseen drivers | Revised path | Race-conditions replay |
|---|---:|---:|
| Whole lap, 279 laps | −1.16 s (−1.30 to −1.04) | −0.20 s (−0.31 to −0.09) |
| Line to Turn 1 braking | +0.27 s | +0.44 s |
| Approach to Turn 4, Turn 9 and Turns 13–14 | −1.11 s (−1.19 to −1.01) | −0.80 s |
| T1–T3, T4, T5–T6, T7–T8 and T10–T12 | −0.11 s | +0.03 s |
| Back straight and run to the finish | −0.21 s | +0.13 s |

Each section row averages that section over its own timed laps.

**Most of the revised path's fast bias is the amount of energy, not where it goes.** Adding only the rear-axle recovery limit to the revised path moves its unseen-driver bias from −1.16 to −0.24 s over the eight draws (−0.35 to −0.13 s), and its final-stint bias from −0.34 to +0.58 s (−0.39 to +0.53 s over all 214 final-stint laps the backtest scores, not only the 195 the release scored). On Hamilton's lap 44 on draw 0 it cuts the energy spent from 5.99 to 3.84 MJ and adds 0.93 s. What is left in the race replay still has the allocation pattern: slow on the main straight (+0.44 s), fast through Turns 13–14 (−0.44 s) and Turn 9 (−0.22 s), where it deploys, and on the approach to Turn 4 (−0.14 s), where it doesn't.

## 1. What the clocks add over a naive clock

The naive clock puts each lap at the mean of the driver's earlier green laps on the same tyre set. A set's first lap takes the previous set's mean, and a driver's first green lap of the race gets no forecast. It is scored on the held-out laps the `9bc83a4` release also scored (279 unseen-driver laps and 195 final-stint laps), less the six unseen drivers' first green laps. That leaves 273 and 195 laps, and every clock below is scored on those same laps. The backtest now writes the naive clock beside the others in `lap_predictions.csv`.

| Mean absolute lap-time error | Unseen drivers, 273 laps | Final stints, 195 laps |
|---|---:|---:|
| Naive clock | 0.610 s | 0.817 s |
| Expected pace | 0.691 s (0.685–0.701) | 0.522 s (0.519–0.524) |
| Race-conditions replay, equal to the corrected replay on every draw | 0.903 s (0.889–0.921) | 0.835 s (0.789–0.888) |
| Revised path | 1.294 s (1.218–1.387) | 0.677 s (0.663–0.703) |
| Release `9bc83a4`, expected pace / physics | 0.637 / 0.776 s | 0.477 / 0.815 s |
| Each stint's own mean, known in hindsight (not a forecast) | 0.504 s | 0.675 s |

Ranges are over the eight draws. The naive clock and the release don't depend on the line. Scoring only laps with an earlier lap on the same set (262 and 182 laps) gives 0.575 and 0.740 s for the naive clock, against 0.687 and 0.509 s for expected pace, and nothing below changes.

**On final stints the clocks add the stint's shape.** Expected pace beats the naive clock on 12 or 13 of the 13 final stints on every draw. The revised path, which fits nothing to lap time, beats it on 9 or 10. Most of the gain is inside the stint: after each stint's mean error is removed, expected pace misses by 0.45 s and the naive clock by 0.72 s. A flat clock that knew each stint's mean in advance would still miss by 0.675 s, because lap times move with fuel, tyres and traffic through a stint. The physics carries that movement and the naive clock can't.

**On unseen drivers the naive clock leads because of one driver.** Expected pace runs slow on Hülkenberg's 24 laps, by 1.69 s on average, where the naive clock misses by 0.53 s. On the other five drivers (249 laps) expected pace is ahead, 0.595 s (0.592–0.599) against 0.618 s, and it beats the naive clock on three or four of them depending on the draw. On draw 0 the corrected replay already runs 1.02 s slow on Hülkenberg's laps, and the stint-pace term adds 0.67 s. The release missed him by 1.70 s too. Why the replay runs slow on him isn't checked here.

**The physics gets the shape right and the level wrong.** Each clock's error splits into its mean on each stint and the rest. The first column is that per-stint mean's size, averaged over laps.

| Unseen drivers, 273 laps | Mean error per stint | Error within the stint |
|---|---:|---:|
| Naive clock | 0.396 s | 0.431 s |
| Expected pace | 0.586 s (0.578–0.603) | 0.351 s (0.349–0.353) |
| Race-conditions replay | 0.834 s (0.819–0.850) | 0.391 s (0.388–0.396) |
| Revised path | 1.201 s (1.125–1.297) | 0.369 s (0.363–0.372) |

Every physics clock follows the laps within a stint better than the naive clock does. On drivers it hasn't seen, it lacks the level, which the naive clock reads off the driver's own laps. For the revised path the level error is mostly its fast bias, −1.15 s on these laps (−1.29 to −1.03 s over the draws). Most of that bias is the energy it recovers from front-axle braking (see the starting point).

## 2. The same energy, moved to the straights

The race replay deploys the MGU-K at the full speed cap wherever the car is below v*, anywhere on the lap. This test lets it deploy only inside the four straight-mode zones, under the same speed cap. The zones are the main straight, Turn 3 to Turn 4, Turn 5 to Turn 7 and Turn 9 to Turn 10, each running from 60 m past one apex to 150 m before the next. Each lap's total is held at what the race replay deployed on that lap, 4.04 MJ on average (3.96 to 4.17 over the draws), and v* is re-solved to spend exactly that. Nothing is fitted to lap time. Every lap the release scored is replayed on all eight draws, and the unchanged replay matches the backtest's race replay exactly on every lap and section. `python -m parc_ferme.bench.energy_split OUT BACKTEST ...` runs it on saved backtest folders. The lap sim now takes a per-segment deployment map and a fixed budget; with neither, the backtest's output is unchanged byte for byte.

| Unseen drivers, 279 laps | Race-conditions replay | Same energy, straights only |
|---|---:|---:|
| v*, median | 239 km/h | 314 km/h |
| Speed at the line (drivers 301 km/h) | 283 km/h | 314 km/h |
| Deployed through Turns 13–14 | 0.68 MJ | 0.31 MJ |
| Deployed on the run to the finish | 0.00 MJ | 0.69 MJ |
| Error, line to Turn 1 braking | +0.44 s (+0.43 to +0.45) | +0.02 s (−0.00 to +0.03) |
| Error, Turns 13–14 | −0.44 s (−0.48 to −0.42) | −0.14 s (−0.17 to −0.12) |
| Error, run to finish | +0.05 s | −0.15 s |
| Error, main straight from Turn 14's exit to Turn 1 braking (252 laps) | +0.49 s | −0.14 s |
| Error, Turn 9 | −0.22 s | −0.06 s |
| Error, approach to Turn 4 | −0.14 s | −0.39 s |
| Error, back straight | +0.08 s | −0.27 s |
| Error, T1–T3 | +0.01 s | +0.16 s |
| Error, T5–T6 | −0.02 s | +0.25 s |
| Error, T7–T8 | −0.04 s | +0.31 s |
| Error, T10–T12 | +0.00 s | +0.14 s |
| Error, T4 | +0.08 s | +0.08 s |
| Sum of the eleven sections' absolute errors | 1.53 s | 1.96 s |
| Error, whole lap | −0.20 s (−0.31 to −0.09) | −0.05 s (−0.16 to +0.14) |
| Mean absolute error, whole lap | 0.901 s | 0.893 s |

Errors are mean signed errors, each section over its own timed laps. Speeds and energy are means over laps and draws.

**By the brief's test, the main-straight deficit and the Turns 13–14 gain are one allocation error.** Moving the same energy shrinks both on every draw and in both held-out sets. On the final stints, line to Turn 1 braking goes from +0.43 to +0.02 s and Turns 13–14 from −0.34 to −0.02 s.

**The drivers don't deploy on the straights only.** The same move breaks the rest of the lap. Every corner section that loses deployment turns slow (T1–T3, T5–T6, T7–T8 and T10–T12, by 0.14 to 0.35 s), and every straight that gains it turns fast (approach to Turn 4, back straight, run to finish). Summed over the sections, the error grows from 1.53 to 1.96 s, and it grows on every draw. Counted from Turn 14's exit to Turn 1 braking, the main straight swings from 0.49 s slow to 0.14 s fast. The car crosses the line at 314 km/h, where the drivers do 301 and the race replay 283. The drivers sit between the two allocations. Compared with the race replay, they spend less through Turns 13–14 and carry more onto the main straight, but they still deploy out of the other corners. Working that allocation out by hand would fit deployment to the section times. S9's energy-optimal lap is the way to get it from physics. Step 3 tests a rival explanation: the exits are quick because nothing limits rear traction.

**For the same energy, the confined lap is 0.15 s slower.** The whole-lap error moves from −0.20 to −0.05 s on unseen drivers and from +0.48 to +0.63 s on final stints. The mean absolute error improves on unseen drivers on seven of the eight draws (0.901 to 0.893 s) and worsens on final stints on seven (0.835 to 0.914 s). That change is mostly the confined allocation's cost in time landing on each set's existing bias, so the lap error can't judge the allocation. The sections can.

**Confining deployment also recovers less.** The confined lap recovers 3.89 MJ against 4.04. It recovers more where it brakes off the straights it now deploys on, on the approach to Turn 4 and the back straight (by 0.08 and 0.05 MJ). It recovers less in T1–T3, Turn 9, T10–T12 and Turns 13–14 (by 0.05 to 0.08 MJ each), whose braking zones it now reaches from exits without deployment. So it spends 0.16 MJ a lap more than it recovers. A third replay that spends only what it recovers (3.88 MJ) moves no section by more than 0.04 s and the lap by 0.05 s, and changes nothing above. No lap leaves the 4 MJ battery window: the stored charge swings by at most 1.38 MJ in a lap, against 1.11 MJ for the race replay.

**What deployment doesn't explain in Turns 13–14.** After the move, the unseen drivers' laps are still 0.14 s fast there (the final stints' 0.02 s). On draw 0 the race replay reaches the section's entry gate, 151 m before Turn 13's apex, at 196 km/h, and 178 km/h with the energy moved. The drivers' speed trace gives 154 km/h. Speed may be changing fast at that gate, so a small offset between the position and speed feeds would move the observed figure. It isn't checked.

## 3. A rear-axle traction limit, without the relocation

The lap sim's car is a point mass: out of a corner it can push with all four tyres, up to whatever grip cornering leaves. The power unit drives only the rear axle. This test caps the drive force at what the rear axle can carry and leaves deployment as the race replay has it, anywhere below v*. The rear axle carries its share of the weight and of the downforce, plus the load the drive force itself moves rearward (centre-of-gravity height over wheelbase). Its friction circle also carries its share of the cornering force, which steady yaw balance puts at its share of the weight. It uses the team's fitted grip coefficient, the same as the front. The rear shares of the weight (0.54) and of the downforce (0.55) and the centre-of-gravity height (0.28 m) are estimates, the ones the experimental two-track car on branch `qss-mpcc` uses. The wheelbase is the rules' 3.4 m maximum (secondary source). The lap sim runs the limit only when a lap is given a `RearAxle` (`simulate(..., axle=RearAxle())`). Without one, the draw-0 backtest writes the same files as after step 1, byte for byte.

**The bench.** Before Barcelona, `python -m parc_ferme.bench.traction` runs the limit on a synthetic 3,060 m circuit with six corners of 25 to 250 m radius, turning 30° to 120°. Its pass conditions are that with the limit the drive force read back from the speeds never exceeds the rear axle's grip, that the limit binds somewhere, and that the energy-neutral lap still spends what it harvests. It passes.

| Synthetic circuit | |
|---|---:|
| Largest drive force read back, as a share of the rear axle's grip | 1 (to 1e-14) |
| Where the limit binds | 83 of 1,530 segments, 78 to 186 km/h |
| Largest demand the point-mass car makes of the rear axle, as a share of its grip | 1.58 (above 1 on 4.1% of the lap) |
| Speed above which power, not the rear axle, limits the drive on a straight in corner mode | 120 km/h on the engine, 175 km/h with the MGU-K |
| Cost at one fixed v* (deploying everywhere) | 0.64 s |
| Cost with v* re-solved to spend what the lap harvests | 0.30 s (0.27 to 0.39 s over the estimates' ranges) |
| Energy-neutral lap, spent minus harvested | 2e-10 MJ |

The ranges move each estimate alone: rear weight share 0.52 to 0.56, rear downforce share 0.50 to 0.60, centre-of-gravity height 0.25 to 0.32 m. Under the energy-neutral rule the limit costs half what it costs at a fixed v*, because the energy the exits can no longer use is spent higher up the straights (v* rises from 207 to 217 km/h).

A third pass condition was dropped after the first bench run and before any Barcelona replay with the limit: that at one fixed v* the limit only removes speed. It failed on 6 of the 1,530 points, which ended up faster with the limit by at most 0.0015 km/h. It tests the integrator, not the limit. Where the point-mass car rides its corner limit, cornering leaves it no grip to drive with, but a car just below that limit has some, growing with the square root of the gap. So a slightly slower entry to one explicit step can give a faster exit. The bench reports these points instead.

**Barcelona.** The replays are the same as in step 2: every lap the release scored, on all eight draws, nothing fitted to lap time, and the unchanged replay matching the backtest's race replay exactly on every lap and section. Each lap spends what it harvests, as the race replay does. A second run holds each lap at what the race replay deployed and moves no time below by more than 0.011 s.

| Unseen drivers, 279 laps | Race-conditions replay | With the rear-axle limit |
|---|---:|---:|
| v*, median | 239 km/h | 256 km/h |
| Deployed per lap | 4.04 MJ | 4.02 MJ |
| Speed at the line (drivers 301 km/h) | 283 km/h | 286 km/h |
| Error, line to Turn 1 braking | +0.44 s (+0.43 to +0.45) | +0.39 s (+0.38 to +0.41) |
| Error, Turns 13–14 | −0.44 s (−0.48 to −0.42) | −0.36 s (−0.40 to −0.33) |
| Error, Turn 9 | −0.22 s (−0.27 to −0.17) | −0.21 s (−0.28 to −0.17) |
| Error, approach to Turn 4 | −0.14 s | −0.16 s |
| Error, back straight | +0.08 s | +0.03 s |
| Error, run to finish | +0.05 s | +0.01 s |
| Error, T1–T3 | +0.01 s | +0.18 s |
| Error, T4 | +0.08 s | +0.13 s |
| Error, T5–T6 | −0.02 s | +0.30 s |
| Error, T7–T8 | −0.04 s | +0.19 s |
| Error, T10–T12 | +0.00 s | +0.29 s |
| Sum of the eleven sections' absolute errors | 1.53 s | 2.25 s |
| Error, whole lap | −0.20 s (−0.31 to −0.09) | +0.79 s (+0.66 to +0.96) |
| Mean absolute error, whole lap | 0.901 s | 1.109 s |

**The limit doesn't remove the exit gains.** It takes 0.09 s off the Turns 13–14 gain, a fifth of it, and nothing off Turn 9's, on every draw. The three fast sections together (approach to Turn 4, Turn 9 and Turns 13–14) go from −0.80 to −0.73 s. The main straight gains 0.05 s on every draw, a tenth of its deficit, and not from the limit itself. The limit keeps energy from the slow exits (0.29 MJ in T1–T3, 0.33 MJ in T10–T12), and the energy-neutral rule spends it higher up the speed range: v* rises by 17 km/h, and deployment grows on the back straight (+0.20 MJ), on the approach to Turn 4 (+0.09 MJ) and through Turns 13–14 (+0.28 MJ), which offsets part of the limit's effect there. On the final stints (195 laps) the pattern is the same. Turns 13–14 go from −0.34 to −0.25 s, Turn 9 stays at −0.12 s, the line to Turn 1 braking goes from +0.43 to +0.39 s, and the lap from +0.48 to +1.50 s.

**It breaks the sections the replay already had right.** The five slow-corner sections were within 0.08 s without it. With it, each is 0.13 to 0.30 s slow on every draw, and the lap turns 0.79 s slow on unseen drivers. The race replay's straight-mode drag is chosen by training-lap error from 0.6 to 1.0 times the nominal 0.80 m². It sits at the top, the nominal value, on all eight draws, so the limit wasn't tested against a drag that had absorbed a missing traction limit. Choosing the drag again with the limit on would move it down the grid and speed up the straights. That is a fit to lap time, which the brief rules out, and drag waits for the CFD surrogate, so it isn't run.

**The result doesn't hang on the estimates.** On draw 0, each estimate moved alone to the ends of its range:

| Draw 0, unseen drivers | Whole lap | Line to Turn 1 braking | Turns 13–14 | Turn 9 | Sum of section errors |
|---|---:|---:|---:|---:|---:|
| No limit | −0.09 s | +0.45 s | −0.44 s | −0.19 s | 1.49 s |
| Limit as built | +0.96 s | +0.40 s | −0.36 s | −0.19 s | 2.33 s |
| Rear weight share 0.52 / 0.56 | +1.02 / +0.90 s | +0.39 / +0.40 s | −0.36 / −0.36 s | −0.18 / −0.19 s | 2.40 / 2.26 s |
| Rear downforce share 0.50 / 0.60 | +1.38 / +0.72 s | +0.40 / +0.40 s | −0.27 / −0.39 s | −0.18 / −0.19 s | 2.49 / 2.18 s |
| Centre-of-gravity height 0.25 / 0.32 m | +1.10 / +0.78 s | +0.39 / +0.40 s | −0.34 / −0.38 s | −0.18 / −0.19 s | 2.42 / 2.20 s |

No setting takes the Turns 13–14 gain below 0.27 s or the main-straight deficit below 0.39 s, and every setting makes the lap and the sum of section errors worse. The setting that does most for Turns 13–14, the least rear downforce, makes the lap 1.38 s slow.

**The drivers' throttle agrees only in part.** The sim's throttle is the share of available power it uses, so where the limit binds it reads part throttle. The drivers' channel is pedal position, and an engine map can deliver less than full torque at full pedal in the low gears, so full pedal doesn't prove full power. This is a rough check (estimated).

| Time at 95% throttle or more, unseen drivers | Race replay | With the limit | Drivers |
|---|---:|---:|---:|
| T1–T3 | 15% | 4% | 8% |
| T5–T6 | 33% | 25% | 43% |
| T7–T8 | 36% | 18% | 21% |
| T9 | 32% | 22% | 31% |
| T10–T12 | 6% | 2% | 6% |
| T13–T14 | 52% | 36% | 42% |

In T7–T8 and Turns 13–14 the drivers spend less of the section at full pedal than the replay does, as a traction limit would make them, and in Turns 13–14 the limit overshoots. In T5–T6, Turn 9 and T10–T12 the limit moves the sim away from the drivers, who are at full pedal at least as often as the replay without it.

**Reading.** A rear-axle limit that shares the team's grip coefficient with the front axle is too tight out of the slow corners. Even at its tightest it leaves most of the Turns 13–14 gain and all of Turn 9's. Real rear tyres are wider than the fronts, which would give the rear axle more grip per unit of load than this model does (estimated, not tested). A per-axle tyre model is S8's job. Step 2's reading stands: the main-straight deficit and the Turns 13–14 gain move together when the energy moves, and barely when traction is limited. The limit stays off. `python -m parc_ferme.bench.energy_split` now also runs the `traction` and `traction_same_energy` replays, and reports each section's full-throttle share beside the drivers'.

## 4. The heavy-braking sections

Summed over the five heavy-braking sections (T1–T3, T4, T5–T6, T7–T8 and T10–T12), the revised path is 0.11 s fast on unseen drivers: −0.112 s (−0.167 to −0.075). This step breaks that down by corner and asks whether it comes from the brake utilisation, which the backtest fits to brake work and not to time, or from the wings, which the lap sim switches from straight mode to corner mode at once. `python -m parc_ferme.bench.braking_split OUT BACKTEST ...` replays every lap the release scored on all eight draws: the revised path as the backtest runs it, then with one thing changed. The changes are the utilisation at each step from 0.80 to 1.00, the wings closing over 0.2 s and over 0.4 s, and each of the race replay's six factors alone. Nothing is fitted to lap time, and the unchanged replays match the backtest's revised and race laps exactly on every lap. The bench also cuts each heavy-braking section at the corner apexes inside it, which puts each change on the run into a corner. Only the sim's time is cut there: a gate at an apex is too sensitive to where the line and the driven path part to time the drivers.

**The wings, closing over time.** The lap sim can now close the wings linearly in time from where the car leaves straight mode, at a zone's end or where it starts braking inside one, and open them at once when the car is back in straight mode (`simulate(..., wing_close_s=...)`). Braking moves where the closing starts, and the closing changes the braking, so the speeds and the wing openings are solved together. The rules cap the closing at 0.4 s (FIA Section C, front and rear wing adjuster systems). On a test stadium of two 1.2 km straights joined by 60 m hairpins, closing over 0.4 s moves each brake point 4 to 6 m earlier and costs 8.3 ms a lap at 0.5 m steps. Integrating the same two stops in time gives 8.8 ms: 4.4 ms and 5.8 m of extra braking distance per stop from 343 km/h. At Barcelona's 2 m steps the lap sim gives 7.9 ms on the stadium, so there it reads about 11% low (estimated from the stadium). Four passes between speeds and openings settle the lap: sixteen change the stadium lap by at most 0.014 ms. The closing is off by default, and without it the draw-0 backtest's outputs match those after step 1 byte for byte, apart from the run time stored with the fits.

| Mean signed error, revised path | Unseen drivers | Final stints | Final stints minus unseen drivers |
|---|---:|---:|---:|
| T1–T3 | −0.011 s | +0.132 s | +0.143 s |
| T4 | +0.070 s | +0.146 s | +0.076 s |
| T5–T6 | −0.105 s | −0.022 s | +0.083 s |
| T7–T8 | −0.053 s | −0.028 s | +0.025 s |
| T10–T12 | −0.013 s | +0.147 s | +0.159 s |
| Sum of the five | −0.112 s (−0.167 to −0.075) | +0.375 s (+0.329 to +0.399) | +0.487 s (+0.471 to +0.504) |
| Whole lap | −1.158 s (−1.296 to −1.038) | −0.339 s (−0.460 to −0.230) | +0.819 s |

Each section averages over its own timed laps: 249 to 268 of the unseen drivers' 279, and 173 to 190 of the final stints' 195.

| Change in the error, unseen drivers | T1–T3 | T4 | T5–T6 | T7–T8 | T10–T12 | Sum of the five | Whole lap |
|---|---:|---:|---:|---:|---:|---:|---:|
| Utilisation +0.05 | −0.033 s | −0.012 s | −0.042 s | −0.014 s | −0.060 s | −0.161 s (−0.166 to −0.156) | −0.126 s (−0.131 to −0.120) |
| Wings closing over 0.4 s | 0.000 s | 0.000 s | +0.001 s | 0.000 s | +0.001 s | +0.002 s (+0.001 to +0.003) | −0.011 s (−0.018 to −0.005) |
| The same, at the revised lap's energy | 0.000 s | 0.000 s | +0.002 s | 0.000 s | +0.001 s | +0.003 s (+0.002 to +0.003) | +0.003 s (−0.001 to +0.005) |
| Rear-axle recovery alone | +0.012 s | 0.000 s | +0.074 s | +0.010 s | +0.001 s | +0.097 s (+0.085 to +0.114) | +0.915 s (+0.881 to +0.945) |

Each change is paired lap by lap. The utilisation row is half the change from 0.85 to 0.95. On the final stints each change is the same to within 0.001 s in every section and 0.004 s on the lap.

**Most of the 0.11 s is energy, in T5–T6.** Adding only the rear-axle recovery limit, the starting point's main change, takes the sum from −0.112 to −0.014 s (−0.074 to +0.025), and T5–T6 from −0.105 to −0.031 s. In T5–T6 the revised path, which recovers energy from all four wheels, deploys 1.42 MJ a lap, against 0.93 MJ with rear-axle recovery alone. Cut at the apexes, the limit's time lands on the runs from Turn 4's exit to Turn 5 (+0.013 s), from Turn 5 to Turn 6 (+0.048 s) and out of Turn 6 (+0.014 s). The race replay, which has the limit, is at +0.025 s (−0.035 to +0.064).

**The wings closing don't make it.** At the rules' 0.4 s the sum moves by +0.002 s, or +0.003 s with each lap held at the revised lap's energy, and no section moves by more than 0.002 s in either set. Over 0.2 s nothing moves by as much as 0.001 s. The fitted corner mode has a downforce area (ClA) of 2.56 to 3.09 m² on the eight draws, against 2.00 m² in straight mode, so a slow closing costs little grip. The longer braking recovers 0.04 MJ a lap more. The energy-neutral lap spends it on the straights, so the whole lap gets 0.011 s faster: 0.004 s from the line to Turn 1 braking, 0.004 s on the back straight, 0.003 s on the run to the finish and 0.002 s on the approach to Turn 4.

The closing changes the deceleration at speed far more than the time:

| Revised path, peak deceleration above 250 km/h | Into Turn 1 | Into Turn 4 | Into Turn 10 |
|---|---:|---:|---:|
| Wings switching at once | 4.23–4.52 g | 3.64–3.87 g | 3.83–4.07 g |
| Wings closing over 0.4 s | 3.87–4.10 g | 3.16–3.37 g | 3.35–3.52 g |

Each figure is the lap's largest deceleration above 250 km/h in the 400 m before the apex, averaged over a draw's first 40 unseen-driver laps. The ranges are over the draws. The drivers' peak deceleration flattens at about 3.5 g above 250 km/h ([Barcelona analysis](barcelona-analysis.md)). With the closing, the sim comes down to that plateau into Turns 4 and 10 and stays 0.4 to 0.6 g above it into Turn 1. The comparison is rough, because the drivers' figure isn't computed the same way (estimated). So the plateau is consistent with the wings closing over the rules' 0.4 s, and that closing is worth almost no time.

**The utilisation is too coarse to rule out, but it can't fit both sets.** One step of 0.05 moves the sum by 0.16 s on both sets, more than the whole 0.11 s, and brake work barely separates 0.85 from 0.90 (table below). The backtest picks 0.90 on draws 0, 1, 5 and 7 and 0.85 on the other four. The revised path's −0.11 s is the mean of the two: −0.03 s at 0.85 and −0.20 s at 0.90. So the unseen drivers alone can't show a utilisation error of this size. The final stints are slow in the same sections at every utilisation brake work allows: +0.46 s at 0.85 and +0.29 s at 0.90. A utilisation that zeroed the unseen drivers' sum, about 0.84 (estimated, by interpolation), would leave the final stints about 0.49 s slow (estimated). The final stints reach zero only at 1.00, where the unseen drivers are 0.49 s fast. Choosing the utilisation by time would be a fit to time, which the brief rules out, and it wouldn't give one value anyway.

| Brake utilisation | Brake-work error, training laps | Sum of the five, unseen drivers | Sum of the five, final stints | Whole lap, unseen drivers |
|---|---:|---:|---:|---:|
| 0.80 | 0.164 MJ | +0.163 s | +0.652 s | −0.936 s |
| 0.85 | 0.138 MJ | −0.027 s | +0.461 s | −1.090 s |
| 0.90 | 0.136 MJ | −0.196 s | +0.290 s | −1.223 s |
| 0.95 | 0.153 MJ | −0.349 s | +0.137 s | −1.342 s |
| 1.00 | 0.177 MJ | −0.486 s | −0.001 s | −1.447 s |

The brake-work error is the backtest's own loss: how far the sim's braking work falls outside the bounds the drivers' braking windows put on it, averaged per corner over the training laps, then over the draws. On each draw, 0.85 and 0.90 differ by 0.001 to 0.011 MJ.

**The two sets disagree by 0.49 s here, and no braking or energy change moves that.** Every utilisation, both wing replays and each race factor alone except traffic and weather leave the final stints 0.485 to 0.489 s slower than the unseen drivers over the five sections (0.47 to 0.51 over the draws). Weather alone takes the gap to 0.478 s, traffic alone to 0.384 s and the full race replay to 0.377 s. The traffic factor scales a corner's grip with the car's exposure to the car ahead, relative to the training laps. Here it slows the unseen drivers by 0.048 s and speeds the final stints by 0.055 s, so by its measure the unseen drivers' laps run in more traffic than the training laps and the final stints in less. Most of the gap is in T1–T3 (0.14 s) and T10–T12 (0.16 s). The whole lap's gap between the sets is 0.82 s. The sets differ in who drives and when: the final stints are the last stints of the drivers the backtest trains on, and the unseen drivers' laps are every lap of six drivers it doesn't train on. What makes the gap isn't tested here.

**T4 is slow and T7–T8 fast in both sets, in every replay.** Across all the replays, T4 is +0.04 to +0.09 s and T7–T8 −0.03 to −0.09 s on unseen drivers, and the final stints keep both signs. The two nearly cancel in the sum (+0.017 s). The energy moves them by 0.01 s at most, the wings by nothing, and the utilisation by about 0.01 s a step. They aren't explained here.

**The sim's braking time can't be checked against the pedal.** In every section the sim brakes for longer than the drivers press the pedal, by 0.3 s in T4 to 1.8 s in T1–T3. The sim counts any braking force at the wheels above 0.1 g, including what the MGU-K recovers, and the pedal channel misses deceleration on a lift with the MGU-K recovering (estimated). So the two aren't compared here. Timing each braking phase from the drivers' speed traces would fit the braking to time, which is the owner's call.

**Reading.** The 0.11 s isn't a braking error. Most of it is the energy the revised path recovers from the front axle and spends between Turn 4's exit and Turn 6's: with rear-axle recovery alone, the sum is −0.01 s. Closing the wings over the rules' maximum adds 0.003 s, though it brings the sim's peak deceleration at speed down to the drivers' plateau into Turns 4 and 10. The utilisation could hide an error this size, since brake work can't tell 0.85 from 0.90. But it moves both held-out sets together, and they disagree by 0.49 s in these sections whatever the braking or the energy. That gap, and T4 and T7–T8, stay open. The utilisation stays fitted to brake work, and the wings stay instant by default.

## 5. The leftover gaps at Turns 3 and 9

Two fast sections are left in the race replay that moving the energy doesn't explain. The approach to Turn 4, which starts 155 m past Turn 3's apex (the brief's T3), is −0.138 s (−0.154 to −0.120) on unseen drivers, with almost no energy deployed in it (0.002 MJ a lap). T9, from 95 m past Turn 8's apex to 100 m past Turn 9's, is −0.215 s (−0.271 to −0.167), with 0.21 MJ deployed. This step reports where they come from and changes nothing.

`python -m parc_ferme.bench.speed_profiles OUT BACKTEST ...` places the drivers' speed and throttle on each draw's line through the position feed and sets them beside the replays on a 5 m grid: from 100 m before Turn 3's apex to 80 m before Turn 4's, and from 25 m before Turn 6's apex to 125 m before Turn 10's. An apex here, as for the zones above, is the corner's marker in the timing feed's layout, placed on the line. The replays are the revised path, the race replay, the race replay's energy on the straights only (step 2), the race replay with the rear-axle traction limit (step 3), and the race replay with the curvature scale the path fit gave Turn 3, 7 or 9 set back to the line's own. Nothing is fitted, and the revised and race replays match the backtest's laps exactly. A lap enters the comparison where neither feed has a gap over 0.8 s along the stretch and the position never steps back by more than 1 m: at least 192 of the 279 unseen-driver laps through Turn 3 on every draw and 142 through Turns 7 to 9. On draw 0 two thirds of the laps left out are lost to gaps in the position feed. On those laps the race replay's errors are −0.136 s on the approach and −0.182 s in T9. At the six section gates inside the two stretches, the drivers' speeds read this way differ from the backtest's own gate speeds by 0.15 km/h or less on average, with a mean absolute difference of 0.2 to 0.9 km/h.

| Mean signed error, unseen drivers | Approach to T4 | T7–T8 | T9 | Back straight | Whole lap |
|---|---:|---:|---:|---:|---:|
| Revised path | −0.280 s | −0.053 s | −0.275 s | −0.124 s | −1.158 s |
| Race replay | −0.138 s | −0.040 s | −0.215 s | +0.076 s | −0.203 s |
| Its energy on the straights only | −0.391 s | +0.310 s | −0.055 s | −0.271 s | −0.048 s |
| With the rear-axle traction limit | −0.158 s | +0.186 s | −0.214 s | +0.033 s | +0.787 s |
| With Turn 3 on the line's own curvature | −0.127 s | −0.040 s | −0.216 s | +0.075 s | −0.141 s |
| With Turn 7 on the line's own curvature | −0.138 s | −0.565 s (−0.651 to −0.314) | −0.220 s | +0.076 s | −0.786 s |
| With Turn 9 on the line's own curvature | −0.139 s | −0.040 s | −0.324 s (−0.372 to −0.280) | +0.046 s | −0.353 s |

The last five rows change the race replay. Each section averages over its own timed laps, 265 to 267 of the 279.

**Both gaps are speed the sim brings into the section.** The race replay starts the approach to Turn 4 15.6 km/h faster than the drivers (14.1 to 17.0) and T9 26.1 km/h faster (20.8 to 27.5). Each error splits exactly into a part from the path's length and a part from its mean speed:

| Race replay, unseen drivers | Error | From the path's length | From the mean speed | Mean speed, drivers and sim |
|---|---:|---:|---:|---:|
| Approach to T4, 241 laps | −0.137 s | −0.012 s | −0.125 s (−0.141 to −0.107) | 254.6 and 262.1 km/h |
| T9, 246 laps | −0.209 s | −0.054 s | −0.155 s (−0.210 to −0.105) | 212.9 and 220.2 km/h |

These are the laps on which the drivers' speed trace covers the section. The fitted lengths are the training laps' medians, and the unseen drivers' speed traces run 0.89 m longer on the approach and 3.11 m (3.07 to 3.16) longer in T9. Integrated along the line, the race replay gains 0.120 s on the approach itself, where it deploys almost nothing, and 0.171 s from T9's start to Turn 9's apex, then gives 0.025 s back past the apex. This split along the line is estimated: it leaves out how much longer than the line each path runs. With the length parts it comes within 0.02 s of the sections' errors on the same laps.

| Unseen drivers, 192 laps or more | Turn 3's apex | +30 m | +60 m | +100 m | +155 m, approach starts | Turn 4 − 105 m, approach ends |
|---|---:|---:|---:|---:|---:|---:|
| Drivers | 191.6 km/h | 194.8 km/h | 201.0 km/h | 213.5 km/h | 231.6 km/h | 206.7 km/h |
| Drivers' throttle | 55% | 65% | 75% | 90% | 99% | 0% |
| Race replay | −5.0 | −2.0 | +7.1 | +16.1 | +15.6 | −2.0 |
| Its deployment | 0 kW | 28 kW | 66 kW | 271 kW | 4 kW | 0 kW |
| Its error since the last point, along the line (estimated) | | +0.011 s | −0.008 s | −0.037 s | −0.065 s | −0.120 s |
| Energy on the straights only | −5.0 | −2.0 | +4.1 | +15.0 | +20.6 | −2.0 |
| Rear-axle traction limit | −5.0 | −2.2 | +4.0 | +9.3 | +13.0 | −2.0 |
| Turn 3 on the line's own curvature | −7.3 | −4.3 | +4.8 | +14.1 | +14.4 | −2.1 |

Each speed is a mean over the laps, then over the draws. The replay rows give km/h above the drivers. The drivers' throttle is their pedal, and the sim's is the share of its available power it uses, so the two compare only at 0 and 100%.

**Out of Turn 3 the sim gains 18 km/h on the drivers in 70 m.** The race replay reaches Turn 3's apex 5.0 km/h slower than the drivers (4.1 to 5.8), with its minimum 6.5 km/h below theirs. From 30 to 100 m past the apex it goes from 2.0 km/h slow to 16.1 km/h fast, half of that by 60 m. Over that stretch the drivers are at 65 to 90% throttle, and they reach full throttle only about 150 m past the apex. The race replay itself uses only 31 to 61% of the power available to it from the apex to 60 m past it, so in the model grip, not power, sets how fast it gains there. Deploying before the zone opens adds about 3 km/h, because the engine alone can't use all of that grip. With its energy on the straights only, the sim deploys nothing before the zone opens 52 to 54 m past the apex, and at 60 m it is 4.1 km/h fast instead of 7.1. Inside the zone both replays deploy 270 to 340 kW by 100 m. The feed has no deployment channel, so how much of that the drivers match isn't known. Deploying more there, as the straights-only replay does, takes the sim to 20.6 km/h fast at the approach and −0.391 s on it. The traction limit takes 6.8 km/h off at 100 m and leaves 13.0 km/h at the approach, −0.158 s on it. The path fit barely touches Turn 3: its scale is 0.983 (0.962 to 0.992), and setting it back to 1 makes the apex 2.3 km/h slower and the approach 0.011 s less fast.

| Unseen drivers, 142 laps or more | T6 + 75 m, T7–T8 starts | Turn 7's apex | +60 m | Turn 8's apex | T8 + 95 m, T9 starts | Turn 9's apex | +60 m | +100 m, T9 ends |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Drivers | 244.2 km/h | 137.3 km/h | 142.2 km/h | 165.2 km/h | 217.4 km/h | 197.8 km/h | 206.4 km/h | 222.6 km/h |
| Drivers' throttle | 33% | 5% | 72% | 81% | 100% | 44% | 83% | 99% |
| Race replay | −26.0 | −21.3 | +26.9 | +30.5 | +26.1 | +5.6 | −5.6 | +5.3 |
| Its deployment | 0 kW | 0 kW | 350 kW | 253 kW | 19 kW | 0 kW | 81 kW | 293 kW |
| Its error since the last point, along the line (estimated) | | +0.350 s | +0.043 s | −0.113 s | −0.258 s | −0.171 s | +0.025 s | 0.000 s |
| Energy on the straights only | −26.0 | −21.3 | +12.1 | +7.8 | −6.4 | +5.6 | −7.0 | +4.6 |
| Rear-axle traction limit | −26.0 | −21.3 | +10.1 | +13.8 | +24.8 | +5.6 | −7.3 | −2.2 |
| Turn 7 on the line's own curvature | −4.0 | −2.3 | +37.9 | +37.4 | +27.2 | +5.6 | −5.6 | +5.2 |
| Turn 9 on the line's own curvature | −26.0 | −21.3 | +26.9 | +30.5 | +26.3 | +13.1 | +1.0 | +10.1 |

**Out of Turn 7 the sim gains 48 km/h on the drivers in 60 m.** The race replay reaches Turn 7's apex 21.3 km/h slower than the drivers, with its minimum 16.0 km/h below theirs. 60 m past the apex it is 26.9 km/h faster, at full throttle with 350 kW deployed, where the drivers are at 72% throttle. It takes Turn 8 30.5 km/h faster than they do (8.6 to 35.6) and starts T9 26.1 km/h fast. Deployment makes about 15 km/h of the 48. With the energy on the straights only, the sim still gains 33 km/h on the drivers in those 60 m, starts T9 6.4 km/h slow and leaves T9 at −0.055 s, but T7–T8 runs 0.310 s slow, as step 2 found. The traction limit leaves T9 at −0.214 s.

**The path fit hides Turn 7's exit by slowing Turn 7.** The fit tightens Turn 7 by a factor of 1.331 (1.181 to 1.375). With Turn 7 back on the line's own curvature, the race replay comes into Turn 7 within 4 km/h of the drivers, and its minimum is 1.5 km/h above theirs (−3.1 to +8.1) instead of 16.0 below. It is then 37.9 km/h fast 60 m past the apex, T7–T8 runs 0.565 s fast and the lap 0.786 s, while T9 barely moves. So on the line's own curvature the sim takes Turn 7 at the drivers' minimum speed, and the fit's extra 33% absorbs the sim's run out of it. Turn 9 works the same way on a smaller scale. The fit tightens it by 1.048 (1.006 to 1.082), which puts the sim's minimum 5.5 km/h below the drivers' (4.7 to 5.9) and holds T9 at −0.215 s instead of −0.324 s. The fit can do this because it weighs a corner's minimum speed against its sections' times ([lap-time budget](s6-s7-barcelona/lap-time-budget.md)).

**The line takes Turn 9 later than the drivers do.** The line turns tightest 28.0 m past Turn 9's apex (23.8 to 37.6), and the sim is slowest 30.6 m past it (26.2 to 41.6), with or without the fit's scale there. The drivers are slowest 9.7 m past it. So at the apex the sim is still off the throttle and 5.6 km/h faster than the drivers, who are back to 44% throttle, and it is slowest about 21 m after them. At Turn 7 the order is the other way round: the line turns tightest 12.9 m past the apex (10.7 to 13.7), the sim is slowest 14.5 m past it and the drivers 20.6 m. At Turn 3 all three fall 15 to 18 m before the apex on average. How much of T9's error the later corner makes isn't separated here.

**What the feed can't separate.** The position feed snaps every car onto one line, so it can't show where the drivers put the car across the track. Two readings fit both corners, and neither is tested here (estimated). The drivers' path may keep turning for longer past the apex than the line the search found, which keeps them on part throttle for 60 to 150 m. Or the field car may have more grip on these exits than the drivers use. Step 3's traction limit, a grip limit of the second kind, takes 7 to 17 km/h off the exits, but it leaves both gaps and makes the slow sections 0.13 to 0.30 s slow. A clock offset between the two feeds would shift every gate speed too. At the drivers' 5 m/s² on these exits, 0.1 s of offset is 1.8 km/h (estimated), far short of the 15.6 and 26.1 km/h gaps. The plan's joint-line bench (item 7) is the first step toward separating line from grip, and it waits for the owner's go.

**The car barely slows where the zones open.** Both zones open past the apexes: 52.0 to 53.6 m past Turn 3's and 53.5 to 55.8 m past Turn 9's over the draws. From 20 m before each opening to 60 m after it, the race replay's speed never falls by more than 0.3 km/h (Turn 3) or 0.6 km/h (Turn 9) between neighbouring 2 m points, and it gains 41 and 44 km/h across that stretch. On the lines of the straightening's first test (fcfa78e), the race car slowed in straight mode there while the drivers accelerated. On the S1 lines it doesn't.

**The final stints show the same pattern, with smaller gaps.** The race replay is −0.084 s (−0.099 to −0.068) on the approach to Turn 4 and −0.124 s (−0.177 to −0.078) in T9, and it starts them 12.4 and 24.1 km/h faster than the drivers. It reaches Turn 3's apex 7.2 km/h slow and Turn 7's 18.3 km/h slow, and it is 24.4 km/h fast 60 m past Turn 7's apex. With Turn 7 on the line's own curvature, T7–T8 runs 0.552 s fast. With Turn 9 on its own, T9 runs 0.233 s fast.

**Reading.** Neither gap is made in its own section. Both are speed the sim carries out of the corner before, and moving the energy accounts for only part of it. Out of Turn 3 it gains 18 km/h on the drivers in 70 m. The first 9 km/h, by 60 m, come on part power, and deploying before the zone opens adds about 3 km/h of them. Past the opening the feed can't say how the drivers' deployment compares with the sim's. Out of Turn 7 it gains 48 km/h in 60 m. Deployment makes about 15 km/h of that, and without it the sim reaches T9 slow, but then T7–T8 is 0.31 s slow. The path fit hides most of the run out of Turn 7 by making Turn 7 16 km/h too slow, and part of T9's by making Turn 9 5.5 km/h too slow. About 0.05 s of T9 is path length, and the line takes Turn 9 about 20 m later than the drivers, whose cost this step doesn't measure. Whether the drivers' path out of these corners or the field car's grip on the exits makes the difference is the line-versus-grip question that the feed can't answer. Nothing was changed.
