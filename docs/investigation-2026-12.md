# Investigation, December 2026

Branch `energy-split`, Barcelona 2026 race only. From 2026-12-08 this branch gathers information and fixes nothing. Every code change below is a test, switched off by default, and every proposal is marked as one and not applied. Steps 1–6 ran before that instruction; [barcelona-energy-split.md](barcelona-energy-split.md) has their full write-up, and this record puts all seven steps in one format. Steps 8–10 act on three of the proposals, at the owner's go on 2026-12-16, on the branch `followups` off this one. Step 8 changes the revised path itself, so it isn't switched off. Line-dependent figures are quoted over the eight line-search draws: draw 0 is the page's sweep order, draws 1–7 are seeds 1–7. Each figure is measured unless it says estimated. Each step's scripts and logs are in [out/investigation-2026-12/](../out/investigation-2026-12/). The data files the steps wrote (CSV, NumPy, pickle and JSON) are kept out of the branch, at the same paths under the tag [`energy-split-pre-rebase`](https://github.com/raahimnawaz/parc-ferme/tree/energy-split-pre-rebase/out/investigation-2026-12). `git restore --source=energy-split-pre-rebase --worktree -- out/investigation-2026-12` puts them back in place.

## Summary

The brief asked whether the revised path's fast-corner bias and its main-straight deficit are one battery-allocation error. The one allocation tested says no. Moving the same energy onto the straights fixes the main straight and Turns 13–14 together (step 2), as one allocation error would, but every corner section that loses deployment turns slow, and the sum of the section errors grows from 1.53 to 1.96 s. Whether the drivers' real allocation does better is S9's test.

The other gaps have causes of their own. The heavy-braking 0.11 s is front-axle recovery energy, a physical limit the revised path lacks (step 4). The fast approaches to T4 and T9 are speed carried out of T3 and T7 (step 5). A rear-axle traction cap explains a fifth of T13–T14 and makes five new errors (step 3). A global line search finds a faster line that fits the drivers' corner speeds worse (step 6). On synthetic races, a line fitted from braking samples and corner minima tells each corner's radius, against the other corners, apart from each team's grip, to about 1% of radius, though its intervals come out too narrow. It can't tell the line's overall width apart from the field's grip (step 7). The naive clock beats expected pace on unseen drivers because of one driver (step 1).

Steps 8–10 acted on the three proposals that were ready. The rear-axle recovery limit is physics, but the path fit soaks it up: refitted, it loosens T5 and T8, and the heavy-braking sections go back to −0.14 s (step 8). The replay runs slow on Hülkenberg for two reasons of about 0.45 s each, his team's corners and the traffic term on a driver who ran close behind, and the replay lacks the tow down the main straight (step 9). By their own speeds T5 and T7 are average corners, not the path's two tightest, so the path's factors there carry something besides the corners. Braking and minima disagree at four other corners, though, so their fit can't set the path's corners yet (step 10). The next tests are each team's grip from braking in the replay (step 10) and the tow (step 9). The allocation waits for S9, and the traction limit for S8's per-axle tyres.

## Status

| Step | Status | Commit | What ran | Headline number | Measured or estimated | Open questions |
|---|---|---|---|---|---|---|
| 1. Naive clock | done | b34b44f | A stint-mean clock scored beside the backtest's clocks on the release's held-out laps, 8 draws | Unseen drivers' lap MAE: naive 0.610 s, expected pace 0.691 s (0.685–0.701). Final stints: 0.817 s and 0.522 s | Measured | Why the replay runs 1.02 s slow on Hülkenberg (draw 0) |
| 2. Same energy on the straights | done | f451ee1 | Race replay deploying only in the four zones, same energy per lap, 8 draws | Main straight +0.440 → +0.016 s, T13–T14 −0.444 → −0.136 s, but the sum of the section errors rises from 1.53 to 1.96 s | Measured | The drivers' real allocation (S9). T13–T14 entry gate speed, feed offset unchecked |
| 3. Rear-axle traction limit | done | 1df3523 | Race replay with a rear-axle drive cap, 8 draws. Synthetic bench. Draw-0 sensitivity | T13–T14 −0.444 → −0.359 s, T9 −0.215 → −0.214 s, lap −0.203 → +0.787 s | Measured. Axle parameters estimated | Per-axle tyre grip (S8) |
| 4. Heavy-braking sections | done | 9fca7ec | Revised path with utilisation 0.80–1.00, wings closing over 0.2 or 0.4 s, and each race factor alone, 8 draws | Sum of the five −0.112 s, −0.014 s with rear-axle recovery alone. Wings over 0.4 s: +0.002 s | Measured. The zeroing utilisation is estimated | The 0.49 s gap between the held-out sets. T4 slow and T7–T8 fast |
| 5. Leftover gaps at T3 and T9 | done | bdb5130 | The drivers' speed traces beside the replays on a 5 m grid, and the race replay with T3, T7 or T9 back on the line's curvature, 8 draws | Approach to T4 entered 15.6 km/h fast, T9 26.1 km/h fast. The sim gains 18 km/h out of T3 in 70 m and 48 km/h out of T7 in 60 m | Measured. Split along the line estimated | Line or grip on the exits (step 7) |
| 6. Global line search | done | 64cb572 | Grid search plus collocation (`method="global"`) for car0 and the global field car, and S3's chain | Same car 1.07–2.08 s faster than the 8 draws. S3 misfit 11.7 km/h, against 8.0–9.1 and 4.4. Length 4,562 m, against Hamilton's 4,649 m | Measured. Kernel convergence estimated | Switch the default? Keep the grid stage? |
| 7. Line-fit bench | done | d5e7f63 | 100 synthetic races in each of three worlds: one radius factor per corner, shared by every car, fitted with each team's μ and C<sub>L</sub>A from braking samples and corner minima | Team μ against the field: calibrated in every world, error 0.7–0.8% against a 2.4% spread. Line shape: error 0.8% of radius against a 9.1% spread, but 95% intervals cover 77% (a bench readout error; fixed in step 10, braking alone's cover 90%) | Measured on synthetic races. The fast-corner bias's cause estimated | Exits aren't in the fit. Where the fast corners' bias comes from |
| 8. Rear-axle recovery, applied | done | 4bbc26e | The revised path and its fit with rear-axle-only recovery, 8 draws. The limit replayed on the base corner factors | Revised path on unseen drivers 1.16 → 0.44 s fast, section sum 1.85 → 1.69 s, but heavy braking −0.112 → −0.141 s: the refit loosens T5 and T8 (−0.014 s without it). Expected pace 0.693 → 0.689 s | Measured | A corner fit without the section times |
| 9. Hülkenberg | done | d93061c | The backtest folders read by driver, section, race condition and gap to the car ahead, 8 draws, both builds | Replay 0.90 s slower on him than on the field: 0.48 s the Audi car's corners (his teammate's last stint, 1.58 s), 0.43 s the race conditions, almost all traffic. The main straight lacks the tow: 0.17 s within 0.5 s of the car ahead | Measured. Tow against Overtake not separable | Why the Audi car's corners run slow |
| 10. Corner shape at Barcelona | done | 6cc179f | The line fit on each draw's clean training laps, from braking samples, corner minima or both, u 0.85–0.95, 8 draws. Step 7's bench again with its readout fixed | T7 is an average corner by its own speeds, 0.04–0.20 below the revised path's shape in every draw and variant; T5 the same, T9 and T14 the other way. Braking and minima disagree at four corners by up to 0.28. Braking puts Audi's grip 0.09 above its minima, and that gap ranks with the path's corner error across teams at 0.70. On the bench, braking alone's shape intervals are now calibrated with confounders | Measured. The link to the corner error estimated | Whether braking grip per team fixes the corner sections |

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

