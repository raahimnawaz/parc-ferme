# Investigation, December 2026

Branch `energy-split`, Barcelona 2026 race only. From 2026-12-08 this branch gathers information and fixes nothing. Every code change below is a test, switched off by default, and every proposal is marked as one and not applied. Steps 1–6 ran before that instruction; [barcelona-energy-split.md](barcelona-energy-split.md) has their full write-up, and this record puts all seven steps in one format. Line-dependent figures are quoted over the eight line-search draws: draw 0 is the page's sweep order, draws 1–7 are seeds 1–7. Each figure is measured unless it says estimated. Each step's scripts and logs are in [out/investigation-2026-12/](../out/investigation-2026-12/). The data files the steps wrote (CSV, NumPy, pickle and JSON) are kept out of the branch, at the same paths under the tag [`energy-split-pre-rebase`](https://github.com/raahimnawaz/parc-ferme/tree/energy-split-pre-rebase/out/investigation-2026-12). `git restore --source=energy-split-pre-rebase --worktree -- out/investigation-2026-12` puts them back in place.

## Summary

Written when step 7 finishes.

## Status

| Step | Status | Commit | What ran | Headline number | Measured or estimated | Open questions |
|---|---|---|---|---|---|---|
| 1. Naive clock | done | b34b44f | A stint-mean clock scored beside the backtest's clocks on the release's held-out laps, 8 draws | Unseen drivers' lap MAE: naive 0.610 s, expected pace 0.691 s (0.685–0.701). Final stints: 0.817 s and 0.522 s | Measured | Why the replay runs 1.02 s slow on Hülkenberg (draw 0) |
| 2. Same energy on the straights | done | f451ee1 | Race replay deploying only in the four zones, same energy per lap, 8 draws | Main straight +0.440 → +0.016 s, T13–T14 −0.444 → −0.136 s, but the sum of the section errors rises from 1.53 to 1.96 s | Measured | The drivers' real allocation (S9). T13–T14 entry gate speed, feed offset unchecked |
| 3. Rear-axle traction limit | done | 1df3523 | Race replay with a rear-axle drive cap, 8 draws. Synthetic bench. Draw-0 sensitivity | T13–T14 −0.444 → −0.359 s, T9 −0.215 → −0.214 s, lap −0.203 → +0.787 s | Measured. Axle parameters estimated | Per-axle tyre grip (S8) |
| 4. Heavy-braking sections | done | 9fca7ec | Revised path with utilisation 0.80–1.00, wings closing over 0.2 or 0.4 s, and each race factor alone, 8 draws | Sum of the five −0.112 s, −0.014 s with rear-axle recovery alone. Wings over 0.4 s: +0.002 s | Measured. The zeroing utilisation is estimated | The 0.49 s gap between the held-out sets. T4 slow and T7–T8 fast |
| 5. Leftover gaps at T3 and T9 | done | bdb5130 | The drivers' speed traces beside the replays on a 5 m grid, and the race replay with T3, T7 or T9 back on the line's curvature, 8 draws | Approach to T4 entered 15.6 km/h fast, T9 26.1 km/h fast. The sim gains 18 km/h out of T3 in 70 m and 48 km/h out of T7 in 60 m | Measured. Split along the line estimated | Line or grip on the exits (step 7) |
| 6. Global line search | done | 64cb572 | Grid search plus collocation (`method="global"`) for car0 and the global field car, and S3's chain | Same car 1.07–2.08 s faster than the 8 draws. S3 misfit 11.7 km/h, against 8.0–9.1 and 4.4. Length 4,562 m, against Hamilton's 4,649 m | Measured. Kernel convergence estimated | Switch the default? Keep the grid stage? |
| 7. Line-fit bench | running | — | Synthetic circuit: one shared line per corner and grip per team, fitted from speed traces | — | — | — |

## Shared inputs

**The eight base backtests** are in [base/](https://github.com/raahimnawaz/parc-ferme/tree/energy-split-pre-rebase/out/investigation-2026-12/base) under the tag: `backtest` (draw 0) and `backtest_1` to `backtest_7`. Each was made by

```
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 PYTHONPATH=<checkout>/src \
  PARC_FERME_DATA=~/parc-ferme/data ~/parc-ferme/.venv/bin/python -W ignore \
  out/investigation-2026-12/base/measure.py backtest SEED OUTDIR
```

with SEED `none` for draw 0 and 1 to 7 for the others (`base/run_draws.sh`). The code was commit 3809e39, the S1 arc-length fix. Its backtest is the same as main's e7495fa, which is this branch's base. In steps 2–5 each bench first replays the unchanged clocks and logs the largest lap-time difference from these folders: 0.0 s every time (measured, in each step's log). The section means in the tables below match too. The session is the Barcelona race (OpenF1 session 11307). Laps are scored on the held-out laps the `9bc83a4` release scored: 279 laps of six unseen drivers and 195 laps of final stints.

**The names** map to the backtest's columns as follows:

- revised path: `fixed`
- race replay (race-conditions replay): `race`
- corrected replay: `calibrated`, equal to the race replay on every lap here
- expected pace: `pace`
- naive clock: `naive`, added in step 1

**Section tables.** [section_tables.md](../out/investigation-2026-12/section_tables.md) has every replay of steps 1–5 for both held-out sets. `tools/section_tables.py` generates it from the raw outputs. The tables below are the unseen drivers' and come from `tools/compact_tables.py`. Each section averages over its own timed laps on each draw. The tables give the mean over the eight draws and, in brackets, the range.

## Step 1. A naive clock beside the lap clocks

**Question.** What do the lap clocks add over a naive clock that puts each lap at the mean of the driver's earlier green laps on the same tyre set?

**Code (b34b44f).** The backtest writes the naive clock into `lap_predictions.csv` (`sim/barcelona_backtest.py`). Nothing else changes: the draw-0 re-run matches the base folder apart from the new column ([step1/logs/energy_naive_0.log](../out/investigation-2026-12/step1/logs/energy_naive_0.log)).

**Ran.**

- `measure.py backtest none OUTDIR` at b34b44f, which gives [step1/naive_0/](https://github.com/raahimnawaz/parc-ferme/tree/energy-split-pre-rebase/out/investigation-2026-12/step1/naive_0).
- `python -W ignore out/investigation-2026-12/step1/naive_clock.py OUT.json base/backtest base/backtest_{1..7}`, which gives [step1/naive_8draws.json](https://github.com/raahimnawaz/parc-ferme/blob/energy-split-pre-rebase/out/investigation-2026-12/step1/naive_8draws.json).

Draws 0–7.

| Mean absolute lap-time error | Unseen drivers, 273 laps | Final stints, 195 laps |
|---|---:|---:|
| Naive clock | 0.610 s | 0.817 s |
| Expected pace | 0.691 s (0.685–0.701) | 0.522 s (0.519–0.524) |
| Race replay, equal to the corrected replay | 0.903 s (0.889–0.921) | 0.835 s (0.789–0.888) |
| Revised path | 1.294 s (1.218–1.387) | 0.677 s (0.663–0.703) |
| Release `9bc83a4`, expected pace / physics | 0.637 / 0.776 s | 0.477 / 0.815 s |

The naive clock gives no forecast for a driver's first green lap, so six unseen-driver laps drop out (279 to 273).

**By section.** The naive clock is a lap clock and has no sections. This is the starting point of the physics replays that the later steps change:

| Unseen drivers, mean signed error [s] | Revised path | Race replay | Corrected replay |
|---|---:|---:|---:|
| Main straight, line to T1 braking | +0.274 (+0.256 to +0.298) | +0.440 (+0.429 to +0.449) | +0.440 (+0.429 to +0.449) |
| Approach to T4 | −0.280 (−0.309 to −0.246) | −0.138 (−0.154 to −0.120) | −0.138 (−0.154 to −0.120) |
| T9 | −0.275 (−0.343 to −0.202) | −0.215 (−0.271 to −0.167) | −0.215 (−0.271 to −0.167) |
| T13–T14 | −0.558 (−0.604 to −0.531) | −0.444 (−0.476 to −0.424) | −0.444 (−0.476 to −0.424) |
| Braking zone T1–T3 | −0.011 (−0.052 to +0.022) | +0.011 (−0.028 to +0.045) | +0.011 (−0.028 to +0.045) |
| Braking zone T4 | +0.070 (+0.063 to +0.077) | +0.077 (+0.070 to +0.084) | +0.077 (+0.070 to +0.084) |
| Braking zone T5–T6 | −0.105 (−0.116 to −0.096) | −0.024 (−0.040 to −0.006) | −0.024 (−0.040 to −0.006) |
| Braking zone T7–T8 | −0.053 (−0.080 to −0.028) | −0.040 (−0.068 to −0.017) | −0.040 (−0.068 to −0.017) |
| Braking zone T10–T12 | −0.013 (−0.020 to +0.000) | +0.001 (−0.007 to +0.013) | +0.001 (−0.007 to +0.013) |
| Back straight | −0.124 (−0.145 to −0.089) | +0.076 (+0.057 to +0.095) | +0.076 (+0.057 to +0.095) |
| Run to finish | −0.085 (−0.100 to −0.074) | +0.051 (+0.040 to +0.060) | +0.051 (+0.040 to +0.060) |
| Whole lap | −1.158 (−1.296 to −1.038) | −0.203 (−0.312 to −0.091) | −0.203 (−0.312 to −0.091) |

**What didn't work, and the negatives.** On unseen drivers the naive clock beats expected pace (0.610 against 0.691 s). The reason is one driver: expected pace runs 1.69 s slow on Hülkenberg's 24 laps. On draw 0 the corrected replay is already 1.02 s slow on him, and the stint-pace term adds 0.67 s. On the other five drivers (249 laps) expected pace leads, 0.595 s (0.592–0.599) against 0.618 s. Split each clock's error into its mean on each stint and the rest. Every physics clock follows the laps within a stint better than the naive clock does (expected pace 0.351 s against 0.431 s), but misses the level (0.586 s against 0.396 s).

**Proposal, not applied.** Keep the naive clock as the floor every clock has to beat. Find out why the replay runs 1.02 s slow on Hülkenberg before changing the pace term. I'd act on that check first, because one driver decides the unseen-driver ranking.

## Step 2. The same energy, moved to the straights

**Question.** Are the race replay's main-straight deficit and its Turns 13–14 gain one battery-allocation error?

**Code (f451ee1).** The lap sim takes a per-segment deployment map (`RaceLoads.deploy_map`) and a fixed energy budget (`simulate(..., budget_mj=...)`). The new bench is `bench/energy_split.py`. With neither, the draw-0 backtest writes the same files byte for byte ([step2/logs](../out/investigation-2026-12/step2/logs/), `energy_map_none_0.log` and `energy_budget_none_0.log`).

**Ran.** `python -W ignore -m parc_ferme.bench.energy_split OUT base/backtest base/backtest_{1..7}` gives [step2/relocate/](https://github.com/raahimnawaz/parc-ferme/tree/energy-split-pre-rebase/out/investigation-2026-12/step2/relocate): `summary.json`, plus `laps.csv` and `sections.csv` for each draw. Draws 0–7. It replays every scored lap three ways: deploying anywhere below v\* (the race replay), only inside the four straight-mode zones at the same energy per lap, and in the zones spending only what the lap recovers. Nothing is fitted to lap time.

| Unseen drivers, mean signed error [s] | Race replay | Same energy, straights only | Straights, spending only what it recovers |
|---|---:|---:|---:|
| Main straight, line to T1 braking | +0.440 (+0.429 to +0.449) | +0.016 (−0.004 to +0.034) | +0.052 (+0.033 to +0.074) |
| Approach to T4 | −0.138 (−0.154 to −0.120) | −0.391 (−0.436 to −0.349) | −0.388 (−0.432 to −0.347) |
| T9 | −0.215 (−0.271 to −0.167) | −0.055 (−0.089 to −0.027) | −0.055 (−0.089 to −0.027) |
| T13–T14 | −0.444 (−0.476 to −0.424) | −0.136 (−0.169 to −0.117) | −0.136 (−0.169 to −0.117) |
| Braking zone T1–T3 | +0.011 (−0.028 to +0.045) | +0.157 (+0.095 to +0.182) | +0.157 (+0.096 to +0.182) |
| Braking zone T4 | +0.077 (+0.070 to +0.084) | +0.082 (+0.076 to +0.087) | +0.082 (+0.076 to +0.087) |
| Braking zone T5–T6 | −0.024 (−0.040 to −0.006) | +0.245 (+0.220 to +0.283) | +0.245 (+0.220 to +0.283) |
| Braking zone T7–T8 | −0.040 (−0.068 to −0.017) | +0.310 (+0.178 to +0.357) | +0.310 (+0.178 to +0.357) |
| Braking zone T10–T12 | +0.001 (−0.007 to +0.013) | +0.143 (+0.122 to +0.165) | +0.143 (+0.122 to +0.165) |
| Back straight | +0.076 (+0.057 to +0.095) | −0.271 (−0.288 to −0.233) | −0.263 (−0.280 to −0.225) |
| Run to finish | +0.051 (+0.040 to +0.060) | −0.152 (−0.164 to −0.143) | −0.150 (−0.162 to −0.141) |
| Whole lap | −0.203 (−0.312 to −0.091) | −0.048 (−0.164 to +0.135) | +0.002 (−0.107 to +0.189) |

Other measurements over the draws, unseen drivers:

- v\* median: 239 km/h → 314 km/h.
- Speed at the line: 283 km/h → 314 km/h. The drivers do 301 km/h.
- Energy deployed through T13–T14: 0.68 MJ → 0.31 MJ.
- Energy deployed on the run to the finish: 0.00 MJ → 0.69 MJ.
- Sum of the eleven sections' absolute errors: 1.53 s → 1.96 s, larger on every draw.
- Lap MAE: 0.901 s → 0.893 s on unseen drivers, and 0.835 s → 0.914 s on final stints.

**What didn't work.** Confining deployment fixes the main straight and Turns 13–14 together. But every corner section that loses deployment turns slow (T1–T3, T5–T6, T7–T8 and T10–T12, by 0.14 to 0.35 s), and every straight that gains it turns fast. Spending only what the lap recovers moves no section by more than 0.04 s.

**Open.**

- The drivers sit between the two allocations.
- At the T13–T14 entry gate the race replay does 196 km/h and the moved replay 178 km/h, against the drivers' 154 km/h. An offset between the speed and position feeds at that gate isn't checked.

**Proposal, not applied.** Don't hand-allocate deployment between sections, which would fit it to section times. Get the allocation from S9's energy-optimal lap and test it against these section errors. I'd act on this when S9 exists. It is the one test that could explain the main straight and T13–T14 together without a fit.

## Step 3. A rear-axle traction limit, without the relocation

**Question.** Are the exits quick because nothing limits rear traction?

**Code (1df3523).** The rear-axle drive cap is `simulate(..., axle=RearAxle())` in `sim/lapsim.py`, off by default. The synthetic bench is `bench/traction.py`. `bench/energy_split.py` also runs the `traction` and `traction_same_energy` replays. Without an axle, the draw-0 backtest writes the same files byte for byte ([step3/logs](../out/investigation-2026-12/step3/logs/), `energy_traction_off_0.log` and `energy_axle_off_0.log`). The rear weight share (0.54), rear downforce share (0.55) and centre-of-gravity height (0.28 m) are estimates. The wheelbase is the rules' 3.4 m maximum, from a secondary source.

**Ran.**

- `python -m parc_ferme.bench.traction` on a synthetic 3,060 m circuit gives [step3/traction_bench_after.json](https://github.com/raahimnawaz/parc-ferme/blob/energy-split-pre-rebase/out/investigation-2026-12/step3/traction_bench_after.json).
- `python -W ignore -m parc_ferme.bench.energy_split OUT base/backtest base/backtest_{1..7}` gives [step3/traction/](https://github.com/raahimnawaz/parc-ferme/tree/energy-split-pre-rebase/out/investigation-2026-12/step3/traction), draws 0–7.
- `python -W ignore out/investigation-2026-12/step3/traction_sensitivity.py base/backtest OUT.csv` gives [step3/traction_sensitivity_0.csv](https://github.com/raahimnawaz/parc-ferme/blob/energy-split-pre-rebase/out/investigation-2026-12/step3/traction_sensitivity_0.csv): draw 0, each estimate alone at the ends of its range.

| Unseen drivers, mean signed error [s] | Race replay | With the rear-axle limit | Limit, at the replay's energy |
|---|---:|---:|---:|
| Main straight, line to T1 braking | +0.440 (+0.429 to +0.449) | +0.394 (+0.383 to +0.406) | +0.392 (+0.381 to +0.404) |
| Approach to T4 | −0.138 (−0.154 to −0.120) | −0.158 (−0.175 to −0.137) | −0.160 (−0.176 to −0.140) |
| T9 | −0.215 (−0.271 to −0.167) | −0.214 (−0.276 to −0.165) | −0.214 (−0.276 to −0.166) |
| T13–T14 | −0.444 (−0.476 to −0.424) | −0.359 (−0.398 to −0.332) | −0.360 (−0.400 to −0.333) |
| Braking zone T1–T3 | +0.011 (−0.028 to +0.045) | +0.179 (+0.122 to +0.213) | +0.179 (+0.122 to +0.213) |
| Braking zone T4 | +0.077 (+0.070 to +0.084) | +0.127 (+0.110 to +0.142) | +0.127 (+0.110 to +0.142) |
| Braking zone T5–T6 | −0.024 (−0.040 to −0.006) | +0.298 (+0.269 to +0.341) | +0.298 (+0.268 to +0.341) |
| Braking zone T7–T8 | −0.040 (−0.068 to −0.017) | +0.186 (+0.096 to +0.212) | +0.186 (+0.096 to +0.212) |
| Braking zone T10–T12 | +0.001 (−0.007 to +0.013) | +0.292 (+0.271 to +0.334) | +0.292 (+0.271 to +0.334) |
| Back straight | +0.076 (+0.057 to +0.095) | +0.033 (+0.015 to +0.057) | +0.030 (+0.012 to +0.053) |
| Run to finish | +0.051 (+0.040 to +0.060) | +0.010 (−0.000 to +0.021) | +0.008 (−0.003 to +0.019) |
| Whole lap | −0.203 (−0.312 to −0.091) | +0.787 (+0.661 to +0.956) | +0.776 (+0.651 to +0.944) |

**Synthetic bench.** It passes:

- The drive force read back from the speeds never exceeds the rear axle's grip (to 1e-14).
- The limit binds on 83 of 1,530 segments, at 78–186 km/h.
- The energy-neutral lap spends what it harvests, to 2e-10 MJ.
- Costs: 0.64 s at a fixed v\*, and 0.30 s with v\* re-solved (0.27 to 0.39 s over the estimates' ranges).

**What didn't work.** The limit takes a fifth of the T13–T14 gain (−0.444 → −0.359 s) and none of T9's. It turns the five slow-corner sections 0.13 to 0.30 s slow on every draw, and the lap 0.79 s slow. On draw 0, no setting of the three estimates takes T13–T14 below 0.27 s or the main straight below 0.39 s, and every setting makes the lap worse. A third pass condition, that at a fixed v\* the limit only removes speed, failed on 6 of 1,530 points by at most 0.0015 km/h. That is a property of the explicit steps, not of the limit, so it was dropped before any Barcelona run.

**Blocked.** Re-selecting the race replay's straight-mode drag with the limit on. The drag sits at the top of its grid (0.80 m², nominal) on all eight draws. Choosing it again would be a fit to lap time, which the brief rules out, and drag waits for the CFD surrogate.

**Proposal, not applied.** Keep the limit off and revisit it with S8's per-axle tyre model. Real rear tyres are wider than the fronts, which would give the rear more grip per unit load (estimated). I wouldn't act on the cap as built: it explains a fifth of one error and makes five new ones.

## Step 4. The heavy-braking sections

**Question.** Is the revised path's −0.11 s over the five heavy-braking sections a braking error: the utilisation, or the wings switching to corner mode at once?

**Code (9fca7ec).** Wing closing is `simulate(..., wing_close_s=...)`, off by default. The new bench is `bench/braking_split.py`. Without the closing, the draw-0 outputs match step 1's byte for byte apart from the stored run time ([step4/logs/wings_off_0.log](../out/investigation-2026-12/step4/logs/wings_off_0.log)).

**Ran.**

- `python -W ignore -m parc_ferme.bench.braking_split OUT base/backtest base/backtest_{1..7}` gives [step4/braking_split2/](https://github.com/raahimnawaz/parc-ferme/tree/energy-split-pre-rebase/out/investigation-2026-12/step4/braking_split2): `sections.csv` and `corners.csv`, draws 0–7, about 5 min.
- `python step4/scripts/decel_w.py W base/backtest base/backtest_{1..7}`, with W = 0 and 0.4, gives the peak decelerations (`step4/logs/decel_w0.log` and `decel_w0.4.log`).
- `python step4/scripts/factors2.py OUT.csv base/backtest base/backtest_{1..7}` gives each race factor alone (`step4/scripts/factors2_8draws.csv`).

| Unseen drivers, mean signed error [s] | Revised path | Utilisation 0.85 | Utilisation 0.90 | Wings closing 0.4 s | Rear-axle recovery only |
|---|---:|---:|---:|---:|---:|
| Main straight, line to T1 braking | +0.274 (+0.256 to +0.298) | +0.265 (+0.255 to +0.283) | +0.284 (+0.274 to +0.298) | +0.270 (+0.252 to +0.295) | +0.442 (+0.430 to +0.450) |
| Approach to T4 | −0.280 (−0.309 to −0.246) | −0.278 (−0.309 to −0.241) | −0.281 (−0.309 to −0.246) | −0.281 (−0.310 to −0.248) | −0.138 (−0.154 to −0.121) |
| T9 | −0.275 (−0.343 to −0.202) | −0.273 (−0.341 to −0.202) | −0.275 (−0.343 to −0.204) | −0.275 (−0.344 to −0.202) | −0.219 (−0.274 to −0.170) |
| T13–T14 | −0.558 (−0.604 to −0.531) | −0.557 (−0.604 to −0.528) | −0.559 (−0.605 to −0.531) | −0.559 (−0.606 to −0.531) | −0.444 (−0.476 to −0.425) |
| Braking zone T1–T3 | −0.011 (−0.052 to +0.022) | +0.006 (−0.052 to +0.057) | −0.029 (−0.083 to +0.022) | −0.011 (−0.051 to +0.022) | +0.001 (−0.037 to +0.035) |
| Braking zone T4 | +0.070 (+0.063 to +0.077) | +0.076 (+0.063 to +0.089) | +0.063 (+0.050 to +0.077) | +0.070 (+0.063 to +0.077) | +0.070 (+0.063 to +0.077) |
| Braking zone T5–T6 | −0.105 (−0.116 to −0.096) | −0.081 (−0.107 to −0.047) | −0.127 (−0.150 to −0.096) | −0.104 (−0.116 to −0.095) | −0.031 (−0.047 to −0.013) |
| Braking zone T7–T8 | −0.053 (−0.080 to −0.028) | −0.046 (−0.074 to −0.028) | −0.060 (−0.090 to −0.040) | −0.053 (−0.080 to −0.028) | −0.043 (−0.071 to −0.020) |
| Braking zone T10–T12 | −0.013 (−0.020 to +0.000) | +0.018 (−0.018 to +0.053) | −0.044 (−0.081 to −0.009) | −0.012 (−0.020 to +0.001) | −0.012 (−0.019 to +0.002) |
| Back straight | −0.124 (−0.145 to −0.089) | −0.130 (−0.145 to −0.089) | −0.116 (−0.131 to −0.077) | −0.127 (−0.147 to −0.096) | +0.078 (+0.059 to +0.097) |
| Run to finish | −0.085 (−0.100 to −0.074) | −0.091 (−0.100 to −0.086) | −0.079 (−0.087 to −0.074) | −0.088 (−0.102 to −0.076) | +0.053 (+0.041 to +0.061) |
| Whole lap | −1.158 (−1.296 to −1.038) | −1.090 (−1.296 to −0.899) | −1.223 (−1.422 to −1.038) | −1.170 (−1.306 to −1.050) | −0.243 (−0.351 to −0.130) |

Summed over the five heavy-braking sections, unseen drivers:

- Revised path: −0.112 s (−0.167 to −0.075).
- With rear-axle recovery alone: −0.014 s (−0.074 to +0.025).
- With the wings closing over 0.4 s: +0.002 s more (+0.001 to +0.003). The same, at the revised lap's energy: +0.003 s.
- One utilisation step of 0.05: −0.161 s (−0.166 to −0.156).

| Brake utilisation | Brake-work error, training laps | Sum of the five, unseen drivers | Sum of the five, final stints |
|---|---:|---:|---:|
| 0.80 | 0.164 MJ | +0.163 s | +0.652 s |
| 0.85 | 0.138 MJ | −0.027 s | +0.461 s |
| 0.90 | 0.136 MJ | −0.196 s | +0.290 s |
| 0.95 | 0.153 MJ | −0.349 s | +0.137 s |
| 1.00 | 0.177 MJ | −0.486 s | −0.001 s |

| Revised path, peak deceleration above 250 km/h | Into T1 | Into T4 | Into T10 |
|---|---:|---:|---:|
| Wings switching at once | 4.23–4.52 g | 3.64–3.87 g | 3.83–4.07 g |
| Wings closing over 0.4 s | 3.87–4.10 g | 3.16–3.37 g | 3.35–3.52 g |

The drivers' peak deceleration flattens at about 3.5 g above 250 km/h. Their figure isn't computed the same way, so the comparison is rough (estimated).

**What didn't work.**

- **The wings.** Closing over the rules' 0.4 s moves no section by more than 0.002 s, though it brings the peak deceleration down to the drivers' plateau into T4 and T10.
- **The utilisation.** Brake work can't tell 0.85 from 0.90: they differ by 0.001 to 0.011 MJ on each draw. No single value fits both held-out sets. Zeroing the unseen drivers' sum takes about 0.84, which would leave the final stints about 0.49 s slow (both estimated by interpolation).

**Open.**

- Over the five sections, the final stints run 0.485 to 0.489 s slower than the unseen drivers whatever the braking or the energy (0.47 to 0.51 over the draws). Traffic alone takes that gap to 0.384 s, and the full race replay to 0.377 s.
- T4 is +0.04 to +0.09 s and T7–T8 −0.03 to −0.09 s in every replay.

**Blocked.**

- Timing each braking phase from the drivers' speed traces would fit the braking to time, which is the owner's call.
- The sim's braking time can't be checked against the pedal channel. The pedal misses lift-off recovery by the MGU-K (estimated).

**Proposal, not applied.** Give the revised path the race replay's rear-axle recovery limit. It accounts for 0.10 of the 0.11 s, and it is a physical constraint the revised path lacks, since the MGU-K drives only the rear axle. Keep the utilisation fitted to brake work, and the wings instant by default. I'd act on the recovery limit, because it is physics rather than tuning.

## Step 5. The leftover gaps at Turns 3 and 9

**Question.** Where do the race replay's fast approach to T4 (−0.138 s) and fast T9 (−0.215 s) come from?

**Code (bdb5130).** The new bench is `bench/speed_profiles.py`. Nothing else changed.

**Ran.** `python -W ignore -m parc_ferme.bench.speed_profiles OUT base/backtest base/backtest_{1..7}`, about 70 s for draws 0–7. It gives [step5/speed_profiles5/](https://github.com/raahimnawaz/parc-ferme/tree/energy-split-pre-rebase/out/investigation-2026-12/step5/speed_profiles5): `points`, `sections`, `gates`, `minima`, `lengths`, `openings`, `covered` and `draws`. The location checks are in [step5/scripts/](../out/investigation-2026-12/step5/scripts/).

| Unseen drivers, mean signed error [s] | Race replay | T3 on the line's curvature | T7 on the line's curvature | T9 on the line's curvature |
|---|---:|---:|---:|---:|
| Main straight, line to T1 braking | +0.440 (+0.429 to +0.449) | +0.440 (+0.428 to +0.448) | +0.440 (+0.429 to +0.449) | +0.439 (+0.427 to +0.447) |
| Approach to T4 | −0.138 (−0.154 to −0.120) | −0.127 (−0.136 to −0.112) | −0.138 (−0.154 to −0.119) | −0.139 (−0.155 to −0.121) |
| T9 | −0.215 (−0.271 to −0.167) | −0.216 (−0.271 to −0.167) | −0.220 (−0.277 to −0.167) | −0.324 (−0.372 to −0.280) |
| T13–T14 | −0.444 (−0.476 to −0.424) | −0.444 (−0.477 to −0.425) | −0.443 (−0.476 to −0.424) | −0.446 (−0.480 to −0.427) |
| Braking zone T1–T3 | +0.011 (−0.028 to +0.045) | +0.064 (+0.021 to +0.140) | +0.011 (−0.028 to +0.045) | +0.011 (−0.028 to +0.045) |
| Braking zone T4 | +0.077 (+0.070 to +0.084) | +0.079 (+0.071 to +0.088) | +0.077 (+0.070 to +0.084) | +0.077 (+0.070 to +0.084) |
| Braking zone T5–T6 | −0.024 (−0.040 to −0.006) | −0.024 (−0.040 to −0.006) | −0.078 (−0.098 to −0.057) | −0.025 (−0.040 to −0.007) |
| Braking zone T7–T8 | −0.040 (−0.068 to −0.017) | −0.040 (−0.069 to −0.017) | −0.565 (−0.651 to −0.314) | −0.040 (−0.068 to −0.017) |
| Braking zone T10–T12 | +0.001 (−0.007 to +0.013) | +0.001 (−0.007 to +0.013) | +0.001 (−0.007 to +0.013) | −0.003 (−0.010 to +0.007) |
| Back straight | +0.076 (+0.057 to +0.095) | +0.075 (+0.057 to +0.094) | +0.076 (+0.057 to +0.095) | +0.046 (+0.030 to +0.066) |
| Run to finish | +0.051 (+0.040 to +0.060) | +0.051 (+0.039 to +0.060) | +0.051 (+0.040 to +0.060) | +0.050 (+0.038 to +0.058) |
| Whole lap | −0.203 (−0.312 to −0.091) | −0.141 (−0.284 to −0.059) | −0.786 (−0.962 to −0.437) | −0.353 (−0.492 to −0.278) |

**Where the gaps come from.** All speeds are means over the laps, then over the draws.

- The race replay enters the approach to T4 15.6 km/h faster than the drivers (14.1 to 17.0) and T9 26.1 km/h faster (20.8 to 27.5).
- Each section's error splits into a part from the path's length (−0.012 and −0.054 s) and a part from the mean speed (−0.125 and −0.155 s).
- Out of T3 the sim gains 18 km/h on the drivers in 70 m. In the model grip sets that gain, not power: the replay uses only 31–61% of its available power from the apex to 60 m past it.
- Out of T7 it gains 48 km/h in 60 m. Deployment makes about 15 km/h of that.
- The path fit's T7 curvature scale is 1.331 (1.181 to 1.375). It puts the sim's T7 minimum 16 km/h below the drivers'. On the line's own curvature the minimum comes within 1.5 km/h (−3.1 to +8.1), and T7–T8 runs 0.565 s fast.
- The line turns tightest 28.0 m past T9's apex (23.8 to 37.6). The drivers are slowest 9.7 m past it.

**What didn't work.**

- Energy on the straights only: T9 −0.055 s, but T7–T8 +0.310 s.
- The traction limit: T9 stays at −0.214 s.
- T3 back on the line's curvature: the approach moves by 0.011 s.

**Open.** Whether the drivers' path out of these corners or the field car's grip on the exits makes the difference. That is the line-versus-grip question of step 7. A clock offset between the feeds is too small to explain it: 0.1 s of offset is 1.8 km/h (estimated).

**Proposal, not applied.** Fit a corner's curvature factor to that corner's own minimum speed, or to its entry and apex, and leave the exits to a traction or line model. As it stands, T7's factor of 1.33 hides a 48 km/h exit gain behind an apex 16 km/h too slow. I'd act on separating the corner factor from the exit once step 7 says whether the exits are a line or a grip error.

## Step 6. A global line search

**Question.** Against the pattern search's eight draws, what does a global line search (dynamic programming, then collocation) give? The plan asked for three things: the lap time, the corner misfit against 8–9 km/h and against 4.4 km/h, and the length against Hamilton's integrated 4,649 m.

**Code (64cb572).** The new search is in `sim/global_line.py`, reached by `circuit_model(..., method="global")` and `grip.analyse(..., method="global")`. It adds casadi as a dependency. The pattern search stays the default, so no downstream figure changes.

**Ran.** Each script is in [step6/](../out/investigation-2026-12/step6/) with its log. The command form is `PYTHONPATH=src PARC_FERME_DATA=~/parc-ferme/data ~/parc-ferme/.venv/bin/python -W ignore out/investigation-2026-12/step6/<script>.py`.

- `bench_same_car.py`: lap and misfit for one car on the 8 draws and on the global line.
- `bench_chains.py`: S3's chain, pattern search over 8 draws and the global search.
- `bench_polish_starts.py`: the collocation from four starts.
- `refine_global.py`: the pattern search run on from the global line.
- `colloc_mc_*.log`: curvature-rate limits from 1e-3 to 3e-3.
- `diag_polish_split.py` and `diag_polish_converge.py`: the 0.39 s split, and the kernel's convergence with step size.
- `ham_length.py` and `speed_scale_by_driver.py`: lengths.

The four logs of the last two pairs were re-run on 2026-12-08 so that their output is saved. They match the write-up.

| Car | Line | Length | Lap |
|---|---|---:|---:|
| Car0 (mu 1.905, ClA 2.843 m²) | Minimum-curvature | 4,543.3 m | 76.407 s |
| | Pattern search, 8 draws | 4,545.7–4,547.8 m | 74.988–75.480 s |
| | Grid's line | 4,558.2 m | 74.559 s |
| | Global line | 4,562.2 m | 73.396 s |
| Global field car (mu 1.670, ClA 2.341 m²) | Pattern search, 8 draws | 4,545.8–4,547.7 m | 81.072–81.257 s |
| | Global line | 4,557.2 m | 79.998 s |

| S3 corner misfit | Minimum-curvature line | Pattern chain, 8 draws | Global chain |
|---|---:|---:|---:|
| Field car refitted on its own line | 4.4 km/h (car0) | 8.0–9.1 km/h (mean 8.4) | 11.7 km/h |
| Car0 held fixed | 4.4 km/h | 10.7–13.7 km/h (mean 12.6) | 26.2 km/h |

**Length.** Hamilton's lap 44 integrates to 4,648.9 m. His speed channel reads 0.9998 of the position feed's speed on straights, which gives 4,648.1 m rescaled. The field's fastest laps integrate to 4,599.3–4,653.4 m (median 4,633.3 m). The global line is 87–92 m short of Hamilton's lap, the pattern lines 101–103 m and the minimum-curvature line 106 m.

**By section.** Not run: blocked. Putting the global line through the backtest means switching the default line, which moves every downstream figure. That is the owner's call.

**What didn't work.**

- The faster line fits the drivers' corner speeds worse. It takes T1, T7, T9 and T14 on arcs 23–45% wider than the minimum-curvature line, where car0 would be 34–43 km/h faster than the drivers.
- The grid stage decides nothing at Barcelona: the collocation ends on the same line from four starts, within 0.2 ms.
- The collocation's own lap is 0.39 s faster than the lap sim on the built line. Most of the gap (0.24 s) is the built line's curvature. The lap sim's 2 m steps add 0.067 s, and the kernel's 2 m laps run about 0.08–0.10 s slow of where they converge (estimated by extrapolation).
- The plan's 2 m stations and a rate limit in the grid weren't built. The grid's knots are 20 m apart, and the collocation holds the rate limit.

**Proposal, not applied.** Keep the pattern search as the default and keep `method="global"` as an option. Drop the grid stage if the search time matters: it takes 22 s and decides nothing here. I wouldn't switch the default, because the faster line moves the corner speeds away from the drivers'.

## Step 7. A line fitted to the data (bench only)

Running. This section is filled in as the bench runs.
