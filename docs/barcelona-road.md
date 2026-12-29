# Barcelona's real road, and where the corner errors come from

The model can now drive on the surveyed road: the real white lines, the crests and dips, and the banking
(`surveyed=("road", "dips", "banking")` on `circuit_model` and `grip.analyse`). None of it is fitted to laps. With all three,
corner speeds it wasn't fitted on get better, and it **passes** the rule set for it. It is still **off** by default, because
turning it on would move every number published for this race.

## What was measured

| Part | Source | Result |
|---|---|---|
| White lines | Public aerial photo from the Catalan mapping agency ([ICGC](https://www.icgc.cat/)), unrolled along the lap at 10 cm | Width 10.7–15.6 m, median 11.6. The centreline is 4,658 m; the official lap is 4,657 m |
| Height and cross-slope | ICGC's 0.5 m laser survey, 2021–2023 ([banking](barcelona-banking.md)) | 29.6 m of height range, slopes to 5.7% |
| Rubber line | The dark strip on the same photo | A check only. The model never sees it |

The edges were bridged by hand at the pit exit and under one gantry. The photo shows kerbs, but they are not used: the
car stays 0.3 m inside the white lines.

| Line | Distance from the rubber in corners (RMS) | Lap with the car over a white line |
|---|---|---|
| Timing feed | 1.9 m | 5% |
| Model now | 4.0 m | 34%, by up to 6.5 m |
| Model on the surveyed road | 1.9 m | none |

## The test

Eight draws of the line search, each car refitted to the training laps on its own line. The rule: a lower mean miss than
now on both holdouts, and better on at least 6 of 8 draws in each. The bench is `python -m parc_ferme.bench.road OUT`
([every draw and corner](barcelona-road.csv)).

| RMS corner-speed miss [km/h] | Unseen drivers | Final stints | Tyre grip | Downforce area [m²] |
|---|---|---|---|---|
| Now | 7.02 | 8.65 | 1.81 | 2.52 |
| Real white lines | 10.84 | 11.65 | 2.02 | 2.11 |
| and dips | 6.45 | 7.77 | 1.88 | 2.85 |
| and banking | **5.74** | **7.06** | 1.63 | 3.41 |

**With the dips and banking it passes**, closer than now on 7 of 8 draws of both sets. Tyre grip and downforce move into their
[published ranges](#published-ranges-for-grip-and-downforce) too. The white lines alone are worse than now: T14 sits in a dip
that presses the car down, and without it the model is 28 km/h too slow there. The banking takes another 0.7 km/h off both
misses, on 6 and 7 of 8 draws.

| Slowest-point error, unseen drivers [km/h] | T1 | T3 | T4 | T5 | T7 | T9 | T10 | T12 | T14 |
|---|---|---|---|---|---|---|---|---|---|
| Now | +11.0 | −1.1 | −4.7 | −5.2 | +4.1 | −0.5 | −3.7 | −6.7 | −12.5 |
| Surveyed road | −5.8 | +0.8 | −2.3 | −1.4 | +1.9 | −0.5 | −3.7 | +8.8 | −12.0 |

T14 is as wrong as before, and T12 goes from 7 km/h too slow to 9 too fast. Both are looked at below.

**These laps had been read before.** The first run of this test failed, with 8.44 and 9.47 km/h for the surveyed road against 6.40
and 8.14 for the model as it is. Two faults were fixed in between. The line could leave the road by up to 1 m wherever the timing
feed's path did, and the heights and slopes sat 7 to 8 m along the lap from their place. Keeping the line inside the white lines
does nearly all of it: 6.21 and 7.53 on its own. The rule didn't change.

The model as it is moved too, to 7.02 and 8.65. The heights change its lap by at most 12 ms, but on six of the eight draws the
line search then stopped on a different line. So the surveyed road was also scored against the first run's eight draws, and
passes there on 6 and 7 of 8. The dips without the banking pass only against this run's.

## Where in each corner

Each corner is cut into 100 slices of 3 m, with 55–231 real samples from held-out laps in each
(`python -m parc_ferme.bench.slices OUT now banking`, [every slice](barcelona-road-slices.csv)).

![Real and modelled speed through nine corners](barcelona-road-slices.png)

Time error on the surveyed road, in milliseconds. Negative means the model gains time.

| Corner | 150–60 m before | 60–15 m before | Apex ±15 m | 15–60 m after | 60–150 m after |
|---|---|---|---|---|---|
| T1 | −88 | +83 | −38 | −133 | −245 |
| T3 | −252 | −5 | −4 | −17 | −114 |
| T4 | −48 | +105 | −41 | −152 | −318 |
| T5 | −92 | +83 | −26 | −248 | −322 |
| T7 | −47 | +43 | −48 | −218 | −314 |
| T9 | −72 | +14 | +3 | −15 | −62 |
| T10 | −6 | +191 | −69 | −282 | −446 |
| T12 | −140 | +19 | −91 | −165 | −362 |
| T14 | −16 | +63 | +17 | −30 | −44 |

- **The exit is the largest error at six of the nine corners.** From 10 to 80 m after the apex the model pulls 1.4 g at
  T7 where real cars pull 0.8, and 1.6 against 0.9 at T5. The drivers are at 52–83% throttle there. The windows overlap
  between neighbours such as T3 and T4, so the columns can't be added into a lap.
- **The model's slowest point is 9–33 m too early** at every corner. It turns in hard, then leaves early.
- **T14 is the line.** Real cars hold about 213 km/h for over 100 m. Held to within 0.3–1.5 m of the rubber, the model misses
  T14 by at most 6 km/h, because the radius is 106–112 m instead of 99 m. The model's own clock prefers that path too, but
  [its search never finds it](barcelona-whole-model.md#t14-the-search-gets-stuck).
- **T12 is not the line.** The model is still 11–14 km/h too fast on the rubber.
- T9 and T10 can't be separated this way: the rubber is too faint there to give a sensible path.

**A rear-axle traction limit helps too.** With it in the search and the fit, the miss is 4.89 and 6.47 km/h against 5.74 and
7.06 without it, better on 8 and 7 of 8 draws, with grip at 1.57 and downforce area at 3.66 m². On the first run's lines, which
could leave the road, it made both worse (8.72 and 9.99 against 8.44 and 9.47) and was rejected. It had no rule set first and
these laps had been read, so this is a lead, not a pass. It stays off.

**The exits were traced afterwards** to [battery power, the driver's pedal and drivetrain losses](barcelona-exits.md). With those
three switched on in the search as well ([the whole model](barcelona-whole-model.md)), exits and lap time come much closer, but
T14 gets worse and the slowest points come out no closer than the model as it is.

## Published ranges for grip and downforce

| Quantity | Range | Source |
|---|---|---|
| Peak sideways tyre grip | 1.80 at 2,000 N per tyre, 1.45 at 6,000 N | [Perantoni and Limebeer](https://ora.ox.ac.uk/objects/uuid:ce1a7106-0a2c-41af-8449-41541220809f), parameter table |
| Peak sideways tyre grip | 2.0 at 3,000 N, less 0.05 per 1,000 N more: the mean of 1.85 at the front and 2.15 at the rear | [TUM's F1 car](https://github.com/TUMFTM/laptime-simulation/blob/master/laptimesim/input/vehicles/F1_Shanghai.ini) |
| Downforce area in corners, 2026 | about 3.2–4.3 m² | Low end: the same paper's 3.0 × 1.5 m², less the 30% [the rules aim for](https://www.redbull.com/ca-en/f1-new-rules-regulations). TUM's car, less the same 30%, gives 3.4. High end: 2.8 × 1.55 m² from [a 2026 lap study](https://nhsjs.com/2026/quantifying-the-impact-of-2026-formula-one-technical-regulations-on-lap-performance-and-optimal-electrical-energy-deployment-strategy/), which also uses 2.5 |

The model now fits a downforce area of 2.52 m², outside the range, and grip of 1.81, between the two sources. On the whole
surveyed road both are inside, at 3.41 m² and 1.63. That supports the road, and says the wrong road was bending the car. Both tyre figures are for
older tyres, and the 2026 study is not a team or FIA source, so these are ranges for a warning, not targets.

## Pirelli's sheets

The FIA publishes Pirelli's prescriptions for each race. They carry no 1–5 ratings for grip or roughness.

| 2026 race | Compounds | Running pressure, front / rear [psi] | Camber limit, front / rear |
|---|---|---|---|
| [Barcelona](https://www.fia.com/system/files/decision-document/2026_barcelona-catalunya_grand_prix_-_competition_notes_-_pirelli_preview_v2.pdf) | C2, C3, C4 | ≥26.5 / ≥25.5 | −3.00° / −1.75° |
| [Austria](https://www.fia.com/system/files/decision-document/2026_austrian_grand_prix_-_competition_notes_-_pirelli_preview.pdf) | C3, C4, C5 | ≥24.5 / ≥24.5 | −3.00° / −1.75° |
| [Britain](https://www.fia.com/system/files/decision-document/2026_british_grand_prix_-_competition_notes_-_pirelli_preview.pdf) | C1, C2, C3 | ≥28.5 / ≥26.5 | −2.75° / −1.50° |

Softer compounds and lower pressures should grip more, so they are known differences a per-track grip adjustment should be
checked against. Pirelli calls Barcelona's asphalt [very abrasive](https://www.formula1.com/en/latest/article/what-tyres-will-the-teams-and-drivers-have-for-the-2026-barcelona-catalunya-grand-prix.2wVnaPZmlQUuj9P72FrjuA).

## Other circuits

The precise scans made for teams and games aren't public. National laser surveys are, and eight more circuits have been
read from them: Zandvoort, Spa, Spielberg, Austin, Miami, Montreal, Monaco and Las Vegas. England's service has Silverstone
but refused every request as one too many. [Every circuit](circuits.md) has the roads and what they do to the model.

Steep corners are safe to use. The model's banking is exact for the tyres at any slope; only the wings' share is
approximate, which at Zandvoort's 30% moves the corner speed by less than 1%.