**The rebase onto main.** On 2026-12-16 the branch was rebased onto main at d79c501, which had added the two-track car and open sections to the lap sim. Both sides' additions are off by default, and the merged kernel keeps all of them. Every step ran on its commit from before the rebase, and this record cites those. The tag `energy-split-pre-rebase` keeps them, with the data files. Rerun on the rebased branch, base backtest draw 0 matches the stored folder in all 22 files (largest difference 0), and step 7's first clean race matches its stored scores exactly.

| Step | Ran at | Rebased |
|---|---|---|
| 1 | b34b44f | 1d1451a |
| 2 | f451ee1 | 0c36e76 |
| 3 | 1df3523 | 73a98a3 |
| 4 | 9fca7ec | d064cb6 |
| 5 | bdb5130 | 7dade2d |
| 6 | 64cb572 | 28318e4 |
| This record | 56f803b | 94ae0d9 |
| 7 | d5e7f63 | 48f5cdf |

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

**Blocked.** Re-selecting the race replay's straight-mode drag with the limit on. The drag sits at the top of its grid (0.80 m², nominal) on all eight draws. Choosing it again would be a fit to lap time, which the brief rules out, and drag waits for the CFD surrogate. (The surrogate was [parked](limits.md#the-cfd-map-tested-before-building-it-parked) on 21 December: drag comes from telemetry first. The field's [has since been read there](straight-mode-drag.md), at 0.98 m² with the drivetrain losses in.)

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

**Question.** Step 5 left open whether the gains out of T3 and T7 come from the drivers' line or the car's grip. Before fitting a line to Barcelona's feed, can a fit separate the two at all? On synthetic races whose line and team grip are known, fit one radius factor per corner, shared by every car, together with each team's grip, and check the fit's intervals against the truth with the coverage gate: calibrated when 95% intervals cover at least 0.90 and the z-scores' spread is at most 1.25, resolved when the median standard error is at most a third of the design spread.

