# Barcelona's real road, and where the corner errors come from

The model can now drive on the surveyed road: the real white lines, the crests and dips, and the banking
(`surveyed=("road", "dips", "banking")` on `circuit_model` and `grip.analyse`). None of it is fitted to laps. It stays
**off**: it puts the line where cars drive, but corner speeds it wasn't fitted on get worse, because it uncovers two
other errors.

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
| Model now | 4.0 m | 34%, by up to 6.4 m |
| Model on a surveyed road (first version, before the photo) | 1.9 m | 3% |

## The test

Eight draws of the line search, each car refitted to the training laps on its own line. The rule: a lower mean miss than
now on both holdouts, and better on at least 6 of 8 draws in each. The bench is `python -m parc_ferme.bench.road OUT`
([every draw and corner](barcelona-road.csv)).

| RMS corner-speed miss [km/h] | Unseen drivers | Final stints | Tyre grip | Downforce area [m²] |
|---|---|---|---|---|
| Now | **6.40** | **8.14** | 1.81 | 2.47 |
| Real white lines | 11.16 | 11.98 | 1.98 | 2.30 |
| and dips | 8.33 | 9.49 | 1.83 | 3.18 |
| and banking | 8.44 | 9.47 | 1.62 | 3.52 |

**It misses the rule.** A first version, on a road centre about 1 m off, [scored 5.40 and 6.48](barcelona-t1-error.md). That
does not survive the measured edges. T1 goes from +9.5 to −3.1 km/h, but T14 goes to −21.7 and T12 to +9.0.

## Where in each corner

Each corner is cut into 100 slices of 3 m, with 55–231 real samples from held-out laps in each
(`python -m parc_ferme.bench.slices OUT now banking`, [every slice](barcelona-road-slices.csv)).

![Real and modelled speed through nine corners](barcelona-road-slices.png)

Time error on the surveyed road, in milliseconds. Negative means the model gains time.

| Corner | 150–60 m before | 60–15 m before | Apex ±15 m | 15–60 m after | 60–150 m after |
|---|---|---|---|---|---|
| T1 | −109 | +51 | −38 | −144 | −292 |
| T3 | −275 | −22 | −8 | −26 | −136 |
| T4 | −79 | +39 | −33 | −137 | −298 |
| T5 | −117 | +81 | −22 | −243 | −322 |
| T7 | −62 | +27 | −37 | −210 | −309 |
| T9 | −77 | +6 | −8 | −21 | −64 |
| T10 | −10 | +220 | −66 | −293 | −462 |
| T12 | −133 | +17 | −100 | −176 | −372 |
| T14 | −2 | +104 | +32 | −28 | −40 |

- **The exit is the largest error at seven of the nine corners.** From 10 to 80 m after the apex the model pulls 1.5 g at
  T7 where real cars pull 0.8, and 1.7 against 0.9 at T5. The drivers are at 50–83% throttle there. The windows overlap
  between neighbours such as T3 and T4, so the columns can't be added into a lap.
- **The model's slowest point is 10–29 m too early** at every corner but T3. It turns in hard, then leaves early.
- **T14 is the line.** Real cars hold about 213 km/h for over 100 m. Held to within 0.3–1.5 m of the rubber, the model misses
  T14 by at most 6 km/h, because the radius is 106–112 m instead of 93 m. The model's own clock prefers that path too, but
  [its search never finds it](barcelona-whole-model.md#t14-the-search-gets-stuck).
- **T12 is not the line.** The model is still 11–15 km/h too fast on the rubber.
- T9 and T10 can't be separated this way: the rubber is too faint there to give a sensible path.

**Tested and rejected:** a rear-axle traction limit in the search and the fit. The miss was 8.72 and 9.99 km/h against
8.44 and 9.47 without it. The exits were [traced afterwards](barcelona-exits.md): battery power, the driver's pedal and drivetrain losses.

**Tested since:** the same road with those three switched on in the search as well
([the whole model](barcelona-whole-model.md)). Exits and lap time come much closer, and T14 still fails the rule.

## Published ranges for grip and downforce

| Quantity | Range | Source |
|---|---|---|
| Peak sideways tyre grip | 1.80 at 2,000 N per tyre, 1.45 at 6,000 N | [Perantoni and Limebeer](https://ora.ox.ac.uk/objects/uuid:ce1a7106-0a2c-41af-8449-41541220809f), parameter table |
| Peak sideways tyre grip | 2.0 at 3,000 N, less 0.05 per 1,000 N more: the mean of 1.85 at the front and 2.15 at the rear | [TUM's F1 car](https://github.com/TUMFTM/laptime-simulation/blob/master/laptimesim/input/vehicles/F1_Shanghai.ini) |
| Downforce area in corners, 2026 | about 3.2–4.3 m² | Low end: the same paper's 3.0 × 1.5 m², less the 30% [the rules aim for](https://www.redbull.com/ca-en/f1-new-rules-regulations). TUM's car, less the same 30%, gives 3.4. High end: 2.8 × 1.55 m² from [a 2026 lap study](https://nhsjs.com/2026/quantifying-the-impact-of-2026-formula-one-technical-regulations-on-lap-performance-and-optimal-electrical-energy-deployment-strategy/), which also uses 2.5 |

The model now fits a downforce area of 2.47 m², outside the range, and grip of 1.81, inside it. On the whole
surveyed road both are inside. That supports the road, and says the wrong road was bending the car. Both tyre figures are for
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
