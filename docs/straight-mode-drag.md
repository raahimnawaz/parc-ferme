# Straight-mode drag

With its wings open, the 2026 car's drag area is **0.98 m²** in Barcelona's race if its engine makes 400 kW. The laps support
that to about ±0.05 m². They can't give the engine's power, and every 10 kW moves the answer by 0.026 m².

The value belongs with the [drivetrain losses](missing-effects.md) it was read with. Both are in `sim/drivetrain.py`, as `DRAG`
and `Drivetrain`.

## Why it needed settling

Two branches read battery power from the same race with the same formula and disagreed, because each assumed another drag:

| Drag area [m²] | Used by | Where it came from |
|---|---|---|
| 0.80 | The default car, and the first [whole-model test](barcelona-whole-model.md) | No source recorded |
| 0.65 | The first [battery energy account](barcelona-exits.md#where-the-battery-energy-comes-from) | Halfway between 0.80 and the 0.50 of S9's first car |
| 0.98 | `s9-sessions` (not merged) | One stretch at Barcelona, taking race cars to run on the FIA's battery limit there |

## Reading it from laps

At full throttle

    engine + battery = losses + mass × acceleration × speed + ½ × air density × drag area × speed³

so drag and battery power can't be told apart, except where the battery's power is known. That is in two places:

- **Switched off.** Late on a long straight many cars run on the engine alone.
- **At the FIA's limit.** Out of a corner they use all that C5.2.8 allows: 350 kW up to 290 km/h, falling to nothing at 345.
  Qualifying runs on the Overtake limit, 350 kW up to 337 km/h and nothing from 355.

`python -m parc_ferme.bench.straight_drag OUT` reads 41 races, sprints and qualifying sessions at 20 circuits. On each
circuit's fastest straight it takes every place where a car is at full throttle, above 285 km/h, at least 3 s behind the next car,
and holding its battery power steady: 77,000 samples. For each drag it counts how many come out within 15 kW of one of the
two states. The right drag puts the most there. A wrong one leaves them at odd powers in between.

![Share of steady running on a known battery state, by drag](straight-mode-drag.png)

| Drag area [m²] | 0.50 | 0.65 | 0.80 | 0.90 | **0.98** | 1.06 | 1.20 |
|---|---|---|---|---|---|---|---|
| Steady running on a known state | 1% | 2% | 4% | 20% | **30%** | 20% | 3% |

- **The season gives 0.97 m²** (95% range 0.96–1.00). Either state alone agrees: 0.98 with the battery off, 0.97 at the limit.
  No session reads below 0.89.
- **Barcelona gives 0.98 m² over all race laps**, tow included, and 1.00 in clear air. Qualifying gives 1.02. Only laps the
  backtests train on are read.
- **Clean air gives about 0.03 m² more.** A car 3 s behind another still saves some drag. In the 27 sessions with enough running
  more than 10 s behind, that running reads 0.026 ± 0.006 higher ([tow by distance](team-drag.md#how-its-read)).
- **Simulated cars** with 0.65, 0.80 and 0.98 m² are read back within 0.01.

[Every session](straight-mode-drag.csv).

## What moves it

| Assumption changed | Season's drag area [m²] |
|---|---|
| 380 kW engine | 0.92 |
| 430 kW engine | 1.06 |
| Tyres' rolling loss 2% of their load, not 3% | 1.01 |
| Gearbox loses 2%, not 4% | 1.01 |

S9's stretch at Barcelona gives 0.92, 0.98 and 1.06 for the 380, 400 and 430 kW engines.

400 kW is the design target Honda and F1 have quoted, and 48% of the fuel energy the FIA lets in. For 0.80 m² to be right the
engine would have to make about 330 kW (40%), and for 0.65 m² about 280 kW (34%).

## What isn't known

- **Engine power.** If a better figure comes, change the drag with it.
- **Drag with the wings closed.** It is set to 1.28 m², which keeps the default car's gap of 0.30 m². The moment the wings open
  only shows the gap is between 0.2 and 0.5. It matters to the battery's energy: with 0.1 m² less, a race lap spends 0.2 MJ
  less and falls 0.3 MJ less short of paying for it.
- **Each car's own drag.** S4's [ranges](limits.md#s4-against-the-fields-drag) all hold this value, but they are about 1.1 m²
  wide. Teams that share an engine are [told apart](team-drag.md), but only against each other.
- **Spielberg.** It's left out until S9's next test there has been written ([what has been read](circuits.md#the-test)).

## What it changes

- **Braking can't pay for a race lap's battery use.** About 1.9 MJ of the 6.4 spent has to be charged on part throttle
  ([account](barcelona-exits.md#where-the-battery-energy-comes-from)).
- **The [whole-model test](barcelona-whole-model.md) still fails, at Turn 14.** Corner speeds hardly depend on this drag.
- **The default car stays at 0.80 m².** It has smaller losses and stops using the battery before the straight ends. At 0.98 it
  would reach 307 km/h before Turn 1, where real cars reach 333.
