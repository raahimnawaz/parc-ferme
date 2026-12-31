# The season car

One car for the whole field, for every circuit of 2026. It is fitted to practice at 19 circuits at once: tyre grip is the
same everywhere, and each circuit has its own downforce, since teams change wings. It is then tested on the races, which
the fit never reads. It is the middle of the field, not any team's car.

It is the first step of S12. [Every driver's own car](car-profiles.md) has come since, as a difference from a middle car
fitted again on qualifying laps, with each circuit's own drag and the corrected roads. This page stays as the record of the
first one, which is the one the races have tested.

## Result

**It misses corner speeds by 8.7 km/h on average, against 14.7 for [Barcelona's car](circuits.md), and passes at 9 of 18
circuits.** Barcelona's car passes at one. That is with each circuit's own practice in the fit.

**At a circuit the fit has never seen, it misses by 10.5 km/h and passes at 6 of 18.** That is the project's [real pass
mark](limits.md#rules-for-every-number-on-the-page). Its battery power and pedal still come from that circuit's practice,
so a circuit that hasn't run yet would be harder still.

The [rules](#the-test) were written before any race was scored, and the races were scored once, on 29 December 2026.

![The season car's miss at every circuit, and the downforce it reads](season-car.png)

| Rule | Needed | Result |
|---|---|---|
| 1. Circuits passed, at 8.14 km/h or less | | **9 of 18** |
| 2. Closer than Barcelona's car | 13 of 18 | **17** |
| 3. Closer than with one downforce for every circuit | 13 of 18 | **17** |
| 4. Closer 60 m after slow corners | 13 of 18 | **17** |
| 5. The race asks for the same downforce, within 10% | 13 of 18 | **14** |
| 6. Its 80% ranges hold known answers | 70 to 90% of the time | Grip 80% and 82%, downforce 76% and **69.7%, a miss** |
| 7. Closer on the way into fast corners | 11 of 14 | **14** |

It passes at Austin, the Hungaroring, Interlagos, Madring, Melbourne, Mexico City, Miami, Monaco and Montreal. Rule 6
misses by 0.3 points, in made-up seasons whose errors grow with speed. So the downforce ranges here are slightly too
narrow.

**What each piece is worth**, over the 18 circuits:

| Version | Average miss [km/h] | Passes |
|---|---|---|
| Barcelona's car | 14.7 | 1 |
| `carried`: its grip and downforce, on the season car's lines and driving | 10.3 | 5 |
| `one`: a circuit the fit has never seen | 10.5 | 6 |
| **`wing`: the season car** | **8.7** | **9** |
| `level`: with the races' own grip | 8.7 | 9 |
| `track`: with a small grip adjustment per circuit | 8.5 | 10 |
| `own`: the best car of this kind for each race | 7.2 | 13 |
| `copy`: practice's own corner speeds, no car | 3.1 | 17 |

- **Better lines and measured driving bring 4.4 of the 6.0 km/h gained.** The car's own numbers bring the other 1.6.
- **The races have the same grip as practice's long runs**, within 0.4%.
- **Practice's own speeds are much closer than any car.** Once a weekend has had its practice, copying them forecasts
  corner speeds best. The model is for what practice can't show, such as a circuit that hasn't run yet.

**The car.** Tyre grip is 1.72 (80% range 1.67 to 1.77) and the typical downforce 3.34 m². Both are inside the published
ranges. By circuit, downforce runs from 2.7 m² at Sepang to 3.8 at Lusail. Sepang, Barcelona, Madring and Silverstone
read under the published 3.2. Monza reads 3.8, high for a circuit where teams run their smallest wings. Lusail's race
asks for 4.4, just over the range.

**It isn't proven to be downforce.** Rule 5 says each circuit's number repeats from practice to race. It doesn't say what
the number is. Practice fits slightly better if circuits differ in tyre grip instead, by 5%, with one downforce
everywhere. In 200 made-up seasons where only downforce differed, none leaned that far towards grip. So S10's gate is met
as it was written, but the split between grip and downforce is still open.

**The guessed roads** miss by 17.7 km/h (Baku), 11.5 (Singapore) and 6.4 (Las Vegas). Barcelona's car is closer at all
three. They say nothing about either car until their width is measured.

**The lap isn't scored.** The car's lap is 0.9 s quicker than the field's typical race lap at the median circuit, from
4.0 quicker at Monaco to 0.6 slower at Lusail.

Every circuit is in [season-car.csv](season-car.csv) and every corner in [season-car-corners.csv](season-car-corners.csv).

## Where it still goes wrong

![Where in the corner the season car goes wrong](season-car-slices.png)

**One corner at a time.** One corner makes 31 to 80% of each circuit's squared miss. Without it, 15 of the 18 would be
within the pass mark.

| Corner speed [km/h] | Corners | Average error, Barcelona's car | Season car | Typical miss, Barcelona's car | Season car |
|---|---|---|---|---|---|
| Under 90 | 41 | +1 | +4 | 6 | 7 |
| 90-120 | 34 | 0 | +2 | 6 | 7 |
| 120-160 | 35 | −12 | −2 | 15 | 11 |
| 160-200 | 20 | −22 | −1 | 24 | 9 |
| Over 200 | 13 | −32 | −7 | 36 | 12 |

The fast corners are where it gained. In 100 slices around each corner, it is still 13 km/h too fast leaving corners
under 120 km/h, where Barcelona's car is 22, and 8 too slow turning into faster ones, where Barcelona's is 13 to 25.

### What was checked

These checks came after the scores, on the lines that were scored. None of them changes the car. The line-search check
used one of the eight draws, and the last two used three, so read those three as a guide.

| Suspect | Check | Answer |
|---|---|---|
| The car's numbers | The best grip and downforce for each race, on the same lines | A small part. Over the 143 corners the miss goes from 8.8 to 7.6, and 11 of the 22 furthest corners stay at least 12 off |
| The line search is stuck | Search from two more starting lines, then with [all of the line moving at once](line-search.md), and keep what is quicker by the model's own clock | Yes. More starting lines gain less than 0.05 s at 19 of 22 circuits, but they jam the same way. Moving the whole line at once gains 0.5 to 1.6 s at all 22, in practice and on the roads as corrected since |
| Corners in a sequence | Compare corners with and without another one close by | No. They miss by 8.9 with one within 100 m, and by 8.1 with none within 250 m |
| The feed's clocks | Match the speeds to the distance between positions | A little. [Speeds run about 0.09 s late](circuits.md#data-checks). Reading them 0.1 s earlier takes 2 to 3 km/h off the errors at turn-in and on the way out, adds 3 to 5 before braking, and changes no count |
| Banking | Practice again, with the measured slopes on | Yes, at Zandvoort. T3 leans 18% and goes from 42 km/h too slow to right. [Other corners there get worse](circuits.md#known-errors). Of the 12 slowest-reading corners only two more have a measured slope: Montreal's T8 is flat and Austin's T4 leans out by 3% |
| A slow choice of line | The line that takes one corner as fast as possible, at any cost to the lap, searched for both ways | Partly. Of the 12 corners where the car is at least 12 km/h too slow, the best line gets within 3 km/h of the real speed, or past it, at 4 and within 3.1 at 2 more. At the other 6 it stays 7 to 18 short. The lap gets quicker too at 11 of the 12 |
| Kerbs | The same, with a metre of road past each white line | Possible. That is enough road at 11 of the 12, all but Zandvoort's T3 |

So part of the miss is the line search, not the car. At the 6 corners no line reaches, the car is missing grip or road. The
rules allow a car a metre over the white line, but how much of that drivers use is measured at one corner only: at
[Barcelona's T14](barcelona-whole-model.md#t14-the-search-gets-stuck) they run up to the line and not past it.

| Furthest corners | Real lowest speed [km/h] | Error | With the best line for that corner | And a metre of kerb |
|---|---|---|---|---|
| Zandvoort T3 | 121 | −39 | −18 | −16 |
| Silverstone T10 | 253 | −25 | +14 | +16 |
| Shanghai T16 | 147 | −21 | −12 | +11 |
| Lusail T15 | 219 | −19 | −7 | +13 |
| Suzuka T9 | 130 | −16 | −7 | +1 |
| Monza T7 | 165 | −16 | −9 | +9 |
| Melbourne T6 | 187 | −15 | −11 | +12 |
| Zandvoort T8 | 181 | +19 | | |
| Suzuka T6 | 156 | +18 | | |
| Spa T12 | 150 | +18 | | |
| Madring T7 | 81 | +16 | | |
| Silverstone T16 | 96 | +16 | | |

### Known errors

- **Ten corners are at least 12 km/h too fast** and haven't been traced: Austin T6, Madring T7, Monaco T12, Sepang T1,
  Silverstone T16, Spa T12, Suzuka T6, Yas Marina T6, and Zandvoort T8 and T9.
- **The car is slowest about 12 m before the drivers are**, in slow and fast corners alike, with the feed's delay taken
  out. Why isn't known.
- **Shanghai is the weakest circuit.** Its practice has almost no telemetry, so the fit reads the sprint, and its
  positions jump. It already counts as a miss in rules 3, 4 and 5, so none of them holds because of it.
- **The feed's own line isn't the drivers' line.** At Melbourne's T6 it runs along the outside of the road, and at
  Shanghai's T16 it would take 5.5 g. So this page doesn't compare the car's path with it.

### Next

1. Measure how far over the white lines drivers go, from the rubber on the aerial photos, at the corners in the table.
2. Trace the ten corners where it is too fast.
3. Find why the model gives steep banking too much, so the roads can have their slopes.
4. Test [the car fitted since](car-profiles.md#1-the-middle-car-at-its-limit) on a race that hasn't been read. It has the
   [steadier line search](line-search.md), the [corrected road places](circuits.md#where-the-roads-sit), and Baku and
   Singapore in the fit.

## The car

| Part | Value | From |
|---|---|---|
| Tyre grip | One number for every circuit | Fitted to practice |
| Downforce in corners | One number per circuit | Fitted to that circuit's practice |
| Battery power around the lap, pedal after corners | Per circuit | [Measured](barcelona-exits.md) in that circuit's practice |
| Drag, gears, drivetrain losses, weight, power limits | The same everywhere | Measured earlier, or the rules |
| Road | Measured position at every circuit ([12 of the 19 it was fitted on have moved 1 to 6 m since](circuits.md#where-the-roads-sit)), and a measured width at 19. No dips or slopes, which [don't help yet](circuits.md#known-errors) | Photos, maps and published widths |
| Line | Searched for this car from two starts, the smoothest line and the most evenly curved one. The quicker pieces of both are joined and searched once more | |

**Circuits.** The fit reads 19. Spielberg is left out, because its battery use stays unread until S9's next test there.
Baku, Las Vegas and Singapore are left out because the width of their road was a guess: one press figure or an assumed 12
m. A wrong width changes every corner speed the model gives, so the guess would end up in the car. They get the shared
grip and the typical downforce, and are driven and reported beside the rest. Baku's and Singapore's widths have been
measured since, and both are in [the car fitted after this one](car-profiles.md#1-the-middle-car-at-its-limit). Las
Vegas's has been measured only in part. Yas Marina's T5 and T9 are left out too: they were rebuilt after its width was
measured. The counts below are over 18, because Barcelona's race was used to build the model.

**Practice laps.** Only long runs count: green laps without the first and last of each set of tyres, at least four in a
row, within 7% of that session's typical long-run lap, and followed by the position feed and the telemetry from start to
end. That leaves 4,987 laps, from 56 at Singapore to 411 at Sepang. Six sprint weekends have one practice session, and
Las Vegas had one dry one. Shanghai's one has telemetry on 25 of 99 long-run laps, so there the fit reads the sprint,
run the day before the race. The rule was set on practice laps alone.

**The fit.** A corner's lowest speed in practice is the lap model's speed for that circuit's car, plus an error of the
same size at every corner:

    v = V(grip, downforce of this circuit) + N(0, miss²)
    ln(downforce of this circuit) ~ N(ln(typical downforce), spread²)

Grip, typical downforce, spread, miss and every circuit's downforce are found together. Where a circuit's corners say
little about downforce, as at Monaco, it stays near the typical value. Lines and car depend on each other, so the line is
searched for a nominal car (grip 1.75, 3.8 m²), the car fitted, the line searched again and the car fitted again. This is
done for each of the eight draws of the line search, and every number is the average over them.

## The test

The rules were written on 24 December 2026 and [changed on 28 December](#changed-on-28-december), both before any race
was scored with this car. At each race the car runs in that race's air, on a line searched there, with practice's
battery power and pedal. It is scored on the field's median lowest speed at each corner, on the same corners and
measurement windows as [Barcelona's car](circuits.md). Hungary's race feed is broken, so there the fit reads first and
third practice and is scored on the second.

| Version | What it knows |
|---|---|
| **`wing`, the car under test** | One grip, and this circuit's downforce from its practice |
| `one` | One grip and one downforce, both from the other circuits. The only version that has never seen this circuit's corners |
| `track` | `wing`, and a small grip adjustment for each circuit, also from practice |
| `level` | `wing`, and one number for how much grip the races have over practice, from the other 17 races |
| `own` | Both numbers fitted to the race itself: about the best a car like this can do |
| `carried` | The grip and downforce of Barcelona's car, on `wing`'s lines and with its battery power and pedal. It shows how much of any gain is the lines and the driving, not the car |
| `copy` | No car. Practice's own corner speeds |

Only `wing` can pass. The others show what each piece is worth, and none of them replaces it on these races.

1. **Pass mark.** A circuit passes if `wing` misses by no more than 8.14 km/h RMS over its corners. That is what the
   model missed by on Barcelona's own final stints when the mark was set. It is 8.65 now that the road is laid more
   carefully, and the mark stays.
2. **Better than Barcelona's car**, which is driven again on the same roads, from one start and the default way. `wing`
   misses by less at 13 or more of the 18 circuits. A coin would do that 1 time in 21.
3. **A downforce per circuit earns its place** if `wing` misses by less than `one` at 13 or more.
4. **Exits.** 60 m after corners slower than 120 km/h, `wing` is closer to the real speed than Barcelona's car at 13 or
   more.
5. **The split between tyre grip and downforce resolves**, which is S10's gate, if a second fit of the same kind, to the
   races alone, gives a downforce within 10% of practice's at 13 or more. That much moves a 200 km/h corner by 8 km/h,
   the pass mark.
6. **The fit can be trusted** if it finds known answers. In made-up seasons on the same circuits, the 80% ranges it
   gives for grip and for each circuit's downforce should hold the true value 70 to 90% of the time. This is run with
   errors of one size at every corner, and with errors that grow with speed, as a line of the wrong radius gives.
7. **The way into fast corners.** From 150 to 15 m before corners faster than 160 km/h, `wing`'s speed is closer to the
   real one than Barcelona's car's at 11 or more of the 14 circuits that have one. The error is the RMS over every 3 m, so
   arriving too fast and then turning in too slowly doesn't cancel.

Grip outside [1.45 to 1.80, or downforce outside 3.2 to 4.3 m²](barcelona-road.md#published-ranges-for-grip-and-downforce),
is reported and never clipped. A circuit's downforce also takes up whatever is wrong with its road and line, so a number
outside the range is a place to look.

**What a pass would and wouldn't show.** `wing` has seen the circuit's practice, as a forecast would have by race
morning. So a pass is a race it hasn't seen, not a circuit it hasn't seen. The shared grip also reads circuits that came
later in the season, which a forecast couldn't.

### Changed on 28 December

- **The line has a second start, and rule 7 is new.** Checks of Barcelona's car, on the race lines it already had, showed
  the search stopping short at 16 of 37 fast corners, and that freeing it brings the car closer to the real race speeds
  there. How the two lines are joined was chosen on the model's own lap time alone.
- **`carried` is new**, so the gain from the lines can be told from the gain from the car.
- **Speeds the feed only repeated no longer count.** When it loses a car, the feed repeats the last row, and only some
  rows later marks the pedals as lost. Shanghai's sprint is the worst: T14's lowest speed read 82 km/h and is 61, and T11,
  T13 and T16 move by 4 to 6. Those four corners keep 48 to 65 of its 237 laps. At the other circuits no corner moves by
  more than 1.
- **A guessed road can't shape the car.** Spielberg is out too, so a rule that needed 16 of 22 circuits needs 13 of 18.
- **Monaco's road is measured from kerb to kerb** where the photo shows both, on 792 m of the lap. It is 8.4 to 10.6 m
  wide there, and the rest keeps the median, 9.3. It was 9.5 all the way round.
- **Laps the position feed lost no longer count**, 51 of 4,911, and neither do laps without telemetry, 11 more.
- **Shanghai reads its sprint**, since its practice has almost no telemetry.
- **Slopes were tried again, and stay off.** On practice alone, with the rule written first, one car for many circuits
  had to be closer with them at 8 of the 9 circuits that have them. It was at 4. The test also shows [why they looked so
  bad](circuits.md#known-errors) with a car fitted to one circuit.
- **An earlier fit was thrown away.** The car had been fitted once, and driven in part of the races, before these speeds
  and roads were corrected. None of those races was scored. Practice's misses had been seen. The corrections don't follow
  from them, but from the feed and from where each road's width comes from.

The bench is `python -m parc_ferme.bench.season`, in four stages: `fit`, `recover`, `race` and `score`.
