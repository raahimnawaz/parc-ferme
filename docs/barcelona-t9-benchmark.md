# Barcelona T9 regression benchmark

Keep the **55 FP2 forecasts** fixed when changing the driver model. These laps have already guided development and the car calibration used Sunday data. A gain here needs confirmation on a fresh stint or circuit before changing a default.

## Frozen Friday comparison

Session 11301, 17 drivers, 29 medium and 26 soft laps. The full-lap forecast used the driver's history available at lap start and the predicted pedal model (`keep_pedal`). The split had 28 earlier training laps. The [control](barcelona-paired/fp2-t9-control.csv) and [scoring file](barcelona-paired/fp2-t9-observations.csv) preserve the original seed-zero, 12 m experiment. Use the measured gap and pedal categories only for evaluation. Traffic means less than 2 s to the car ahead at the end of bin 20. Brake and lift describe the measured action in bins 21–40.

| Mean absolute error | Laps | All 100 bins (km/h) | Bin 77 (km/h) | T9 (ms) | Full lap (ms) |
|---|---:|---:|---:|---:|---:|
| All | 55 | 5.055 | 5.080 | 103.8 | 900.2 |
| Traffic | 20 | 5.422 | 6.338 | 116.7 | 1227.8 |
| Clear | 35 | 4.846 | 4.361 | 96.5 | 713.0 |
| Brake | 38 | 4.746 | 5.475 | 102.7 | 1085.8 |
| Lift | 17 | 5.748 | 4.198 | 106.4 | 485.2 |

Compare candidate and control **on the same driver and lap**. Compute one absolute error per lap per metric. For the 100-bin measure, average the absolute speed errors within the lap first. Resample whole drivers 10,000 times with seed 0 inside each group, keeping laps equally weighted. A positive change means larger error. The check flags any metric whose paired 95% interval lies above zero, allowing 0.00001 in the metric's units for arithmetic noise. These are diagnostic intervals across overlapping groups, with no multiple-comparison adjustment. Only six drivers contributed lift laps.

The prior traffic experiment reproduced 4.749 km/h at bin 77 and 892.1 ms over the full lap. It failed this check on lift laps. Mean error across the corner rose by 0.455 km/h and corner time error by 11.4 ms. Keep it experimental.

## Run from the checkout

```sh
python -m pytest -q tests/test_turn9_regression.py
python -m parc_ferme.bench.turn9_regression --out reports/t9-control
python -m parc_ferme.bench.turn9_regression --predictions forecasts.csv --check --out reports/t9-candidate
```

The first command runs on the offline fixtures. The second prints the control against itself. The third evaluates a new forecast. Supply one row per driver and lap with the control file's columns, including 100 predicted bin-centre speeds in km/h and both times in seconds. Keep the original observations separate. Missing or duplicate laps fail. The output contains the paired comparison in `scores.csv` and signed and absolute speed errors in `bins.csv`.

For stored simulator traces use `--traces DIR --mode NAME` in place of `--predictions forecasts.csv`. Each `DRIVER-LAP-NAME.parquet` must cover one full lap with increasing public reference position `ref_m` and simulated path `distance` in metres. Include speed in `speed_ms` and following interval duration in `dt_s`, with a closing node. The 100 equal intervals run from 2682.442 to 2954.208 m on the 4612.227 m public reference. The scorer interpolates squared speed at bin centres and the simulated clock at the two gates. Keep this coordinate system when changing the racing line.

## Live simulator check

The standard test suite also runs the current Sunday QSS simulator on a fixed [training setup](../tests/fixtures/barcelona-race.npz) from the first race line draw. It checks T9 speed at 76.5% of the Sunday section, section and lap times and charge balance for a clear McLaren and a following Ferrari, with controlled weather, fuel and tyre ages. Speed tolerance is 0.01 km/h and time tolerance is 1 ms. Investigate movements before refreshing these pins.

The Friday check scores stored driver forecasts. Generating a new set of 55 forecasts requires the driver pipeline and its inputs. The two Sunday runs catch simulator changes automatically and use their own physical gates. Compare Sunday deployment experiments using [the race replay results](barcelona-s9-t1.md).
