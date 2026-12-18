# Barcelona S9 • Drag, power and deployment through Turn 1

**An earlier battery cut is worth pursuing.** It reduced brake-gate speed error on all eight lines in both holdouts. Its lap gain was confined to the last stints. Lower engine power and higher drag improved the gate speed but penalised the rest of the lap. Keep the existing simulator default and both controls.

![Estimated change in gate speed error and lap error for each of seven changes](barcelona-paired/s9-t1-effects.png)

## Race test

The baseline for the seven changes is the [experimental deployment map](barcelona-s9-t1.md). The production speed rule is a separate reference. Settings were fixed before the comparison. The early cut removes positive battery power between 350 m after the timing line and the T1 apex. Recovery remains available. The power test lowers the engine limit from 400 to 380 kW throughout the lap. Drag area increases from 0.80 to 0.85 m² in straight mode only. These values are sensitivity tests. The telemetry does not measure those settings.

Each variant uses the same team car, fuel burn, tyre age, line, weather, observed traffic, brake model and initial map for a given lap. The QSS race replay scales available electrical duty to match each lap's own rear recovery. The cut removed 0.178 MJ from the late straight on unseen drivers and enabled more deployment elsewhere. The test includes that redistribution. The synthetic estimator did not fit these changes to the race data.

### Unseen drivers

Mean absolute errors on 279 laps from six held-out drivers. The gate is fixed 150 m before the T1 apex. Approach time runs from the timing line to that gate. T1 time runs from the gate to halfway between the T1 and T2 apex stations. It includes braking and the first part of the direction change.

| Scenario | Gate speed (km/h) | Approach (ms) | T1 (ms) | T1–T3 (ms) | Lap (ms) |
|---|---:|---:|---:|---:|---:|
| Original speed rule | 12.92 | 471.2 | 113.9 | 234.1 | 930.1 |
| S9 map | 20.92 | 172.3 | 113.1 | 275.2 | 878.7 |
| Early cut | 18.39 | 168.6 | 113.2 | 274.3 | 879.5 |
| Lower power | 19.30 | 167.1 | 113.2 | 291.7 | 957.8 |
| More drag | 19.39 | 164.5 | 113.2 | 277.1 | 890.0 |
| Cut + lower power | 16.04 | 171.5 | 113.4 | 290.6 | 942.4 |
| Cut + more drag | 16.11 | 166.6 | 113.4 | 276.2 | 885.7 |
| Lower power + more drag | 17.45 | 195.2 | 113.3 | 293.9 | 1011.9 |
| All three | 13.98 | 206.7 | 113.6 | 292.8 | 990.2 |

### Held-out final stints

Mean absolute errors on 214 different laps from 14 drivers.

| Scenario | Gate speed (km/h) | Approach (ms) | T1 (ms) | T1–T3 (ms) | Lap (ms) |
|---|---:|---:|---:|---:|---:|
| Original speed rule | 9.16 | 445.9 | 131.5 | 190.5 | 714.0 |
| S9 map | 15.82 | 116.7 | 129.9 | 303.2 | 928.0 |
| Early cut | 12.71 | 110.7 | 130.1 | 301.9 | 902.7 |
| Lower power | 13.87 | 104.7 | 130.0 | 332.1 | 1289.0 |
| More drag | 13.97 | 102.5 | 130.0 | 306.7 | 1033.0 |
| Cut + lower power | 10.09 | 109.3 | 130.5 | 330.7 | 1245.2 |
| Cut + more drag | 10.13 | 104.4 | 130.4 | 305.4 | 997.5 |
| Lower power + more drag | 11.64 | 134.7 | 130.2 | 335.9 | 1419.8 |
| All three | 9.04 | 148.6 | 131.0 | 334.7 | 1370.5 |

The cut changed unseen-driver lap error by +0.8 ms, with a paired 95% interval from −16.3 to +19.2 ms. Final-stint lap error fell by 25.3 ms, with an interval from −33.8 to −15.7 ms. All three changes together reduced gate speed error by 33% and 43%, but lap error rose by 111.5 and 442.5 ms. In the final stints, the mapped car was already 0.665 s slow on average. Reducing power everywhere pushed this signed bias to 1.137 s.

### Why the apex barely responds

Every treatment produced the same apex speed on each matched lap and line. Its mean absolute error remained 8.11 km/h on unseen drivers and 10.32 km/h on final stints. The QSS braking pass brings the cars to the same corner limit. The interventions leave the line, corner grip and corner downforce unchanged. Even the largest gate speed gain changed the measured T1 time error by only 0.47 ms on unseen drivers.

A [post-run split by observed controls](barcelona-paired/s9-factors-pedals.csv) found that all three changes together left the unseen-driver car 12.66 km/h fast on laps with brake samples before the gate, 9.44 km/h fast with reduced throttle and no brake samples, and 3.29 km/h slow on the nine fully powered approaches per draw. Full power here means at least 95% throttle for essentially all supported samples. The small full-power group and the sample rate limit interpretation. This is evidence to separate lift and brake onset from powered acceleration. It does not identify actual brake pressure or battery settings.

