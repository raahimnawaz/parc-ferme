# A racing-line search that doesn't wobble

**Result.** The new search gives the same corner speeds whatever it starts from. It ran six times at each of 22 circuits
with only its arbitrary choices changed. Between two runs, corner speeds differ by 0.1 to 0.7 km/h typically, and no
corner moves by more than 2.5. With the old search they moved by 1.8 to 5.8 typically, and by up to 16, at the three
circuits where that was measured.

- **Its laps are 0.5 to 1.6 s quicker** than the old search's by the model's own clock (median 1.1), with the same car on
  the same road.
- **It does the job in less work** at every circuit, 2.7 times less at the median.
- **It misses one of its rules at five circuits.** Laps should end within 0.02 s of each other, and there they end 0.025 to
  0.040 s apart, or 0.12 at Monaco ([below](#where-it-misses)).
- **Nothing uses it yet.** It is off by default (`circuit_model(..., method="whole")`, in `sim/whole_line.py`). The race
  pages, the default lap and the [season car](season-car.md) are as they were.

A quicker line isn't always closer to the one drivers take. See [what this doesn't show](#what-this-doesnt-show).

## Why the old search wobbled

A corner is driven at the speed its sharpest point allows. Move one control point of the line and some point almost
always gets sharper, so almost every single move loses time, even where moving several together would gain a second. The
old search moves one at a time, so it stops early. Where it stops depends on where its control points happen to lie, the
order it tries them in, and the line it starts from.

## How the new one works

1. **It moves the whole line at once.** One solve finds the line, the speeds, the drive and brake forces and the pedal
   together (CasADi and IPOPT, as in the [global search](barcelona-energy-split.md#6-a-global-line-search)). The path's
   shape, grip, brakes and road edges are exact. Power, gears and the driver's pedal are straightened out round the
   present lap.
2. **The lap model drives every answer** and has the last word.
3. **The first four answers are taken whole**, even when the lap gets slower. Judging them by lap time from the start is
   what makes a search remember where it began. The last two are joined where each is quicker.
4. **Then each stretch between two braking points settles on its own**, taking as much of each move as gains it time.

The lap model smooths the path twice, which hides ripples finer than about 30 m from the lap but not from the line that
is built. Left free, the solver used that. So curvature the smoothing hides costs time in the search. The new lines hide
less of it than the old ones at 21 circuits, and as much at Montreal.

## The test

The rules were written before a fix was chosen, and the search was tuned on Monza, Yas Marina and Austin only. It was then
frozen and run once on the other 19 circuits. The car and driving are the season car's, in practice's air, on the [measured
roads](circuits.md). No measured corner speed was read. Spielberg is left out, because its battery use stays unread until
S9's next test there.

The six runs are the search as shipped, with its control points slid by 2 m, from a start shaken by up to half a metre
(twice), with its first step held to 5 m, and from a different starting line.

| Rule | Circuits it holds at |
|---|---|
| Between two runs, corner speeds differ by at most 1 km/h typically, and no corner by more than 3 | 22 of 22 |
| All laps end within 0.02 s of each other | 17 of 22 |
| No slower than the old search | 22 of 22 |
| No more work than the old search | 22 of 22 |
| The default lap, the race pages' model and the season car's search are unchanged | Yes, to the last byte |

Every circuit is in [line-search.csv](line-search.csv).

**A second opinion.** The global search was built earlier and works another way: it picks the best of a grid of whole
lines and solves from there. On Barcelona's race page road, with the default car, the two agree within 3 km/h at 13 of 14
corners, all but T9.

| Lap of the default car at Barcelona | Race | Second practice |
|---|---:|---:|
| Old search | 74.10 s | 72.62 s |
| Global search | 71.49 s | 72.23 s |
| New search | 71.22 s | 71.24 s |

So the old search does worst on the road the race pages use: it is 2.9 s behind the new one in the race, and 1.4 in second
practice. That road is laid round the timing feed's line, and lets the car cut chicanes. On the measured road the gap in
the race is 2.0 s.

## Where it misses

| Circuit | Laps within | Where the slowest and quickest run part |
|---|---:|---|
| Silverstone | 0.040 s | Out of T4, 26 ms |
| Miami | 0.033 s | Out of T17, 32 ms |
| Baku | 0.030 s | Out of T6, 14 ms |
| Montreal | 0.025 s | Out of the last chicane, 15 ms |
| Monaco | 0.119 s | T6, 96 ms, of which 84 is the charge for hidden curvature. The laps themselves are within 0.024 |

At the first four, the slower run comes out of that corner with its pedal 4 to 8 points of 100 lower, and stays that far
behind until it is flat out. The model's driver adds pedal at a fixed rate, so a start a moment late is never made up.
Two lines that differ by 6 cm can end up like that. More rounds don't free them. Corner speeds hardly notice, which is
why the first rule holds.

Yas Marina's T5 moves most of the three circuits it was tuned on, by 1.4 km/h. Anywhere from 95 to 98 km/h there gives the
same lap to within 2 ms, so no search can pin it closer.

## What it changes in earlier findings

The season car is at least 12 km/h too slow at 12 corners. An earlier check looked for the line that takes each of them as
fast as possible, found none that helped, and put the blame on grip or road. It used the old search. Repeated with the
whole line moving at once, on the same saved races and cars:

- At 4 corners the best line gets within 3 km/h of the real speed or past it: Austin T4, Montreal T8, Silverstone T10 and
  Suzuka T7. At Hungaroring T4 and Lusail T14 it is 3.1 short.
- At the other 6 it stays 7 to 18 short, so there the car is missing grip or road.
- At 11 of the 12 the whole lap gets 0.3 to 1.1 s quicker too, so the old search had missed these lines, not turned them
  down.

## What this doesn't show

- **That the drivers take these lines.** On Barcelona's old road, an earlier fully searched line [matched the drivers'
  corner speeds worse](barcelona-energy-split.md#6-a-global-line-search): the car fitted on it missed by 11.7 km/h, against
  8.0 to 9.1. On the measured roads the two searches come out level. [A car fitted on
  each](car-profiles.md#1-the-middle-car-at-its-limit) is closer to the drivers' qualifying speeds at 10 of 20 circuits,
  and the average misses are 8.4 km/h on these lines and 8.5 on the old ones.
- **What the season car would score.** Corners move by 3 to 11 km/h typically against the old lines. Those under 90 km/h
  get 1 slower on average and those over 200 get 3 faster. The season car errs the other way in both. It has been [fitted
  on these lines](car-profiles.md#1-the-middle-car-at-its-limit) since, on qualifying laps, and hasn't been scored on a
  race.
