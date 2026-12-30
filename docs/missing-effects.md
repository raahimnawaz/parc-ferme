# What the lap model leaves out

Everything known to change a lap that the published numbers don't yet account for, with its size in lap time.

Each size is how much the model's Barcelona race lap changes when the effect is switched on and nothing else is
refitted. The lap is driven by S3's field car, fitted to the training laps only, with 35 kg of fuel, spending the
battery energy it harvests: 78.1 s, with the wings opening at the FIA's lines. (The live page's car is fitted to every
green lap, and does 77.1 s.) The fastest real race lap was 80.1 s and the median green lap 83.7 s. Plus is slower. A
refit of grip and drag would take up part of each size, so they rank the effects but don't add up to the model's
error.

## Built, off by default

| Effect | Added alone [s] | Taken out last [s] | Where its numbers come from |
|---|---|---|---|
| Tyres drag the car back as they corner | +0.71 | +0.77 | Published tyre data (Limebeer, Perantoni and Rao) |
| Rolling drag grows with downforce. Today's constant rolling drag is worth 0.16 s and is replaced | +0.66 | +0.74 | Published (TUM `laptime-simulation`) |
| Drivers feed the power in after a corner | +0.43 | +0.49 | Measured in Barcelona's race |
| Wheels, tyres and brake discs have to be spun up | +0.39 | +0.37 | Estimate: they act like 44 kg of extra mass |
| The driven tyres slip | +0.37 | +0.42 | Published tyre data, as above |
| Crests and dips change the tyres' load | +0.20 | +0.12 | Track heights in the position feed |
| The engine's own spin and the drive lost at each upshift, together | +0.16 | +0.14 | [Measured for each team](#what-an-upshift-gives-or-costs) |
| The electric motor loses 3% | +0.08 | +0.07 | FIA C5.2.21 |
| Wings take 0.4 s to close | 0.00 | | FIA rules, [measured earlier](barcelona-energy-split.md#4-the-heavy-braking-sections) |
| The gearbox loses 4%, not 5% | −0.11 | −0.14 | Published (TUM) |
| Gears, and less engine power below 10,500 rpm | +0.01 | | Measured gears, FIA power curve |

All of them but the pedal, the hills and the wings: **+2.2 s**. With the pedal as well: **+2.6 s**, a lap of 80.7 s.

Switches on `simulate`: `train=Drivetrain.team(name, date)` for the gears and losses, `pedal=law(measure(session))` for
the driver's foot, `hills=True` and `wing_close_s=0.4`.

## Not built

These are sized with the losses above switched on (all but the pedal, the hills and the wings), a lap of 80.2 s.

| Effect | Size [s] | Roadmap step |
|---|---|---|
| Turbulent air behind another car | 4% less downforce in every corner: +0.29. 24% less, the most measured on older cars: +1.80 | S16 |
| Wind | 3 m/s: 0.31 between the best and worst direction. 6 m/s: 0.66. Close to zero averaged over directions | S11 |
| The tow behind another car | 13% less drag on the straights: −0.26 | S16 |
| Tyre temperature and wear, and the track rubbering in | Each 1% of grip: −0.26 | S13, S14, S16 |
| Brakes getting weaker as they heat up over a race (fade) | How much they fade isn't measured. 5% weaker: +0.09. 10% weaker: +0.19 | None for races yet. S14 has brake temperature, for qualifying |
| Air temperature | 5 °C warmer: +0.05 | S11 |
| Tyres grip less per kilo as load rises | 10 kg of fuel costs 0.22 instead of 0.18 | S8: the two-track car has it |
| Brakes take 0.2–0.3 s to build | +0.01 to +0.02, by hand | None: too small |
| Charging at full throttle, 250 kW zones, and the limit on how fast battery power may fall | Not sized here | S9 |

## Tried and left out

| Effect | What happened |
|---|---|
| Load moving between the tyres (a two-track car) | No gain on laps kept out of the fit, after a fair refit ([paired test](barcelona-paired-draws.md#corner-speed-fit)) |
| A traction limit at the rear axle | Too tight out of slow corners ([energy split, step 3](barcelona-energy-split.md#3-a-rear-axle-traction-limit-without-the-relocation)) |
| Downforce and drag that change with speed or ride height | Within 0.03 s after a refit, so [parked](limits.md#the-cfd-map-tested-before-building-it-parked) |
| Banking, surveyed at 1.3–5.5% by corner in Barcelona | −2.42 s with grip held fixed. After a refit, corner speeds kept out of the fit miss by 7.7 km/h against 6.4 without ([test](barcelona-banking.md#the-test)), so it stays off. Both this and the row below were tested on a road [laid in the wrong place](barcelona-t1-error.md). On the measured road dips and banking both help, and together they pass ([test](barcelona-road.md#the-test)) |
| Crests and dips in the grip fit | Corner speeds miss by 8.4–8.7 km/h with them against 7.8 without (measured with the old wing openings), so they stay off |

## Can't be seen in public data

Kerbs, the differential, resistance to turning (yaw inertia), springs, dampers and ride height, how braking splits
between the discs, the engine and the battery, and engine modes and wear. No channel in the feed shows them.

Kerbs are the next suspect. A metre of road past the white lines would be enough at 11 of the 12 corners where [the season
car](season-car.md#what-was-checked) is furthest too slow, where a better line alone is enough at 4. How much drivers use
may show as rubber on aerial photos.

## What real laps say so far

**The driver's foot is well supported.** Against the median green lap in Barcelona's race, the model's speed misses by:

| Speed miss [km/h rms] | Default | With pedal | With losses | With both |
|---|---|---|---|---|
| Part-throttle sections | 20.6 | 16.8 | 18.4 | 14.3 |
| Full-throttle sections | 19.8 | 17.4 | 22.9 | 20.5 |
| Braking | 18.9 | 19.3 | 16.3 | 16.3 |
| Whole lap | 19.9 | 17.6 | 20.3 | 17.8 |

The pedal was fitted to the throttle channel, never to speed or lap time. Even with both, the model is 1.5 s quicker
than the median driver through the part-throttle sections.

**The losses are only weakly supported.** They were tested on 7,953 full-throttle runs from qualifying and the race at
Barcelona, Spielberg, Spa and Monza, leaving each run's starting energy, drag and battery power free. If battery power
is constant along a run, the losses cut the median miss from 0.562 to 0.542 m/s and fit 78% of runs better. If it may
rise or fall, that shrinks to 0.406 against 0.402, and if it may curve they fit no better (0.298 against 0.304). Teams
don't publish their battery power, and it hides the losses.

**Leaving them out biases drag, equally for every team.** A model without the losses reads 0.15 m² too much
straight-mode drag off a simulated car that has them (0.150–0.162 m² across the eleven teams' drivetrains).

## Before the losses go on by default

1. **Switch the drag and the battery's use with them.** The losses go with [0.98 m² of straight-mode drag](straight-mode-drag.md).
   With the default battery use the car then reaches only 296 km/h before Turn 1, against a real 333, because that lap stops
   using the battery before the straight ends. Spending it [as real cars do](barcelona-exits.md) gives 332.
2. **Refit grip and downforce**, then rerun the benches and the Barcelona backtests.
3. **Share one set of losses with S9**, which has its own in `sim/energy_attribution.py`. Over this lap the two agree on
   the spinning parts to 0.02 s.
4. **Add the drivetrain and the pedal to the car record** (`core/record.py`), so every model reads the same ones.

Until then the published numbers don't use any of them. [The season car](season-car.md) does. It runs with the losses, the
pedal and the measured battery power, refitted to practice at 19 circuits, and it isn't the default yet.

## How drivers feed the power in

`parc-ferme pedal` fits one line to the throttle after every corner that leads onto a straight, on push laps in dry
races and qualifying:

    pedal = min(1, start + per_ms × slowest speed [m/s] + per_s × seconds since)

In Barcelona's race it reads −0.105 + 0.0135 × speed + 0.206 × seconds. A driver is 27% down at the slowest point of a
100 km/h corner, 49% at 160 km/h, and adds 21% a second.

That rate holds while the car gains speed. Where a long corner keeps the speed steady, a driver keeps the pedal near the level the
exit starts from. So the model feeds power in at the full rate once the car gains 2 m/s², at a lower rate below that, and lets
the foot settle to the starting level within about 0.2 s when the car is held back. Both numbers were chosen on the pedal traces
of Barcelona's training laps. On laps kept out, the modelled pedal is 4–10% closer to the real one than with a foot that jumps
back whenever the car slows.

The rate belongs to the circuit: from 13% a second in Budapest's race to 43% in Baku's. Races and qualifying agree on
which circuits are slow (correlation 0.79 over 18 circuits). So fit it at the circuit being modelled: the season's
average would give +0.14 s at Barcelona, not +0.43 s. Redrawing the drivers 40 times keeps it within 0.36–0.53 s (95%).

Two simplifications: the pedal is read as a share of the power on offer, and corners that lead straight into another
follow the same line, though it was fitted without them.

## What an upshift gives or costs

An upshift slows the engine, which hands its spin to the car. It also interrupts the drive:

    push = ½ J (ω₁² − ω₂²) − lost time × power

`parc-ferme shifts` measures the push from the car's kinetic energy across 355,939 upshifts in 120 sessions, less what
the same method reads where no shift happened.

| Team | Push per upshift [kJ] | Drive lost [ms] | Same car, this drivetrain [s] |
|---|---|---|---|
| McLaren | 10.5 | 4.5 | −0.057 |
| Mercedes | 9.3 | 5.2 | −0.031 |
| Ferrari | 9.2 | 6.6 | −0.043 |
| Alpine | 8.6 | 6.4 | −0.030 |
| Williams | 8.3 | 6.9 | −0.026 |
| Cadillac | 8.3 | 8.3 | −0.022 |
| Haas | 8.0 | 8.9 | −0.015 |
| Red Bull | 4.8 | 14.7 | −0.004 |
| Racing Bulls | 3.0 | 17.7 | +0.015 |
| Audi | 2.8, then 6.6 from Monza | 21.6, then 11.0 | +0.073 |
| Aston Martin | 0.2, then 2.4 from Baku | 24.4, then 20.1 | +0.139 |

The last column is lap time against the eleven-team mean, with each team's June gears and shifts on the same car.

- **The push is good to about 1.5 kJ.** That was checked on simulated cars with a known push.
- **The push can't be split for one team.** An inertia of 0.04 kg m² with 2.6 ms lost gives the same push as 0.10 with
  22.5 ms. The drive lost assumes 0.065 for every engine, so it is good to about 5 ms, and a lighter engine looks the
  same as a slower shift. All teams together give 0.054 kg m² and 6.2 ms, and that moves with the time window used.
- **The table covers the whole season.** A forecast of an early race that used it would be reading later races.
