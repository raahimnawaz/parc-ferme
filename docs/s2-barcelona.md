# Barcelona S2 grip envelope and car profiles

The figures below are the pre-S1 checkpoint on `3cb68e1`. The [paired rerun on corrected geometry](barcelona-paired-draws.md) supersedes the model comparison.

## Hamilton’s lap 44

Hamilton recorded 80.122 s. On the same reconstructed racing line, with the same nominal car and 20 kg of assumed fuel, the point-mass solver took 73.933 s and the two-track solver took 76.377 s. The new tyre and axle limits added 2.444 s. Another 3.745 s separates the two-track lap from Hamilton’s time. This is a single-lap illustration using a nominal car. An older nominal run on a previous reconstruction recorded 74.174 s.

## Which model predicts corner speeds?

The point mass already uses physics. Curvature sets lateral demand, tyre grip and downforce limit the available force, and the forward and backward passes apply the power, drag and braking limits. Its single friction circle allows the whole car’s grip to be allocated to acceleration or braking.

The two-track solver calculates vertical load at all four contact patches, finds the maximum lateral force of each axle at a common slip angle using load-sensitive Pacejka curves, and enforces steady yaw balance. It brakes across both axles and drives the rear axle. The 0.28 m centre-of-gravity height, 1.60 m track, 3.4 m wheelbase, front weight/aero/roll fractions and tyre coefficients are shared assumptions. The model uses an ideal brake split and a fixed reference line. The existing line search and default race replay still use the point mass.

The analytic test with zero transfer checks both drive and braking forces at three speeds and three lateral demands. With identical front weight and aero fractions and both axles eligible for traction, the four-wheel version recovers the original point-mass closed lap within one microsecond. With rear drive enabled and transfer still zero, it also matches the separate analytic rear-axle traction limit.

The Barcelona test fitted geometry, grip and aero using 523 green laps. It reserved every lap from six drivers (279 laps), and 14 final stints from other drivers (204 laps). Each solver drove the same line. The fixed-parameter comparison changes only the force envelope. The refitted version re-estimates field grip and corner-mode downforce on the training data. At each of 13 grip-limited turns, one prediction is compared with the median measured minimum speed in each reserved group. The table gives RMS error over those turns in km/h. The three focus turns were named in the original spec.

| Unseen laps | Turns scored | Point mass | Two-track, same parameters | Two-track, refitted |
|---|---|---:|---:|---:|
| Drivers | All 13 | 15.69 | 15.85 | 14.42 |
| Drivers | T2, T8, T9 | 19.91 | 15.23 | 18.31 |
| Final stints | All 13 | 16.59 | 17.44 | 15.35 |
| Final stints | T2, T8, T9 | 18.32 | 14.33 | 16.60 |

The spec’s historical roughly 12 km/h figure is a corner-speed RMS error across turns. On the current full-field fit, that error is 10.30 km/h for the point mass, 10.56 km/h for the fixed-parameter two-track car and 9.68 km/h for the refitted car. These full-field numbers reuse the data used to fit each car.

Refitting improved accuracy across all turns on both reserved groups. Keeping the old parameters produced the largest improvement at the three focus turns taken together, at a cost elsewhere. T2 remains the largest error for the refit. The unseen drivers reached a median 125.0 km/h there, against 156.2 from the point mass and 153.8 from the refitted two-track model. Barcelona’s lap time and speed errors motivate further work on the driven line and how drivers brake and deploy energy. This single circuit supports an experimental solver.

The S6 holdout answered a different question. At each stop it forecast the following stint from observations available by that stop. Adding corner phases improved the 20-lap slowdown estimate on 39 of 51 comparable Barcelona and Spielberg stints. Only ten early stops had timing over the full horizon. [S6 method and results](s6-whole-stint.md)

## Barcelona car and driver profiles

The Profiles tab uses 742 green laps with positive times in all eleven track sections. Against the field, each driver is compared with other teams on the same race lap and compound, within five laps of tyre age and 0.15 of mean traffic exposure on a 0–1 scale. Traffic matching requires gaps in at least seven corners per lap. Multiple peers on a lap share one vote. When both drivers have matches, each driver contributes half the team mean. Different teams can therefore have different comparison groups.

The four straights extend from the timing line to T1 braking, on the approach to T4, along the back straight, and from the final complex to the line. The other seven sections contain the corner complexes and their short connectors. Section times include the effects of corner exits, driver inputs and deployment. The estimates describe performance at Barcelona. A driver’s use of a straight cannot independently establish the wing setting.

The teammate comparison subtracts the second driver’s time from the first driver’s on the same lap. The tab gives both strict matches and all shared complete green laps. On 15 matched laps Hamilton gained 0.715 s in corners on Leclerc, including 0.253 s in T1–T3 and 0.197 s at T4, and lost 0.023 s on the straights. The two McLarens had 13 comparable laps. The two Red Bulls and the two Audis had one each. Cadillac’s two drivers shared five green laps, with zero strict matches. Stroll had no strict other-team match, so Aston Martin’s field estimate uses Alonso alone.

Car cards give effective slow- and fast-corner grip, relative downforce and its approximate uncertainty. The 838 kg starting-mass scenario includes 70 kg of fuel for every car. Per-driver fuel burn comes from throttle and RPM. Actual starting mass and absolute downforce for individual entries remain unknown.

## Reproduce

```sh
.venv/bin/parc-ferme sim 11307 --driver HAM --fuel 20 --two-track
.venv/bin/parc-ferme debrief 11307
```

The first command writes the paired lap times and a 465-row acceleration envelope under `reports/11307/two_track/`. The second rebuilds the training/holdout study and renders Profiles and Car model in the Barcelona debrief. Per-turn predictions are in `reports/11307/lap_backtest/s2_heldout_corners.csv`. The complete per-driver section results and comparison counts are in the `profiles` object of `reports/11307/debrief.json`.
