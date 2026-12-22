# Driver model handoff • Barcelona 11307

Resume on `codex/t9-benchmark-s9-deployment` in `parc-ferme-t9-s9` at or after 9a41dbb. This work is separate from the `car-systems` site branch. The simulator defaults are unchanged. The last suite passed all 259 tests.

## Read in this order

1. [Latest pedal results, instructions and CSV links](barcelona-state-pedals.md) at 9a41dbb. The measured-speed substitution at T7 is the best next lead.
2. [Traffic, horizon, charge and the earlier bin 71 intervention](barcelona-t1-exit.md) at bd6619c. Bin 71 is a diagnostic chosen after seeing the error.
3. [T1 energy and clock](barcelona-t1-inverse.md) and [the 11-section S9 benchmark](barcelona-s9-circuit.md) at 6cc6199. Keep [T9](barcelona-t9-benchmark.md) as a regression check.

## Next experiment

Trace the 30–35 km/h T7 entry deficit backwards through T6, starting with matched position gates and clocks. Compare T5 exit speed, T6 positive wheel work, battery timing, the onset of braking, the initial force and reference curvature separately. Test the production speed rule alongside the S9 map. Check alignment before adjusting the release predictor. Substituting measured speed reduced T7 release error from 18.90 to 5.87 m on unseen drivers and 15.89 to 7.10 m on final stints. That is a diagnostic, and measured speed must stay out of forward validation.

Preserve the 542 training laps, 279 unseen-driver laps and 214 held-out final-stint laps. Report both signed changes and paired MAE for T1, T7–T8 and the full lap, with whole-driver intervals. Keep angle and charge limits visible. The conditional replay still uses observed weather and traffic. T1 release alone saved 51 / 41 ms against MPCC and still trailed mapped QSS by 30 / 39 ms. Throttle timing and direct pedal-to-power assumptions both need work.

The local runs are in `reports/11307/{transitions,t1_exit,t1_release,t1_inverse,t1_hybrid,t1_controls,s9_circuit,s9_factors,t1_deployment}`. The source used here is `../parc-ferme-followups/out/investigation-2026-12/recovery`, with `../parc-ferme/data` and `../parc-ferme/.venv/bin/python`. Use `PYTHONPATH=src` in this worktree. The committed CSVs and reports preserve the scores independently of ignored local files.
