# Car systems

Implemented for the Barcelona race, session 11307, on `car-systems`. Design and tolerances dated 17 December 2026.

Open **Car systems** in the race debrief. The starting view shows Hamilton’s typical green lap, lap 57,
at the first supported braking zone. Play uses the lap clock. Drag the slider, point at a distance trace,
click the map or select a braking row to move the cursor. Driver and lap switches preserve distance.
The shareable route is `#ws=systems&driver=HAM&lap=typical`. Set **Longitudinal g** to **Simulated replay**
or [open the comparison](https://raahimnawaz.github.io/parc-ferme/2026/07-barcelona-grand-prix-race/#ws=systems&driver=HAM&lap=typical&ax=sim).

## What it is and why

A new workspace on the Barcelona race debrief, **Car systems**, that shows one car the way a team's car-systems
screens do: its loads, brakes, tyres and power unit together, for one lap, under a picture of the car that plays
through the lap. It answers "what was this car doing here, and how close to its limits was it?" in one place,
where today the pieces sit across Lap analysis, Tyres & brakes and Fuel & acceleration. It is also the project's
vehicle-dynamics showcase.

The public feed measures none of what such screens show: there are no suspension, ride-height, wheel-load,
brake-pressure, temperature or battery channels. So every quantity here is measured (speed, throttle, brake on/off,
gear, RPM, position), derived from measured channels with the project's fitted models, or a model estimate, and the
page says which. The units are ones the feed can bound: kN, MJ, g and a share of the fitted grip, not °C or mm.

## Goals

- One workspace that shows, for a chosen driver and lap, the car view and four panels: Loads, Brakes, Tyres and
  Power unit.
- Every model number shown as a band, with its assumptions named and an amber known-error note where it is known to
  be wrong.
- Checks before the page: the steps that turn measured channels into loads, grip used and disc heat recover the
  sim's own laps.

## Non-goals

- Tyre temperature. It waits on S8 and a bench, then joins the car view.
- Ride height, heave, pitch or roll in mm. Spring and damper rates aren't public.
- Rear-disc heat. The rear discs share the braking with the MGU-K's recovery, which the feed can't see.
- Any lap in the car view. The first version offers the fastest and the typical lap, as Lap analysis does.
- Other sessions. The workspace is built for the Barcelona race (11307), like Tyres & brakes, under the
  Barcelona-only focus.

## Anti-goals

It has failed, however well it works, if:

- a model number reads as a measurement: a temperature, a ride height, or a band drawn as a single line;
- grip used above 100% is clipped or hidden (those readings are the page's best evidence of where the model is
  wrong);
- it changes a number or a note on another workspace;
- it makes the race page heavier. The page is already 8.6 MB of HTML beside a 10.9 MB `debrief.json`.

## Constraints

- The page rules in [limits.md](limits.md): fit only what the data constrains, bench before page, effective not
  physical. A panel shown before it meets its test carries a known-error note saying where it is wrong
  (`known_error` in `site/barcelona.py`).
- Data: OpenF1 car data at about 3.7 Hz (speed in whole km/h, brake 0 or 100), position x/y/z, laps and weather.
- Stack, as the rest of the site: Python builds `debrief.json`; the page is static HTML, CSS and JS in the site's
  look (jet black, Saira Light, Martian Mono), charts in uPlot, the car and the map in SVG.
- The workspace appears only when the S5 audits pass, since its accelerations come from S5. Fuel & acceleration uses
  the same gate.

## Approaches considered

**What the numbers are.**

1. *Units the feed can bound* (chosen by the owner, 17 December). Wheel load in kN, brake heat in MJ, acceleration
   in g, grip used as a share of the team's fitted grip, each as a band with its assumptions listed. It keeps to
   the page rules, and it reads less like a team screen.
2. *Team-screen units.* Disc and tyre temperatures in °C and ride heights in mm, as wide model ranges. It looks like
   ATLAS, but every number rests on guessed disc masses, heat capacities and spring rates that nothing can check,
   which breaks rules 4 and 5.

**How it looks.** Charts alone, or a car view above the charts. The owner asked for visuals and approved the car
view mockup (17 December).

**How the data reaches the page.**

1. *Inline in the page.* Rejected: the page is already 8.6 MB.
2. *Loads computed in the browser.* Rejected: a published page must trace to `debrief.json` alone (`build.py`).
3. *One file per driver, loaded when the driver is picked* (chosen), as the driver timeline's `laps/{code}.json`
   files already are.

**Which grip envelope.**

1. *The point-mass envelope the team grip was fitted and benched in* (chosen): μ times (weight plus downforce), a
   circle, as the lap sim uses it.
2. *The S2 two-track envelope* (`sim/ggv.py`), with tyre load sensitivity. Not now: every team would need its own
   refit, and the comparison bench checks it only at corner minima.

**What the tyre colours show.**

1. *Grip used per axle* (in the first mockup). Rejected after the builder check: the feed can't see how grip use
   splits between the axles, so the colours would show the assumed balances (rule 1).
2. *Grip used for the whole car,* all four tyres one colour.
3. *Wheel load* (chosen by the owner, 17 December). Each tyre differs as the car brakes and turns, driven by the
   measured accelerations. Grip used is shown for the whole car, on the g-g plot and as a read-out.

## What you see

### Choosing a lap

A driver, and the fastest lap or the typical lap. Here the typical lap is the green lap nearest the driver's median
lap time, as the race replays pick it, so the channels, the S7 braking windows and the battery replay all come from
one real lap. Lap analysis's typical lap is a point-by-point median trace; the workspace says which it shows.

### The car view

A top-down car that plays through the lap or follows a scrubber. At the cursor:

- each tyre coloured by its own wheel load, with the load's band beside it in kN: under braking the fronts load
  up, in a corner the outside pair;
- each front disc coloured by stored heat, the rear discs grey (not modelled);
- read-outs: speed, gear and RPM (measured), grip used for the whole car (derived), fuel (estimate), battery charge
  (model, dashed);
- a g-g plot with the lap's trace, the current point and the team's fitted envelope at the current speed; how close
  the point is to the envelope is the grip used;
- the track map with the car's position, coloured by a channel of your choice: speed, gear, braking, grip used or
  disc heat.

Every read-out is tagged measured, derived or model. Moving the scrubber moves the same marker on every chart below.
A colour shows one value, the middle of its band; hovering shows the band.

The layout, as the owner approved it in a mockup (its numbers were placeholders):

```
+---------------------------------------------+------------------------+
| [load]  FL ======= FR  [load]    Speed      | g-g plot: lap trace,   |
|         (disc)   (disc)          Gear, RPM  | current point, team    |
|            car, top-down         Grip used  | envelope at this speed |
| [load]  RL ======= RR  [load]    Fuel       +------------------------+
|         rear discs grey          Battery .. | track map: car         |
|                                             | position, coloured     |
|                                             | by a channel           |
+---------------------------------------------+------------------------+
| > play  -------------|---------------------------   Turn 10 braking  |
+----------------------------------------------------------------------+
  key: tyre colour = wheel load, disc colour = stored heat; measured / derived / model tags; dashed = model
```

### Loads

The lap's g-g plot, and the four wheel loads against distance as bands.

### Brakes

- Every braking zone on the lap, with S7's work at the wheels and its conditional friction work as bands. Tyres &
  brakes shows Turns 7 and 10 across stints; this shows every zone on one lap.
- Front-disc stored heat along the lap, from the measured braking.
- Peak front-disc heat lap by lap through the stint, from measured braking, beside the simulated trend from
  Tyres & brakes. They share the two cooling and front-share constants. The comparison still includes errors
  from sampling, brake timing and acceleration estimation. The gap alone cannot identify driver behaviour.

### Tyres

Grip used per corner for the whole car, lap by lap through the stint. The reference is the team's grip fitted for the
whole race. A fall can reflect wear, traffic or a change of line. At the apex it sits near 100% by construction (the grip
was fitted to the median corner minima), so the information is in how it changes lap to lap and through each
corner, and a corner's offset from 100% is the fit's residual there.

### Power unit

Gear and RPM (measured); fuel mass through the race with the lap marked (estimate); and the battery's charge,
deployment and recovery from the race replay of the same lap (model: the sim's strategy, not the team's).

## How each number is made

- **Longitudinal acceleration.** The S5 estimator's acceleration (`models.state.smooth`), the one Fuel &
  acceleration shows, benched at feed-like sampling.
- **Lateral acceleration.** v²κ, where κ is the curvature of the debrief's line (the one every other panel uses) at
  the same lap fraction.
- **Tyre forces.** Mass times acceleration, plus drag, rolling resistance and grade, with S7's road loads:
  corner-mode drag area 0.9–1.3 m², speed ±0.5 km/h, and elevation from the track.
- **Mass.** The rules' 768 kg plus fuel from the race estimate the brake panels already use (`sim.barcelona.fuel`,
  0.976 kg a lap). Its error is small next to the other ranges (10 kg is 0.1 kN over four wheels), so it enters as
  one value, named in the note.
