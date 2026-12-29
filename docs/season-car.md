# The season car

One car for the whole field, for every circuit of 2026. [Barcelona's car](circuits.md) gets slow corners right at the
other circuits and takes the ones over 160 km/h about 26 km/h too slowly. One race doesn't pin down downforce, and the
line search stops short of the fastest line at 16 of those 37 corners. This car is fitted to the practice sessions of
every circuit at once. Tyre grip is the same everywhere, and each circuit has its own downforce, since teams change
wings. It is then tested on the races, which the fit never reads.

It is the first step of S12. The car each team gets comes later, as a difference from this one.

**Not run yet.** The rules below were written on 24 December 2026 and [changed on 28 December](#changed-on-28-december),
both before any race was scored with this car.

## The car

| Part | Value | From |
|---|---|---|
| Tyre grip | One number for every circuit | Fitted to practice |
| Downforce in corners | One number per circuit | Fitted to that circuit's practice |
| Battery power around the lap, pedal after corners | Per circuit | [Measured](barcelona-exits.md) in that circuit's practice |
| Drag, gears, drivetrain losses, weight, power limits | The same everywhere | Measured earlier, or the rules |
| Road | Measured position at every circuit, and a measured width at 19. No dips or slopes, which [don't help yet](circuits.md#known-errors) | Photos, maps and published widths |
| Line | Searched for this car from two starts, the smoothest line and the most evenly curved one. The quicker pieces of both are joined and searched once more | |

**Circuits.** The fit reads 19. Spielberg is left out, because its battery use stays unread until S9's next test there.
Baku, Las Vegas and Singapore are left out because the width of their road is a guess: one press figure or an assumed 12
m. A wrong width changes every corner speed the model gives, so the guess would end up in the car. They get the shared
grip and the typical downforce, and are driven and reported beside the rest. Yas Marina's T5 and T9 are left out too:
they were rebuilt after its width was measured. The counts below are over 18, because Barcelona's race was used to build
the model.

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

At each race the car runs in that race's air, on a line searched there, with practice's battery power and pedal. It is
scored on the field's median lowest speed at each corner, on the same corners and measurement windows as [Barcelona's
car](circuits.md). Hungary's race feed is broken, so there the fit reads first and third practice and is scored on the
second.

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
