# A profile for each car

[The season car](season-car.md) is the middle of the field. No driver has that car. This page gives each driver their
own, as a difference from it, and tests it on that driver's own qualifying laps: Hamilton's profile against Hamilton's
laps, Verstappen's against Verstappen's.

It has two parts, and each has its rules written before it ran:

1. The middle car, fitted again at its limit, on qualifying laps instead of long runs.
2. A profile for each driver: tyre grip, downforce and drag against that middle car.

## 1. The middle car at its limit

The season car was fitted to practice's long runs, where drivers save their tyres and use about 90% of the grip they
have. A driver's own car shows on the laps they push on. So the middle car is fitted again:

| | Season car | At its limit |
|---|---|---|
| Laps | Practice's long runs | The middle driver's best lap in qualifying |
| Drag | 0.98 m² everywhere | Each circuit's own, read before its race |
| Battery power and pedal | From long runs | From push laps before qualifying, worked out with that circuit's drag |
| Roads | Where they were thought to be | [Where they have been measured to be since](circuits.md#where-the-roads-sit) |
| Line | Piece by piece, the average of eight draws | [All of it at once](line-search.md), which has no draws |
| Left out | Spielberg, Baku, Las Vegas, Singapore | Spielberg and Las Vegas. The other two have had their widths measured |

The fit is the same: one tyre grip for every circuit, and a downforce for each. Interlagos had a wet qualifying, so there
it reads the best practice laps, raised by what such laps usually leave. Race pace is this car with a share of its grip,
one number for every circuit.

**Drag.** [Each circuit's reading](circuits.md) comes from cars in clear air in qualifying and the sprint, never the race.
Two sessions at one circuit disagree by more than their own ranges allow, so every reading is trusted that much less. The
looser it is, the closer it is pulled to the middle of them all. A circuit without a reading gets the middle.

### Its rules

Written on 30 December 2026, before the fit ran. **Nothing here can count as a pass.** The middle driver's qualifying
speeds at most of these circuits had been compared with cars of this kind earlier that day, on the old lines and roads. So
these checks only decide how the car is used:

1. **Which lines.** The car is fitted on lines searched the new way, and again on lines searched the old way, for the
   same cars. The old way comes back if its car is closer to the middle driver's corner speeds at 15 of the 20 circuits
   with a dry qualifying and a measured road. A coin would do that 1 time in 48.
2. **Race pace.** At circuits the car has never seen, on long runs, it is compared with a car fitted to the other
   circuits' long runs. That one is used for race pace if it is closer at 15 of 21.
3. **Published ranges** for grip and downforce are reported and never clipped.

It hasn't been scored on races. The races of 2026 were read when the season car was scored, so they can't test this one.
Its first real test is a 2027 race.

## 2. A profile for each car

**One picture first.** Take two corners at Barcelona, in practice. The middle driver's lowest speed is 104 km/h at turn 10
and 225 km/h at turn 9. Hamilton is 1% faster at the slow one and 3% at the fast one. Verstappen is 0.5% slower at the
slow one and 3% faster at the fast one. Tyre grip helps at any speed. Downforce helps most at high speed. So Hamilton's
lead looks like grip, and Verstappen's looks like downforce. Drag shows on the straights.

The lap model says how much each is worth. At Barcelona:

| | Middle driver | 1% more grip | 1% more downforce | 0.01 m² more drag |
|---|---|---|---|---|
| Turn 10, lowest speed | 104 km/h | +0.6 | +0.1 | 0.0 |
| Turn 9, lowest speed | 225 km/h | +2.4 | +1.3 | 0.0 |
| Main straight, top speed | 333 km/h | +0.1 | +0.1 | −0.4 |
| Lap | 77.7 s | −0.36 s | −0.14 s | +0.04 s |

**The equation.** For every corner that grip limits, every straight and the lap time:

    ln(reading) = level + S₁ · Δln(grip) + S₂ · Δln(downforce) + S₃ · Δdrag + noise

- **Known:** the readings, and `S`, which is the table above for that corner, straight or lap.
- **Unknown:** the level, and three numbers for each car. The level is what the middle of the field does there at that
  moment, so the road, the wind, the tyres and any mistake in the lap model's own speeds drop out with it.

One session at Barcelona gives 22 cars × 14 readings, for 14 levels and 66 numbers. That is enough to solve, but one
reading is only good to about 2%. So all the sessions are solved together, and a car's difference from the middle is split
by how long it lasts:

| Typical size, from practice | Grip | Downforce | Drag [m²] |
|---|---|---|---|
| The team's car, which drifts: half of it is new after 6 circuits | 1.0% | 4.8% | 0.075 |
| The driver's own part, which stays | 1.8% | 2.2% | 0.010 |
| The weekend's set-up | 0.7% | 1.5% | 0.016 |
| The session's fuel, engine setting and day | 0.8% | 0.2% | 0.015 |

These sizes come out of the readings too. They say how far to trust each session: a gap that shows at every circuit goes
into the profile, and one that shows once mostly doesn't. **A driver's profile is their team's car at that point of the
season plus the driver's own part**, with a range for each number.

**What it can't tell apart.** Drag here also holds the engine's power and how the battery is used: 10 kW less looks like
0.026 m² more. Grip also holds the driver. So these are effective numbers, for that driver in that car. A fourth number
was tried on practice, first engine power and then corner speed that brings no lap time. Neither brought lap times closer.

**Two checks on practice alone.**

- *Made-up seasons.* 40 seasons of 22 cars with known profiles, on the real effects of the 22 circuits. The 80% ranges
  hold the true grip 76% of the time, the downforce 78% and the drag 79%.
- *Drag.* [Each team's drag](team-drag.md) has been measured another way, from the moments when the battery's power is
  known. The profiles agree with it across the 11 teams (correlation 0.91, or 0.73 without Aston Martin). They don't
  agree among teams that share an engine (0.37, which chance would often give). So the drag in a profile is mostly the
  engine.

### The test

Every driver's profile is tested on that driver's own qualifying laps, at a circuit it has never seen. It is learned from
the other circuits' qualifying and sprint qualifying. Nothing from the tested session is used but the levels, and those are
the same for everything it is compared with:

| | What it says of a driver's gap to the middle |
|---|---|
| Middle car | None |
| Usual gap | The driver's average gap at the other circuits, one number each for corners, straights and laps. No car model |
| Team's car | The team's part of the profile, without the driver's |
| **Profile** | The team's part and the driver's |
| Forecast | The same, from earlier circuits only |
| Profile with practice | The profile, and what that weekend's sessions before qualifying add to it |
| Copying practice | The driver's own gaps in those sessions, corner by corner. No car model |

Laps are push laps: within 1.5% of the driver's best in that part of qualifying. Q1, Q2 and Q3 each have their own level,
found together, so the ten quickest cars in Q3 aren't compared with each other alone.

### Its rules

Written on 30 December 2026, **before any driver's gaps in qualifying had been read**. What had been read there is the
middle driver's speeds, how many laps there were, what a softer tyre is worth, and each team's drag. The rules were tried
out on practice, with each weekend's last practice in the place of qualifying. The last column comes from there. 20 circuits
count: Interlagos's qualifying was wet, Spielberg is held back, and Las Vegas's road is still a guess. 22 drivers count.

| | Rule | Needed | On practice |
|---|---|---|---|
| 1 | **Every car needs its own profile.** At corners, the profile is closer to the driver's laps than the middle car | 15 of 20 circuits, 16 of 22 drivers | 20 of 20, 20 of 22 |
| 2 | **It is that driver's.** It fits their laps better than most other drivers' profiles do, and is closer at corners than the team's car alone | 16 of 22 drivers, both | 22 of 22, 18 of 22 |
| 3 | **The car model knows more than a usual gap.** The profile is closer than the usual gap, (a) at corners and (b) in lap time | 15 of 20 circuits, each | (a) 17 of 20, (b) **11 of 20** |
| 4 | **It is better than copying practice.** With that weekend's practice added, it is closer in lap time than the driver's own gaps in practice | 15 of 20 circuits | 13 of 15, 12 needed |
| 5 | **Its ranges are honest.** The 80% ranges hold the real gaps 70 to 90% of the time, at corners, on straights and in lap time | All three | 81%, 83%, **91%** |

What follows from each:

- If 1 fails, there are no profiles.
- If only 2 fails, each team gets a profile, and each driver doesn't.
- If 3b fails, as it did on practice, a profile isn't used to say which circuits suit a car's lap time. It still says why
  a car is quicker.
- If 4 fails, practice is copied once it has run, and the profile is for before that.
- If 5 fails because the ranges hold too few of the gaps, they are widened before they are shown. If they hold too many,
  they stay, and the page says so.

The comparison in absolute speeds is reported beside them, with no rule: each driver's own car, driven round the circuit by
the lap model, against that driver's own best lap.
