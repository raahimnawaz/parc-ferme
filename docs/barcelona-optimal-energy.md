# Barcelona energy-optimal lap and straight-line attribution

These figures were re-run on 29 December, with the wings and the 250 kW sectors placed at the FIA's distances, on the first line-search draw. Where the 6 December run from before S1 reads differently, it is quoted. The [post-S1 corner and braking study](barcelona-paired-draws.md) uses the QSS energy policy.

The Barcelona model uses a fixed racing line and quasi-steady (QSS) grip limits. The new lap solver uses spatial midpoint collocation and IPOPT to choose speed, engine power, signed electric power and axle braking. Model predictive contouring control (MPCC) is the subsequent transient corner experiment.

## Energy-optimal lap

The reference is a representative field car with 35 kg of fuel, tyres eight laps old, straight-mode drag area of 0.50 m² and Overtake inactive. The field's has since been read at [0.98 m²](straight-mode-drag.md), and nothing on this page has been re-run with it. The QSS warm start supplies a fixed active-aero schedule. The two-track tyre limits include aerodynamic load, pitch and roll transfer and rear-drive traction. Front and rear friction brakes are independent. Speed and battery charge are periodic. The solver chooses starting charge within the 4 MJ usable store. The race recharge allowance is 8.5 MJ and the alternative deployment curve is capped at 250 kW over three distance ranges. Their endpoints are scaled from the official 4,657 m centreline to the reconstructed distance, less the 40 m between the timing line and the start of our lap. The full power-unit reduction ramp, its reset logic and live Overtake eligibility remain outside this simulation. [FIA Barcelona power-unit information, revision 2](https://www.fia.com/system/files/decision-document/2026_barcelona-catalunya_grand_prix_-_power_unit_information_v2.pdf)

| Spatial grid | Energy-optimal | Speed-gated | Lap gain | Energy deployed and recovered by optimum |
|---|---:|---:|---:|---:|
| 24 m | 83.914 s | 84.539 s | 0.625 s | 6.57 MJ |
| 12 m | 83.687 s | 84.341 s | 0.654 s | 6.63 MJ |

The speed-gated comparator optimises charging and braking on the same mesh and limits positive electrical power to the places selected by the QSS deployment threshold. The energy-optimal version can deploy anywhere the tyre, power and store limits permit. The solve first relaxes the motor direction, then locks each interval to drive or recovery and solves again. IPOPT finds a local solution. The two meshes agree within about 0.2 s on lap time and 0.1 MJ on energy. Before S1 the gains were 0.275 s and 0.335 s; on the S1 track the speed rule deploys 4.96 MJ against the optimum's 6.57 MJ and gives up more of the lap.

## Fuel and tyre wear

The optimal lap holds mass and tyre grip constant within each scenario. On the 24 m grid the lap took 83.571 s with 15 kg of fuel and 84.245 s with 55 kg. Holding fuel at 35 kg gave 82.989 s on a two-lap set and 85.492 s on an 18-lap set. The race replay starts from an assumed 70 kg, burns 0.976 kg per lap, and can decrease mass within the lap. Its fitted field grip-loss coefficient is 0.00344 per lap in log grip before the fitted age weighting. The inverse window replay uses the fuel estimate for the actual race lap. The policy grid holds fuel and tyre age common across cars to isolate the two quantities under study. Matching also controls tyre compound, age and traffic exposure. S6 separately fits wear by compound, car and stint.

## Held-out predictions

For each of eight straight-mode drag areas (0.20–1.25 m²) and four recovered-energy caps (2, 4, 6 and 8.5 MJ), the car drives a charge-neutral lap. Each cap yields an optimal deployment schedule and an energy shadow price in seconds per MJ. The inverse fit chooses one effective drag per entry and one of these budgets per training lap from full-throttle, brake-off windows. Every training lap has equal weight. For unseen laps both the drag and the usual deployment budget are frozen. A push lap funded by a preceding charge lap lies outside this policy family.

