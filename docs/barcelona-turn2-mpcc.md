# Barcelona Turn 2 corner control

The figures below are the pre-S1 checkpoint on `3cb68e1`. The [paired rerun on corrected geometry](barcelona-paired-draws.md) supersedes the model comparison.

The dynamic controller matched the quasi-steady-state (QSS) corner time within 6 ms when tracking its speed
profile. When allowed to choose its speed, it took a further 0.099 s off an already fast prediction. Across
both Barcelona holdouts, QSS remains the better predictor of elapsed corner time.

## QSS reference check

The baseline is the S2 two-track field car refitted on the original 523 training laps. The timing gates are
842.04 and 951.66 m along its racing line. They bracket the same fractional lap window used for the S2
minimum-speed comparison. Both controllers enter at 152.53 km/h and must exit at 188.09 km/h, on the
reference line with the velocity tangent to it. Public telemetry supplies the observations only after the
model runs. [S2 fit and holdouts](s2-barcelona.md#which-model-predicts-corner-speeds)

| Mode | Time between gates | Minimum including gates | Minimum at the original S2 interior nodes | Largest lateral offset |
|---|---:|---:|---:|---:|
| QSS | 2.32578 s | 152.53 km/h | 153.77 km/h | 0.00 m |
| MPCC tracking QSS speed | 2.31988 s | 152.53 km/h | 153.46 km/h | 0.19 m |
| MPCC choosing its speed | 2.22067 s | 152.53 km/h | 153.47 km/h | 0.31 m |

The tracking run uses the QSS speed profile as a soft target. Elapsed time comes from the simulated motion.
Its 0.25% time difference passed the 1% tolerance set before scoring. The free run removes the speed-tracking
penalty. Both runs use the same boundary speeds, geometry, car, actuators and contouring penalty. Halving
spatial spacing from roughly 2 m to 1 m changed the free time by 0.082 ms and its S2 minimum by 0.002 km/h.

## Held-out telemetry

All 279 laps from the six unseen drivers and all 204 laps from the other drivers’ reserved final stints kept
their original assignments. We interpolated the two physical gate crossings from position data and sampled
the speed channel between them. Both metrics below use the same laps with supported gate timing and speed.
The remaining 21 driver laps and 20 final-stint laps lacked joint coverage. Each model makes one field-car
prediction, scored against each supported lap. Errors below are mean absolute errors.

| Holdout | Paired laps | Median recorded time | QSS time error | MPCC time error | QSS minimum-speed error | MPCC minimum-speed error |
|---|---:|---:|---:|---:|---:|---:|
| Unseen drivers | 258 / 279 | 2.743 s | 0.423 s | 0.528 s | 25.69 km/h | 25.69 km/h |
| Final stints | 184 / 204 | 2.716 s | 0.401 s | 0.506 s | 24.18 km/h | 24.18 km/h |

Both models reach their lowest speed at the fixed entry gate. Median measured entry speeds were 126.7 and
129.1 km/h, and exit speeds were 167.2 and 168.7 km/h. The simulation carries excess speed into and out of
the window. The follow-up starts before T1 braking, propagates the entry state through T1–T2 and compares
all eleven sections of a continuous lap. [Upstream T2 and full-lap results](barcelona-hybrid-lap.md)

For continuity with the original S2 score, we also compared the minimum at the native interior simulation
nodes with the lowest telemetry sample in S2’s fractional window on the measured reference. On the same
paired laps this error fell from 29.03 to 28.73 km/h for unseen drivers and from 27.19 to 26.90 km/h for
final stints. The two geometries have different lengths and the S2 sampling convention excludes the simulated
entry boundary. Its 0.30 km/h change disappears when both minima include the physical gates.

## Controller and reproduction

The controller adapts the engine-map-pinn Frenet bicycle formulation to the Barcelona S2 car. It represents
body sideslip, yaw rate and steering angle explicitly. Wheel loads include longitudinal and lateral
transfer. Left and right load-sensitive Pacejka forces sum at each axle, with the S2 axle peaks limiting
combined force. Rear drive follows the reference deployment policy and power limit. Drag, gradient and
rolling resistance enter the longitudinal balance. Yaw inertia is assumed to be mass times the two
axle-to-centre-of-gravity distances. The steering rate limit is 0.9 rad/s. Entry yaw and sideslip are
initialised from a steady turn, since neither is measured.

A spatial implicit-midpoint solve plans to the exit, accounting for forward progress and lateral offset.
It applies about 20 m of each plan and solves again from the propagated state. This deterministic experiment
uses the same dynamics in planning and propagation. It tests an isolated corner with prescribed boundary
speeds. A complete lap also needs the surrounding corners to determine those speeds and the carry-over yaw
and steering states.

From a checkout with the Barcelona race ingested, run:

```sh
.venv/bin/parc-ferme barca-turn2 --plot
```

The command writes the two-mesh predictions, controller traces, all assigned lap keys and paired scores to
`reports/11307/turn2_mpcc/`. The plot option adds the speed profile and a figure comparing both simulations
with telemetry at twelve positions through the corner.
