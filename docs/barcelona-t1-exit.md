# Why the dynamic T1 replay loses time at the apex

The strongest lead is the end of the brake force request. The [first dynamic comparison](barcelona-t1-inverse.md) used measured switch times but converted a time pulse into a distance profile using the **predicted deceleration shape**. A measured duration can still put the end of the force request in the wrong place. The target also penalises early acceleration. The simulator then has to make up speed in a short distance before T2.

## Traffic and closing speed

We compared the extra elapsed time in bins 71–100 for MPCC with observed switches against QSS with predicted controls. Both replays already incorporate an empirical traffic correction to corner grip demand. These are signed shifts in simulated time on the same lap, in milliseconds. The separate T1 timing error uses the position clock.

| Conditions at T1 | Unseen drivers | Final stints |
|---|---:|---:|
| Gap at least 2 s | +111.9 (100 laps) | +100.4 (101) |
| Gap under 2 s | +110.6 (115) | +108.7 (58) |
| Under 2 s and closing | +117.7 (58) | +117.0 (28) |
| Under 2 s and opening or level | +108.0 (47) | +78.5 (17) |

[All traffic groups](barcelona-paired/t1-traffic.csv)

For closing speed we matched the same leading car at the braking gate and apex. Relative speed is the difference between their mean speeds over 150 reference metres. We left 48 laps unclassified where matching or support failed. Lapped cars count. Small samples, driver differences and noisy gaps limit causal interpretation. The loss occurs even in clear air. The public data show at least one throttle sample at or above 10% in this region on 368 of 374 laps.

## Horizon and power tests

We drew 96 complete laps with a fixed seed, including 51 unseen-driver and 45 final-stint laps. All seven variants solved on every lap. Each pair shows unseen drivers / final stints. Late time means the change in elapsed time in bins 71–100 against the first row. Lower absolute errors are better.

| Measured-switch replay | Late time change, ms | Late speed MAE, km/h | T1 MAE, ms | Lap MAE, ms |
|---|---:|---:|---:|---:|
| Original MPCC | 0 / 0 | 11.61 / 12.64 | 178.9 / 210.8 | 968.6 / 1,287.7 |
| Flexible battery | 0.0 / +1.0 | 11.61 / 12.71 | 179.6 / 212.4 | 969.0 / 1,289.0 |
| Stop tracking by observed brake-off | −43.8 / −24.0 | 9.39 / 11.51 | 149.0 / 196.6 | 956.4 / 1,270.8 |
| Free force choice from bin 71 | −111.0 / −94.9 | 5.83 / 7.20 | 100.6 / 138.3 | 933.7 / 1,210.0 |
| Wider line, short horizon | +17.6 / +29.9 | 12.44 / 14.21 | 165.1 / 206.8 | 964.0 / 1,278.1 |
| Wider line, long horizon | +24.9 / +37.3 | 12.77 / 14.71 | 169.7 / 215.2 | 988.7 / 1,343.8 |
| Wider line, long horizon, flexible battery and observed brake-off | −10.1 / +15.2 | 11.08 / 13.61 | 153.7 / 204.4 | 976.9 / 1,328.8 |

[Detailed exit results](barcelona-paired/t1-exit.csv) · [Paired timing changes](barcelona-paired/t1-exit-paired.csv)

**Horizon.** The controller normally looks about 90 m beyond T1, just past the T2 apex. Extending it to 260 m goes through T2 towards T3. Initial longer solves could not reliably rejoin the QSS speed within the 0.20 m corridor. We compared both horizons with the same 2 m allowance within the track. The longer version increased T1 MAE by 4.6 / 8.4 ms and lap MAE by 24.7 / 65.7 ms. The result applies to these endpoints and the matched-speed boundary. The experiment does not test an unconstrained full-lap optimum.

**Battery.** The flexible controller can shift energy between segments inside the solved window. It retains the total QSS electrical allowance, speed taper, recovered charge requirement and battery limits. Even with permission to move deployment, the solution used zero positive electric energy in the late segments. This tests the optimiser under its current power and grip assumptions. It cannot identify actual MGU-K use from public speed data.