The window replay starts at measured position and speed, integrates the local grade, normal-mode motor limit and drag over the measured duration, and predicts exit speed. Every car uses the same reserved three-lap blocks, starting at laps 7, 22, 37 and 52. The existing Barcelona geometry and tyre calibration came from an earlier driver/stint split. Of 1,625 held-out windows on 209 driver-laps, 701 were also excluded from that earlier geometry fit.

| Held-out exit speed, mean absolute error | 24 m grid | 12 m grid |
|---|---:|---:|
| Common drag and budget | 4.643 km/h | 4.562 km/h |
| Individual drag | 4.583 km/h | 4.490 km/h |
| Individual deployment | 4.583 km/h | 4.502 km/h |
| Both | 4.592 km/h | 4.465 km/h |
| Local speed history | 2.004 km/h | 2.004 km/h |

On 133 matched driver-laps, predicting equal straight times gave a 0.244 s mean absolute error. Fitting deployment and drag gave 0.238 s at 24 m spacing and 0.221 s at 12 m. Relative to equal times, squared error rose 0.8% on the first grid and fell 21.6% on the second. On the 24 m grid 16 of 21 cars are fitted 1.10 m² and the 6 MJ budget; Albon, Gasly and Hülkenberg get 0.65 m² and 2 MJ, Alonso 0.95 m² and 4 MJ, and Hamilton 1.25 m² and 6 MJ, the top of the drag grid. On the 12 m grid 14 cars are fitted 1.10 m²: Colapinto drops to 0.65 m², and Alonso and Pérez join Hamilton at 1.25 m². On the coarser grid the battery and drag terms cancel to within 0.22 s for every car: +0.96 and −0.80 s for Hülkenberg, whose measured gap is +0.09 s. The individual drag and deployment shares remain unresolved. Before S1 the two fits gave 0.247 s and 0.249 s against 0.239 s for equal times on 133 laps.

## Every Barcelona entry

Negative means faster. The observed column is the sum of four independently timed straight sections, compared to eligible drivers from other teams on the same race lap. Each peer must use the same compound, be within five laps of tyre age and within 0.15 in mean traffic exposure. Each side of a model pair gets its fitted drag and deployment budget. We swap each input independently and average the two orders of substitution. A change in drag can change the locally optimal deployment at the same budget. Subtracting the two model terms from the measured gap leaves the remainder. All figures below are seconds per lap, and each driver-lap carries equal weight.

