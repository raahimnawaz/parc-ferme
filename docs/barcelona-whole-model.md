# The whole model on Barcelona's real road

The model searched for its own line on the [surveyed road](barcelona-road.md), with the battery power, pedal and drivetrain
losses [measured from the field](barcelona-exits.md) switched on. Corner exits and the lap time come much closer to the real
cars. With one start for its line search it **misses the rule**: the slowest speed in each corner comes out no closer than
today's model, because at T14 the search gets stuck on a line about 0.4 s slower than the one real cars drive. **With a
[second start](#the-search-with-a-second-start) it passes.** The surveyed road alone [passes too](barcelona-road.md#the-test).

All of it is off by default, because switching it on moves every published number for this race.

## The test

The rule was set before the run: over eight draws of the line search, a lower mean miss than now on both sets of laps kept
out of the fit, and better on at least 6 of 8 draws in each. The miss is the RMS error of the slowest speed at nine corners.
Grip and downforce are refitted to the training laps in every case. The road comes from surveys, and the driving from the
training laps' pedal and acceleration, not from corner speeds or lap times. The two cases with it use the
[drag area read with its losses](straight-mode-drag.md), 0.98 m² with the wings open.

| | Now | Real road | Measured driving | Both | Both, second start |
|---|---|---|---|---|---|
| Slowest-point miss, unseen drivers [km/h] | 7.02 | **5.74** | 8.15 | 7.21 | **4.55** |
| Slowest-point miss, final stints [km/h] | 8.65 | **7.06** | 9.55 | 8.61 | **6.64** |
| Draws better than now, of 8 | | 7 and 7 | 2 and 2 | 3 and 4 | 8 and 8 |
| Miss 100 m past the apex, unseen drivers [km/h] | 29.5 | 32.8 | 8.4 | 12.6 | **7.0** |
| Miss 100 m past the apex, final stints [km/h] | 26.9 | 30.0 | 7.2 | 10.5 | **5.6** |
| Lap [s]. The unseen drivers' median is 83.6 | 77.6 | 78.4 | 80.8 | 80.7 | 83.7 |
| Tyre grip ([published](barcelona-road.md#published-ranges-for-grip-and-downforce) 1.45–1.80) | 1.81 | 1.63 | 1.77 | 1.59 | 1.39 |
| Downforce area [m²] (published 3.2–4.3) | 2.52 | 3.41 | 2.60 | 3.73 | 4.06 |

Run it with `python -m parc_ferme.bench.road OUT` ([every draw and corner](barcelona-road.csv)).

| Slowest-point error, unseen drivers [km/h] | T1 | T3 | T4 | T5 | T7 | T9 | T10 | T12 | T14 |
|---|---|---|---|---|---|---|---|---|---|
| Now | +11.0 | −1.1 | −4.7 | −5.2 | +4.1 | −0.5 | −3.7 | −6.7 | −12.5 |
| Real road | −5.8 | +0.8 | −2.3 | −1.4 | +1.9 | −0.5 | −3.7 | +8.8 | −12.0 |
| Both | −6.3 | +5.5 | +2.5 | +0.6 | +0.4 | −1.4 | −1.1 | +6.1 | −18.1 |
| Both, second start | +4.9 | +2.5 | +0.6 | −4.2 | −1.8 | −6.9 | −3.8 | −0.9 | −7.9 |

With one start, on the other eight corners, the two together miss by 4.1 and 4.6 km/h, against 5.8 and 6.9 now, and are
better on all 8 draws of both sets. That describes the result; it is not a pass, because T14 was left out after it failed.

![Real and modelled speed through nine corners](barcelona-whole-model.png)

The slices behind this figure are in [barcelona-road-slices.csv](barcelona-road-slices.csv).

## The search with a second start

The search now also starts from a line whose curvature is spread evenly. It keeps the quicker pieces of the two lines it
finds, by the model's own clock, and searches once more. The same test under the same rule, written before the run, gives
the last column above: closer on both sets of laps, on all eight draws. T14 goes from 18 km/h too slow to 8.

- **It doesn't rest on T14.** Without that corner it misses by 3.9 and 5.6 km/h, against 5.8 and 6.9 now. On the final
  stints that is worse than with one start, 4.6.
- **Its tyre grip is 1.39, under the published 1.45.** The field held back more in this race than at [any other
  circuit](circuits.md#the-test), and the fit reads that as less grip. [The season car](season-car.md), fitted to practice
  at 19 circuits, gets 1.72.
- **These laps had been read before.** The second start was proposed after seeing T14 fail on them. The clean test is on
  [18 other circuits' races](season-car.md#result): there these lines and measured driving take Barcelona's car from a
  miss of 14.7 km/h to 10.3, with its grip and downforce left alone.

Every draw and corner is in [barcelona-second-start.csv](barcelona-second-start.csv).

## T14: the search gets stuck

Real cars hold a radius of 110–117 m for about 100 m through T14. The model's line tightens to 95 m in the middle. Put the
real cars' path into the model's own line at T14 only, and the same car is quicker on all eight draws:

| T14, same car on the same road | The model's line | The real cars' path |
|---|---|---|
| Tightest radius | 95 m | 110 m |
| Slowest speed. Real cars: about 210 km/h | 194 km/h | 220 km/h |
| Lap time | | 0.36–0.48 s quicker |

So the model has no reason to prefer the tight line. It never finds the other one. The search starts from the line of least
total curvature. That line and the real path have the same total within 1%, but it packs the turning into a tight middle.
The search then moves one point at a time, and no short chain of small gains leads from one shape to the other. Changing the
search at T14 only, on all eight draws:

| Search at T14 | Lap time gained, mean [s] | Slowest speed [km/h] |
|---|---|---|
| The same search again | −0.04 | 190 |
| Smaller steps, down to 1 cm | 0.00 | 192 |
| Wider moves with small steps | 0.22 | 204 |
| **Start from a line with its curvature spread evenly** | **0.51** | 223 |
| Start from the real cars' path | 0.19 | 205 |

The even start is the line with the least curvature to the eighth power, instead of squared, so no part of a corner is much
tighter than the rest. It uses only the white lines, and gains 0.36–0.65 s on every draw without being shown where real cars
drive. The real cars' path gains less as a start: for about 100 m it runs up to 0.3 m nearer the white
line than the search allows, and trimming it leaves a kink that costs 0.6 s before the search begins.

The search's own start isn't the smoothest line either. It is one solve from the timing feed's path, which hugs the inside
of [hairpins elsewhere](circuits.md#the-test). Solving it to the end helps T14 without freeing it: the same car goes from
26 to 19 km/h too slow there on the measured road. Its lap is quicker on all eight draws, by 0.24 s on average.

The search did the same on the old road, where [an earlier step](barcelona-energy-split.md#6-a-global-line-search) found it leaves
T14 on its starting arc on every draw. The quicker line a global search found there matched the drivers' corner speeds worse at
other corners, so a better search wasn't sure to pass here.

**What T14 is worth:** with the real cars' path there and grip refitted, the miss falls to 4.4 km/h on unseen drivers and
6.2 on final stints. That beats the model now on all eight draws of both, with grip at 1.61 and downforce area at 3.27 m²,
both inside the published ranges. The tight line had also been bending the car. This isn't a pass either: the path came
from the photo, and it was tried after the test.

The real cars' path is the smoothest line within 1 m of the rubber on the [aerial photo](barcelona-road.md#what-was-measured).
At the other six corners where the rubber is clear, it gains the model 0.13 s at T3, 0.06 s at T7 and nothing at the rest.

## T12: not the line

On the rubber line the model is still 11–14 km/h too fast at T12. Real cars stay at 107–114 km/h from 24 m before the
apex to 24 m after it. The model is slowest 22 m before the apex, and from 30 to 90 m after it is about 20 km/h quicker. The
cause isn't known.

## Held near the rubber all the way round

Measured driving, grip refitted, and the smoothest line within 0.3, 0.6, 1.0 or 1.5 m of the rubber. T9 and T10 are left out
because the rubber there is too faint to follow.

| | Now | On the rubber |
|---|---|---|
| Slowest-point miss at seven corners, unseen drivers [km/h] | 7.8 | 5.0–8.1 |
| The same, final stints [km/h] | 9.3 | 4.5–8.0 |
| T14 error [km/h] | −12.5 | −6.3 to −2.4 |
| T12 error [km/h] | −6.7 | +11.0 to +14.3 |

## Known errors

- **T14's line**, as above. The search with one start draws every published line, and T14 isn't alone: at the other
  circuits it stops short at 16 of the 37 corners taken over 160 km/h ([every circuit](circuits.md#result)).
- **T12** is 6 km/h too fast at its slowest point and 20 too fast 100 m past the apex.
- **The model's slowest point comes 15–36 m too early** at every corner. Little of it is the data's timing: the feed's
  speeds run 0.04 to 0.09 s behind its positions here, depending on how it is measured, or 2 to 5 m at 200 km/h. On the
  rubber line the model is still 9 m early or more at T1, T4, T5, T7 and T12, so the line explains only part of it.
- **The lap is 2.9 s quicker than the unseen drivers' median.** Some of that is traffic, lifting and tyre saving, which the
  model doesn't have. How much isn't measured.
- **The battery doesn't balance.** The lap spends 6.9 MJ and recovers 4.2, because it charges only under braking and real cars
  must also charge on part throttle ([why](barcelona-exits.md#where-the-battery-energy-comes-from)). The scores don't hang on
  the drag: from 0.65 to 0.98 m², on the same lines, unseen drivers' slowest points miss by 7.0–7.2 km/h and their exits by
  12.1–12.6.

The T14, rubber, clock and drag checks were one-off scripts and aren't part of the bench. All but the clock check were run on
the lines in the table above.

The known errors above are for the model with one start.
