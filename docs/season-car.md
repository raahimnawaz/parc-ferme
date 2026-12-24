# The season car

One car for the whole field, for all 23 circuits of 2026. [Barcelona's car](circuits.md) gets slow corners right at the
other circuits and takes fast ones 20 to 30 km/h too slowly, because one race doesn't pin down downforce. This car is
fitted to the practice sessions of every circuit at once. Tyre grip is the same everywhere, and each circuit has its own
downforce, since teams change wings. It is then tested on the races, which the fit never reads.

It is the first step of S12. The car each team gets comes later, as a difference from this one.

**Not run yet.** The rules below were written on 24 December 2026, before any race was scored.

## The car

| Part | Value | From |
|---|---|---|
| Tyre grip | One number for every circuit | Fitted to practice |
| Downforce in corners | One number per circuit | Fitted to that circuit's practice |
| Battery power around the lap, pedal after corners | Per circuit | [Measured](barcelona-exits.md) in that circuit's practice |
| Drag, gears, drivetrain losses, weight, power limits | The same everywhere | Measured earlier, or the rules |
| Road | Measured position and width at every circuit. No dips or slopes, which [don't help yet](circuits.md#known-errors) | Photos, maps and published widths |
| Line | Searched for this car, from the finished start | |

**Practice laps.** Only long runs count: green laps without the first and last of each set of tyres, at least four in a
row, and within 7% of that session's typical long-run lap. That leaves 58 laps at Singapore to 411 at Sepang. Six sprint
weekends have one practice session, and Las Vegas had one dry one. The rule was set on practice laps alone.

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
second. Barcelona's own practice is in the fit, but the counts are over the other 22 circuits.

| Version | What it knows |
|---|---|
| **`wing`, the car under test** | One grip, and this circuit's downforce from its practice |
| `one` | One grip and one downforce, both from the other circuits. The only version that has never seen this circuit's corners |
| `track` | `wing`, and a small grip adjustment for each circuit, also from practice |
| `level` | `wing`, and one number for how much grip the races have over practice, from the other 21 races |
| `own` | Both numbers fitted to the race itself: about the best a car like this can do |
| `copy` | No car. Practice's own corner speeds |

Only `wing` can pass. The others show what each piece is worth, and none of them replaces it on these races.

1. **Pass mark.** A circuit passes if `wing` misses by no more than 8.14 km/h RMS over its corners. Barcelona's car
   passes at 4 of 22 on the same roads and start.
2. **Better than Barcelona's car.** `wing` misses by less at 16 or more of the 22 circuits. A coin would do that 1 time
   in 38.
3. **A downforce per circuit earns its place** if `wing` misses by less than `one` at 16 or more.
4. **Exits.** 60 m after corners slower than 120 km/h, `wing` is closer to the real speed than Barcelona's car, driven
   the default way, at 16 or more.
5. **The split between tyre grip and downforce resolves**, which is S10's gate, if a second fit of the same kind, to the
   races alone, gives a downforce within 10% of practice's at 16 or more. That much moves a 200 km/h corner by 8 km/h,
   the pass mark.
6. **The fit can be trusted** if it finds known answers. In made-up seasons on the same circuits, the 80% ranges it
   gives for grip and for each circuit's downforce should hold the true value 70 to 90% of the time. This is run with
   errors of one size at every corner, and with errors that grow with speed, as a line of the wrong radius gives.

Grip outside [1.45 to 1.80, or downforce outside 3.2 to 4.3 m²](barcelona-road.md#published-ranges-for-grip-and-downforce),
is reported and never clipped. A circuit's downforce also takes up whatever is wrong with its road and line, so a number
outside the range is a place to look.

**What a pass would and wouldn't show.** `wing` has seen the circuit's practice, as a forecast would have by race
morning. So a pass is a race it hasn't seen, not a circuit it hasn't seen. The shared grip also reads circuits that came
later in the season, which a forecast couldn't.

The bench is `python -m parc_ferme.bench.season OUT CIRCUITS`, where `CIRCUITS` is the folder `bench.circuits` saved.
