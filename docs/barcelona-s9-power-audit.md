# Why all 11 teams reached the lower engine limit

The original fit prefers less combined power in some parts of the lap and more in others. Its one engine
offset per team cannot express that pattern. It changes drag and engine power together to compensate for
where the assumed battery policy spends energy. The data do not establish a common 35 kW engine deficit.

This exploratory follow-up leaves the [two-session decision rule](barcelona-s9-two-session-plan.md)
unchanged. The original verdict remains inconclusive. The race policy with a 100 m early cut won the
training comparison narrowly and lost to the optimum on unseen drivers. We use the 100 m cut as the
reference below, alongside alternative policies.

## Reproduction

The original Barcelona field uses 90 clean race laps and 39 qualifying laps from the training drivers.
One team, Aston Martin, contributes only qualifying laps. The race evaluation uses 399 full-throttle
windows from unseen drivers and a separate 513 windows from final stints. The 67 unseen Aston Martin
windows lack a training race budget and stay out. The score is mean absolute exit-speed error in km/h,
using measured entry speed and duration. Training gives each lap one vote. Evaluation gives each window
one vote.

We reproduced the original scores with the 4,551.66 m reference line and its 4,623.00 m corrected path.
The older 4,567.47 m reference is incompatible with this policy bank. The audit checks the line length.

For each team we refit drag and the energy cap of each lap at every engine setting from −35 to +35 kW
in 5 kW steps. The team can use the optimum or the shared qualifying clip. At the chosen clip all 11
lower-bound minima were strict. Choosing the first entry of a tied array cannot explain the result.

| Fit | Lower limit | Upper limit | Median drag area, m² | Unseen drivers | Final stints |
|---|---:|---:|---:|---:|---:|
| 100 m cut | 11/11 | 0/11 | 1.20 | 4.405 | 4.419 |
| Energy optimum | 11/11 | 0/11 | 1.20 | 4.184 | 4.425 |
| Speed rule | 2/11 | 5/11 | 0.80 | 3.720 | 3.820 |
| 100 m cut with engine fixed at 400 kW | — | — | 1.25 | 4.519 | 4.416 |
| 100 m cut using race data only | 6/10 | 4/10 | 0.875 | 3.811 | 3.924 |
| Qualifying only | 8/11 | 0/11 | 1.25 | — | — |

The model applies the nominal engine power at full throttle and estimates a constant correction.
Electrical power follows a precomputed schedule, subject to speed and zone limits. Drag costs more
power as speed rises. Different combinations can give similar speed changes over a short interval.
In particular, fixing engine power barely changes the final-stint result.

## Where the conflict starts

Mean speed error below is simulated minus observed on the training windows. Zone numbers refer to
the timing sections used by the energy solver.

| Section | Qualifying | Race | Teams at −35 kW after excluding section from training |
|---|---:|---:|---:|
| 1 · Start to T1 braking | −5.03 | −1.93 | 11 |
| 3 · Approach to T4 | +0.45 | +1.78 | 4 |
| 5 · After T5 through T6 | +10.42 | +3.38 | 3 |
| 8 · Back straight | +1.50 | +3.58 | 7 |
| 11 · Run to the finish | +16.87 | +2.86 | 3 |

Removing sections 5 and 11 together leaves zero teams at the lower limit and ten at the upper limit.
The held-out windows still cover every section. Their errors become 4.101 and 4.105 km/h. Removing
those sections from the score would hide the problem.

## Electrical assistance as a controlled test

We halved positive motor requests in windows starting in sections 5 and 11 and integrated the windows
again. Regeneration, measured inputs and the candidate grid stayed unchanged. Each row refits the
parameters. The 50% change is a diagnostic perturbation. It does not rebalance the battery over a lap.

| 100 m cut experiment | Lower / upper limits | Unseen drivers | Final stints |
|---|---:|---:|---:|
| Original | 11 / 0 | 4.405 | 4.419 |
| Change race only | 3 / 6 | 4.547 | 4.345 |
| Change qualifying only | 9 / 0 | 4.314 | 4.298 |
| Change both | 3 / 7 | 3.751 | 3.813 |
| Change both and fix engine at 400 kW | — | 4.450 | 4.327 |

Changing both reduces the errors by 14.9% and 13.7%. Seven teams then reach +35 kW. The qualifying
overshoots in sections 5 and 11 shrink to 5.38 and 11.75 km/h while race speeds there become 6.36 and
3.76 km/h too slow. Under the speed rule the same intervention makes unseen-driver error worse,
from 3.720 to 4.584. This sensitivity limits what we can infer about real electrical deployment.

The next discriminating test is a charge-balanced redistribution between the run to the finish and
the start of the lap, with separate qualifying and race schedules. A useful change should improve
both groups without moving the engine estimates to the opposite boundary.

## Reproduce

Use the same setup and saved banks as step 2. The command writes `profiles.csv` and `zones.csv` in a
separate directory. In the CSV the signed residual is observed minus fitted.

```sh
python -m parc_ferme.bench.s9_power_audit "$setup" "$s9_bank" reports/power
```
