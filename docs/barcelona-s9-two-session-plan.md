# S9 • Does the race deployment match the energy optimum? Qualifying and race on one car

Approved by the owner on 2026-12-21; this file is the pre-registration. Step 1 ran and passed. The owner then let
qualifying laps clip, step 1 was re-run with that model, and it passed again. Step 2's rule was amended before any
real lap was fit; both versions stay below.

## Question

Do teams spend the battery the way the S9 energy optimum would in the race, or do they hold it back or harvest
at the end of the straights? The Codex race replays point to the second (the optimal map overshoots the end of the
main straight; an early cut fixes the brake-point speed on 8/8 lines), but on race laps alone a cut, more drag and
less engine power look the same.

## Why one session can't separate them

At the end of the main straight the measured mean fell from 332.5 to 330.1 km/h over 130 m at full throttle
(33-lap diagnostic subset, one line draw, interpolated ~4 Hz samples):

- a = Δ(v²)/(2 s) = (92.36² − 91.69²)/(2 × 130) ≈ 0.47 m/s². At ≈ 800 kg that is ≈ 380 N, ≈ 35 kW at 92 m/s.
- Drag power is ½ ρ CdA v³ ≈ 0.5 × 1.18 × CdA × 784,000 ≈ 463 kW per m² of CdA at this speed.
- So the missing 35 kW is any one of: 0.075 m² more drag, 35 kW of harvest at full throttle, or ≈ 37 kW less
  engine (at 0.95 driveline efficiency).

Parc fermé locks the car from qualifying, so qualifying and the race share drag area and engine. Only the energy
plan changes: a qualifying lap starts with a charged store and may end it empty; a race lap is charge-neutral.
Fitting both sessions with one drag and one engine offset per team breaks the tie.

## First look (seen before this plan was written)

Mean speed on clean laps (no car within 2 s at any corner) along the main straight, 25 m bins, distance from the
timing line. Descriptive only: no intervals, one circuit, positions snapped to one line.

| Distance | Qualifying (52 laps) | Race (312 laps) |
|---|---:|---:|
| 300 m before the line (T14 exit) | 245.3 | 215.2 |
| Just before the line | 294.7 | 301.8 |
| +288 m | 336.5 | 326.5 |
| Peak | 338.0 near +350 m | 330.0 near +475 m |
| +588 m | 328.9 | 328.9 |

Throttle is at 100% on qualifying samples to +588 m, yet qualifying loses 6.7 km/h from +488 to +588 m: about
1.7 m/s², roughly 100 kW more than the drag rise explains, which looks like harvest at full throttle. From T14 to the
line the race out-accelerates qualifying, as if the battery is spent at the end of a flying lap. So the two sessions
do use the battery differently on the same car. The test below is scored on every straight and on held-out laps,
not on this profile.

## Data

