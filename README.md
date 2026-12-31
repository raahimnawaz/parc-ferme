# parc-ferme

[![CI](https://github.com/raahimnawaz/parc-ferme/actions/workflows/ci.yml/badge.svg)](https://github.com/raahimnawaz/parc-ferme/actions/workflows/ci.yml)

**Live: [raahimnawaz.github.io/parc-ferme](https://raahimnawaz.github.io/parc-ferme/)**

[Session archive](https://raahimnawaz.github.io/parc-ferme/#sessions) · [Barcelona](https://raahimnawaz.github.io/parc-ferme/2026/07-barcelona-grand-prix-race/) · [Austria](https://raahimnawaz.github.io/parc-ferme/2026/08-austrian-grand-prix-race/) · [Car systems](https://raahimnawaz.github.io/parc-ferme/2026/07-barcelona-grand-prix-race/#ws=systems&driver=HAM&lap=typical)

Post-session engineering debriefs for 2026 Formula 1, worked out from public timing data by physics models that
are checked against what the cars actually did. The end goal is to simulate a race before it runs.

> **Builds on** [engine-map-pinn](https://github.com/raahimnawaz/engine-map-pinn), whose track model and lap simulator are ported here and extended for 2026. [vehicle-dynamics-estimation](https://github.com/raahimnawaz/vehicle-dynamics-estimation) (tyres and brakes) and [apex-forecast](https://github.com/raahimnawaz/apex-forecast) (race strategy and the Bayesian forecast) are planned to join.

Every estimate carries an uncertainty and the check it passed. A model is first run on synthetic races with known
answers, and a number goes on the page only if its 95% intervals hold the truth at least 90% of the time there.
What the data can't separate is reported as "not resolved".

## Progress

The 2026 Barcelona and Austrian Grands Prix (rounds 7 and 8) are ingested and pass every gating data check.
Both have race debriefs. Spielberg also tests the tyre forecast and the transfer of the Barcelona braking
estimate to a different circuit. Barcelona's car has now been driven at [all 22 other circuits](docs/circuits.md), and
a [season car](docs/season-car.md), fitted to practice at 19 circuits, has been tested on the races. Every driver now has
[a car of their own](docs/car-profiles.md), tested on their own qualifying laps.

| | Model | Status | Where it stands |
|---|---|---|---|
| S1 | Track | Built | 2026 layout from the timing feed (1,035 green laps at Barcelona), with elevation and surveyed widths where they match, and distance measured along the smoothed path |
| S2 | 2026 car, lap sim and racing line | Built | FIA 2026 rules, quasi-steady point mass at 0.3 ms per lap, minimum-time line search in [11.5 s, was 18.2 s](docs/racing-line-benchmark.md) that holds its line under a 1e-5 change to the car. A [steadier search](docs/line-search.md), 0.5–1.6 s a lap quicker, is built and off by default |
| S3 | Effective grip | Built | Slow- and fast-corner grip per team, to 0.5–2.0 and 0.5–2.5 points, including the uncertainty in the field car's downforce. Splitting tyre grip from downforce needs more circuits (only Audi stands out) |
| | Race pace | Built | Per car and sector, with tyres, fuel and traffic taken out; intervals hold the truth 93–95% of the time on the bench |
| S4 | Energy, battery and drag | Not resolved at one circuit | The median 95% interval on a car's drag area is 1.08 m² wide, because battery use trades off against drag. The field's is [0.98 m²](docs/straight-mode-drag.md), and teams that share an engine differ by [up to 0.05](docs/team-drag.md) |
| S5 | Fuel and acceleration | Built | 0.976 kg per typical green lap; fuel interval covers 280 of 299 audit laps |
| S6 | Tyres and whole-stint forecast | Stopped with known errors | Tested at two circuits with mixed results (below). Its 95% intervals held 12 of 13 real Barcelona stints. The separate experimental pooled fit covers early stops; with a tyre-age term that can flatten once it holds all 7 timed early slowdowns at Barcelona, but its intervals are calibrated on straight-line wear. Barcelona stint reports measure entry, minimum speed and exit |
| S7 | Brakes | Barcelona braking windows published | Work at the wheels and a friction range per sampled window, across a lap or stint. The brake load index is S18 |
| S8, S9 | Envelope and energy-optimal lap | In progress | g-g-v envelope and energy-optimal lap. The first paired tests are in and none meets its test yet; see the [roadmap](#roadmap) |
| S10 | Every circuit | In progress | The track builds at all 23 races, and 18 pass every gating data check. Barcelona's car, unchanged, [passes at none of the other 22](docs/circuits.md) on today's road and at 1 on their measured roads, or 2 with a better start for the line search. Since those runs Baku and Singapore have measured road widths, and 14 roads that sat 1–6 m out of place [have been moved](docs/circuits.md#where-the-roads-sit). Each race has the FIA's own energy limit and Overtake lines |
| S12 | Season car | In progress | One car for the whole field, fitted to practice at 19 circuits. It [passes at 9 of 18 races](docs/season-car.md), and at 6 of 18 when its fit has never seen the circuit. [Every driver's own car](docs/car-profiles.md) is a difference from the middle one, and is closer to their qualifying corner speeds at all 20 circuits tested. For lap time it is no better than the driver's usual gap |
| S11, S13, S14, S19a | A rough race forecast, weather, tyre temperature, qualifying | Planned | [Roadmap](#roadmap) |
| S15 | Detailed lap model (MPCC) | In progress | MPCC corners at Barcelona; see the [roadmap](#roadmap) |
| S16–S20 | Race pace, wet running, brake load index, race weekend forecast, race-morning weather | Planned | [Roadmap](#roadmap) |
| S21 | Forward simulation | End goal | [Roadmap](#roadmap) |

Aero CFD, vision channels from onboard video and a per-corner learned correction are side projects off the S1–S21
path. The first two join only if they narrow an interval on the bench, the correction only if it wins on circuits it
hasn't seen. The CFD map is [parked](#aero-cfd-map-parked).

## What it has found so far

**Grip.** Mercedes and Ferrari had the most cornering grip at Barcelona, relative to the mean team: +5.3 ± 1.2% and
+4.1 ± 1.5% in slow corners, +7.0 ± 1.9% and +6.4 ± 2.0% in fast ones. Cadillac had the least in fast corners
(−6.4 ± 2.2%). Comparing every team with the field at the same corner cancels the corner radius, which the feed can't
show. Much of the fast-corner uncertainty is the field car's downforce, which nine corner speeds missed by 8 km/h
leave loose. Across eight line-search draws no team's fast-corner figure moved by a full point.

**Race pace.** Hamilton won by 19.6 s, but his pace and Russell's can't be told apart: Russell +0.01 ± 0.17 s a lap.
Running within 1 s of the car ahead cost 0.19 ± 0.05 s a lap.

**Other circuits.** Driven unchanged at the season's other 22 circuits, Barcelona's car misses their corner speeds by
18.4 km/h on the road the model uses today, and by 15.3 km/h on roads measured from photos and maps. Its tyre grip
carries over, but it is too slow in fast corners. Part of that is the line search stopping short. The rest looks like
downforce: corners over 160 km/h ask for up to 3.9 m² there, and Barcelona's race gives 2.1
([every circuit](docs/circuits.md)).

**Season car.** One car for the whole field, fitted to practice at 19 circuits at once, misses the races' corner speeds
by 8.7 km/h on average, against 14.7 for Barcelona's car on the same 18 races. It passes at 9 of them, and Barcelona's
car at one. At a circuit its fit has never seen, which is the real test, it misses by 10.5 km/h and passes at 6 of 18.
Much of what is left is one bad corner per circuit: without it, 15 of the 18 would pass
([the season car](docs/season-car.md)). Part of it is the line and not the car: at 4 of the 12 corners where it is
furthest too slow, a [steadier line search](docs/line-search.md) finds a line that is fast enough.

**A car for each driver.** Every driver has their own grip, downforce and drag, as a difference from the middle of the
field, and each is tested on that driver's own qualifying laps at circuits it hasn't seen. It is closer to their corner
speeds than the middle car at all 20 circuits and for 21 of 22 drivers. The miss in a driver's gap falls from 3.8 to 2.6
km/h at corners and from 0.88 to 0.38 s a lap. The driver's usual gap at other circuits forecasts lap time just as well:
the profile is closer at 9 of 20 ([every driver](docs/car-profiles.md)).

**Drag.** With the wings open the field's drag area is 0.98 m² if the engine makes 400 kW. It is read at the moments
when a car's battery is switched off or at the FIA's limit, where its power is known, and 20 circuits together give
0.97 m² ([how](docs/straight-mode-drag.md)). Laps can't give the engine's power, and every 10 kW moves the answer by
0.026 m².
The same moments tell teams that share an engine apart, to about ±0.016 m² over the season. McLaren's car has 0.05 m² more
than Alpine's, and Ferrari's has less than the two teams it supplies ([how](docs/team-drag.md)).
Each car's drag by itself isn't resolved. At Barcelona full-throttle acceleration falls from 7.4 to 2.3 m/s² between 250 and
295 km/h as teams cut deployment, and that trades off against drag one for one. A car close behind another also has a tow,
and may use [Overtake](docs/limits.md#laps-close-behind-another-car) for more battery power at high speed. Linking the
battery from lap to lap, bounding drag above the MGU-K's 345 km/h cutoff and comparing cars with the same engine were each
tried there, and none resolved it.

**Tyres.** Each forecast is made at the pit stop from data available by then, and predicts 20 race laps.

| | Hamilton's last Barcelona stint | Barcelona, other drivers | Spielberg, all drivers |
|---|---:|---:|---:|
| Stints and laps scored | 1 and 19 | 26 and 328 | 33 and 546 |
| Lap-time error, pace alone | 0.19 s | 0.460 s | 0.789 s |
| Lap-time error, pace and tyres combined | 0.20 s | 0.491 s | 0.834 s |
| Slowdown error over 20 laps, pace alone | 0.24 s | 0.485 s | 0.915 s |
| Slowdown error over 20 laps, combined | 0.25 s | 0.533 s | 0.908 s |
| Stints where combined predicted the slowdown better | 0 of 1 | 4 of 12 | 12 of 24 |
| Stints whose slowdown fell inside the 95% interval | 1 of 1 | 11 of 12 | 17 of 24 |

Errors are medians, and both forecasts get the same on-track gaps. At Barcelona the combined forecast no longer beats
pace alone: its median slowdown error is 0.533 s against 0.485 s, it predicted the slowdown better on 4 of 12 stints,
and its lap-time error is higher. Before S1 measured distance along the smoothed path it had the lower median
slowdown error (0.371 s against 0.421 s) but predicted only 6 of 13 stints better. For Hamilton it forecasts +1.69 s
against a measured +1.44 s, and pace alone +1.68 s; it had already moved from +1.44 s on 12-02 to +1.84 s before S1.
Each 95% interval is fixed at the stop, and they are wide: Hamilton's ran from +0.21 to +3.18 s (−0.18 to +3.85 s
before S1). At Barcelona they held 12 of 13 slowdowns (12 of 14 before S1); the one miss, Sainz's third set, lay 1.54
standard errors below the edge. Thirteen stints can't tell 95% from 80% coverage, and only one is a first stop,
because the forecast is unavailable for all 16 first stops before lap 17. At Spielberg, where the first stops came
later, they held 6 of 12 first-stop slowdowns; the Spielberg column was not re-run after S1. The page's separate
pit-exit forecast does cover the early Barcelona stops, but it has no synthetic bench yet, so its band is marked
unbenched.

The experimental pooled fit issued 20 of the 21 forecasts for first replacements before lap 17 across both races.
Colapinto's at Barcelona is missing, because too few laps before that stop have complete telemetry.
Its early lead before S1 rested on a track that ran 13–18% long at those stops, where the line took the fast
corners too tight and the field car carried about twice the downforce. On S1's track, with a straight-line
tyre-age term, it and pace alone read more than twice the real early slowdown (median 2.96 s pooled and 3.23 s
for pace alone, against 1.34 s): each fresh set loses pace fast for about 9 laps and then levels off, and a
straight line carries that opening slope across all 20 laps. Since 17 December both forecasts let the tyre-age
term flatten once, at the break (4–12 laps) that best fits the laps before each stop. On Barcelona's 7 timed
early stints the median miss fell from +1.76 to +0.45 s for pace alone and from +1.52 to +0.25 s pooled, and
both forecasts' 95% intervals held all 7 (6 of 7 before), at median widths of 5.7 and 5.4 s. Spielberg, the
second race, backs it less clearly. Its first stops from lap 17 came closer under both (11 and 10 of 12 stints),
but the pooled fit's later stops missed by more (−0.18 to −0.31 s, 3 of 15 closer), its two early stops read
higher still (+0.55 to +1.15 s), and it took the shortest break, 4 laps, at every stop. **Known error:** the
intervals are calibrated on synthetic races whose tyres lose pace in a straight line, so at early stops they are
sized for errors the real races don't make. A bench that draws the bend rose 0.45 s over the first stints where
Barcelona's rose 1.84 s. Sized from each meeting's FP2 long runs it rose 1.89 s, but there the straight-line
forecasts missed the early stops by a median −0.02 s (pace alone) and +0.11 s (pooled), against +1.87 and +1.58 s
in the race (8 stops), so it failed its pre-registered race check: wear sized like the race's doesn't by itself produce the
overshoot. The bench stays as it is and the page carries the note. Corner phases reduced slowdown error in 13 of
21 paired Barcelona stints (median 0.59 s without them, 0.50 s with) and 22 of 29 at Spielberg (0.52 to 0.42 s).
[Early-stop and corner-phase backtest](docs/s6-whole-stint.md#early-stops-and-the-corner-phase-comparison)

**Braking.** On his lap 44 Hamilton's car shed 1.60–1.72 MJ at the wheels into Turn 10, of which friction took
0.66–1.72 MJ under the stated braking assumptions. The range is wide because the feed doesn't show how much the MGU-K recovered.

**Lap sim.** The fitted field car misses corner minimum speeds by 8.7 km/h rms, over the nine corners whose windows
sit on the field's own apex. The line search stops short of the fastest line, at a point its sweep order sets, so the
line and everything fitted on it is one draw. ([A steadier search](docs/line-search.md) isn't used here yet.) Over
eight sweep orders the misfit ran from 7.6 to 8.8 km/h (mean 8.4) and the field car's ClA from 1.7 to 2.4 m². On every
draw the sim is too fast at Turn 1 (+11 ± 2 km/h) and too slow at Turn 14 (−20 ± 2 km/h) and at Turns 5 and 12 (−4 and
−5 km/h, standard deviation at most 0.9). Turn 9 moves most with the line (+6 ± 4 km/h, and +11 on the first draw);
the other four stay within about 5 km/h. Until S1 measured distance along the smoothed path, the track's distance ran
1.5% long on these laps and 4.9% on the backtest's training laps; over the same eight draws the misfit was 9.2 ± 0.8
km/h, ClA 2.5–3.8 m², and Turns 3, 9 and 14 changed sign with the line. A 1e-5 change to the car doesn't move the line
(S2 in the roadmap). S8 and S15 go after the misfit.

[What the lap model leaves out](docs/missing-effects.md) lists every effect known to be missing, with its size in lap
time. The detail is in [the Barcelona analysis](docs/barcelona-analysis.md), [limits and identifiability](docs/limits.md),
[the whole-stint forecasts](docs/s6-whole-stint.md) and [the Barcelona braking notes](docs/s7-barcelona/README.md).

Barcelona’s revised path combines tyre age and braking with measured section distances and corner speeds, and since 17 December it recovers braking energy only through the rear axle, as the MGU-K does. On 493 held-out green laps, its mean absolute error was 0.94 s for unseen drivers and 0.82 s for final stints (0.90–0.96 s and 0.77–0.84 s over eight line-search draws, against 1.22–1.39 s and 0.68–0.73 s when it also recovered through the front axle, and 0.83–1.37 s and 0.69–0.99 s before S1 measured distance along the smoothed path). No term in it is fitted to the lap clock. It runs 0.26–0.44 s fast on the unseen drivers (1.04–1.30 s with front-axle recovery) and 0.31–0.48 s slow on final stints. The limit doesn't fix the heavy-braking sections: the path fit loosens T5 and T8 to win back the exit time, which returns those sections to 0.14 s fast ([step 8](docs/investigation-2026-12.md#step-8-the-rear-axle-recovery-limit-applied)). Before S1, how fast it ran depended on the draw: the field car, fitted on a training-lap track whose distance ran 4.9% long, took 3.3–5.3 m² of ClA, and the draws with more downforce came closer. With S1 every draw lands within 0.19 s of the others; the closer draws had rested on that error. [Why the error rose, and when the path became fast](docs/s6-s7-barcelona/lap-time-budget.md#re-measured-on-the-s1-track). [Hamilton lap 44 and the field comparison](docs/s6-s7-barcelona/lap-time-budget.md)

The race-conditions replay adds corner gaps, lap-start air temperature, pressure and humidity, and fuel burn within the lap. It also tracks front-disc heat. On the same 279 held-out driver laps and 214 held-out final-stint laps, lap-time error was 0.902 s and 0.752 s on the first draw (0.87–0.91 s and 0.71–0.78 s over eight draws, against 0.89–0.92 s and 0.76–0.86 s while only the replay recovered through the rear axle, and 0.82–1.07 s and 0.67–1.38 s before the S1 change). Now that both recover the same way their brake-work errors match: 0.164 and 0.148 MJ on the first draw, and 0.12–0.17 MJ over the eight draws, against 0.16–0.23 MJ before the S1 change. The replay assumes a 55% front braking share and a 500 m cooling half-distance. The front-disc trace shows a repeated lap in thermal equilibrium. The corrected race replay changes effective drag only on powered straights and holds the braking boundaries fixed, but it picks that drag by whole-lap error on the training laps, so the drag absorbs errors from the rest of the lap. It picks 0.80 m², the top of its grid and the car's own straight-mode drag, on every draw since S1 (one draw before S1 picked the bottom, 0.48 m²), and its errors then equal the race-conditions replay's. Picked on the three timed straights instead, on the first draw, it goes to the bottom of the grid. Neither end measures drag. The sim deploys the MGU-K only below about 237 km/h, so it spends no battery energy on the main straight: on 120 unseen-driver laps of that draw the replay crosses the line at 282 km/h against the drivers' 301 km/h and loses 0.54 s by Turn 1 braking. It spends the energy on corner exits instead, 0.59 MJ through Turns 13–14, where it runs 0.50 s fast and the drivers are at full throttle 41% of the time. Where to spend the battery is the energy-optimal lap's question (S9), and the drag fit waits for the CFD surrogate. All three replays and the one-condition-at-a-time results are available in the Barcelona debrief.

## Roadmap

The end goal is a forecast of every 2026 race weekend, built from public data and scored after the race. The
plan below takes the model from one circuit (Barcelona) to all 23. Each step has a test written before it runs.
A step that misses its test ships with a known-error note. Outside work to read first: [references](docs/references.md).
Live status: [project board](https://github.com/users/raahimnawaz/projects/3).

The model only ever uses data from before the weekend it predicts. The 2026 backtest follows the same rule: round 5
is predicted from rounds 1–4 and round 5's practice and qualifying, never from later rounds. Every step passes its
uncertainty forward, so the final forecast carries all of it.

The plan continues the S numbering, in build order since 21 December. S11, S17, S18 and S20 can run alongside.
S19a runs early, right after S10, to show which missing part costs the forecast most. Its ranking can reorder the
steps after it.

| | Step | What it builds | It counts when |
|---|---|---|---|
| S9 | Energy-optimal lap, finish at Barcelona | Fit each team's drag and engine from qualifying and race laps together, then add the CFD drag-curve shape as a prior, which waits for [a car that can supply it](#aero-cfd-map-parked) | Passes the S9 test on real laps, and the CFD prior narrows drag without moving it when its shape is wrong |
| S10 | Every circuit | One command per weekend: sessions, track and line, data checks, clean laps, benches. Per circuit: active-aero zones, track outline, elevation, widths, and banking where a public ground survey resolves it. Per weekend: Pirelli compounds (C-numbers) and minimum pressures, and the FIA's energy limits, engine-part use and penalties. Drops laps with car damage. One shared record of the car on each lap (grip, drag, battery, fuel, tyres and weather, each with a range) that every model reads, in place of the Barcelona-only setup and the separate drag and tyre-wear fits | Each circuit passes the track checks and the synthetic S9 test before its laps count. The lap sim, stint forecast and pit-exit forecast read the same record, and Barcelona's results are reproduced through it before any value changes |
| S19a | Rough race forecast, a first pass at S19 | A simple version of every part, end to end, for the circuits S10 has added: race pace per car, tyre wear per compound from practice, fuel, each circuit's pit loss, stop choice on an empty track, then traffic and safety cars at average rates. Each part can be switched off or swapped for its real value | It runs on every circuit added so far using only data from before each race, is scored against grid order and the real stops, and ranks its parts by how much error each one causes |
| S11 | Weather | Air and track temperature, air density, wind on each straight, rain and the drying line, cloud cover, heat, sand on track, calibrated on past weather (ERA5, from Google Earth Engine) | Each effect is checked on sessions where it varied |
| S12 | Season car | One car per team across all circuits: drag, downforce by speed and ride height, engine with wear over its life, upgrades, a setup term per circuit. Air density, published fuel and weight, compound hardness and track surface per circuit | Predicts a circuit left out of the fit, rotating through all 23, with drag within 0.05 m² |
| S13 | Tyre temperature and pressure | A simplified Farroni thermal model for each tyre, with its running pressure, tested on synthetic laps first to find which of its parameters public telemetry can recover. Feeds S14 and S16 | The parameters it keeps are recovered on synthetic laps within a stated error |
| S14 | Qualifying | Per driver: fuel, tyre preparation, battery charge, track evolution, tyre and brake temperature per corner, tyre pressure, kerb use, wind, wheel inertia, and each driver's line and braking | Predicts qualifying order and gaps from practice better than "same as FP3" on circuits left out |
| S15 | Detailed lap model | The MPCC car on qualifying laps at every circuit, with pitch, heave and suspension travel | Beats the quasi-steady model on sector speeds at circuits left out, or it stays a reference only |
| S16 | Race pace | Tyre wear driven by per-corner tyre work and temperature, graining and blistering, fuel burn, traffic and dirty air, the race battery policy, driver heat at hot races | Forecasts race stints from practice long runs, and its 80% bands hold about 80% of stints |
| S17 | Wet running | Intermediate and wet tyres, grip in the wet, and the switch between tyres | Wet stints and crossover laps from 2026 races |
| S18 | Brake load index and anomalies | Braking energy per zone and laps that don't fit their own model | Brembo's corner ranking, race control and retirements |
| S19 | Race weekend forecast | Strategy and battery use as driver choices, tyre allocation, pit loss, safety cars and red flags, reliability and penalties, starts, team orders, sprints. Thousands of simulated races, with a small statistical correction last | A backtest of all 23 weekends beats grid order and is calibrated against bookmaker odds |
| S20 | Race-morning weather | GFS forecasts from Google Earth Engine fed into S19 | Beats the session weather assumed without it on 2026 race mornings |
| S21 | Forward simulation | S19 published before each race, stored with its model version and inputs, run automatically after qualifying and on race morning | Published before the race, scored after |

**Telemetry like Forza's, on every race page.** The [Car systems](docs/car-systems.md#later) view grows into the layout racing
games use: the car from above, with each wheel's load, grip used, slip, tyre temperature, tyre pressure, brake temperature
and suspension travel, beside the pedals, steering, g, roll and pitch. Loads, grip used and front brake heat are built at
Barcelona and go to every page first. Slip and steering come from S8's two-track car, tyre temperature and pressure from S13,
and suspension travel from S15, last. The public feed measures none of these, so each is marked as a model, and
suspension travel is a range, because teams don't publish their springs.

Each step's panels go live on the page as it lands, with known-error notes. The table below records the work on S1–S21 so far.

Models and roadmap steps share one numbering, S1 to S21, in build order.

| | Step | What it does | It counts when |
|---|---|---|---|
| S2 | Reproducible racing line, **done** | A 1e-5 change in grip moved the Barcelona line 3.2 m and the lap 170 ms. The MGU-K added its full 350 kW in one step below the deploy threshold v*, so lap time jumped whenever a speed sample crossed it. Deployment now ends where the speed crosses v*, and v* is placed exactly, so lap time moves smoothly with the car (0.1–0.4 ms for a 1e-5 change). The field-car fit also depended on where it started, with two basins on the training laps. It now scans a fixed grid and refines the best car, so its answer depends only on the line and the targets. The search still stops short of the fastest line, at a point its sweep order sets. At 1e-4 a few of its accept decisions flip and the line moves: up to 3.0 m, with 95% of it within 0.4 m, for the field car fitted then (19,808 decisions), and up to 0.76 m, 95% within 0.15 m, for the page's field car once S1 measured distance along the smoothed path. So a seed draws the order, and line-dependent numbers are given over draws. Tried and dropped, measured before that S1 change: fading deployment over v* ± 1 m/s (took the grip bench out of calibration; ± 0.1 m/s left the line moving 0.5 m); searching on until no step helps (0.17 s faster at Barcelona for 6.7 times the time); the best of several draws (moved 1.8 m at 1e-4); a gradient polish (moved 0.3 m at 1e-5); refitting the car on each new line until it settles (seven rounds moved ClA between 2.5 and 3.6 m²). Built on 30 December, off by default: a [second search](docs/line-search.md) that moves the whole line at once. At 22 circuits its laps are 0.5–1.6 s quicker, and starting it elsewhere changes corner speeds by 0.1–0.7 km/h typically | The same car gives the same line, within 1 cm, after a 1e-5 change to the car, and the grip bench stays calibrated. Met: 0.0 m at Barcelona and on the test rectangle, before and after the S1 change, and the bench passes with the field car's error carried in |
| S6 | Tyres, **stopped with known errors** | Since 17 December pace alone and the experimental pooled fit let tyre age change slope once, at the break (4–12 laps) that best fits the laps before the stop. On Barcelona's 7 timed early stints the median miss fell from +1.76 to +0.45 s for pace alone and from +1.52 to +0.25 s pooled, and both forecasts' intervals held all 7 (6 before). At Spielberg the first stops from lap 17 came closer under both, but the pooled fit's later stops got worse and it chose the shortest break at every stop. Phases helped on 13 of 21 paired Barcelona stints and 22 of 29 at Spielberg ([backtest and traces](docs/s6-whole-stint.md#early-stops-and-the-corner-phase-comparison)) | Intervals cover real held-out stints, then it joins the page. Partly met: at Barcelona the intervals held 19 of 21 slowdowns for each forecast and 12 of 13 for S6's own; at Spielberg 25–28 of 29 for pace alone and the two pooled fits but 19 of 27 for S6's own, which misses most first stops from lap 17. Known error: the intervals are calibrated on straight-line wear, so at early stops they are sized for the wrong errors. Stopped there on 17 December, with the notes on the page |
| S8 | [g-g-v envelope, paired test](docs/barcelona-paired-draws.md#corner-speed-fit) | Two-track car with Pacejka tyres and load transfer in place of the point mass | It matches the point mass exactly with load transfer off, and lowers the corner misfit against the point mass on the same lines, over several line-search draws (point mass: 8.4 ± 0.5 km/h over eight draws) |
| S9 | [Energy-optimal lap](docs/barcelona-optimal-energy.md), **next** | Battery charge as a state in the lap solve (CasADi/IPOPT), built. Drag is then fitted jointly with one energy price per lap, assuming teams deploy near-optimally. The energy-optimal lap is 0.62 s faster than the speed-gated rule (0.65 s on a 12 m grid; re-run 29 December). The drag fit picks one of 8 values 0.15 m² apart. On bench cars that deploy optimally it misses by up to 0.225 m², with engine power and air load known or hidden. On bench cars with a speed-gated strategy it reads drag high, by 0.375–0.525 m² in 20 of 30 trials with them known (within 0.075 m² for every case before S1), and by up to 0.525 m² with them hidden ([recovery benchmark](docs/barcelona-optimal-energy.md#recovery-benchmark)) | Drag is recovered on bench cars with hidden strategies. Not met on the S1 track |
| S10 | [More circuits](docs/circuits.md) | Freeze the Barcelona scoring rules and run the comparison at Spielberg for its debrief. Then add circuits with different corner speeds, high-speed straights and heavy braking. Mexico City or Las Vegas retries the drag bound | The tyre and downforce split resolves. Met as written: with the [season car](docs/season-car.md), the race asks for practice's downforce within 10% at 14 of 18 circuits. Still open is whether that number is all downforce: tyre grip that differs by circuit fits practice slightly better, and on the same road Barcelona's race gives 2.1 m² and its qualifying 3.9 |
| S12 | Car vector | Mechanical grip per team, an aero map along the wing range and a wing level per circuit, predicted for circuits not yet run, with relative drag across comparable setups and deployment strategy free to vary by weekend. The first step is built: [one car for the whole field](docs/season-car.md), with one tyre grip and a downforce per circuit. So is the second: [a car for every driver](docs/car-profiles.md), in grip, downforce and drag against that one | It predicts a circuit left out of the fit and beats the straight-line baselines below. Not met: the first step passes at 6 of 18 circuits left out of its fit, and the second's lap times only tie with a driver's usual gap |
| S15 | [MPCC and hybrid, paired test](docs/barcelona-paired-draws.md#turn-2) | A dynamic bicycle with Pacejka tyres through each corner, priced by the whole-lap solve. The hybrid completed all eleven Barcelona sections on three training-derived lines | It reproduces the quasi-steady corner times on the same envelope, then lowers the misfit in the same paired comparison |
| S16 | Two-car test at Barcelona, planned | Two MPCC cars on one clock, after S15's one-car test. The faster one starts a second behind, and each plans around the other. Following closely costs downforce and drag, by published amounts that are not tuned to the pass mark | It matches [what following cost](docs/barcelona-analysis.md) in the real race, 0.19 ± 0.05 s a lap within 1 s, and [the gain down the main straight](docs/investigation-2026-12.md), 0.17 ± 0.04 s within 0.5 s at T14's exit, from the tow and Overtake together. The cars never overlap |
| S18 | Brake load index and anomalies | Braking energy per zone and a brake load index on S7's windows, and laps that don't fit their own model | Brembo's corner ranking, race control and retirements |
| S19 | Monte Carlo race | Safety cars, pit losses, starts, overtakes and strategy on top of the pace model, with a lap-by-lap replay of the strategy calls | Brier score on finishing positions, and real stops and undercuts |
| S21 | **Forward simulation** | Sample each team's car from its uncertainty and drive the next circuit before it runs | Published before the race, scored after |

**Barcelona T1–T2.** Keep QSS as the reference. On the same public line and measured approach speeds, QSS beat the hybrid on T2 time and all three speeds on each of 21 additional FP2 stints (128 matched laps). With the earlier ±0.10 m corridor, the hybrid gained 20 ms in mean time accuracy but lost speed accuracy on every stint. Traffic splitting preserved the pooled result. The next attribution test requires independent lateral position and brake pressure. [Stint and traffic results](docs/barcelona-t1-error.md#other-fp2-long-runs)

**Barcelona T9.** At the same measured approach speeds, replacing the public line’s curvature alone raised the QSS minimum from 138 to 196 km/h. The measured minimum averaged 199 km/h across 103 FP2 laps. [Curvature, speed and corner time](docs/barcelona-paired-draws.md#turn-9-on-fp2-long-runs)

On a continuous QSS lap, 50 m joins inside T9 connected the searched line to the public line used everywhere else. T9 and full-lap time both moved closer to telemetry on 84 of the same 103 laps. Shortening the joins to 40 m reversed the average gain. [Full-lap comparison](docs/barcelona-paired-draws.md#full-lap-with-the-searched-line-through-t9)

**Car systems (Barcelona).** Play the fastest or typical green lap for any of 22 drivers. Front-disc heat is
available on 21 of 44 laps. The other 23 contain gaps during braking shared across the field. Estimating energy
from speed changes and including brake transitions cut median lap-mean heat error from 7.64% to 2.03% on
44 simulated replays. Both replay checks pass. At public-feed sampling, braking grip, wheel work and heat
still miss their targets. [Results](docs/car-systems.md#results) · [Gaps and recovery tests](docs/car-systems.md#braking-and-heat-recovery)

**Longitudinal acceleration.** Choose **Simulated replay** in Car systems to compare the simulator’s
acceleration with the estimate from speed readings. On 493 held-out Barcelona laps, mean absolute error
at hidden speed readings rose from 5.32 to 5.42 km/h under braking (5.31–5.52 over eight line-search draws) and
from 2.55 to 4.44 km/h overall.
Telemetry stays selected by default. [Comparison and limits](docs/car-systems.md#replay-acceleration)

**Braking between readings.** Constraining the replay to match the observed speed loss and retaining
35.9% of its variation reduced braking speed error from 2.97 to 2.88 km/h versus linear interpolation on
493 held-out Barcelona laps. On synthetic cars, median hard-braking grip error fell 29% in Barcelona
and 29% at Spielberg. Median peak heat error fell 13% and 15%. Large errors still exceed the targets,
so the results appear in Validation only. [Method and limits](docs/car-systems.md#speed-constrained-replay)

### Drag and battery validation across circuits

On 1,625 held-out Barcelona full-throttle windows, allowing both drag and deployment to vary by car reduced
exit-speed error by 0.051 km/h on the 24 m grid (to 4.59 km/h) and 0.096 km/h on the 12 m grid (to 4.47 km/h).
Local speed history achieved 2.00 km/h mean absolute error by capturing repeatable patterns whose causes are
still unknown. On 133 matched driver-laps, predicting equal times across four straights gave 0.244 s mean
absolute error. The two physics fits gave 0.238 s and 0.221 s. Barcelona leaves the shares of observed error
attributable to drag, deployment and other model assumptions unresolved. A charge-neutral lap also misses a
push lap funded by energy saved on a preceding lap. Re-run on 29 December. [Held-out results and per-car breakdown](docs/barcelona-optimal-energy.md#held-out-predictions)

Freeze the fit and scoring before testing on another circuit. Compare exit-speed error against the shared
drag-and-deployment model and matched straight-time error against equal times. Keep local speed history as a
benchmark where prior laps at that circuit are available. High-speed straights give more leverage on drag,
heavy braking changes recovery opportunities, and multiple straights test how a car allocates energy. Start
with relative drag across comparable setups. In simulation a true 5% spread in drag between teams with the
same engine is found 75% of the time after 5 circuits and 92% after 10, if relative drag stays fixed and each
team's battery use varies from circuit to circuit. [Same-engine benchmark](docs/limits.md#drag-against-same-engine-cars-measured-not-resolved-at-barcelona)
Reading cars only where the battery's power is known has since told them apart: [team drag](docs/team-drag.md).

The quadratic drag law gives force as ½ × air density × airspeed² × drag area. The current lap model uses
ground speed as a proxy for airspeed and a fixed drag area within each aero mode. This assumes still air and
an instantaneous aero response within the mode. The equation itself allows drag area to vary with setup.
At 300 km/h in still air at 1.2 kg/m³, reducing drag area by 0.05 m² saves about 17 kW at the wheels. Extra
deployment could produce the same acceleration at that instant. [Drag equation](https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/drag-equation/)

### Aero CFD map (parked)

The plan was to run CFD on a generic 2026 car across wing levels, active-aero modes, ride heights and yaw, and let
the lap model read its drag and downforce from the results. It was parked on 21 December for two reasons:

- **It would hardly change the lap.** Let downforce vary by up to 40% with speed, and drag by half as much, then
  refit the car to the same corner speeds: the Barcelona lap moves by 0.03 s at most. Straight-mode drag matters far
  more. Each 0.1 m² is worth 0.3 s a lap, and the median 95% interval on a car's drag is 1.08 m² wide.
- **The car at hand can't supply it.** In the files of the study on the Car page, a strip half a metre wide down the
  middle of the floor sits up to 10 mm below the road, so no air passes under it. In our own run that car makes
  0.54 m² of downforce, against 2.4 m² for the fitted field car. It also has no straight-mode rear wing.

Drag from telemetry (S9) and more circuits (S10) come first. The map comes back if the season car (S12) needs
downforce to change with speed in a way corner speeds can't show, and then on a car whose floor clears the road. S9's
CFD prior waits for the same car. The test above measured lap time, not whether the shape of a drag curve helps
separate drag from engine power. [Test, limits and costs](docs/limits.md#the-cfd-map-tested-before-building-it-parked)

If the map comes back, check its mesh before using its numbers: wall y+ (dimensionless first-cell distance) on the
floor, diffuser and wings, and coarse, medium and fine meshes at the same settings. A difference between setups no
larger than the change between meshes is unresolved. Adopt the map only if it narrows drag intervals on the bench and
improves straight-line prediction on a circuit held out of the fit, with the generic car's mismatch to each team
carried as uncertainty.

### Plugging into apex-forecast

[apex-forecast](https://github.com/raahimnawaz/apex-forecast) infers driver skill and team strength from finishing
orders with a Bayesian rank-ordered logit. It has no physical model of the car at the next circuit, which is what
this simulator can supply. None of this is built yet.

| From the simulator | Into apex-forecast |
|---|---|
| Sampled lap-time gap per car at the next circuit | A circuit-specific pace term beside each team's random walk, with a fitted weight, so it can shrink to zero |
| Tyre wear per compound predicted for that circuit | Its pit-strategy layer. That layer was built and didn't improve the forecast (RPS 0.1028 against 0.1026), because it had to use a season-average tyre profile |
| Finishing-position probabilities from the race simulation | Scored beside its own forecast |

Both projects learn from the same races, so the sampled gaps aren't independent evidence. The link ships only if it
improves apex-forecast's walk-forward ranked probability score.

## The debrief site

The [site layout](docs/site-layout.md) has four site-wide pages (Races, Season, Car and Model) and one page per race.
Every race page lists the same 18 tabs under Weekend, Race, Telemetry, Simulation and Validation. Tabs that aren't
built yet are dimmed and say which roadmap step they wait for. Search the archive by event or circuit, or filter by
season and session type.
The race overview links to every driver and each recorded tyre stint. Fuel, track position and Car systems
traces load by driver.

`parc-ferme debrief` builds a telemetry workstation for a session in the manner of the tools teams use (ATLAS,
MoTeC): channels against distance, with the detail a click away. It goes into `_site/` from one JSON document
(`debrief.json`) that records every number, check and channel and the code version. It stays out of the published site:
no page loads it, and it is half of each race's size.

| Workspace | |
|---|---|
| Overview and Driver timeline | Race classification, lap deficits and tyre stints. Select a driver for the timeline or a stint for the map of its opening lap. |
| Braking study | Compare linear interpolation and two speed-constrained replay estimates against hidden speeds at Barcelona and synthetic grip and heat on both tracks. |
| Lap analysis | Any two cars' fastest or typical laps against distance: speed, time gap, throttle, brake, gear and engine speed, under a strip of sectors, corners and straight-mode zones. A track map coloured by who was faster in each of 25 mini-sectors, the lap summary in timing-screen colours, and a reference cursor that measures any stretch. The sim overlay shows speed, controls and energy. Barcelona uses the revised replay for car A’s lap, with measured lap-start weather, observed corner gaps, declining fuel mass, rear regeneration and front brake-disc heat. |
| Profiles (Barcelona) | Measured corner and straight time differences for 11 teams and 22 drivers. Open a team for all eleven sections, matched and unrestricted teammate comparisons, relative grip and downforce estimates. |
| Tyres & brakes (Barcelona) | Held-out lap accuracy, Hamilton lap 44 by section, and field patterns. Select a driver and stint to compare corner phases with a traffic filter. Inspect each lap’s wheel and friction work under declining or fixed fuel. |
| Car systems (Barcelona) | Play or scrub one real lap across the car, acceleration plot, track and four panels. The car is in 3D, its tyres coloured by load and its front wheels by brake heat, with a flat drawing one click away. Both S5 audits must pass. Bands show estimated wheel loads, whole-car grip and front-disc energy, with missed checks beside each panel. Dashed battery traces show the replay strategy. |
| Race pace | Time lost per lap to the fastest car, sector by sector, and the cost of running in traffic. |
| Car model | The sim car's parameters, where each comes from (rules, measured, fitted or nominal) and the lap-time effect of +1% on each; cornering grip by team. |
| Optimal lap (Barcelona) | The energy-optimal lap against the speed-gated rule, with fuel and tyre-age variants, and the grip envelope's corner speeds. |
| Car (site-wide page) | The car from Massimiliano Toffoli's 2026 OpenFOAM study in 3D. Flow adds the air moving round the whole car, 40 times slower than real, blue where it is slow and red where it is fast. That air comes from a smaller run of the same case made for this page: body drag is 4% above the study's, body lift 7% below, and airbox pressure less than half. Pause the air, drag to turn the car, scroll to zoom or pick one of six views. For display only: the lap model doesn't use it. |
| Fuel & acceleration | Select a driver's full race, tyre stint or custom lap range to see cumulative fuel and lap-average burn rate. Open a lap for one-second rates, the mass-only time gain and signed acceleration. Dark dashed G curves join short gaps, constrained by the measured speed change. |
| Model health | Data checks, interval coverage for grip and race pace, and whether the session resolves each quantity, drag included. The Energy and drag card compares independent and linked laps, with bench coverage and exit-speed error on held-out blocks. |

The page is static HTML, CSS and JavaScript. Traces are drawn with [uPlot](https://github.com/leeoniya/uPlot)
(MIT), loaded from a pinned CDN build with an integrity hash. The 3D car's viewer,
[model-viewer](https://github.com/google/model-viewer) (Apache-2.0), loads the same way on the Car page and the first
time the Car systems tab opens.
`parc-ferme publish` pushes the site to the `gh-pages`
branch, which GitHub Pages serves. It refuses if the code or any page isn't built from a commit. Rebuilding after
each session isn't automated yet. The code has the wing zones of every 2026 circuit, so pages also build for other
races whose data pass the gating checks. Barcelona, Austria and 16 more are published. On those 16, every driver laps in
their own car, and the simulated laps run from 1.5 s slower to 4.2 s quicker than the drivers' fastest race laps, by
circuit ([a page for each race](docs/circuits.md#a-page-for-each-race)). The other 5 races fail a data check.

## Quick start

```bash
uv venv --python 3.12 && uv pip install -e ".[dev]"
.venv/bin/parc-ferme ingest 11307     # 2026 Barcelona GP race, from OpenF1
.venv/bin/parc-ferme check 11307      # data checks + warm-up analyses, written to reports/11307/
.venv/bin/parc-ferme sim 11307        # nominal 2026 car on the minimum-time line vs Hamilton's best lap
.venv/bin/parc-ferme grip 11307       # S3: grip per team, the fitted field car, driven distance per section
.venv/bin/parc-ferme shifts           # each team's gears and what its upshifts give or cost (--save stores them)
.venv/bin/parc-ferme pedal            # how drivers bring the power back after a corner, by circuit
.venv/bin/parc-ferme energy 11307     # S4 diagnostic: conditional wheel power over straight-line windows
.venv/bin/parc-ferme energy 11307 --fit  # linked battery histories, paired intervals and block-held-out speeds
.venv/bin/parc-ferme bench --energy-only # calibrate and audit the S4 fits on the same blind cars
.venv/bin/parc-ferme bench --state-only  # S5 fuel-map and acceleration coverage on blind laps
.venv/bin/parc-ferme tyres 11307 --driver HAM --stint 4  # S6: forecast one stint at the stop and score it
.venv/bin/parc-ferme tyre-phases 11307 --driver HAM --stint 4  # measured phases and early/late stint comparison
.venv/bin/parc-ferme tyre-backtest 11315  # S6 against race pace at every stop (Spielberg, ingested first)
.venv/bin/parc-ferme tyre-phase-backtest 11307 --workers 4  # early stops and the paired corner-phase comparison
.venv/bin/parc-ferme brakes 11307 --driver HAM --lap 44  # S7 braking work by measured corner window
.venv/bin/parc-ferme brakes 11307 --driver HAM --stint 4  # S7 windows across a confirmed set
.venv/bin/parc-ferme bench            # S5, S4, grip and race-pace interval studies
.venv/bin/parc-ferme debrief 11307    # the session's workstation, built into _site/ (refused if a gating check fails)
.venv/bin/parc-ferme debrief 11315    # Austria, including race overview and timeline
.venv/bin/parc-ferme debrief 11253 --own-cars  # Suzuka, with every driver's own car (needs the saved fits)
.venv/bin/parc-ferme site             # rebuild _site/ from every debrief already built
.venv/bin/parc-ferme publish          # rebuild _site/ and push it to gh-pages (GitHub Pages)
.venv/bin/python -m pytest
```

`check` exits non-zero if any gating check fails, and `debrief` won't build a page for a session that fails one.
Preview the site with `python -m http.server -d _site`.

## Data

| Source | Used for |
|---|---|
| [OpenF1](https://openf1.org) | Laps, sectors, speed traps, stints, pit stops, race control, weather, intervals, results, and car data and positions at about 4 Hz. No login. |
| Circuit info (the F1 timing feed's companion service) | Corner numbers and positions, marshal sectors, pit loss, track outline. |
| [TUMFTM racetrack-database](https://github.com/TUMFTM/racetrack-database) | Track centreline and width. LGPL-3.0; downloaded at ingest, not redistributed. |
| [Jolpica](https://github.com/jolpica/jolpica-f1) | Official classification, grid after penalties, retirement reasons. |
| [Toffoli (2026), Zenodo](https://doi.org/10.5281/zenodo.23604411) | The 3D car and the Car page's fallback picture, from the study's sample case. CC BY 4.0. `scripts/cfd_run.py` runs the air round it in OpenFOAM v2606, and `scripts/cfd_car.py` builds the model from the mirrored half-car surfaces and that air. The results are committed. |

Everything is cached under `data/` (not committed) so a session loads offline after one ingest.

## Data checks

| Check | What it guards against |
|---|---|
| `drivers` | Missing cars or results without a driver entry. |
| `lap_count` | The winner's timed laps disagree with the classified race distance. |
| `sectors_sum_to_lap` | Sector times that don't add up to the lap time. |
| `stints_contiguous` | Tyre stints with gaps or overlaps, which would corrupt tyre age. |
| `pit_stops_match_stints` | Pit entries that don't line up with tyre changes. A race's log is rebuilt from its flagged out-laps where the two disagree, and the check says so. |
| `car_data_rate` | Telemetry that is too sparse or has long dropouts. |
| `lap_distance` | Speed integrated over each fastest lap must match the driven line within 2%, and that line the official lap, from 3% shorter to 1% longer. |
| `speed_scale` | The speed channel must agree with speed from the position feed on straights within 1%. |
| `centreline_matches_layout` | The centreline file must be the layout actually raced. |
| `results_match_official` | OpenF1's classification must match the official one. |
| `green_laps`, `degradation_fits` | Enough clean racing laps, and tyre wear fits that are finite and tight. |

## Layout

Under `src/parc_ferme/`, `core/` defines the track and car, `sim/` computes the racing line and simulated lap,
and `models/` estimates race quantities from telemetry. The `bench/` package checks the models against synthetic
data. The `debrief/` and `site/` packages build the session report. Run `.venv/bin/parc-ferme --help` for the
current command list.

Track geometry and the lap sim are ported from [engine-map-pinn](https://github.com/raahimnawaz/engine-map-pinn)
and extended for 2026.

## License

MIT
