# Barcelona energy-optimal lap and straight-line attribution

These figures were re-run on 17 December on main, after S1 measured distance along the smoothed path, on the first line-search draw. Where the 6 December run from before S1 reads differently, it is quoted. The [post-S1 corner and braking study](barcelona-paired-draws.md) uses the QSS energy policy.

The Barcelona model uses a fixed racing line and quasi-steady (QSS) grip limits. The new lap solver uses spatial midpoint collocation and IPOPT to choose speed, engine power, signed electric power and axle braking. Model predictive contouring control (MPCC) is the subsequent transient corner experiment.

## Energy-optimal lap

The reference is a representative field car with 35 kg of fuel, tyres eight laps old, straight-mode drag area of 0.50 m² and Overtake inactive. The QSS warm start supplies a fixed active-aero schedule. The two-track tyre limits include aerodynamic load, pitch and roll transfer and rear-drive traction. Front and rear friction brakes are independent. Speed and battery charge are periodic. The solver chooses starting charge within the 4 MJ usable store. The race recharge allowance is 8.5 MJ and the alternative deployment curve is capped at 250 kW over three distance ranges. Their endpoints are scaled from the official 4,657 m centreline to the reconstructed distance. The full power-unit reduction ramp, its reset logic and live Overtake eligibility remain outside this simulation. [FIA Barcelona power-unit information, revision 2](https://www.fia.com/system/files/decision-document/2026_barcelona-catalunya_grand_prix_-_power_unit_information_v2.pdf)

| Spatial grid | Energy-optimal | Speed-gated | Lap gain | Energy deployed and recovered by optimum |
|---|---:|---:|---:|---:|
| 24 m | 84.032 s | 84.504 s | 0.472 s | 6.25 MJ |
| 12 m | 83.929 s | 84.382 s | 0.453 s | 6.39 MJ |

The speed-gated comparator optimises charging and braking on the same mesh and limits positive electrical power to the places selected by the QSS deployment threshold. The energy-optimal version can deploy anywhere the tyre, power and store limits permit. The solve first relaxes the motor direction, then locks each interval to drive or recovery and solves again. IPOPT finds a local solution. The two meshes agree within about 0.1 s on lap time and 0.14 MJ on energy. Before S1 the gains were 0.275 s and 0.335 s; on the S1 track the speed rule deploys 4.79 MJ against the optimum's 6.25 MJ and gives up more of the lap.

## Fuel and tyre wear

The optimal lap holds mass and tyre grip constant within each scenario. On the 24 m grid the lap took 83.665 s with 15 kg of fuel and 84.406 s with 55 kg. Holding fuel at 35 kg gave 83.131 s on a two-lap set and 85.539 s on an 18-lap set. The race replay starts from an assumed 70 kg, burns 0.976 kg per lap, and can decrease mass within the lap. Its fitted field grip-loss coefficient is 0.00328 per lap in log grip before the fitted age weighting. The inverse window replay uses the fuel estimate for the actual race lap. The policy grid holds fuel and tyre age common across cars to isolate the two quantities under study. Matching also controls tyre compound, age and traffic exposure. S6 separately fits wear by compound, car and stint.

## Held-out predictions

For each of eight straight-mode drag areas (0.20–1.25 m²) and four recovered-energy caps (2, 4, 6 and 8.5 MJ), the car drives a charge-neutral lap. Each cap yields an optimal deployment schedule and an energy shadow price in seconds per MJ. The inverse fit chooses one effective drag per entry and one of these budgets per training lap from full-throttle, brake-off windows. Every training lap has equal weight. For unseen laps both the drag and the usual deployment budget are frozen. A push lap funded by a preceding charge lap lies outside this policy family.

The window replay starts at measured position and speed, integrates the local grade, normal-mode motor limit and drag over the measured duration, and predicts exit speed. Every car uses the same reserved three-lap blocks, starting at laps 7, 22, 37 and 52. The existing Barcelona geometry and tyre calibration came from an earlier driver/stint split. Of 1,724 held-out windows on 209 driver-laps, 758 were also excluded from that earlier geometry fit.

| Held-out exit speed, mean absolute error | 24 m grid | 12 m grid |
|---|---:|---:|
| Common drag and budget | 5.156 km/h | 3.939 km/h |
| Individual drag | 5.059 km/h | 3.916 km/h |
| Individual deployment | 5.315 km/h | 3.939 km/h |
| Both | 5.039 km/h | 3.916 km/h |
| Local speed history | 2.013 km/h | 2.013 km/h |

On 134 matched driver-laps, predicting equal straight times gave a 0.242 s mean absolute error. Fitting deployment and drag gave 0.351 s at 24 m spacing and 0.232 s at 12 m. Relative to equal times, squared error rose 69.6% on the first grid and fell 13.0% on the second. On the 24 m grid four cars (Lawson, Lindblad, Ocon and Pérez) sit at the top of the drag grid, 1.25 m², and the battery and drag terms often pull against each other: +0.62 and −1.06 s for Hülkenberg, whose measured gap is +0.09 s. On the 12 m grid every car keeps one budget and every car but Alonso is fitted 0.65 m², so the whole gain over equal times comes from his higher drag (0.80 m²), on his three laps and the laps compared with them. The individual drag and deployment shares remain unresolved. Before S1 the two fits gave 0.247 s and 0.249 s against 0.239 s for equal times on 133 laps.

## Every Barcelona entry

Negative means faster. The observed column is the sum of four independently timed straight sections, compared to eligible drivers from other teams on the same race lap. Each peer must use the same compound, be within five laps of tyre age and within 0.15 in mean traffic exposure. Each side of a model pair gets its fitted drag and deployment budget. We swap each input independently and average the two orders of substitution. A change in drag can change the locally optimal deployment at the same budget. Subtracting the two model terms from the measured gap leaves the remainder. All figures below are seconds per lap, and each driver-lap carries equal weight.

| Team | Driver | Matched laps | Measured | Battery 24 m | Drag 24 m | Remainder 24 m | Battery 12 m | Drag 12 m | Remainder 12 m |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Alpine | COL | 7 | +0.024 | -0.189 | +0.109 | +0.104 | +0.000 | +0.000 | +0.024 |
| Alpine | GAS | 8 | +0.028 | -0.087 | -0.306 | +0.421 | +0.000 | +0.000 | +0.028 |
| Aston Martin | ALO | 3 | +1.075 | +0.767 | -0.622 | +0.930 | +0.000 | +0.334 | +0.741 |
| Aston Martin | STR | 0 | — | — | — | — | — | — | — |
| Audi | BOR | 8 | +0.070 | -0.077 | +0.025 | +0.121 | +0.000 | +0.000 | +0.070 |
| Audi | HUL | 2 | +0.087 | +0.623 | -1.061 | +0.525 | +0.000 | +0.000 | +0.087 |
| Cadillac | BOT | 3 | +0.432 | -0.119 | -0.157 | +0.709 | +0.000 | +0.000 | +0.432 |
| Cadillac | PER | 10 | +0.393 | -0.242 | +0.487 | +0.148 | +0.000 | +0.000 | +0.393 |
| Ferrari | HAM | 6 | +0.046 | -0.125 | +0.312 | -0.141 | +0.000 | +0.000 | +0.046 |
| Ferrari | LEC | 9 | -0.126 | -0.087 | +0.311 | -0.350 | +0.000 | -0.024 | -0.102 |
| Haas F1 Team | BEA | 7 | +0.037 | -0.447 | +0.463 | +0.021 | +0.000 | -0.020 | +0.057 |
| Haas F1 Team | OCO | 6 | -0.001 | -0.241 | +0.379 | -0.138 | +0.000 | +0.000 | -0.001 |
| McLaren | NOR | 7 | -0.284 | +0.562 | -0.225 | -0.622 | +0.000 | +0.000 | -0.284 |
| McLaren | PIA | 7 | +0.026 | +0.591 | -0.304 | -0.261 | +0.000 | +0.000 | +0.026 |
| Mercedes | ANT | 5 | -0.108 | +0.392 | -0.569 | +0.069 | +0.000 | +0.000 | -0.108 |
| Mercedes | RUS | 7 | -0.150 | +0.721 | -0.541 | -0.330 | +0.000 | +0.000 | -0.150 |
| Racing Bulls | LAW | 8 | -0.091 | -0.393 | +0.628 | -0.327 | +0.000 | +0.000 | -0.091 |
| Racing Bulls | LIN | 4 | -0.201 | -0.515 | +0.694 | -0.380 | +0.000 | +0.000 | -0.201 |
| Red Bull Racing | HAD | 11 | -0.020 | -0.096 | -0.290 | +0.366 | +0.000 | +0.000 | -0.020 |
| Red Bull Racing | VER | 5 | -0.284 | +0.173 | -0.654 | +0.197 | +0.000 | +0.000 | -0.284 |
| Williams | ALB | 4 | +0.143 | -0.210 | -0.105 | +0.457 | +0.000 | +0.000 | +0.143 |
| Williams | SAI | 7 | +0.147 | +0.037 | -0.078 | +0.188 | +0.000 | +0.000 | +0.147 |

Stroll had three powered-window laps, below the five-training-lap threshold, and no strictly matched field timing. The measured times also reflect exits, weather, slipstream, engine power and vehicle differences outside the two model inputs. Barcelona alone does not distinguish all of these effects.

## Recovery benchmark

The inverse fit also saw synthetic windows generated from three drag values halfway between grid points and different energy caps. Half the scenarios used a speed-gated deployment policy outside the fitted family. Each case below has 30 trials. The hidden cases add an unobserved engine offset up to 35 kW and an air-load change up to 15%.

| Bench strategy | Engine power and air load | Median drag error | Largest |
|---|---|---:|---:|
| Energy-optimal | known | 0.075 m² | 0.225 m² |
| Energy-optimal | hidden | 0.075 m² | 0.375 m² |
| Speed-gated | known | 0.375 m² | 0.375 m² |
| Speed-gated | hidden | 0.225 m² | 0.525 m² |

Before S1 every case stayed within 0.075 m² with engine and air known and 0.225 m² with them hidden. The energy files have had no commit since they were checked in on 7 December (c39a962), the day after that run, so the shift comes from what they are given: the track S1 measured, and the line and QSS warm start built on main since. With engine and air known every speed-gated error is positive, 19 of 30 at +0.375 m². The fit assumes the optimum, so it reads the rule's slower straights as extra drag, and on the S1 track the rule gives up 0.47 s a lap to the optimum where it gave up 0.28 s before. That link is a reading, not a measured cause. The audit uses Hamilton’s sampled entries and durations, rounded exit speeds, lap-level noise and 120 synthetic trials. These recovery errors depend on the simulated policy and the assumed nuisance effects.

## Reproduce

```sh
.venv/bin/parc-ferme barca-backtest
.venv/bin/parc-ferme barca-energy --plot
.venv/bin/parc-ferme debrief 11307
```

The first step creates the Barcelona training line and section timing files. The energy run writes solved speed, power and charge traces, scenario lap times, held-out window predictions, per-lap energy prices, synthetic recovery results and the per-driver time decomposition under `reports/11307/optimal_energy/`. The rebuilt Barcelona debrief displays the lap in **Car model** and the contributions in **Profiles**. The solver uses the [CasADi optimal-control tools](https://web.casadi.org/docs/#optimal-control-with-casadi).