**What the physics allows.** At a corner's grip limit, 1/v² = κ/(μg) − ρC<sub>L</sub>A/(2mg). Every corner tighter by a factor k and every car's grip higher by k give the same corner speeds. Braking breaks the tie only through the braking utilisation u: (μk, κk, u/k) leaves every braking speed unchanged too. So the line's shape, each corner against the others, and each team's grip against the field can be separated from speed traces. The line's overall width and the field's absolute grip can be separated only as well as u is known, and step 4 found that brake work can't tell 0.85 from 0.90.

**Code (d5e7f63).** The bench is `bench/line_fit.py`, tested by `tests/test_line_fit.py`. Nothing in it feeds S3, the backtest or the page. The fit has one log-radius factor per corner on top of the reference line, the same for every car, and each team's log μ and log C<sub>L</sub>A. It takes clean-air laps only, and two kinds of data from them: the braking samples below 250 km/h, without the first and last of each braking run, and each lap's lowest speed through each corner, as S3 takes it. Exits are left out. Standard errors are one-step jackknives, over drivers for the line and over corners for grip. Where u is uncertain, its spread is added to the line's width and the field's grip. Three variants: braking and minima together, braking alone, and minima alone.

**Ran.** `PYTHONPATH=src python -m parc_ferme.bench.line_fit out/investigation-2026-12/step7 WORLD 100-199`, 100 races (seeds 100–199) of 11 teams and 50 laps in each of three worlds:

- clean: the cars' line off the sim's by 9.5% per corner (the bench's harsher test of Barcelona's misfit), the same for every car, and nothing else. u = 0.90, and the fit knows it.
- confounded: the same line error plus every confounder of the grip bench: each driver's own line and grip share, lap-to-lap scatter, compounds, wear, fuel, track evolution, dirty air, traffic and lost samples. u = 0.90, known.
- u_unknown: as confounded, with u drawn from 0.85–0.95 for each race while the fit assumes 0.90.

The two confounded worlds ran on three processes each; the bench skips a race whose scores exist. Each world's log is in [step7/](../out/investigation-2026-12/step7/). `step7/tables.py` builds [step7/tables.md](../out/investigation-2026-12/step7/tables.md) from the outputs.

Values are in log units, so 0.01 is about 1%. Joint is braking and minima together. A corner's factor is its log-radius against the reference line, its shape is the factor less the mean over corners, and the line's width is that mean. "Against the field" is each team's value less the field's mean. † marks figures that carry the readout error under "What didn't work". Step 10 re-ran the bench with the error fixed and found that it also reached the joint fit, so the joint fit's shape and width figures carry it too. Step 10's table replaces every figure it touched.

| 95% coverage / z spread | Clean: joint | Clean: braking | Confounded: joint | Confounded: braking | u unknown: joint | u unknown: braking |
|---|---|---|---|---|---|---|
| Line shape | 0.13 / 20.3 | 0.35 / 16.2 † | 0.77 / 1.92 | 0.72 / 1.94 † | 0.79 / 1.99 | 0.74 / 2.04 † |
| Each corner's factor | 0.23 / 8.00 | 0.22 / 1.85 | 0.70 / 1.43 | 0.85 / 1.22 | 0.98 / 0.98 ✓ | 0.99 / 0.98 ✓ |
| Line width | 0.04 / 20.9 | 0.17 / 11.0 † | 0.37 / 3.01 | 0.73 / 1.96 † | 1.00 / 0.98 ✓ | 1.00 / 0.95 ✓ † |
| Team μ against the field | 0.94 / 1.07 ✓ | 0.93 / 1.10 ✓ | 0.93 / 1.13 ✓ | 0.93 / 1.08 ✓ | 0.92 / 1.12 ✓ | 0.92 / 1.11 ✓ |
| Team C<sub>L</sub>A against the field | 0.91 / 1.18 ✓ | 0.93 / 1.10 ✓ | 0.90 / 1.21 ✓ | 0.92 / 1.12 ✓ | 0.90 / 1.19 ✓ | 0.91 / 1.18 ✓ |
| Field μ | 0.87 / 0.42 | 0.92 / 1.08 ✓ | 0.65 / 1.33 | 0.74 / 1.71 | 0.97 / 0.99 ✓ | 0.98 / 1.00 ✓ |
| Field C<sub>L</sub>A | 0.57 / 0.43 | 0.97 / 0.91 ✓ | 0.49 / 1.21 | 0.68 / 1.78 | 0.47 / 1.14 | 0.69 / 1.63 |

✓ calibrated.

