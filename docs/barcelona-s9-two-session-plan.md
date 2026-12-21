# S9 • Does the race deployment match the energy optimum? Qualifying and race on one car

Draft for the owner's approval. Nothing here has run. Once approved, this file is the pre-registration.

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

- Qualifying policy: the S9 optimum with a charged store at the start and free charge at the end (new solver option;
  today the solver forces periodic charge).
- Race policy, chosen by fit from four families:
  1. the S9 optimum as solved, including any full-throttle harvest it chooses;
  2. the speed-gated rule;
  3. no deployment over the end of each long straight (cut position fitted);
  4. harvest at full throttle over the end of each long straight (super clipping; position and power fitted).
- Energy budget per race lap fitted, as now.

Family 4 matters: the current race replay copies only the optimum's positive deployment, so it cannot harvest on
throttle. Super clipping is legal and can itself be optimal when braking can't fill the 8.5 MJ allowance. Without
it, a car that super-clips would be scored as "not optimal".

## Step 1 • Synthetic cars (before any real lap)

Synthetic teams with known drag, hidden engine offset (±35 kW) and air load (±15%), a hidden race policy from the
four families plus positions the fit isn't told about. Sample qualifying and race laps with the real clean-lap
counts and the same noise and rounding as Codex's recovery bench.

Pass only if, with engine and air hidden:

- median drag error ≤ 0.05 m²;
- race family identified in ≥ 80% of cases, unannounced positions included (race-only today: 43/120);
- the joint fit beats the race-only fit on both.

If it fails, stop and report. Real laps are not run.

## Step 2 • Real laps, decision rule fixed now

- **Not energy-optimal** if family 2 or 3 wins: for at least 7 of 11 teams the optimum needs a race drag outside the
  qualifying drag's bench-calibrated 95% band while family 2 or 3 sits inside it, and the winner lowers held-out
  clean-air race speed error on unseen drivers.
- **Optimal with super clipping** if family 4 or family 1 wins the same tests.
- **Can't tell** otherwise.

The family is chosen pooled across the field, never per team on a handful of laps. Per-team results are reported
descriptively. Whatever the outcome, it is published with a known-error note.

## Code it needs

- Merge from `codex/t9-benchmark-s9-deployment`: `deploy_allowed` in `EnergyLap.solve`, `bench/s9_recovery.py`,
  `corner_gaps(include_leader=)`, the T9 regression panel and the docs.
- `EnergyLap`: optional start charge and free end charge.
- Race replay: carry the optimum's full-throttle harvest, not only its deployment.
- `s9_recovery`: qualifying laps, family 4, one drag across both sessions.
- Window extraction for qualifying push laps with the clean-air filter.
- `parc-ferme check` on practice and qualifying: it crashes today on the empty pit table OpenF1 sends for those
  sessions, and `car_data_rate` crashes on qualifying's per-segment durations.
