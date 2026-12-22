# Driver reconstruction and prediction

Local decision plan aligned with the [main roadmap at 8d3b102](https://github.com/raahimnawaz/parc-ferme/blob/8d3b102/README.md#roadmap).
The [tracking issue and seven subissues](https://github.com/raahimnawaz/parc-ferme/issues/1) cover the S7/S10 pilot and follow-up work. S9 drag and deployment recovery remains the next roadmap priority.
Keep the current simulator defaults and the published scores until an independent comparison passes.

## One vehicle model, two uses

* **Historical reconstruction** uses each driver's recorded position along the track, speed, controls, traffic and race events. Carry fuel, charge, tyres, brakes and motion state between sections and through each stint. Record uncertainty on inferred brake force and lateral offset. Score with withheld signals and independent lateral observations. A brake flag establishes pedal use but gives no pressure.
* **Prediction** freezes the information available at a declared cutoff. Estimate driver-specific braking onset, duration and effective force, with separate lift and braking possibilities. Sample plausible actions and traffic rather than committing every car to a mean pedal trace. Future telemetry must remain hidden. Give unseen drivers a field prior and report uncertainty.

## Proposed sequence and dependencies

1. **S7 and S10**. Estimate pedal timing and force. Test the T7–T8 approach, the T9 work interval from the end of bin 20 to the end of bin 40, and the exit together. Put the control targets inside the dynamic solve. Retain the optimised guide with continuous states. Keep speed at bin 77 out of fitting.
2. **S8 and S9**. Check tyre force limits, roll and load transfer, fixed versus reallocated deployment and the recovery and fuel budgets. Separate control errors from geometry and power errors. Do not infer brake pressure, drag or the battery split from kinetic energy alone.
3. **S10 and S11**. Compare the saved forecast, a matched dynamics control, approach alone, pedal guidance alone, both together and a separately labelled recorded-pedal replay. Freeze settings before transfer. Repeat with independent stints, multiple line draws, Sunday race data and Spielberg. Do not use the Friday test with a Sunday car fit as a live forecast.
4. **S12**. Test shared car parameters against team-specific parameters on a circuit excluded from fitting. Build an individual historical race replay with explicit evidence for each driver and flag missing data, pit passages and neutralisations.
5. **S13–S15**. Forecast qualifying separately with low fuel, tyre preparation, track evolution, run timing and traffic. Predict the interacting race field with starts, overtakes, pit strategy, weather, incidents and safety cars. Retain S14 brake-load and anomaly checks. Freeze and publish pre-event forecasts, then score qualifying time and order, race pace, stops and finishing probabilities.

## Barcelona pilot results

All rows use the same 55 later FP2 laps from 17 drivers. The 28 earlier laps supplied the field fit. Completed laps informed individual action timing, force and speed. The model solved separate braking and lifting trajectories before weighting their predictions by probability. Only replay used the current lap's pedal intervals. The speed history comparison uses driver and field history weighted by tyre age and compound. No variant here uses the actual gap on the target lap.

The experiment re-solved 2,350–3,130 m on one 12 m grid, starting from the saved state, with free terminal speed and the saved terminal lateral and angular states. Tyre grip, mass and power allowances came from the saved forecast. Roll, lateral load transfer, steering, tyre-force limits and the energy constraints remained active. Two recorded-pedal solves required a different numerical start and objective scaling. All 495 solves passed the physical checks, with at least 9 cm sampled clearance. The matched control reproduced the saved speed error within 0.001 km/h.

| Mean absolute error | 100 bins (km/h) | 957 raw samples (km/h) | 21–40 (km/h) | 77 (km/h) | Exit (km/h) | Loss 21–40 (kJ) | T9 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Saved MPCC | 5.172 | 5.312 | 5.765 | 5.185 | 5.417 | 74.53 | 103.8 |
| Approach only | 5.154 | 5.292 | 5.739 | 5.179 | 5.465 | 73.56 | 104.0 |
| Recorded pedals only | 5.131 | 5.215 | 6.079 | 5.021 | 5.459 | 48.28 | 101.2 |
| Approach and recorded pedals | 5.068 | 5.155 | 5.895 | 5.032 | 5.502 | 48.27 | 100.6 |
| Approach and predicted actions | 5.259 | 5.388 | 6.068 | 5.101 | 5.501 | 75.58 | 105.5 |
| Speed history alone | 4.816 | 5.016 | 4.642 | 5.500 | 4.984 | 75.18 | — |

**Braking.** The action probability selected the right action on 42 of 55 laps at a 50% threshold. Conditional on the 38 braking laps, mean absolute onset and duration errors were 8.79 m and 0.153 s. No brake was already active at the first interval. Only 2–5 pedal samples support each window. Estimated force is a proxy derived from work. Replay reduced positive drive above 0.1 kN during 19.79 s of observed braking from 2.82 to 0.74 s. Steps with at least half their length under braking forbid positive force. Partial overlaps still contribute error. The signed braking-lap loss shortfall fell from 63.47 to 26.38 kJ in replay and to 60.23 kJ with predicted actions.

**Approach.** On lift laps, mean speed bias was +7.52 km/h near T7 at 2,500 m (16 supported crossings), −2.86 at 2,600 m, −4.36 at T9 entry and −6.12 at gate 20 (17 each). The approach target alone moved gate 20 to −5.89. Predicted actions moved it to −6.44 and gate 40 to −10.11. Across T9, predicted actions reduced braking-lap speed MAE from 4.83 to 4.73 but increased lift-lap MAE from 5.94 to 6.43. Check registration, traction and deployment through T8 before attributing the shortfall to one cause.

**Why 77 got worse.** The earlier calculation changed the approach and wheel work but carried the original kinetic-energy changes forward from gate 40. On lift laps, a slow gate 40 and too little subsequent energy loss had partly cancelled. At 77 the average contributions were −8.65 and +7.00 km/h. Correcting gate 40 from −7.99 to −3.21 moved the average bias at 77 from −1.65 to +3.42. Absolute error rose from 4.18 to 5.31 on lifts and from 5.63 to 6.13 on brakes, even though mean signed braking bias fell. Overall error rose from 5.185 to 5.881. Re-solving downstream brought recorded-pedal error to 5.032. Adding a second speed target after 40 raised it to 5.539 despite a better exit.

**Decision.** Leave the new settings experimental. Replay improved 29 of 55 laps and prediction improved 25. The 95% interval for the change in 100-bin speed MAE from 10,000 driver resamples was −0.236 to +0.031 km/h for replay and −0.058 to +0.246 for prediction. Both include zero. The Sunday car fit, reused Friday sample and locally fixed boundaries preclude a claim of forward accuracy. The history profile is the strongest whole-corner speed comparison here. It does not supply a physical trajectory or a simulated clock.

Local reproduction uses the saved stint inputs and the scripts under `reports/11301/t9-energy-check/mpcc/`. Run `prepare.py`, `run.py 0 55`, `retry.py 55` for any missing solves, `score.py` and `raw.py` with the project environment. The report directory is ignored by Git.

## Integration decision

Use the same lap IDs for every comparison. Record failures, driver and action splits, 100-bin speed MAE, raw speed error, bins 20, 40 and 77, exit speed, corner and lap clocks, and early and late energy errors. Check uncertainty by resampling drivers. Adjacent bins share telemetry. A speed-derived energy trace is a diagnostic, not independent position evidence.

Keep the candidate experimental if it relies on future inputs, trades a substantial downstream error for an early gain, or cannot satisfy vehicle, track and energy checks. Require consistent gains against both the current model and simple history baselines across fresh data before adopting a default. Review the independent T10–T12 distance discrepancy and main-straight deployment separately.

Related work: [stint and action tests](barcelona-t9-stint.md), [section trials](barcelona-section-trials.md), [hybrid and reconstruction tests](barcelona-paired-draws.md).