| RMS error (median SE) | Design spread | Clean: joint | Clean: braking | Confounded: joint | Confounded: braking | u unknown: joint | u unknown: braking |
|---|---:|---|---|---|---|---|---|
| Line shape | 0.091 | 0.006 (0.0003) | 0.007 (0.0006) † | 0.008 (0.004) | 0.011 (0.005) † | 0.008 (0.004) | 0.011 (0.005) † |
| Each corner's factor | 0.095 | 0.004 (0.0004) | 0.003 (0.0006) | 0.008 (0.004) | 0.009 (0.005) | 0.033 (0.032) | 0.033 (0.033) |
| Line width | 0.026 | 0.006 (0.0003) | 0.006 (0.0006) † | 0.006 (0.002) | 0.007 (0.004) † | 0.032 (0.032) | 0.031 (0.032) † |
| Team μ against the field | 0.024 | 0.004 (0.0005) | 0.0007 (0.0006) | 0.008 (0.007) | 0.007 (0.007) | 0.008 (0.007) | 0.007 (0.007) |
| Team C<sub>L</sub>A against the field | 0.038 | 0.011 (0.0015) | 0.002 (0.002) | 0.024 (0.021) | 0.022 (0.021) | 0.024 (0.021) | 0.022 (0.021) |
| Field μ | — | 0.006 (0.003) | 0.004 (0.002) | 0.010 (0.005) | 0.013 (0.006) | 0.033 (0.033) | 0.034 (0.033) |
| Field C<sub>L</sub>A | — | 0.020 (0.009) | 0.011 (0.005) | 0.035 (0.015) | 0.033 (0.013) | 0.038 (0.014) | 0.033 (0.012) |

Race by race, team μ against the field is resolved in 72 to 76 of the 100 races of each confounded world, with braking alone or joint, and in 98 to 100 clean races. The line's shape is resolved in none, since it isn't calibrated (with the readout fixed, braking alone resolves it in all 100 races of both confounded worlds; step 10). The free-u direction is flat, as the physics says: with u freed, the fit's smallest singular value is 7e-5 to 8e-5 of its largest (median), against 1e-2 for the next. A clean race takes 3 s to make and 2 s to fit; a confounded one 4 s and 38 s. [step7/tables.md](../out/investigation-2026-12/step7/tables.md) has every variant, minima alone included, and the per-race verdicts.

**What didn't work.**

- **The line's intervals.** The shape's error is 0.6–1.1% of radius against a 9.1% spread, but its 95% intervals cover the truth 72–79% of the time with confounders and 13–35% in the clean world. With the readout error below fixed (step 10), braking alone's cover 90% with confounders, which is calibrated, and the joint fit's 87%. The jackknife over drivers sees each driver's scatter, not an error every driver shares, and two such errors show in the clean world. Braking alone puts every corner it fits 0.1–0.5% too wide. The minima add more at the fast corners: in the joint fit the z-scores average 12 to 18 at the six corners taken at 138 km/h or more, 3 to 9 at the three taken at 112–122 km/h, and under 2 in size at the four below 100 km/h. That fits the sim's car slowing on drag past its grip limit in fast corners, which the fit's envelope leaves out (estimated).
- **The line's width.** With u known, the joint fit's width covers the truth 4% of the time in the clean world and 37% with confounders. With u drawn from 0.85–0.95 and its spread added, it covers the truth, but its standard error, 0.032, is larger than the width's whole design spread of 0.026. The fit can't say how much wider the whole line is, as the physics predicts.
- **The field's downforce** is biased in every world in the joint fit, with z-scores averaging −1.8 to −2.0 and coverage 0.47–0.57, and with confounders in braking alone too (0.68–0.69). With confounders, minima alone push it the other way, +3.5 to +3.9.
- **Team downforce against the field** is calibrated in every world with braking, but resolved only in the clean world. With confounders its median SE is 0.021, against the 0.013 the gate needs.
- **Minima alone** need the fuel burn. At a corner's limit the downforce term is ρC<sub>L</sub>A/(2mg), so at the clean world's fixed fuel a team's downforce trades exactly against an equal shift in every corner's curvature, which changes the shape. The shape's median SE is then 0.91, ten times its spread. With fuel burning, in the confounded worlds, it is 0.010, but its intervals cover 79–81%.
- **A readout error in the bench.** Braking alone leaves a corner out when it has fewer than 20 braking samples below 250 km/h: the 167 km/h corner in 69 of 100 clean races and 73 of 100 confounded ones, the 194 km/h corner in 7 and 10. The fit holds that corner at the reference line, but the shape and width readouts still average over all 13 corners. That puts the left-out corner's true offset, about 0.007 after dividing by 13, into every corner's shape and the width, where the jackknife can't see it. Each corner's factor is unaffected. The joint fit and minima alone leave a corner out too, in 12 or 13 races of each world, so they carry the error as well (found in step 10, which fixes it).

**Open.**

- Exits aren't in the fit, so step 5's question stays open for the exits: whether the drivers' path keeps turning past the apex, or the car has grip on the exits that the drivers don't use.
- Whether the fast corners' bias is the car slowing past its grip limit: not measured corner by corner against the sim.

