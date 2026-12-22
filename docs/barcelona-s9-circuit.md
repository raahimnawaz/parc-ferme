# Barcelona S9 across all 11 timing sections

**The largest speed error survives a battery cut.** In T7–T8 the mapped car is 44.2 km/h slow at bin 19 for unseen drivers and 36.3 km/h slow at bin 18 on final stints. The largest local time improvement from a cut comes at T13–T14. Neither finding justifies changing the full-lap default.

![Signed speed error by distance bin on the two held-out cohorts](barcelona-paired/s9-circuit.png)

## Race test

This extends the [T1 factorial](barcelona-s9-factors.md) to every section of Barcelona race 11307. Each cell shows unseen drivers / held-out final stints. Times are mean absolute errors in milliseconds or changes in those errors relative to the S9 map. Negative changes help. The map's lap errors are 878.7 / 928.0 ms.

| Section | Map error | Cut effect | All three effect | Lap effect of cut | Lap effect of all three |
|---|---:|---:|---:|---:|---:|
| Start to T1 braking | 172.3 / 116.7 | −3.7 / −6.0 | +34.3 / +31.8 | +0.8 / −25.3 | +111.5 / +442.5 |
| T1–T3 | 275.2 / 303.2 | −0.9 / −1.3 | +17.6 / +31.5 | +0.8 / −25.3 | +111.5 / +442.5 |
| Approach to T4 | 180.9 / 126.1 | −18.1 / −17.7 | −68.8 / −55.4 | −0.7 / −32.1 | +115.9 / +451.9 |
| T4 | 155.0 / 141.4 | 0.0 / 0.0 | +0.7 / +1.5 | −0.7 / −32.1 | +115.9 / +451.9 |
| T5–T6 | 227.7 / 310.4 | +0.7 / +0.9 | +65.1 / +76.7 | −0.4 / −7.7 | +129.0 / +482.3 |
| T7–T8 | 242.1 / 252.9 | 0.0 / 0.0 | +37.8 / +39.4 | 0.0 / 0.0 | +133.2 / +491.7 |
| T9 | 183.7 / 114.6 | −3.8 / −2.0 | −22.9 / −7.8 | −0.3 / −6.5 | +130.0 / +484.4 |
| Back straight | 82.2 / 72.7 | −1.1 / +4.4 | +23.2 / +56.5 | +0.2 / −45.4 | +106.3 / +429.5 |
| T10–T12 | 204.7 / 271.2 | −0.3 / −0.6 | +9.5 / +17.8 | +0.2 / −45.4 | +106.3 / +429.5 |
| T13–T14 | 287.7 / 190.0 | −49.6 / −35.4 | −97.2 / −59.8 | +0.4 / −8.7 | +130.5 / +485.5 |
| Run to finish | 73.5 / 69.2 | −14.7 / −8.0 | −2.9 / +8.4 | +4.2 / +60.5 | +168.9 / +567.7 |

[All individual and combined tests, controls and intervals](barcelona-paired/s9-circuit.csv) · [All 2,200 split and distance rows](barcelona-paired/s9-circuit-profiles.csv)

The three interventions are a local ban on positive battery deployment, a 20 kW lower engine limit throughout the lap and 0.05 m² more straight-mode drag area. Each combination includes the same condition-dependent QSS car, fuel estimate, tyre age, observed weather and traffic. The reference speed rule and the experimental map are separate controls. For each lap the solver rescales deployment elsewhere against available recovery. Lap effects include this redistribution.

T1 keeps its original cutoff from 350 m to the apex. Other cuts run from halfway between successive apexes to the entry apex of the group at T4, T5, T7, T9, T10 or T13. The finish test cuts from halfway between T14 and the timing line until the line. Each approach and its corner group share one cut. Rows with the same intervention repeat the same lap outcome. Effects cannot be added together.

The 279 unseen-driver and 214 final-stint laps repeat across eight reference lines. The 110,432 new cut combinations supplement 35,496 existing full-lap runs. The maximum new charge mismatch was below 0.000001 MJ, the largest battery excursion was 1.577 MJ and the largest excess recovery moved to friction was 1.207 kJ. All speed-profile replays reproduced their stored clocks within 1 µs. Paired timing intervals use 5,000 whole-driver resamples. There are just six unseen drivers. These comparisons are exploratory.

## Where to investigate

- **T7–T8** has the largest speed deficit. At its worst bins, 97.5% / 94.7% of stable brake brackets have the brake on. The local cut has effectively zero effect. Check the approach from T6, distance alignment and braking force before attributing this to deployment.
- **T13–T14** improved on eight of eight draws with a cut. The paired 95% intervals for the local change are −58.7 to −38.7 ms and −47.5 to −20.0 ms. The unseen-driver lap interval spans −5.7 to +8.7 ms. The largest speed overshoot already exists at bin 1, before the cut can correct it.
- **T5–T6** has the highest final-stint section error. The local cut slightly worsens both cohorts. At T10–T12 a cut improves the final-stint lap by 45.4 ms but the local time by only 0.6 ms. A better lap score cannot identify the cause of the local error.

Each section's speed profile keeps laps with all 100 bins supported by unique forward sample brackets no longer than 0.8 s. Pedal percentages use stable brackets for that channel. Timing uses independently supported position crossings. Complete speed coverage near the start and finish is sparse, down to five laps in a finish profile. Bins within a section are interpolated and correlated. The T1–T3 bins cover a longer interval than the [T1 braking test](barcelona-t1-inverse.md).

## Synthetic identification

The [synthetic results](barcelona-paired/s9-circuit-synthetic.csv) repeat six inverse fits on 540 cases per approach using the original 441 Hamilton powered windows across 56 laps. Each local cut has its own solved policies. Unknown-cut cases perturb the cutoff by the same relative amount as the T1 test. Each fit sees 18 laps. Zone zero pools all windows, including effects of redistribution outside the cut. Group numbers 0–7 follow T1, T4, T5, T7, T9, T10, T13 and finish in order.

Only five timing sections have enough powered windows for an isolated fit. With hidden engine power and air load, the joint estimator identified the cut family at the specified location in 33/60 cases using zone 1 alone, 51/60 in zone 3, 12/60 in zone 5, 50/60 in zone 8 and 54/60 in zone 11. That combines the original and higher-drag truth cases, excluding the unannounced cut locations. Zone 5's powered samples start after the T5 apex and can only register the resulting redistribution. No local powered observation supports a T7 or T13 cut. Across all windows the joint fit recovered all 30 hidden speed-rule cases per group with median drag error 0.050 m². Those repeated cases share the same data. Synthetic success does not establish what the real drivers deployed.

## Reproduce

Start with the [S9 factorial files](barcelona-s9-factors.md#checks-and-reproduction) and [driver control grids](barcelona-t1-actions.md) for the same backtests. Use a fresh output directory for changed inputs because the circuit and synthetic commands resume completed files.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
root=reports/11307
python -m parc_ferme.bench.s9_circuit "$root/s9-source" "$root"
python -m parc_ferme.bench.s9_zones "$root/lap_backtest/setup.npz" "$root/optimal_energy" "$root"
python -m parc_ferme.bench.s9_profiles "$root/s9-source" "$root"
```