| Use | Session | Laps |
|---|---|---|
| Car (drag, engine offset) | Qualifying 11303 | 77 push laps within 3% of the driver's best; 76 with no car within 2 s at T1, 52 clean at every corner |
| Race policy | Race 11307 | Same clean-air rule (312 laps within 3% of the driver's best are clean at every corner), and clear of Overtake as in `drag_bound` |
| Sensitivity only | FP3 11302 | 73 push laps, 34 clean at every corner; setups can still change before qualifying |
| Not used here | FP1 11300, FP2 11301 | Setups can differ from the parc-fermé car; FP1 had 7 reserve or rookie drivers. FP2 long runs stay for race behaviour later |

The race had a car within 1 s at T1 on 222 of 1,063 laps; qualifying on none of 77.

Race scoring keeps the existing 279 unseen-driver and 214 final-stint laps as holdouts.

## Model

Per team: one straight-mode drag area and one engine-power offset, shared by qualifying and race.

- Qualifying policy, amended 2026-12-21 by the owner before step 2: each team's qualifying laps run either the S9
  optimum with a charged store at the start and free charge at the end, or super clipping on the race grid (100, 200
  or 300 m before each long-straight braking point, at 50, 100 or 150 kW; a charged start plus forced harvest, so no
  new solver code). The clip's position and power are pooled across the field, as the race family is, because 1–6
  laps per team can't support a per-team fit. Each team then picks the optimum or that clip.
- Race policy, chosen by fit from four families:
  1. the S9 optimum as solved, including any full-throttle harvest it chooses;
  2. the speed-gated rule;
  3. no deployment over the end of each long straight (cut position fitted);
  4. harvest at full throttle over the end of each long straight (super clipping; position and power fitted).
- Energy budget per race lap fitted, as now.

Family 4 matters: the current race replay copies only the optimum's positive deployment, so it cannot harvest on
throttle. Super clipping is legal and can itself be optimal when braking can't fill the 8.5 MJ allowance. Without
it, a car that super-clips would be scored as "not optimal".

Letting qualifying clip partly brings the confound back there: a clip and more drag both slow the end of a straight.
Windows away from the braking points (T14 to the line, the early main straight, T4, T10) should still pin drag down.
If drag error goes over 0.05 m², that is an honest negative result, and the threshold is not softened.

## Step 1 • Synthetic cars (before any real lap)

Synthetic teams with known drag, hidden engine offset (±35 kW) and air load (±15%), a hidden race policy from the
four families plus positions the fit isn't told about. Sample qualifying and race laps with the real clean-lap
counts and the same noise and rounding as Codex's recovery bench.

Pass only if, with engine and air hidden:

- median drag error ≤ 0.05 m²;
- race family identified in ≥ 80% of cases, unannounced positions included (race-only today: 43/120);
- the joint fit beats the race-only fit on both.

If it fails, stop and report. Real laps are not run.

Step 1 is re-run with the amended qualifying model. Its truths gain qualifying laps that clip: 150 m at 100 kW and
250 m at 75 kW, which the fit isn't told, 200 m at 100 kW, which it is, and fields where alternate teams clip.
Qualifying family identification is reported the way race family identification is, but not gated. The gate is
unchanged.

## Step 1 • Result (2026-12-21): passed, twice

First run, with the qualifying model as first written: 80 synthetic fields per lap design, with engine (±35 kW) and
air (±15%) hidden, each team on its real clean-lap counts (`bench/s9_sessions.py`):

| Lap design | Median drag error | Race family named | Race laps alone |
|---|---:|---:|---|
| Training race laps + seen-driver qualifying | 0.025 m² | 74/80 | 0.037 m², 73/80 |
| Training + final-stint race laps | 0.026 m² | 73/80 | 0.035 m², 72/80 |

All three criteria pass in both designs. What the pass does not show:

- Qualifying sharpens drag, not the family call. The edge is one field in 80, and with engine and air known, race
  laps alone name one more field (39/40 vs 38/40). The family is named well because it is chosen across the field;
  per team, unannounced cuts are named 63–72% of the time.
- At 0.425 m² and a 3 MJ budget the optimum spends nothing in the last 200 m before the three long-straight braking
  points, so a 100–200 m cut is the same lap; 4 of 10 optimum fields were named "cut". No deployment at the end of a
  straight is not by itself suboptimal.
- Clean training race laps: Aston Martin 0, Alpine 1, Audi 2, Cadillac 3. Their race-only drag misses by up to
  0.21–0.35 m² (95th percentile).

Re-run with the amended qualifying model: 4,000 fields, 100 per race policy and qualifying truth (seed 20261225,
`bench/s9_rule.py`), training race laps plus seen-driver qualifying:

| Qualifying truth | Median drag error | Race family named | Qualifying family named | Model as first written |
|---|---:|---:|---:|---:|
| Optimum | 0.026 m² | 94.2% | 99.8% | 0.026 m² |
| Clip 150 m at 100 kW (not on the grid) | 0.031 m² | 95.8% | 100% | 0.044 m² |
| Clip 200 m at 100 kW | 0.026 m² | 94.2% | 100% | 0.065 m² |
| Clip 250 m at 75 kW (not on the grid) | 0.033 m² | 94.5% | 100% | 0.078 m² |
| Alternate teams clip at 150 m | 0.028 m² | 93.8% | 100% | 0.034 m² |
| All | 0.029 m² | 94.5% | 100% | 0.042 m² |

Race laps alone: 0.036–0.037 m², family named in 91.1–92.8% of fields. All three criteria pass on every qualifying
truth, in both lap designs. The model as first written fails once qualifying clips at 200 m or 250 m.

## Step 2 • Real laps, decision rule fixed now

- **Not energy-optimal** if family 2 or 3 wins: for at least 7 of 11 teams the optimum needs a race drag outside the
  qualifying drag's bench-calibrated 95% band while family 2 or 3 sits inside it, and the winner lowers held-out
  clean-air race speed error on unseen drivers.
- **Optimal with super clipping** if family 4 or family 1 wins the same tests.
- **Can't tell** otherwise.

The family is chosen pooled across the field, never per team on a handful of laps. Per-team results are reported
descriptively. Whatever the outcome, it is published with a known-error note.

Amended below before any real lap; this version stays for the record.

## Step 2 • Rule amended before any real lap (2026-12-21)

The rule above was tested on the step 1 re-run's simulated fields first (`bench/s9_rule.py`): 8 race policies, each
with the five qualifying truths, engine and air hidden. Bands and thresholds come from one set of fields
(seed 20261222), the rates below from 4,000 others (seed 20261225). The pooled cost gap is how much better the
best-fitting not-optimal race variant fits the whole field than the best-fitting optimal one. Training race laps
plus seen-driver qualifying, amended qualifying model:

| Rule | "Not optimal" when the race runs the optimum | Not-optimal races caught | Can't tell |
|---|---:|---:|---:|
| As written (7 of 11 teams) | 0% | 0.2% | 81% |
| Pooled drag band | 0.2% | 14% | 60% |
| Pooled cost gap, threshold set on all optimal races | 18% | 84% | 10% |
| Pooled cost gap, threshold set on races that run the optimum | 3.2% | 77% | 16% |

As written, the rule can't say "not optimal": a wrong race family moves the fitted drag by about 0.05 m², inside
every team's qualifying band (0.11–0.30 m²). The evidence is in the pooled fit, not in per-team drag.

**Amended rule.** Fit the field once with each race variant; each team's qualifying laps run the optimum or the
field's clip, as in the model above. A variant's cost is the sum over laps of each lap's mean absolute exit-speed
error.

- **Not energy-optimal** if the best speed-rule or cut variant beats the best optimum or super-clipping variant by
  more than 4.9 km/h of summed lap error, and also predicts unseen drivers' clean-air race windows better. 4.9 is
  the 97.5th percentile of that margin on simulated races that run the optimum.
- **Optimal, super clipping included,** if the best optimum or super-clipping variant fits better and also predicts
  unseen drivers better.
- **Can't tell** otherwise.

**Check before the verdict.** The threshold assumes the simulator's noise and candidate grid. Fit the real laps and
report only the best fit's error per lap, without its family. On simulated fields it is 0.9–3.3 km/h. If the real
laps sit above that, re-run this calibration with both noise terms scaled to match and use its threshold.

**Why the selection criterion changed.** The criterion fixed before the first run asked for ≤ 5% false verdicts in
each class. The threshold set on all optimal races passed (3.4% on the first run's 640 fields). But that class mixes
the optimum with super-clipping races, which are easy to call: on races that run the optimum it said "not optimal"
12–15% of the time. The criterion now also requires ≤ 5% on those races. It was checked on fields the first run never
saw, where the old threshold gave 18%.

**What it can't see.** Every cut of 200 m or more and the speed rule are caught (100%); they lose 0.1–0.7 s a lap
at 5–7 MJ. A 150 m cut loses 0.00–0.09 s a lap: the rule catches it 7% of the time, calls it optimal 9% (all of its
2.2% false "optimal" verdicts), and can't tell the rest. "Not optimal" here means a deployment that costs about
0.1 s a lap or more. On races that run the optimum, the false "not optimal" rate is 2–5% depending on the
qualifying truth.

## Code it needs

- Merge from `codex/t9-benchmark-s9-deployment`: `deploy_allowed` in `EnergyLap.solve`, `bench/s9_recovery.py`,
  `corner_gaps(include_leader=)`, the T9 regression panel and the docs.
- `EnergyLap`: optional start charge and free end charge.
- Race replay: carry the optimum's full-throttle harvest, not only its deployment.
- `s9_recovery`: qualifying laps, family 4, one drag across both sessions.
- Window extraction for qualifying push laps with the clean-air filter.
- `parc-ferme check` on practice and qualifying: it crashes today on the empty pit table OpenF1 sends for those
  sessions, and `car_data_rate` crashes on qualifying's per-segment durations.