**Proposal, not applied.** Fit Barcelona's corner factors from braking samples and corner minima, jointly with each team's grip, as step 5 proposed, and read only their shape, each corner against the others. Their width moves with u, which brake work can't pin down at Barcelona (step 4). Quote the shape without intervals, since no world calibrates its intervals (step 10: with the readout fixed, braking alone's are calibrated with confounders), and take each team's grip against the field from braking alone, where it is calibrated in every world. Average the bench's readouts over the fitted corners only before using braking alone for the shape. I'd act on the shape fit, because on the bench the joint fit recovers every corner's shape to 0.6–0.8% of radius whatever the confounders, while T7's factor of 1.33 is 0.29 in log radius. Barcelona's feed doesn't come from the fit's own model, so its errors will be larger (estimated).

## Step 8. The rear-axle recovery limit, applied

**Question.** Step 4 found that most of the revised path's 0.11 s in the heavy-braking sections is energy it recovers from the front axle, which the MGU-K can't do, and proposed giving it the race replay's rear-axle recovery limit. Put in as it would ship, with the path fit refitted on it, does the limit do what step 4's replay measured?

**Code (4bbc26e).** On the branch `followups`, off this one, at the owner's go on 2026-12-16. The revised path's two stages, `distance` and `fixed`, recover only from the rear axle's share of the braking: `revised_loads` in `sim/barcelona.py` is the replay's `RaceLoads` with nothing else switched on. `fit_path` simulates its corner factors with the same limit. The limit leaves the race replay's conditions, since every revised lap now has it, so the one-condition table loses its row. It isn't a switch, because it is physics. `tests/test_barcelona.py` checks that the revised path never recovers more than the rear share.

**Ran (d93061c).** The eight base backtests again on this code: `recovery/run_draws.sh none 1 2 3 4 5 6 7`, six minutes each, all eight at once. `step8/compare.py` sets them against the base ones ([compare.txt](../out/investigation-2026-12/step8/compare.txt)). `step8/old_factors.py` replays the revised path with the limit on each base backtest's own corner factors, unrefitted, which is step 4's measurement, in 10 s ([old_factors.log](../out/investigation-2026-12/step8/old_factors.log)). Run on step 8's own backtests, it gives `compare.py`'s numbers exactly, so the two measure sections the same way.

| Mean over the eight draws (min to max) | Before | Limit, path refitted | Limit, base corner factors |
|---|---|---|---|
| Revised path, unseen drivers: heavy-braking sum | −0.112 s | −0.141 s (−0.183 to −0.099) | −0.014 s (−0.074 to +0.025) |
| Revised path, unseen drivers: sum of \|section error\| | 1.853 s | 1.687 s (1.606 to 1.753) | 1.545 s (1.466 to 1.647) |
| Revised path, unseen drivers: lap MAE (mean signed error) | 1.299 s (−1.158 s) | 0.969 s (−0.444 s) | not run |
| Revised path, held-out stints: lap MAE (mean signed error) | 0.696 s (−0.387 s) | 0.780 s (+0.328 s) | not run |
| Race replay, unseen drivers: lap MAE (mean signed error) | 0.901 s (−0.203 s) | 0.930 s (−0.405 s) | not run |
| Race replay, held-out stints: lap MAE (mean signed error) | 0.808 s (+0.444 s) | 0.714 s (+0.242 s) | not run |
| Race replay, unseen drivers: sum of \|section error\| | 1.531 s | 1.666 s | not run |
| Expected pace, lap MAE: unseen drivers, held-out stints | 0.693 s, 0.517 s | 0.689 s, 0.518 s | not run |

The early-to-late change moves by under 0.02 s for every clock, and the brake-work error by under 0.012 MJ. On the main straight the revised path is now as slow as the race replay, +0.44 s against +0.27 s before. The naive clock still beats expected pace on unseen drivers, 0.610 against 0.689 s, and without Hülkenberg expected pace still leads, 0.590 against 0.618 s.

**What the refit did.** The path fit loosened T5 in every draw (by 0.01–0.05 in curvature ratio) and T8 in six of eight (0.05–0.41). It tightened T11 in seven (up to 0.08). In draw 3, T7 and T8 traded 0.16 against 0.41, a pair the fit can't tell apart.

**Reading.** The limit is right. On the base corner factors it gives step 4's −0.014 s and the smallest section-error sum of the three. But the path fit sets each corner's curvature from the section times around it, and those times carry the energy. With less energy to deploy, the exits slow, and the fit loosens the corners to win the time back, which returns the heavy-braking sections to −0.141 s. Expected pace doesn't move, because its stint-pace term takes up the level. So the corner factors absorb an energy error as readily as a line error. That was step 5's finding for T7, and it now holds for the whole path.

**What didn't work.** Step 4's 0.10 s was measured on a replay that kept the old corner factors. It doesn't survive the refit (measured).

**Open.** Whether a corner fit that leaves out the section times, as step 5 proposed, keeps the limit's gain. Step 10 tests the data side of that.