**Acceleration.** At bin 71 the reference car was already 7.0 / 10.5 km/h too slow. From the slowest point within the last 30 bins to the last bin it regained 12.3 / 13.4 km/h compared with 2.8 / 3.1 km/h in the interpolated measurements. The minimum was too low and the rebound was too large. Sparse sampling can smooth the measured minimum. The request ended a mean 12.0 / 7.6 m beyond the observed brake-off midpoint. It ran long on 47/51 and 40/45 laps.

Free force choice removes a tracking penalty around the start of bin 71, about 17 m before the apex. The solver can keep braking and all physical constraints stay active. Modelled brake work in the late mesh intervals fell from 152 / 137 kJ to 51 / 50 kJ. Positive wheel work changed from 150 / 164 kJ to 166 / 156 kJ. The dominant change was less late braking. Work is summed over simulation segments whose midpoints lie from 18 m before to 40 m after the apex. Timing uses exact gates.

## Full release check

The 96-lap sample suggested a useful sensitivity test. We repeated it on **all 374 eligible laps**, including that sample, and also used forecast switches. All 1,870 solves completed. The primary reference line, 0.20 m corridor, short horizon and 0.14 rad sideslip limit match the original MPCC replay. The baseline electrical allowance was unchanged except in the explicitly flexible case.

| Replay | Bins 71–100 MAE, km/h | T1 MAE, ms | Lap MAE, ms |
|---|---:|---:|---:|
| Measured switches, original | 11.87 / 12.95 | 190.3 / 211.7 | 921.0 / 1,159.3 |
| Measured switches, stop tracking by brake-off | 9.99 / 11.70 | 166.9 / 195.3 | 911.7 / 1,137.8 |
| Measured switches, free from 71 | 6.34 / 7.13 | 117.2 / 133.8 | 890.9 / 1,073.7 |
| Measured switches, free from 71 and flexible battery | 6.35 / 7.18 | 117.4 / 134.7 | 891.1 / 1,074.7 |
| Predicted switches, free from 71 | 6.03 / 7.14 | 109.4 / 128.5 | 896.4 / 1,078.7 |

[All release results](barcelona-paired/t1-release.csv) · [Paired changes and 95% intervals](barcelona-paired/t1-release-paired.csv)

With predicted switches the change reduced T1 MAE by 76.0 / 74.0 ms versus predicted MPCC, improving 328 of 374 laps. Lap MAE fell by 29.4 / 78.2 ms, with paired whole-driver intervals of −80.7 to +27.9 ms and −98.6 to −58.2 ms. The first whole-lap gain is uncertain. Compared with **predicted QSS**, T1 MAE changed by 0.0 / −0.4 ms and lap MAE increased by 5.6 / 54.3 ms. The original QSS model remains the reference.

Across the full measured-switch panel the target ran a mean 10.0 / 7.1 m beyond observed brake release. The car regained 11.7 / 13.1 km/h from its local minimum against 2.9 / 2.7 km/h in the data. Free force choice brought this down to 6.8 / 7.0 km/h, still too much. No release run deployed electrical energy in the late intervals. All battery excursions stayed below 1.40 MJ and charge errors below 0.000001 MJ.

These are conditional replays with measured traffic and weather. The hand-selected bin is a diagnostic. It used a known error location and has no independent validation. A more transferable test would advance the brake pulse using the optimiser's own elapsed time, predict the transition to throttle and validate against fresh laps. That would allow a driver to keep braking past bin 71 whenever the state requires it.

## Reproduce

Run the [T1 energy and clock comparison](barcelona-t1-inverse.md#reproduce) first. Then run both panels.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
root=reports/11307
python -m parc_ferme.bench.t1_exit "$root/s9-source" "$root"
python -m parc_ferme.bench.t1_exit "$root/s9-source" "$root" --release
```

The first command writes the 96-lap sensitivity test under `t1_exit`. The second writes the complete check under `t1_release`. In the paired files, `reference` denotes measured-switch MPCC, `mpcc` predicted MPCC and `forecast` predicted QSS.