A useful next comparison would replay T1 with measured approach speed, then vary lift onset and braking while keeping the powered straight fixed. The [S10 line and braking comparison](barcelona-t1-error.md) still needs independent lateral and pressure data.

## Synthetic drag recovery

The audit reproduced all 120 original [S9 synthetic drag estimates](barcelona-optimal-energy.md#recovery-benchmark). Synthetic exits used Hamilton's 441 observed window entry conditions and durations across 56 laps. Each fit sampled 18 whole laps, added lap-level and independent speed noise, and rounded speeds to integer km/h. The remaining windows test predicted exits against noise-free synthetic outcomes. The three original true drag values of 0.425, 0.575 and 0.725 m² and energy budgets of 3, 5 and 7 MJ lie between grid points.

The main comparison changes the candidate drag spacing and deployment families independently. Each model uses one drag and one policy family per synthetic car and chooses an energy budget per fitting lap. On unseen laps it uses the best shared budget from fitting. No policy labels or true drag enter the inverse fit.

| Median absolute drag error on speed-gated cars | Known engine and air | Hidden engine and air |
|---|---:|---:|
| Original optimal-only grid, 0.15 m² spacing | 0.375 m² | 0.225 m² |
| Finer optimal-only grid, 0.05 m² spacing | 0.325 m² | 0.275 m² |
| Three policies, 0.15 m² spacing | 0.075 m² | 0.075 m² |
| Three policies, 0.05 m² spacing | 0.025 m² | 0.050 m² |

The last fit identified the speed rule on all 60 trials. The original bias primarily came from excluding that policy. The finer grid alone made recovery worse with hidden engine and air. Hidden cases draw engine offsets up to ±35 kW and effective air-load shifts up to ±15%. Air load and physical drag area remain hard to separate. The [full synthetic results](barcelona-paired/s9-factors-recovery.csv) also report a fixed-budget squared-loss comparison with and without estimating the engine offset using the local response to power.

**Does a deliberate cut leave a measurable signature?** At the original drag and energy settings, the unrestricted optimum already deployed just 0–0.0063 MJ late on the straight. The main fit recognised only 18 of 30 cuts with engine and air known and 13 of 30 with both hidden. When cut positions changed to 290 or 410 m without telling the estimator, it identified 68 of 120 known and 43 of 120 hidden cases.

An additional matched stress test used 0.825, 0.875 and 0.925 m² and a 7.5 MJ budget. Without a cut these cars deployed roughly 0.13–0.29 MJ late on the straight. We used the same sampling and noise with and without the cut. The main fit identified all 30 cuts and all 30 uncut policies with known power and air. With both hidden it identified 28 cuts and 26 uncut cases out of 30 each. These 120 follow-up cases bring the total to 540. All synthetic cars share the estimator's underlying vehicle equations. Recovery here is a controlled test of identifiability, with no independent measurement of a real car's drag.

## Checks and reproduction

Each paired comparison repeats the same 493 distinct race laps on eight line draws for nine scenarios, totalling 35,496 replays. Both original control clocks reproduced within one microsecond. Lap counts stay at 493. Timing and speed measurements must have the same support across all scenarios. The unseen-driver set has 213–214 measured gate speeds and 251–253 measured T1 intervals per draw. The final-stint set has 168 speeds and 193 T1 intervals. Average each draw's errors equally. The intervals use 5,000 paired resamples of whole drivers with all laps and lines kept together. With six unseen drivers, treat them as approximate. The Barcelona cohorts have already informed development.

Maximum charge imbalance was below 0.000004 MJ and maximum battery excursion was 1.470 MJ. One lower-power, higher-drag replay crossed a discontinuous aero switch. On that lap the solver used the lower deployment bracket and shifted 0.926 kJ of surplus recovery to the equivalent rear friction work. The adjustment is opt-in and fails above 2 kJ. The original control solver retains its strict behaviour.

[Paired changes and support](barcelona-paired/s9-factors-paired.csv) · [All eleven sections by draw](barcelona-paired/s9-factors-draw_scores.csv) · [Battery checks](barcelona-paired/s9-factors-energy.csv)

Use the [original energy run](barcelona-optimal-energy.md#reproduce) and [eight backtests and deployment controls](barcelona-s9-t1.md#reproduce) from the same checkout and line. From the repository root run

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
root=reports/11307
python -m parc_ferme.bench.s9_recovery "$root/lap_backtest/setup.npz" "$root/optimal_energy" "$root/s9_factors"
python -m parc_ferme.bench.t1_factors "$root/s9-source" "$root/t1_deployment" "$root/s9_factors"
python -m pytest -q tests/test_s9_factors.py
```

For a repeat analysis, `--reuse` loads the previously solved synthetic policy grid and `--score-only` reuses stored race outcomes. The two switches apply to their respective commands.