**Proposal, not applied.** Keep the limit: it is physics, the race replay already had it, and the path fit and the replay now share one energy model. Merging it is the owner's call, since it lowers the race replay's section fit (1.531 to 1.666 s) while it brings the revised path's level within 0.44 s on unseen drivers. A merge must also re-quote the README's two backtest paragraphs from step 8's draws: every number in them comes from the base draws, and the second lists the limit as a race condition. Fit the corner factors from each corner's own speeds rather than the section times, and only then judge the heavy-braking sections. I'd act on the corner fit, because without it the path fit can absorb any energy fix.

## Step 9. Why the replay runs slow on Hülkenberg

**Question.** Step 1 found that the naive clock beats expected pace on unseen drivers because of one driver. Expected pace runs 1.69 s slow on Hülkenberg, 1.02 s of it in the replay. Why, before anyone changes the pace term?

**Code.** None. `step9/hulkenberg.py` reads the backtest folders and fits nothing.

**Ran (d93061c).** On the eight base backtests ([base.txt](../out/investigation-2026-12/step9/base.txt)) and on step 8's eight ([recovery.txt](../out/investigation-2026-12/step9/recovery.txt)). Numbers are for draw 0 of the base backtests. Every number holds across the draws to the precision given.

**Two halves of about 0.45 s each.** Against every other held-out lap, the replay runs 0.90 s slower on him (+1.02 s, against +0.12 s on the rest).

- **0.48 s is the revised path, all of it in the corner sections:** T1–T3, T4, T5–T6, T9, T10–T12 and T13–T14. The straights add −0.01 s. His teammate shares it. Bortoleto's held-out last stint, on the car his own training laps fitted, is 1.58 s slow in the same corners against the rest of the field, and 0.15 s on the straights. So it is the Audi car, not the driver.
- **0.43 s is the race conditions, almost all of it the traffic term:** 0.47 s a lap on him, against −0.01 s on the rest. He ran close behind other cars for most of his race. His median gap to the car ahead at a corner was 0.64 s, against 1.5–3.2 s for the other unseen drivers, and on laps 19–28 it was 0.1–0.9 s at every corner.

**The traffic term holds on the field and fails on his laps.** Within each stint, with tyre age held, the revised path, which has no traffic term, misses −1.09 ± 0.15 s per second of traffic term across all 493 held-out laps. So the time the term charges does show up. On his 25 laps the sign flips: +1.36 ± 0.32. His close laps are also the laps after his new hard tyres came in (laps 19–28 of a stint that started on lap 15), so his laps alone can't say how much of that is traffic.

**The tow the replay lacks.** Laps that leave T14 within 0.5 s of the car ahead beat the revised path down the main straight by 0.17 ± 0.04 s more than the same driver's average lap. Within 0.5–1 s the margin is 0.07 ± 0.02 s, and beyond 1 s there is none. The back straight shows no gain (−0.03 s within 1 s of the car ahead at T9). The replay's traffic term adds dirty air's loss in the corners but nothing on the straights. Whether the gain is the tow's lower drag or Overtake deployment within a second, the feed can't tell. His own close laps were 0.28 s faster on the main straight than his clear ones, against the model's change.

**The pace term's 0.67 s** is its intercept, 0.53 s on every unseen driver, plus race progress. That adds 0.15 s on him, because his laps stop at lap 28, and takes 0.35–0.40 s off the drivers who ran past lap 60.

**On step 8's backtests** the replay runs +0.80 s on him (from +1.02 s) and expected pace +1.67 s. The corners' excess is 0.37 s. The traffic slope is −1.11 for the field against +1.40 for him, and the main straight gains 0.17 and 0.07 s.

**What didn't work.** His laps alone can't separate traffic from new tyres warming up and wearing (above).

**Open.** Why the Audi car's corners run slow for both its drivers: its grip comes from corner minima, which the corner section times don't follow (not checked). Whether the main-straight gain is lower drag or Overtake.

**Proposal, not applied.** Don't change the pace term on this. The unseen-driver ranking is decided by one driver whose error is half his team's corners and half running close behind. Give the traffic term the main-straight tow, as physics: lower drag behind a car within about a second, its size fitted on training laps and scored on held-out ones. Check the Audi car's grip against its own corner section times. I'd act on the tow first, because it shows on the whole field, not one driver.

## Step 10. Barcelona's corner shape from braking and minima

**Question.** Steps 5 and 7 proposed fitting Barcelona's corner factors from each corner's own speeds, its braking samples and its minimum, jointly with each team's grip, and reading only their shape. Step 8 added a reason: the path fit takes its factors from section times, which also carry the energy. Is T7's factor of 1.33 in T7's own speeds, and can such a fit set the revised path's corners?

