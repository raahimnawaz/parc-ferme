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

**Most of the revised path's fast bias is the amount of energy, not where it goes.** Adding only the rear-axle recovery limit to the revised path moves its unseen-driver bias from −1.16 to −0.24 s over the eight draws (−0.35 to −0.13 s), and its final-stint bias from −0.39 to +0.53 s. On Hamilton's lap 44 on draw 0 it cuts the energy spent from 5.99 to 3.84 MJ and adds 0.93 s. What is left in the race replay still has the allocation pattern: slow on the main straight (+0.44 s), fast through Turns 13–14 (−0.44 s) and Turn 9 (−0.22 s), where it deploys, and on the approach to Turn 4 (−0.14 s), where it doesn't.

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