- **Downforce.** ½ρ·ClA·v², with ρ from the weather and ClA the team's fitted corner-mode value: the field car's
  fit times the team's relative downforce. In a straight-mode zone the nominal straight-mode ClA is used; where the
  wing state is unknown, the band covers both.
- **Wheel loads.** Weight and downforce split between the axles by the weight and aero balances, plus pitch transfer
  (longitudinal tyre force × CoG height / wheelbase) and roll transfer (lateral force × CoG height / track width,
  split between the axles by the roll balance). The centres are the S2 two-track car's values: CoG height 0.28 m,
  track width 1.60 m, wheelbase 3.4 m (the rules' maximum), front weight 46%, front aero 45%, front roll 48%. The
  CoG height and the three balances enter as ranges.
- **Grip used.** The whole car's tyre force, as a share of the team's point-mass envelope: μ times weight plus
  downforce. The page doesn't split it between the axles. The feed can't see that split (rule 1), and the assumed
  balances alone would set it: with the 0.55 front brake share, limit braking would read the rear at about 116% and
  the front at about 90%, from that one constant.
- **Front-disc heat.** The model subtracts drag, rolling and grade work from the kinetic energy lost over each
  braking interval. The replay model (`RaceLoads` and `disc_heat` in `sim/lapsim.py`) assumes 55% of total wheel
  braking power heats the front discs. Recovery acts through the rear axle. Stored heat halves every 500 m
  of travel. Heat carries from lap to lap within a stint, as
  `front_heat_summary` in `debrief/barcelona.py` carries the simulated heat. This energy index in MJ has no
  temperature calibration. Its absolute level scales with the front share (0.60 would read 9% higher).
- **Bands.** Wheel loads and grip use S7's speed rounding and drag range, the wing state where it is unknown,
  and the S5 acceleration's error. The heat band varies drag for the same measured speed change. Wheel
  loads add the CoG height, the three balances and the downforce: ClA over the interval the page quotes for the fit
  (2.404 m² with a log standard error of 0.366, giving 1.667–3.468 m² on this draw), times the team's relative
  downforce over its interval (3–10% by team). That makes the load bands wide, about ±0.6 kN a wheel from downforce
  alone at 250 km/h. The lowest line draw of about 1.6 m² falls below the field interval. The tests sample
  interior chassis and aerodynamic parameters as well as checking load conservation.
- **The grip envelope's own uncertainty** (the fit's μ and ClA, and the team's grip) moves every grip-used reading at
  a given speed together. It cancels when one corner is compared lap to lap, which is what the Tyres panel shows
  (rule 3), so it is shown once, as a band on the g-g plot's envelope and in the Tyres panel's note, not inside each
  point's band. Between corners taken at different speeds it doesn't cancel, and the note says so.

## Checks before the page

1. **Identities** (unit tests). The four loads sum to weight plus downforce. Braking loads the front axle. A
   right-hand corner loads the left wheels. With no acceleration, the loads are the static and aero split. A
   point on the team's envelope reads 100% grip used.
2. **Recovery from sampled simulation.** Each team's sim lap on the debrief line, sampled like the feed
   (about 3.7 Hz, speed rounded to whole km/h), goes through the same steps. Whole-car grip used must match the
   sim's own use of its envelope: 100% at its cornering limit, its brake-utilisation share under braking. Wheel
   braking power and front-disc heat must match the sim's own. Each check has a tolerance the plan states before the
   run. Only cornering grip met its target.
3. **Disc heat against replay.** Both checks now pass on the replay’s own speed and brake switch. The maximum
   lap-mean error fell from 8.18% to 3.03% and the maximum zone-peak error fell from 14.99% to 4.87%.

A failed check doesn't hold a panel back. The panel carries a known-error note saying what failed and by how much,
and the result is written at the panel's text.

## Results

The Barcelona build covers 1,035 green laps and 22 drivers. The two selected laps per driver contain 304 supported
closed-throttle brake windows. These come from S7 on the original telemetry. The energy check below tests a separate
estimate from speed changes and the brake switch on the 10 m grid.

The synthetic check simulated one lap per team, rounded speed to whole km/h, sampled at about 3.7 Hz and dropped
3.5% of samples, using seed 11307. The replay check used the 44 replay traces already on the grid. Grip errors
are absolute differences in percentage points. Energy errors are absolute relative errors in percent. Targets
were fixed before the run. Counts exclude unsupported points, zones or laps, recorded in the missing column.

| Source | Quantity | Scored | Missing | Observed | Target | Result |
|---|---|---:|---:|---|---|---|
| Sampled sim | Cornering grip at ≥99% use and ≤0.2 g absolute longitudinal acceleration | 102 | 0 | median 0.43 pp, p95 1.67 pp | ≤3 and ≤6 pp | Pass |
| Sampled sim | Braking grip at ≤−2 g | 489 | 5 | median 5.09 pp, p95 42.18 pp | ≤5 and ≤10 pp | Miss |
| Sampled sim | Wheel energy per brake application | 157 | 1 | median 15.59%, max 100% | ≤5% and ≤10% | Miss |
| Sampled sim | Peak front heat per application | 144 | 14 | median 7.03%, max 13.78% | max ≤10% | Miss |
| Sampled sim | Heat deposited per lap | 10 | 1 | median 6.21%, max 7.98% | max ≤5% | Miss |
| Replay | Peak front heat per application | 698 | 0 | median 1.87%, max 4.87% | max ≤10% | Pass |
| Replay | Mean front heat per lap | 44 | 0 | median 2.36%, max 3.03% | max ≤5% | Pass |

The grip bands contained 84.3% of supported cornering points and 60.3% of supported hard-braking points.
These are sensitivity ranges. They do not guarantee a particular coverage level. Both checks use simulated
truth. Neither measures actual wheel loads, tyre temperatures or battery state.

Heat requires a supported acceleration estimate at every braking point. The page leaves heat blank on 23 of 44
selectable laps, including Hamilton’s fastest lap 44. Across all green laps, 511 have usable heat and 238 carry
from the previous lap. Gaps and stint changes restart the periodic estimate. A missing value never becomes zero.

At Turn 1 on Hamilton’s fastest lap the minimum in the corner window was at 820 m. Curvature was −0.01545 m⁻¹.
The summed load midpoints were 8.51 kN on the left versus 1.85 kN on the right, confirming the
right-turn sign convention.

The selected driver file is fetched on demand. The largest is 97,827 bytes and the embedded systems index is
1,455 bytes. To reproduce the build, keep the Barcelona side reports and the Spielberg S6 comparison summary
in `reports/11307/` and `reports/11315/` respectively. Run `parc-ferme debrief 11307` and serve `_site/` over HTTP.

## Braking and heat recovery

### Why only 21 traces are complete

The raw speed samples have 28 distinct interruptions lasting 0.84–1.44 s that overlap braking on the selected
laps. All 22 cars lack readings over each of those intervals in the archive. The same interruption can affect
several cars. This produces 31 gaps on 23 laps, with 109 unsupported points out of 3,639 braking grid points.
Hamilton’s fastest lap 44 loses four points at 750–780 m and three at 1,670–1,690 m.

S5 needs speed on both sides of a sample and rejects intervals above 0.8 s. The hole between valid acceleration
estimates therefore lasts longer than the raw interruption. Even one missing braking step leaves the heat
deposited there unknown. This affects later heat, and the periodic start condition depends on the full lap.
The page withholds the trace and resets carry. Its other supported channels remain visible.

S5’s two-second interpolation window could cover every affected braking point on 20 more laps. That would make
41 traces displayable, including 20 with inferred sections. Antonelli lap 46, Lawson lap 45 and Lindblad lap 45
each have a 2.041 s gap between supported estimates during the same interruption.

### What improved

The original calculation used smoothed acceleration at the start of a step and counted braking only when the
interpolated switch reached 50%. Smoothing spreads a sharp deceleration beyond the switch window. The new
calculation uses ½m(v₀² − v₁²) over the interval, subtracts road losses, and includes adjacent supported intervals
where the interpolated switch is positive at either endpoint. Only net negative wheel work generates heat.
This can still misattribute deceleration near a lift or miss a short brake application. The S7 work table,
the grip calculation and the rule for suppressing a trace with unsupported braking remain unchanged.

Median absolute relative errors below use the same reference laps for all four methods. The 44 replays have a
denser speed trace than the feed. A second check drew ten fresh sets of sample times and dropouts per team
(seeds 11309–11318). These are 110 observations of 11 simulated laps, with 97 complete heat traces and 1,392
supported zone peaks. The new draws test sensitivity to sampling on the same circuit.

| Method | Replay mean heat | Replay zone peak | Fresh sampled heat deposited | Fresh sampled zone peak |
|---|---:|---:|---:|---:|
| Original | 6.85% | 5.37% | 14.42% | 14.62% |
| Include switch transitions | 5.29% | 3.96% | 8.92% | 9.65% |
| Interval energy alone | 5.85% | 5.64% | 15.22% | 16.18% |
| Both, now used | 2.36% | 1.87% | 6.64% | 7.48% |

On the original sampled benchmark, median zone work error fell from 21.21% to 15.59%, peak heat from 15.26%
to 7.03%, and deposited heat from 13.30% to 6.21%. On the fresh draws the maximum errors for heat deposited
and peak heat were 10.07% and 21.24%. Small reference work can make zone percentages extremely unstable.

For grip under hard braking, replacing only estimated longitudinal acceleration with simulation truth cut
the 95th-percentile error from 41.58 to 2.99 percentage points across 4,920 matched points. This diagnoses
acceleration timing and magnitude as a major source of error. The public feed cannot supply that exact signal.

### Replay acceleration

Can replay acceleration replace the estimate on a real lap? The synthetic test above gives the estimator
the exact acceleration of the same virtual car. On a real lap the driver may brake at a different point
or with different force. A correct simulator calculation can still be wrong for that driver.

For each of 44 selectable laps we take the speed change over each native solver step divided by its
elapsed time, including the step across the timing line. We align the result by fraction of distance
driven before rounding for display. The page substitutes that value in longitudinal load transfer,
whole-car grip and the acceleration plot. It keeps the measured speed, estimated lateral acceleration,
fuel, grip fit and other inputs fixed. The two acceleration traces appear together under Loads.
Replay bands omit both the telemetry acceleration allowance and any replay error, so their width
cannot establish accuracy. The switch preserves the original braking support checks, 21 heat traces,
brake work, stint history and battery strategy.

We froze the Barcelona setup and used the existing driver and final-stint holdouts. On each lap we
removed every seventh interior speed reading, varying the offset by lap, before fitting acceleration
or integrating the distance clock. We kept only bracketed gaps of at most 0.8 s supported by both
methods. Starting from the previous retained speed, we integrated acceleration up to the missing reading
at eight evenly spaced midpoints. The previous brake switch defines the braking subset.

| Held-out sample | Readings | Telemetry MAE | Replay MAE | Linear interpolation MAE |
|---|---:|---:|---:|---:|
| Unseen drivers, braking | 2,373 | 5.40 | 5.37 | 2.94 |
| Final stints, braking | 1,740 | 5.21 | 4.95 | 3.00 |
| Braking, combined | 4,113 | 5.32 | 5.19 | 2.97 |
| All readings, combined | 20,425 | 2.55 | 4.31 | 1.67 |

All errors are in km/h. The 95th percentile of absolute braking error fell from 17.82 to 13.87 km/h.
Linear interpolation between the adjacent retained speeds reached 8.75 km/h. This simple baseline
estimates missing speed well but cannot tell us how brake force varied inside the interval. The test
uses later samples, measured lap duration and observed race conditions. It checks speed reconstruction,
leaving real grip, wheel loads and brake force unverified. Of the 44 selectable laps, 12 fall in the
driver holdout, 18 in the final-stint holdout and 14 in training. The 14 training laps are excluded
from the speed comparison.

Run `python -m parc_ferme.bench.replay_acceleration` after the Barcelona debrief to regenerate
`reports/11307/replay_acceleration.json`. Next, constrain the area under a simulated braking profile
to match the measured speed change between consecutive readings. Compare it with linear interpolation
and test grip separately on synthetic laps.

### Speed-constrained replay

[Barcelona validation](https://raahimnawaz.github.io/parc-ferme/2026/07-barcelona-grand-prix-race/#ws=braking) ·
[Spielberg validation](https://raahimnawaz.github.io/parc-ferme/2026/08-austrian-grand-prix-race/#ws=braking)

For each supported pair of readings we know the average acceleration from the speed change and elapsed time.
We sample the replay acceleration at 16 equally spaced time midpoints on the retained distance clock.
Subtracting its interval mean leaves a shape with zero integral. Add a fraction of that shape to the observed
average and integrate back to speed. Both endpoints agree with the observations for every weight.
A weight of zero gives linear speed interpolation. A weight of one keeps the full shape.

We fitted a single weight on 4,701 masked braking readings from 542 training laps by minimizing absolute
speed error. We froze it at 0.392896 before scoring the two held-out splits, with the same masking and
support rules as the previous study. Neither the clock nor the fit sees the hidden speeds.

| Barcelona speed error in km/h | Linear | Full shape | Fitted blend |
|---|---:|---:|---:|
| Braking MAE on 279 unseen-driver laps | 2.939 | 3.082 | 2.851 |
| Braking MAE on 214 final-stint laps | 3.004 | 3.007 | 2.886 |
| Braking MAE on all 4,113 hidden brake-on readings | 2.967 | 3.050 | 2.866 |
| Braking 95th percentile of absolute error | 8.754 | 9.441 | 8.853 |
| MAE on all 20,425 hidden readings | 1.673 | 1.981 | 1.650 |

The blend improved mean braking error on 318 of 493 laps. The full shape helped only 222. The blend
slightly worsened the 95th percentile. These are offline reconstruction tests that use both neighbouring
measurements and observed conditions. There are no measurements of real tyre grip or disc heat here.

#### Synthetic grip and heat

Each circuit has 11 synthetic team cars at 20 kg fuel. A separate field car at 40 kg fuel supplies the replay
shape. Ten draws per team use irregular sampling, speed rounding and 3.5% random dropout, seeds 12001–12010.
The cars share a solver and a racing line. This makes the synthetic alignment more favourable than on track.
The Barcelona weight stays fixed for Spielberg. Both arms use the same 10 m clock, switch edges, support,
mass, drag bounds and cooling law. The speed curve changes heat by redistributing energy relative to brake
transitions and cooling. The original telemetry method already uses linearly interpolated speeds for heat.

| Circuit and median absolute error | Linear | Full shape | Fitted blend | Reduction vs linear |
|---|---:|---:|---:|---:|
| Barcelona braking grip | 3.70 pp | 1.43 pp | 2.51 pp | 32.0% |
| Barcelona peak heat per zone | 7.76% | 3.87% | 6.66% | 14.2% |
| Barcelona heat deposited per lap | 6.42% | 2.31% | 5.39% | 16.0% |
| Barcelona mean stored heat | 8.17% | 4.12% | 7.17% | 12.2% |
| Spielberg braking grip | 4.50 pp | 1.95 pp | 3.02 pp | 32.8% |
| Spielberg peak heat per zone | 7.15% | 3.17% | 6.07% | 15.2% |
| Spielberg heat deposited per lap | 7.31% | 3.26% | 6.29% | 14.0% |
| Spielberg mean stored heat | 7.86% | 3.83% | 6.82% | 13.2% |

Grip uses the midpoint of the model band on supported points where true acceleration is at most −2 g.
We scored 4,924 points at Barcelona and 4,681 at Spielberg. With the current smoothed telemetry method,
median errors were 4.41 and 6.32 percentage points. We scored peaks in the original synthetic braking
zones even when the sampled switch missed the event. Barcelona had 103 complete heat traces and 1,649
scored zones. Spielberg had 102 and 1,221. Each circuit had 110 draws. Unavailable traces stay missing.

**Limits.** The blend’s 95th-percentile grip errors were 30.11 and 39.70 pp against a 10 pp limit.
The worst peak heat errors were 17.62% and 30.43% against 10%. The worst errors in deposited heat
were 8.10% and 9.57% against 5%. Sampling the prior 10 m earlier on the distance axis raised the
95th-percentile grip errors to 35.20 and 49.25 pp, worse than linear interpolation on both tracks.
The heat model shares the simulator’s front share and cooling assumptions.

#### Aligning the start of braking

The brake switch brackets the start between the last off reading and the first on reading. The new
test pairs that bracket with a nearby simulated start. Both must be each other's closest match within
40 m. Intervals over 0.8 s are ineligible. The replay moves through 33 possible start positions inside
the bracket. We keep the one whose mean acceleration best matches the observed speed loss. We still
preserve both measured speeds exactly. The clock, brake switch and speed loss use only retained readings.

The main comparison changes only the interval containing the switch. The original replay weight is
39.29%. Fitting a separate weight to 1,127 hidden transition readings on Barcelona training laps gives
62.74% for those intervals. We froze that value for both circuits. The weight-only control applies the
same 62.74% without moving the replay. Both controls keep 39.29% away from the switch.

| Synthetic absolute error | Previous blend | Alignment only | Weight only | Both |
|---|---:|---:|---:|---:|
| Barcelona median braking grip, pp | 2.515 | 2.530 | 2.512 | 2.476 |
| Barcelona 95th percentile grip, pp | 30.11 | 26.41 | 26.81 | 18.23 |
| Barcelona median peak heat error | 6.66% | 6.63% | 6.10% | 6.00% |
| Barcelona median deposited heat error | 5.39% | 5.39% | 4.59% | 4.69% |
| Spielberg median braking grip, pp | 3.022 | 3.005 | 2.946 | 2.920 |
| Spielberg 95th percentile grip, pp | 39.70 | 34.05 | 34.78 | 25.92 |
| Spielberg median peak heat error | 6.07% | 6.01% | 5.47% | 5.30% |
| Spielberg median deposited heat error | 6.29% | 6.18% | 5.63% | 5.50% |

These use precisely the earlier 110 feeds per circuit. Weighting accounts for most of the median heat
gain. The largest benefit of alignment is in the high grip errors. With 330 fresh feeds per circuit
(seeds 13001–13030), the combined 95th-percentile grip errors were 18.59 and 25.87 pp, down from 30.54
and 38.67. Median peak errors fell from 6.70% to 6.00% and 5.99% to 5.27%. These repeat the sparse
sampling on the same cars and solver. They provide no independent measurement of real brake temperature.

| Hidden speed MAE, km/h | Readings | Previous blend | Alignment only | Weight only | Both |
|---|---:|---:|---:|---:|---:|
| Barcelona onset | 986 | 4.245 | 3.319 | 4.203 | 3.094 |
| Barcelona all | 20,425 | 1.650 | 1.605 | 1.648 | 1.594 |
| Spielberg onset | 1,238 | 4.372 | 3.406 | 4.522 | 3.556 |
| Spielberg all | 24,655 | 1.968 | 1.920 | 1.976 | 1.927 |

Barcelona uses the earlier conditioned replay and 493 held-out laps. Spielberg uses a 40 kg field
car and 681 held-out laps from the same driver and stint split procedure. Its field fit uses the
session's telemetry, so this checks masked readings within the event. It is an offline reconstruction.
The earlier brake-on group starts with the pedal already pressed. Its error is unchanged by construction.
The extra weight helped Barcelona but hurt Spielberg compared with alignment alone.

In the report, `switch` changes only rising intervals, `weight_only` changes the coefficient alone and
`refit` combines them. `midpoint` and `loss` also apply a tapered shift around each start. With the same
coefficient, spreading the loss-based shift beyond onset raised median peak heat errors to 6.75% and
6.08%. Sampling the prior 10 m early raised the combined 95th-percentile grip errors to 23.78 and 34.74 pp.

Neither circuit passes the 10 pp grip limit. Worst peak errors with both changes were 17.15% and 30.14%
against 10%. Worst deposited heat errors were 6.60% and 9.31% against 5%. Keep this as a benchmark.
The real Barcelona display still has 21 of 44 complete heat traces. No missing accelerations were filled.

After building the two debriefs, run the following from the project environment. The final two commands
attach the matching reports to the session documents.

```sh
python -m parc_ferme.bench.replay_acceleration
python -m parc_ferme.bench.brake_blend 11307
python -m parc_ferme.bench.brake_blend 11315
parc-ferme debrief 11307
parc-ferme debrief 11315
```

### Why the extra traces stay off

We removed three consecutive readings around a random brake-on sample in each of 110 otherwise intact
synthetic feeds. In 99 cases the gap triggered the braking support check and was short enough to bridge.
We scored the same original braking zone even if the switch disappeared. With the new interval method, the
95th-percentile error in that zone’s peak rose from 8.95% intact to 14.46% after interpolation. The worst
bridged peak missed by 16.84%, above the predeclared 10% maximum. The original method with the S5 acceleration
bridge missed by up to 31.89%. No interpolated lap counts as complete.

More races can test the method over different braking profiles and provide examples of repeated driver
behaviour. They cannot restore a missing sample or reveal brake pressure, front bias, recovery or cooling
on this lap. Validate any inferred trace on masked braking windows and held-out circuits, and use independent
pressure, motion or thermal measurements to check physical accuracy.

Run `python -m parc_ferme.bench.heat_recovery` after building the debrief to write
`reports/11307/heat_recovery.json` with per-lap gaps, cross-car timestamps and the comparisons above.

## Known-error notes the page carries

- Wheel loads rest on an assumed CoG height and balances that nothing in the feed checks: their pattern follows the
  measured accelerations, their size the assumptions.
- How grip use splits between the axles is not resolved, so the page shows the whole car's.
- Lateral acceleration uses the debrief's line, which misses at named corners: Turns 2, 8 and 9 in the g-g-V
  comparison, and it takes Turn 9 about 20 m later than the drivers.
- Grip used sits near 100% at the apexes by construction.
- Disc heat rests on two assumed constants, and it is an energy index, not a temperature.
- The battery follows the simulated strategy. The team’s strategy is unknown.

## Data and files

- `build.py` adds `d["systems"]` to `debrief.json`. Per driver, it holds the two laps' channels on the 10 m grid
  (measured, derived and bands) and the per-lap, per-corner summaries for every green lap.
- `write()` in `site/render.py` splits it into `systems/{code}.json` beside the page, as it already does for
  `laps/{code}.json`. The page loads a driver's file when that driver is picked. The budget is about 150 KB a
  driver; the laps files are about 122 KB. The page's inline data doesn't grow beyond the workspace's HTML.
- New code:
  - the models as pure functions in `src/parc_ferme/models/` (loads, grip used, measured disc heat);
  - the assembly in `src/parc_ferme/debrief/systems.py`;
  - the workspace in `src/parc_ferme/site/systems.py` and `static/systems.js`;
  - tests beside the existing ones.

## Design calls to check

Made while writing this down, not asked of the owner:

- The typical lap is the real green lap nearest the median lap time, as the race replays pick it.
- Grip used is measured against the team's grip fitted for the whole race, so wear shows as a fall through a stint.
- The grip envelope's own uncertainty is shown once, not inside each point's band (rule 3). Wheel loads carry the
  downforce uncertainty, since nothing cancels there.
- Disc heat keeps the replay's two constants, so measured and simulated heat compare like with like.
- Fuel mass enters as one value.
- The track map can take a channel's colour.
- Each driver's data is its own file, loaded when the driver is picked.

## Display conventions

The tab follows Tyres & brakes and requires both S5 audits. It uses S5 acceleration, the grip fit’s corner windows
and the lowest measured speed in each window. The steering and suspension motion are unobserved. Each load uses
quasi-static transfer with an assumed centre height of 0.25–0.31 m and front shares of 44–48% for weight, 42–48%
for aero and 43–53% for roll. The colour scales span 0–8 kN and 0–2.5 MJ. Numeric bands retain their full limits,
including possible wheel lift and grip above 100%. Values are packed as hundredths of kN and g, thousandths of MJ
and grip share, and milliseconds.

## Later

- Tyre temperature, after S8 and a bench.
- Any lap in the car view.
- Relative heave, pitch and roll. With no spring rates there are no mm.
- Other sessions, when the focus widens.
