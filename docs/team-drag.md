# Team drag

Teams that share an engine don't have the same drag. With the wings open, McLaren's car has about **0.05 m²** more drag area
than Alpine's, 5% of the car's. Ferrari's has 0.03 to 0.04 m² less than those of the two teams it supplies. Red Bull's and
Racing Bulls' can't be told apart.

![Each team's drag against the average of the teams with its engine](team-drag.png)

| Engine | Team | Drag area against the engine's average [m²] | 95% range | [Engine speed](#what-could-pass-for-drag) taken out |
|---|---|---|---|---|
| Mercedes | Alpine | **−0.020** | −0.036 to −0.004 | −0.018 |
| | Williams | −0.007 | −0.023 to 0.009 | −0.005 |
| | Mercedes | −0.003 | −0.019 to 0.013 | −0.002 |
| | McLaren | **+0.030** | 0.014 to 0.046 | +0.024 |
| Ferrari | Ferrari | **−0.025** | −0.044 to −0.006 | −0.025 |
| | Haas | +0.006 | −0.011 to 0.023 | +0.006 |
| | Cadillac | **+0.019** | 0.002 to 0.036 | +0.019 |
| Red Bull Ford | Red Bull | −0.005 | −0.021 to 0.010 | −0.005 |
| | Racing Bulls | +0.005 | −0.010 to 0.021 | +0.005 |

In bold, the range leaves out zero. At 315 km/h, 0.05 m² takes about 19 kW, or 5 km/h of top speed.

## How it's read

The [field's drag](straight-mode-drag.md) is read at the moments when a car's battery is off or at the FIA's limit, because its
power is known there. This reads each car's drag at the same moments: 102,000 readings from 41 races, sprints and qualifying
sessions at 20 circuits.

A car is compared only with cars in the same battery state, on the same 100 m of the straight, in the same ten minutes, so the
road's slope and the wind are the same for both. The tow is measured from the same readings and taken out:

| Behind the next car [s] | 1.5–2 | 2–2.5 | 2.5–3 | 3–4 | 4–5 | 5–7 | 7–10 | Over 10 |
|---|---|---|---|---|---|---|---|---|
| Drag area saved [m²] | 0.10 | 0.08 | 0.07 | 0.06 | 0.04 | 0.03 | 0.02 | Taken as 0 |

Each circuit counts once. Teammates drive the same car, and over the season theirs differ by 0.007 m² (rms).

    python -m parc_ferme.bench.team_drag OUT                  # the teams, the rule and every other case
    python -m parc_ferme.bench.team_drag OUT --rehearse 100   # the rule on simulated seasons

## The rule was set first

The rule and its code were committed (`b0bd623`) when only Barcelona had been read by team. Teams that share an engine are told
apart if all three of these hold, and they do:

| Needed | The season |
|---|---|
| They differ by more than teammates do (p < 0.01), and by 0.010 m² rms or more | 0.020 m², p = 0.000003 |
| The other circuits predict the gaps at one left out, better than with the teams shuffled (p < 0.01) | p < 0.001 |
| Readings with the battery off and at the limit agree on who has less drag (p < 0.05) | Correlation 0.77, p = 0.007 |

On 100 simulated seasons with as much running as the real one, none of which the rule was set on:

| Simulated teams | The rule passed |
|---|---|
| All equal | 0 of 100 |
| All equal, but some batteries about 5 kW short of the limit or not quite off, which looks like drag | 3 of 100 |
| 0.02 m² apart | 81 of 100 |

The 95% ranges held the true value 98% of the time or more. `--rehearse 100` runs the 100 seasons the rule was set on, and
those give 0, 5 and 84.

## How steady it is

| Drag area [m²] | McLaren − Alpine | Cadillac − Ferrari |
|---|---|---|
| As read | 0.050 | 0.044 |
| Battery off | 0.042 | 0.052 |
| Battery at the limit | 0.057 | 0.019 |
| Races and sprints | 0.053 | 0.040 |
| Qualifying | 0.046 | 0.048 |
| More than 5 s behind the next car | 0.049 | 0.051 |
| Without Barcelona, which the method was built on | 0.049 | 0.045 |
| 380 or 430 kW engines | 0.049, 0.053 | 0.043, 0.047 |
| Engine speed taken out | 0.042 | 0.044 |

McLaren has more than Alpine at all 20 circuits, by 0.02 to 0.13 m². Cadillac has more than Ferrari at 18 of 20. Ferrari's gap is
the less sure of the two: at the limit it's under half what it is with the battery off.

At a circuit left out, the other 19 predict each team's gap within 0.020 m² (rms). Taking all teams as equal gives 0.026.

[Every team](team-drag.csv) and [every circuit](team-drag-circuits.csv).

## What could pass for drag

- **Engine speed.** The readings show the engine giving about 9 kW less at 12,000 rpm than at 11,000. McLaren's top gear is 6%
  shorter than the other Mercedes-engined cars', so its engine turns faster, and that is 0.006 of its 0.030 m². On simulated
  seasons this correction takes out three quarters of a known loss, so it may be a little more. It was added after the rule had
  been applied, and the rule still holds with it.
- **Engine power.** Teams that share an engine are taken to get the same power from it, and 10 kW less would read as 0.026 m² more.
  A gap in power shrinks with the cube of speed and one in drag doesn't. On a scale where 0 is all drag and 1 all power, the season
  gives −0.3 ± 0.65 with the engine's speed taken out, and −1.3 ± 0.8 as read. Simulated seasons of each kind give 0.2 ± 0.3 and
  1.1 ± 0.3. That leans to drag and doesn't settle it.
- **Other losses.** What the gearbox loses, and what downforce costs in the tyres, count as drag. A gearbox losing 1% more reads as
  0.01 m².
- **Speed sensors.** Teams' speed channels agree with the cars' positions within 0.2% (checked once). The ranges allow 0.003 m²
  for it.

## What isn't known

- **Teams on different engines.** Their drag can't be told from their engine's power. If every engine gave the same, Aston Martin's
  car would have 0.10 m² more drag than the average team's. Its Honda giving 39 kW less would look the same.
- **One circuit's gaps.** Teams bring different wings to different circuits, and these are averages over the season.
- **Drag with the wings closed.** It isn't read.
- **Spielberg.** It's left out until S9's next test there has been written ([what has been
  read](circuits.md#the-test)). Another 15 of 56 sessions have too little steady
  running, all of Monaco's and Singapore's among them.