| Team | Driver | Matched laps | Measured | Battery 24 m | Drag 24 m | Remainder 24 m | Battery 12 m | Drag 12 m | Remainder 12 m |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Alpine | COL | 7 | +0.024 | -0.153 | +0.115 | +0.062 | +0.776 | -0.688 | -0.064 |
| Alpine | GAS | 7 | +0.034 | +0.894 | -0.740 | -0.120 | +0.857 | -0.763 | -0.060 |
| Aston Martin | ALO | 3 | +1.076 | +0.312 | -0.246 | +1.010 | +0.000 | +0.232 | +0.844 |
| Aston Martin | STR | 0 | — | — | — | — | — | — | — |
| Audi | BOR | 8 | +0.071 | -0.080 | +0.061 | +0.090 | -0.100 | +0.052 | +0.118 |
| Audi | HUL | 2 | +0.086 | +0.963 | -0.797 | -0.080 | +0.460 | -0.400 | +0.026 |
| Cadillac | BOT | 3 | +0.431 | +0.000 | +0.000 | +0.431 | +0.000 | +0.000 | +0.431 |
| Cadillac | PER | 10 | +0.392 | -0.096 | +0.069 | +0.420 | -0.096 | +0.305 | +0.184 |
| Ferrari | HAM | 6 | +0.045 | +0.000 | +0.215 | -0.170 | -0.094 | +0.302 | -0.163 |
| Ferrari | LEC | 9 | -0.126 | -0.245 | +0.202 | -0.083 | -0.247 | +0.198 | -0.077 |
| Haas F1 Team | BEA | 7 | +0.039 | -0.294 | +0.242 | +0.090 | -0.263 | +0.215 | +0.087 |
| Haas F1 Team | OCO | 6 | +0.002 | -0.020 | +0.002 | +0.020 | -0.038 | -0.083 | +0.123 |
| McLaren | NOR | 7 | -0.284 | -0.226 | +0.182 | -0.240 | -0.300 | +0.223 | -0.206 |
| McLaren | PIA | 7 | +0.026 | -0.088 | +0.062 | +0.052 | -0.130 | +0.101 | +0.055 |
| Mercedes | ANT | 5 | -0.109 | -0.214 | +0.166 | -0.061 | -0.225 | +0.184 | -0.068 |
| Mercedes | RUS | 7 | -0.150 | +0.000 | -0.037 | -0.114 | -0.077 | +0.027 | -0.101 |
| Racing Bulls | LAW | 8 | -0.091 | -0.055 | +0.046 | -0.081 | -0.211 | +0.176 | -0.056 |
| Racing Bulls | LIN | 4 | -0.201 | +0.000 | -0.013 | -0.187 | -0.057 | +0.036 | -0.179 |
| Red Bull Racing | HAD | 11 | -0.023 | -0.098 | +0.079 | -0.004 | -0.146 | +0.117 | +0.006 |
| Red Bull Racing | VER | 5 | -0.284 | +0.000 | -0.014 | -0.269 | +0.000 | -0.147 | -0.136 |
| Williams | ALB | 4 | +0.144 | +0.842 | -0.697 | -0.001 | +0.777 | -0.706 | +0.073 |
| Williams | SAI | 7 | +0.146 | +0.000 | -0.024 | +0.170 | -0.111 | +0.054 | +0.203 |

Stroll had three powered-window laps, below the five-training-lap threshold, and no strictly matched field timing. The measured times also reflect exits, weather, slipstream, engine power and vehicle differences outside the two model inputs. Barcelona alone does not distinguish all of these effects.

## Recovery benchmark

The inverse fit also saw synthetic windows generated from three drag values halfway between grid points and different energy caps. Half the scenarios used a speed-gated deployment policy outside the fitted family. Each case below has 30 trials. The hidden cases add an unobserved engine offset up to 35 kW and an air-load change up to 15%.

| Bench strategy | Engine power and air load | Median drag error | Largest |
|---|---|---:|---:|
| Energy-optimal | known | 0.075 m² | 0.225 m² |
| Energy-optimal | hidden | 0.075 m² | 0.225 m² |
| Speed-gated | known | 0.375 m² | 0.525 m² |
| Speed-gated | hidden | 0.375 m² | 0.525 m² |

Before S1 every case stayed within 0.075 m² with engine and air known and 0.225 m² with them hidden. Most of that shift came with the S1 track. With engine and air known every speed-gated error is positive, 19 of 30 at +0.375 m² and 1 at +0.525 m². The fit assumes the optimum, so it reads the rule's slower straights as extra drag, and the rule now gives up 0.62 s a lap to the optimum where it gave up 0.28 s before S1. That link is a reading, not a measured cause. The audit uses Hamilton’s sampled entries and durations, rounded exit speeds, lap-level noise and 120 synthetic trials. These recovery errors depend on the simulated policy and the assumed nuisance effects.

## Reproduce

```sh
.venv/bin/parc-ferme barca-backtest
.venv/bin/parc-ferme barca-energy --plot
.venv/bin/parc-ferme debrief 11307
```

The first step creates the Barcelona training line and section timing files. The energy run writes solved speed, power and charge traces, scenario lap times, held-out window predictions, per-lap energy prices, synthetic recovery results and the per-driver time decomposition under `reports/11307/optimal_energy/`. The rebuilt Barcelona debrief displays the lap in **Car model** and the contributions in **Profiles**. The solver uses the [CasADi optimal-control tools](https://web.casadi.org/docs/#optimal-control-with-casadi).
