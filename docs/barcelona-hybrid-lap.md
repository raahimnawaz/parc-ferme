# Barcelona hybrid lap and Turn 2 entry

The figures below are the pre-S1 checkpoint on `3cb68e1`. The [paired rerun on corrected geometry](barcelona-paired-draws.md) supersedes the model comparison.

Starting on the main straight, MPCC predicted 158.3 km/h at the Turn 2 entry gate. QSS predicted 152.5 km/h. The continuous hybrid lap predicted 158.4 km/h there. All three ran faster through the gates than the median held-out car. The QSS baseline had the lowest error on entry speed, minimum speed and elapsed time on both holdouts.

## Turn 2 on the original holdouts

The training set contains 523 Barcelona green laps. The six unseen drivers account for 279 reserved laps, and the reserved final stints from other drivers account for 204. The comparison uses the same 258 driver laps and 184 final-stint laps with supported timing and speed as the original T2 experiment. Each model supplies one representative field-car prediction for each metric. These are mean absolute errors against individual laps. [Original fixed-entry experiment](barcelona-turn2-mpcc.md)

| Holdout | Model | Entry speed error (km/h) | Minimum speed error (km/h) | Corner time error (s) |
|---|---|---:|---:|---:|
| Unseen drivers | QSS | 25.67 | 25.69 | 0.423 |
| Unseen drivers | Upstream MPCC | 31.49 | 31.50 | 0.545 |
| Unseen drivers | Whole-lap hybrid | 31.55 | 31.56 | 0.550 |
| Final stints | QSS | 24.07 | 24.18 | 0.401 |
| Final stints | Upstream MPCC | 29.89 | 30.00 | 0.523 |
| Final stints | Whole-lap hybrid | 29.95 | 30.06 | 0.528 |

The local experiment starts at 654.98 m, about 33 m before the first brake application on the training-derived QSS trace. It inherits the QSS speed and a steady-turn state there, carries steering, sideslip and yaw rate through T1, and chooses its own speed at the 842.04 m T2 entry. Only the 951.66 m exit retains the prior QSS boundary speed of 188.09 km/h. Moving the start another 150 m upstream gave 158.47 km/h at entry and 2.203 s between the gates on the 2 m mesh. The full-lap run frees both T2 boundaries. All three models reached their lowest T2 speed at the entry gate.

## The whole lap

QSS provides the racing line, the active-aero schedule and an electrical energy allowance for each distance interval. The dynamic bicycle model plans one periodic trajectory through every corner. All six states close at the main-straight seam, including speed, lateral position, heading error, sideslip, yaw rate and steer angle. A receding-horizon controller then drives the trajectory with 240 m of lookahead, applying about 80 m at a time. Each solve starts from the propagated state and aims for the future state in the periodic plan. Section boundaries are scoring gates. The controller carries state across them.

The hybrid replay deployed and recovered 1.982 MJ, with a 0.588 MJ charge swing inside the 4 MJ store. The QSS policy allows 4.964 MJ of deployment. Where rear braking could not replenish that energy, the planner scaled the segment allowances to 40.5% of the original. The resulting performance differences include the effects of both the transient dynamics and the revised battery use. This benchmark uses the S2 speed-gated electrical policy, fixed 35 kg fuel scenario and field grip fit. The separate Barcelona energy-optimal solver and race-specific deployment modes are outside this run.

The 4 m and 2 m periodic plans gave lap times of 80.474 and 80.492 s. The final controller replay took 80.492 s. Planning and replay share one deterministic vehicle model. The test measures its fit to race telemetry on this circuit.

| Holdout | Laps | Median recorded lap (s) | QSS lap (s) | Hybrid lap (s) | QSS absolute error (s) | Hybrid absolute error (s) |
|---|---:|---:|---:|---:|---:|---:|
| Unseen drivers | 279 | 83.555 | 82.082 | 80.492 | 1.989 | 3.216 |
| Final stints | 204 | 82.388 | 82.082 | 80.492 | 1.279 | 2.207 |

## Section timing

Each row compares both models on identical laps with supported time, entry speed and minimum speed for that section. Counts vary with telemetry coverage. The measured lap times above have independent timing-line support. The overlapping T2 window is scored separately from the eleven sections that sum to one lap.

| Section | Driver laps | QSS MAE (s) | Hybrid MAE (s) | Final-stint laps | QSS MAE (s) | Hybrid MAE (s) |
|---|---:|---:|---:|---:|---:|---:|
| Start to T1 braking | 214 | 0.530 | 0.518 | 159 | 0.533 | 0.520 |
| T1–T3 | 175 | 1.250 | 1.636 | 133 | 1.111 | 1.497 |
| Approach to T4 | 241 | 0.096 | 0.103 | 173 | 0.103 | 0.072 |
| T4 | 235 | 0.204 | 0.200 | 179 | 0.161 | 0.162 |
| T5–T6 | 194 | 0.181 | 0.245 | 137 | 0.147 | 0.334 |
| T7–T8 | 225 | 0.482 | 0.751 | 175 | 0.450 | 0.719 |
| T9 | 246 | 0.286 | 0.554 | 178 | 0.185 | 0.430 |
| Back straight | 235 | 0.192 | 0.118 | 179 | 0.254 | 0.086 |
| T10–T12 | 177 | 0.341 | 0.317 | 128 | 0.232 | 0.231 |
| T13–T14 | 221 | 0.248 | 0.599 | 150 | 0.334 | 0.441 |
| Run to finish | 251 | 0.088 | 0.063 | 186 | 0.105 | 0.065 |

The hybrid improves the back-straight prediction on both holdouts. The T1–T3 time error grows by about 0.39 s on each. At 685 m the unseen drivers were down to a median 287 km/h while both dynamic models were still above 319 km/h. The next diagnostic is braking for T1. Compare brake onset, deceleration versus distance and the driven line on training laps, then test any change against this same gate and lap assignment.

## Reproduce

```sh
.venv/bin/parc-ferme barca-hybrid --plot
```

The run writes lap and section scores, per-lap observations, mesh checks, battery and vehicle traces, the section map and the T1–T2 speed comparison to `reports/11307/hybrid_lap/`.
