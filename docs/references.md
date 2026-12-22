# Outside work to read before each roadmap item

Listed from memory on 17 December 2026. Versions, licences and claims are not checked yet: check each one,
and read its licence before reusing code. The cars in these sources are pre-2026, so use them to check
methods, not numbers.

| Item | Source | What to take from it |
|---|---|---|
| S2, S8, S9, S15 racing line | TUM `global_racetrajectory_optimization` (minimum-curvature and minimum-time lines) | Compare lines at Barcelona: is the 8–10 km/h speed-trace miss our line or our car? |
| S2, S9 lap and energy | TUM `laptime-simulation` (quasi-steady lap with hybrid energy) | Cross-check QSS lap time and energy use at one circuit. |
| S6 tyres | Statistical papers on F1 tyre slowdown | How they separate fuel and track evolution from tyre age, and whether they model a fast early loss that levels off. |
| Tyre temperature | Farroni et al., TRT and TRICK tyre thermal models | The standard thermal model. Keep it simple: public data can't pin most of its parameters. |
| S19 race simulation | TUM `race-simulation` (Heilmeier et al., 2020: Monte Carlo for safety cars and failures) | Closest open match to S19: overtaking, pit stops, safety-car odds. Check the design against it; keep our tyre model. |
| S21 result forecasts | Van Kesteren & Bergkamp (2023), Bayesian ranking that separates driver skill from car advantage | Priors and structure for the Plackett–Luce layer. |
| S21 result forecasts | Henderson & Kirrane (2018), truncated and time-weighted Plackett–Luce for F1 forecasts | Model variants and how to score forecasts. |
| S21 scoring | Bookmakers' odds | Record forecasts before each race and score log loss and calibration against the market. |

Probably skip: TUM's "virtual strategy engineer" (neural networks for pit decisions trained on their own
simulator). Strategy here should come from our physics.
