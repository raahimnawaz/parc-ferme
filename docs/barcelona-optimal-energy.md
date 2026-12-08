# Barcelona energy-optimal lap and straight-line attribution

These energy and drag figures come from the pre-S1 checkpoint. The [post-S1 corner and braking study](barcelona-paired-draws.md) uses the QSS energy policy.

The Barcelona model uses a fixed racing line and quasi-steady (QSS) grip limits. The new lap solver uses spatial midpoint collocation and IPOPT to choose speed, engine power, signed electric power and axle braking. Model predictive contouring control (MPCC) is the subsequent transient corner experiment.

## Energy-optimal lap

The reference is a representative field car with 35 kg of fuel, tyres eight laps old, straight-mode drag area of 0.50 m² and Overtake inactive. The QSS warm start supplies a fixed active-aero schedule. The two-track tyre limits include aerodynamic load, pitch and roll transfer and rear-drive traction. Front and rear friction brakes are independent. Speed and battery charge are periodic. The solver chooses starting charge within the 4 MJ usable store. The race recharge allowance is 8.5 MJ and the alternative deployment curve is capped at 250 kW over three distance ranges. Their endpoints are scaled from the official 4,657 m centreline to the reconstructed distance. The full power-unit reduction ramp, its reset logic and live Overtake eligibility remain outside this simulation. [FIA Barcelona power-unit information, revision 2](https://www.fia.com/system/files/decision-document/2026_barcelona-catalunya_grand_prix_-_power_unit_information_v2.pdf)

| Spatial grid | Energy-optimal | Speed-gated | Lap gain | Energy deployed and recovered by optimum |
|---|---:|---:|---:|---:|
| 24 m | 84.248 s | 84.523 s | 0.275 s | 6.05 MJ |
| 12 m | 84.313 s | 84.648 s | 0.335 s | 7.13 MJ |

The speed-gated comparator optimises charging and braking on the same mesh and limits positive electrical power to the places selected by the QSS deployment threshold. The energy-optimal version can deploy anywhere the tyre, power and store limits permit. The solve first relaxes the motor direction, then locks each interval to drive or recovery and solves again. IPOPT finds a local solution. The two meshes agree closely on lap time while allowing different deployment traces.

## Fuel and tyre wear

The optimal lap holds mass and tyre grip constant within each scenario. On the 24 m grid the lap took 83.410 s with 15 kg of fuel and 84.931 s with 55 kg. Holding fuel at 35 kg gave 83.194 s on a two-lap set and 86.087 s on an 18-lap set. The race replay starts from an assumed 70 kg, burns 0.976 kg per lap, and can decrease mass within the lap. Its fitted field grip-loss coefficient is 0.00294 per lap in log grip before the fitted age weighting. The inverse window replay uses the fuel estimate for the actual race lap. The policy grid holds fuel and tyre age common across cars to isolate the two quantities under study. Matching also controls tyre compound, age and traffic exposure. S6 separately fits wear by compound, car and stint.

## Held-out predictions

For each of eight straight-mode drag areas (0.20–1.25 m²) and four recovered-energy caps (2, 4, 6 and 8.5 MJ), the car drives a charge-neutral lap. Each cap yields an optimal deployment schedule and an energy shadow price in seconds per MJ. The inverse fit chooses one effective drag per entry and one of these budgets per training lap from full-throttle, brake-off windows. Every training lap has equal weight. For unseen laps both the drag and the usual deployment budget are frozen. A push lap funded by a preceding charge lap lies outside this policy family.

The window replay starts at measured position and speed, integrates the local grade, normal-mode motor limit and drag over the measured duration, and predicts exit speed. Every car uses the same reserved three-lap blocks, starting at laps 7, 22, 37 and 52. The existing Barcelona geometry and tyre calibration came from an earlier driver/stint split. Of 1,690 held-out windows on 204 driver-laps, 763 were also excluded from that earlier geometry fit.

| Held-out exit speed, mean absolute error | 24 m grid | 12 m grid |
|---|---:|---:|
| Common drag and budget | 5.335 km/h | 5.303 km/h |
| Individual drag | 5.316 km/h | 5.297 km/h |
| Individual deployment | 5.335 km/h | 5.311 km/h |
| Both | 5.096 km/h | 5.287 km/h |
| Local speed history | 1.983 km/h | 1.983 km/h |

On 133 matched driver-laps, predicting equal straight times gave a 0.239 s mean absolute error. Fitting deployment and drag gave 0.247 s at 24 m spacing and 0.249 s at 12 m. Relative to equal times, squared error rose 0.7% on the first grid and fell 1.7% on the second. The individual drag and deployment shares remain unresolved.

## Every Barcelona entry

Negative means faster. The observed column is the sum of four independently timed straight sections, compared to eligible drivers from other teams on the same race lap. Each peer must use the same compound, be within five laps of tyre age and within 0.15 in mean traffic exposure. Each side of a model pair gets its fitted drag and deployment budget. We swap each input independently and average the two orders of substitution. A change in drag can change the locally optimal deployment at the same budget. Subtracting the two model terms from the measured gap leaves the remainder. All figures below are seconds per lap, and each driver-lap carries equal weight.

| Team | Driver | Matched laps | Measured | Battery 24 m | Drag 24 m | Remainder 24 m | Battery 12 m | Drag 12 m | Remainder 12 m |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Alpine | COL | 7 | +0.022 | +0.210 | -0.238 | +0.050 | +0.002 | +0.026 | -0.006 |
| Alpine | GAS | 7 | +0.090 | +0.329 | -0.440 | +0.201 | -0.039 | +0.086 | +0.042 |
| Aston Martin | ALO | 3 | +1.093 | +0.236 | -0.235 | +1.093 | +0.000 | +0.237 | +0.856 |
| Aston Martin | STR | 0 | — | — | — | — | — | — | — |
| Audi | BOR | 8 | +0.075 | +0.237 | -0.317 | +0.155 | +0.485 | -0.714 | +0.303 |
| Audi | HUL | 2 | +0.079 | +0.348 | -0.485 | +0.216 | +0.000 | +0.000 | +0.079 |
| Cadillac | BOT | 3 | +0.436 | -0.295 | +0.297 | +0.433 | +0.000 | +0.000 | +0.436 |
| Cadillac | PER | 10 | +0.395 | -0.445 | +0.623 | +0.216 | -0.017 | +0.036 | +0.376 |
| Ferrari | HAM | 7 | +0.063 | -0.322 | +0.564 | -0.179 | -0.011 | +0.026 | +0.048 |
| Ferrari | LEC | 9 | -0.129 | -0.399 | +0.599 | -0.329 | -0.004 | +0.003 | -0.128 |
| Haas F1 Team | BEA | 6 | -0.124 | -0.451 | +0.623 | -0.296 | -0.051 | +0.095 | -0.167 |
| Haas F1 Team | OCO | 6 | -0.008 | -0.329 | +0.459 | -0.138 | +0.010 | +0.000 | -0.018 |
| McLaren | NOR | 7 | -0.280 | +0.188 | -0.259 | -0.209 | -0.009 | +0.052 | -0.323 |
| McLaren | PIA | 7 | +0.018 | +0.270 | -0.383 | +0.131 | +0.003 | +0.055 | -0.040 |
| Mercedes | ANT | 5 | -0.096 | +0.204 | -0.266 | -0.034 | +0.010 | +0.000 | -0.106 |
| Mercedes | RUS | 7 | -0.154 | +0.453 | -0.521 | -0.086 | -0.009 | +0.052 | -0.196 |
| Racing Bulls | LAW | 8 | -0.089 | -0.473 | +0.447 | -0.063 | +0.011 | +0.030 | -0.131 |
| Racing Bulls | LIN | 4 | -0.201 | -0.397 | +0.350 | -0.154 | +0.025 | +0.000 | -0.226 |
| Red Bull Racing | HAD | 11 | -0.036 | +0.223 | -0.275 | +0.015 | -0.276 | +0.134 | +0.106 |
| Red Bull Racing | VER | 5 | -0.285 | +0.517 | -0.728 | -0.074 | +0.000 | +0.000 | -0.285 |
| Williams | ALB | 4 | +0.143 | +0.222 | -0.301 | +0.222 | +0.007 | +0.000 | +0.136 |
| Williams | SAI | 7 | +0.143 | +0.277 | -0.365 | +0.231 | +0.027 | +0.021 | +0.096 |

Stroll had three powered-window laps, below the five-training-lap threshold, and no strictly matched field timing. The measured times also reflect exits, weather, slipstream, engine power and vehicle differences outside the two model inputs. Barcelona alone does not distinguish all of these effects.

## Recovery benchmark

The inverse fit also saw synthetic windows generated from three drag values halfway between grid points and different energy caps. Half the scenarios used a speed-gated deployment policy outside the fitted family. With known engine power and air load, the maximum drag error was 0.075 m². With an unobserved engine offset up to 35 kW and air-load variation up to 15%, the maximum error was 0.225 m². The audit uses Hamilton’s sampled entries and durations, rounded exit speeds, lap-level noise and 120 synthetic trials. These recovery errors depend on the simulated policy and the assumed nuisance effects.

## Reproduce

```sh
.venv/bin/parc-ferme barca-backtest
.venv/bin/parc-ferme barca-energy --plot
.venv/bin/parc-ferme debrief 11307
```

The first step creates the Barcelona training line and section timing files. The energy run writes solved speed, power and charge traces, scenario lap times, held-out window predictions, per-lap energy prices, synthetic recovery results and the per-driver time decomposition under `reports/11307/optimal_energy/`. The rebuilt Barcelona debrief displays the lap in **Car model** and the contributions in **Profiles**. The solver uses the [CasADi optimal-control tools](https://web.casadi.org/docs/#optimal-control-with-casadi).