**Code (6cc179f).** Two changes to the bench, `bench/line_fit.py`. Its shape and width readouts now average over the corners a fit actually fitted, which fixes step 7's readout error. And the fit takes the air density it assumes as an input. `step10/barcelona_shape.py` runs the fit on a backtest draw: the draw's line and its training laps, those in clean air only (no car ahead within 1 s at any corner), the braking samples as step 7 takes them, and each lap's minimum through the nine corners that have an apex of their own, in S3's windows. Each corner's factor spreads along the line as the revised path spreads its own, linearly to the next corner, so the two compare corner for corner. Nothing here feeds the backtest or the page.

**Ran.** On step 8's eight draws, each variant at u = 0.85, 0.90 and 0.95, in 6.5 minutes on four processes ([recovery.log](../out/investigation-2026-12/step10/recovery.log)). 337 of the 542 training laps are in clean air: 15 drivers in 10 teams, 14,440 braking samples and 3,033 minima. Braking alone fits ten corners, since T3, T6, T8 and T11 have fewer than 20 braking samples, and minima alone fit nine. The table takes the eight corners that every variant fits, and gives each corner's log curvature against their mean, so 0.10 is about 10% tighter than the average of the eight. `step10/deceleration.py` and `step10/team_corners.py` follow up two of the findings below.

| u = 0.90, mean over the eight draws (min to max) | Revised path | Braking and minima | Braking alone | Minima alone |
|---|---|---|---|---|
| T1 | −0.02 | +0.08 (+0.05 to +0.12) | +0.05 (+0.03 to +0.07) | +0.16 (+0.05 to +0.23) |
| T4 | −0.08 | −0.02 (−0.04 to −0.00) | −0.05 (−0.07 to −0.04) | −0.04 (−0.06 to −0.02) |
| T5 | +0.20 | −0.02 (−0.13 to +0.07) | −0.14 (−0.24 to −0.07) | −0.16 (−0.22 to −0.13) |
| T7 | +0.18 | +0.01 (−0.01 to +0.05) | +0.01 (−0.02 to +0.04) | +0.08 (+0.04 to +0.17) |
| T9 | −0.08 | +0.20 (+0.13 to +0.27) | +0.38 (+0.34 to +0.42) | +0.12 (+0.09 to +0.14) |
| T10 | −0.09 | −0.29 (−0.35 to −0.24) | −0.37 (−0.40 to −0.31) | −0.09 (−0.13 to −0.04) |
| T12 | +0.02 | −0.02 (−0.10 to +0.03) | −0.09 (−0.15 to −0.05) | −0.14 (−0.16 to −0.10) |
| T14 | −0.15 | +0.06 (−0.02 to +0.17) | +0.20 (+0.13 to +0.29) | +0.07 (+0.03 to +0.10) |

**T7's factor isn't in T7's speeds.** The revised path makes T7 the second-tightest of the eight corners in seven draws and the tightest in one, 0.18 above their mean. Its factor of 1.32–1.38 is 0.28–0.32 in log. Every variant puts T7 lower in every draw, by 0.16–0.20 with braking alone or joint and by 0.04–0.14 with minima alone. By its own speeds T7 is an average corner, fourth of the eight with braking alone in every draw. T5 shows it more strongly: the path makes it the tightest in the other seven draws, and its speeds put it 0.15–0.44 lower. T9 and T14 go the other way, 0.14–0.49 looser in the path than their speeds. Moving u from 0.85 to 0.95 moves T7's shape by 0.011 at most. So the path's corner factors carry something besides the corners' speeds, as step 5 found for T7's exit and step 8 for the energy.

**The two kinds of data disagree at four corners.** Braking alone and minima alone agree within 0.01–0.08 at T4, T5, T7 and T12. They differ by 0.11 at T1, 0.13 at T14, 0.26 at T9 and 0.28 at T10. On the bench, the joint fit recovered each corner's shape to within 0.6–1.1%. The joint fit can't meet both kinds here: it runs 2.2 km/h faster than the drivers through the minima (1.7–2.9 over the draws) and 0.4 km/h slower on the braking samples.

**The drivers' braking rises with speed faster than the fitted car's.** Their deceleration in the braking samples, the feed's speed differenced over two samples, on draw 0, by speed ([deceleration.log](../out/investigation-2026-12/step10/deceleration.log)):

| Speed | 175–200 km/h | 200–225 km/h | 225–250 km/h | 100–125 km/h | 125–150 km/h |
|---|---|---|---|---|---|
| Drivers, 90th percentile | 2.68 g | 3.11 g | 3.40 g | 0.94 g | 1.42 g |
| Braking-alone field car on a straight, full grip | 2.38 g | 2.75 g | 3.18 g | 1.53 g | 1.76 g |

Above 175 km/h the drivers brake harder than the fitted car can at full grip. Below 150 km/h they brake far less, trail braking into the corner. The fit takes every braking sample as braking at one utilisation, turning only as much as the reference line, so it can't follow both ends, and the corner factors take up the difference (estimated).

