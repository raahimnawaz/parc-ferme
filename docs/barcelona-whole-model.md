# The whole model on Barcelona's real road

The model searched for its own line on the [surveyed road](barcelona-road.md), with the battery power, pedal and drivetrain
losses [measured from the field](barcelona-exits.md) switched on. Corner exits and the lap time come much closer to the real
cars. The slowest speed in each corner does not, so it **misses the rule** and everything stays off.

One corner decides that. At T14 the line search gets stuck on a line about half a second slower than the one real cars drive.

## The test

The rule was set before the run: over eight draws of the line search, a lower mean miss than now on both sets of laps kept
out of the fit, and better on at least 6 of 8 draws in each. The miss is the RMS error of the slowest speed at nine corners.
Grip and downforce are refitted to the training laps in every case. The road comes from surveys, and the driving from the
training laps' pedal and acceleration, not from corner speeds or lap times. The two cases with it use the
[drag area read with its losses](straight-mode-drag.md), 0.98 m² with the wings open.

| | Now | Real road | Measured driving | Both |
|---|---|---|---|---|
| Slowest-point miss, unseen drivers [km/h] | **6.40** | 8.44 | 8.19 | 8.31 |
| Slowest-point miss, final stints [km/h] | **8.14** | 9.47 | 9.63 | 9.64 |
| Draws better than now, of 8 | | 0 and 1 | 0 and 0 | 0 and 0 |
| Miss 100 m past the apex, unseen drivers [km/h] | 29.4 | 33.6 | **9.1** | 12.0 |
| Miss 100 m past the apex, final stints [km/h] | 26.8 | 30.8 | **7.7** | 10.0 |
| Lap [s]. The unseen drivers' median is 83.6 | 77.6 | 78.1 | 80.6 | 80.6 |
| Tyre grip ([published](barcelona-road.md#published-ranges-for-grip-and-downforce) 1.45–1.80) | 1.81 | 1.62 | 1.75 | 1.59 |
| Downforce area [m²] (published 3.2–4.3) | 2.47 | 3.52 | 2.72 | 3.78 |

Run it with `python -m parc_ferme.bench.road OUT` ([every draw and corner](barcelona-road.csv)).

| Slowest-point error, unseen drivers [km/h] | T1 | T3 | T4 | T5 | T7 | T9 | T10 | T12 | T14 |
|---|---|---|---|---|---|---|---|---|---|
| Now | +9.5 | −1.8 | −4.5 | −5.3 | +4.9 | −1.4 | −3.7 | −6.8 | −10.3 |
| Real road | −3.1 | +2.9 | +4.1 | −1.4 | +1.4 | +2.7 | −5.6 | +9.0 | −21.7 |
| Both | −3.0 | +7.2 | +3.2 | +2.1 | −1.0 | −1.7 | −1.7 | +5.8 | −21.7 |

On the other eight corners the two together miss by 4.3 and 4.6 km/h, against 5.6 and 6.9 now, and are better on all 8 draws
of both sets. That describes the result; it is not a pass, because T14 was left out after it failed.

![Real and modelled speed through nine corners](barcelona-whole-model.png)

The slices behind this figure are in [barcelona-road-slices.csv](barcelona-road-slices.csv).

## T14: the search gets stuck

Real cars hold a radius of 110–117 m for about 100 m through T14. The model's line tightens to 93 m in the middle. Put the
real cars' path into the model's own line at T14 only, and the same car is quicker on all eight draws:

| T14, same car on the same road | The model's line | The real cars' path |
|---|---|---|
| Tightest radius | 93 m | 110 m |
| Slowest speed. Real cars: about 210 km/h | 191 km/h | 220 km/h |
| Lap time | | 0.42–0.59 s quicker |

So the model has no reason to prefer the tight line. It never finds the other one. The search starts from the line of least
total curvature. That line and the real path have the same total within 1%, but it packs the turning into a tight middle.
The search then moves one point at a time, and no short chain of small gains leads from one shape to the other. Changing the
search at T14 only, on all eight draws:

| Search at T14 | Lap time gained, mean [s] | Slowest speed [km/h] |
|---|---|---|
| The same search again | 0.00 | 187 |
| Smaller steps, down to 1 cm | 0.07 | 190 |
| Wider moves with small steps | 0.35 | 204 |
| **Start from a line with its curvature spread evenly** | **0.51** | 214 |
| Start from the real cars' path | 0.54 | 218 |

The even start is the line with the least curvature to the eighth power, instead of squared, so no part of a corner is much
tighter than the rest. It uses only the white lines, and gains 0.36–0.65 s on every draw without being shown where real cars
drive.

The search's own start isn't the smoothest line either. It is one solve from the timing feed's path, which hugs the inside
of [hairpins elsewhere](circuits.md#the-test). Solving it to the end doesn't free T14: the same car goes from 26 to 24 km/h too
slow there on the measured road. Its lap is quicker on all eight draws, by 0.14 s on average.

The search did the same on the old road, where [an earlier step](barcelona-energy-split.md#6-a-global-line-search) found it leaves
T14 on its starting arc on every draw. The quicker line a global search found there matched the drivers' corner speeds worse at
other corners, so a better search isn't sure to pass here.

**What T14 is worth:** with the real cars' path there and grip refitted, the miss falls to 4.4 km/h on unseen drivers and
6.0 on final stints. That beats the model now on all eight draws of both, with grip at 1.56 and downforce area at 3.46 m²,
both inside the published ranges. The tight line had also been bending the car. This isn't a pass either: the path came
from the photo, and it was tried after the test.

The real cars' path is the smoothest line within 1 m of the rubber on the [aerial photo](barcelona-road.md#what-was-measured).
At the other six corners where the rubber is clear, it gains the model 0.14 s at T3 and nothing at the rest.

## T12: not the line

On the rubber line the model is still 10–15 km/h too fast at T12. Real cars stay at 107–114 km/h from 24 m before the
apex to 24 m after it. The model is slowest 22 m before the apex, and from 30 to 90 m after it is about 21 km/h quicker. The
cause isn't known.

## Held near the rubber all the way round

Measured driving, grip refitted, and the smoothest line within 0.3, 0.6, 1.0 or 1.5 m of the rubber. T9 and T10 are left out
because the rubber there is too faint to follow.

| | Now | On the rubber |
|---|---|---|
| Slowest-point miss at seven corners, unseen drivers [km/h] | 7.0 | 4.8–8.2 |
| The same, final stints [km/h] | 8.6 | 4.2–8.1 |
| T14 error [km/h] | −10.3 | −6.8 to +2.4 |
| T12 error [km/h] | −6.8 | +10.1 to +14.6 |

## Known errors

- **T14's line**, as above. The same search draws every published line, so other circuits may have a corner like it. That
  hasn't been checked.
- **T12** is 6 km/h too fast at its slowest point and 21 too fast 100 m past the apex.
- **The model's slowest point comes 18–36 m too early** at eight of the nine corners. It isn't a timing fault in the data:
  the feed's position and speed clocks agree to 0.04 s (median of 1,035 laps, −0.06 to +0.16 s by driver). On the rubber
  line the model is still 9–27 m early at T1, T4, T5, T7 and T12, so the line explains only part of it.
- **The lap is 3.0 s quicker than the unseen drivers' median.** Some of that is traffic, lifting and tyre saving, which the
  model doesn't have. How much isn't measured.
- **The battery doesn't balance.** The lap spends 6.9 MJ and recovers 4.2, because it charges only under braking and real cars
  must also charge on part throttle ([why](barcelona-exits.md#where-the-battery-energy-comes-from)). The scores don't hang on
  the drag: from 0.65 to 0.98 m², on the same lines, unseen drivers' slowest points miss by 8.0–8.2 km/h and their exits by
  10.4–10.6.

The T14, rubber, clock and drag checks were one-off scripts and aren't part of the bench. The T14 and rubber ones were run with
0.80 m² of drag, on lines where T14 missed by −21.0 km/h.

**Proposed next:** give the search the even start as well, keep whichever line the model itself drives quicker, and repeat this
test under the same rule.