**Team grip from braking.** Braking alone puts the teams' μ against the field between −0.096 (Alpine) and +0.097 (Ferrari), each within about ±0.01 over the draws. The revised path takes each team's grip from S3's corner minima, and minima alone here put Audi's μ 0.091 lower than braking does (0.087–0.093), the largest gap of the ten teams, then McLaren's 0.073 and Ferrari's 0.068. Across the ten teams, that gap ranks with the revised path's error over the corner sections on held-out laps at 0.70 (Spearman; [team_corners.txt](../out/investigation-2026-12/step10/team_corners.txt)). Against the other teams, the path runs slow in the corners on Audi by 0.59 s a lap, McLaren by 0.60 s and Ferrari by 0.30 s. Red Bull (0.68 s) and Alpine (0.28 s) run slow too, with gaps below zero. So part of step 9's Audi excess may be grip that the corner minima miss (estimated, not run).

**Step 7's bench, with the readout fixed.** The same 300 races again (`step10/run_bench.sh`, 2.8 hours on a loaded machine; [bench_tables.md](../out/investigation-2026-12/step10/bench_tables.md)). The joint fit and minima alone also leave a corner out, in 12 or 13 races of each world, against 73–77 for braking alone, so step 7's readout error reached them too. Each corner's factor, each team's grip and the field's grip come out exactly as in step 7. The line's shape and width change:

| 95% coverage / z spread (RMS error) | Clean: joint | Clean: braking | Confounded: joint | Confounded: braking | u unknown: joint | u unknown: braking |
|---|---|---|---|---|---|---|
| Line shape, step 7 | 0.13 / 20.3 (0.006) | 0.35 / 16.2 (0.007) | 0.77 / 1.92 (0.008) | 0.72 / 1.94 (0.011) | 0.79 / 1.99 (0.008) | 0.74 / 2.04 (0.011) |
| Line shape, fixed | 0.15 / 5.64 (0.003) | 0.70 / 1.86 (0.002) | 0.87 / 1.30 (0.006) | 0.90 / 1.18 (0.007) ✓ | 0.87 / 1.33 (0.006) | 0.90 / 1.19 (0.007) ✓ |
| Line width, step 7 | 0.04 / 20.9 (0.005) | 0.17 / 11.0 (0.006) | 0.37 / 3.01 (0.006) | 0.73 / 1.96 (0.007) | 1.00 / 0.98 (0.032) ✓ | 1.00 / 0.95 (0.031) ✓ |
| Line width, fixed | 0.04 / 3.50 (0.003) | 0.12 / 1.64 (0.002) | 0.42 / 1.08 (0.005) | 0.87 / 1.02 (0.005) | 0.99 / 0.98 (0.033) ✓ | 1.00 / 0.97 (0.032) ✓ |

With the readout fixed, braking alone's shape is calibrated with confounders, and resolved in all 100 races of both confounded worlds, where step 7 resolved it in none. The joint fit's isn't, at 87% coverage. The clean world's intervals stay too narrow, as step 7 found. None of this carries over to Barcelona's feed: there braking alone and minima alone disagree by 0.26–0.28 at T9 and T10, about 50 times the bench's median standard error of 0.005, so the feed breaks the model the intervals rest on.

**What didn't work.** The fit can't set the revised path's corners yet. On the real feed its two kinds of data disagree at four corners by up to 0.28, 25 times the bench's error or more.

**Open.**

- Why the drivers' braking rises faster with speed than the car's: trail braking on a line that turns in before the reference line does, or more downforce under braking than the corner-mode car has (not tested).
- Whether each team's grip from braking closes the corner sections' error on Audi, McLaren and Ferrari (not run).
- The exits, which no step has fitted.

**Proposal, not applied.** Test team grip from braking in the replay: swap S3's team μ for braking alone's and score the held-out laps. Then fit braking only where the drivers reach their plateau, above 175 km/h, add trail braking to the bench's world, and run the shape fit again. Until it passes, treat T7's 1.33 as what the section times need, not as the drivers' line. I'd act on the team-grip test first, because it's one change to the replay and the corner error already ranks with the grip gap across the teams.

## 22 December: the wings open at the FIA's lines

The lap model used to open Barcelona's wings 60 m past each corner. They now open at the FIA's lines, half-way through
the flaps' travel: at 1358, 2229, 2976 and 4419 m on our lap, from 1198, 2202, 2915 and 4353 m. The optimum's 250 kW
sectors moved 40 m earlier. Results dated before this used the old openings.

Averaged over eight line searches, held-out lap-time errors don't change (0.97 s for unseen drivers, 0.80 s for final
stints). The approach to Turn 4 improves (0.15 to 0.09 s fast). Final-stint corner speeds get worse (8.0 to 8.9 km/h),
because the search settles on other lines: with the old lines kept, no corner's lowest speed moves. The synthetic drag
test's largest miss grows from 0.375 to 0.525 m². Spielberg has no FIA lines entered yet and keeps the 60 m rule.
