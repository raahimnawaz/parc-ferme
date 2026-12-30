# Limits and identifiability

What the public feed can and can't separate, and how each model handles it. Written in response to a review that
raised four concerns: parameter coupling in S3–S6, the limits of a quasi-steady point-mass sim, inferring brake loads
from an on/off brake signal, and scope. All four are real. Numbers below are from the 2026 Barcelona race (OpenF1
session 11307) unless stated, and estimates are marked as such.

## Rules for every number on the page

1. **Fit only what the data constrains.** Reparameterise into combinations the data can see, and report a split as
   "not resolved" when its interval is as wide as the differences between teams.
2. **Physics fixes what physics knows.** Mass, the power-unit limits, air density and the lap-time cost of fuel come
   from the rules, the weather and the lap sim, not from a fit.
3. **Compare like with like, so shared unknowns cancel.** Teams against the field at the same corner (the corner
   radius cancels). For drag the closest pair is two teammates, who share the car, engine and fuel, so their
   disagreement measures the estimator's noise. Cars that share an engine can use different fuel, so even engine
   power may not cancel, and battery use doesn't: comparing their drag resolved nothing at Barcelona (S4 below).
   Comparing them only where the battery's power is known, over 20 circuits, [does](team-drag.md).
4. **Bench before page.** A parameter goes on the page only if the test bench recovers it and its stated interval
   covers the true value at the stated rate, with the confounders below switched on: deployment strategies,
   clipping, lift-and-coast, fuel, tyre wear, track evolution, traffic.
5. **Effective, not physical.** Fitted quantities are named for what they are (effective cornering grip, not tyre
   friction coefficient), and wide intervals are shown, not hidden.
6. **Measured inputs are never tuned to laps.** Road position, width, banking, dips, car weight, power limits and air
   density come from surveys, rules and weather. If a measured input makes the fit worse, look for the error it uncovered.
7. **Published ranges are alarms.** Tyre grip and downforce have [ranges from published sources](barcelona-road.md#published-ranges-for-grip-and-downforce).
   A fit outside them means something else is wrong. It is reported, never clipped to the edge.
8. **One car across circuits.** Tyres and car behaviour are shared. Each track gets one small grip adjustment and its own
   downforce, because teams change wings. The first car built this way is [the season car](season-car.md).
9. **The pass mark is a circuit the fit has never seen.** Held-out laps at a circuit already used are a check, not a pass.
   The season car passes it at 6 of 18 circuits.

## 1. Parameter coupling (S3–S6)

The feed has speed, throttle, rpm and gear at about 3.7 Hz, an on/off brake and positions [snapped to one
line](circuits.md#data-checks). No wheel speeds, ride heights, loads, brake pressure or battery state.

| Wanted | Confounded with | What separates it | What is reported |
|---|---|---|---|
| Tyre grip vs downforce (S3) | Each other | Speed dependence: slow corners mostly tyre grip, fast corners grip × downforce | Grip in slow and fast corners, about 1% (done). The split only where its interval excludes zero (Audi at Barcelona). Over 19 circuits one tyre grip and a downforce for each fit practice, but [one downforce and a grip for each fit it as well](season-car.md#result) |
| Drag (S4) | Deployed power, clipping, derating, and regen while coasting | Stretches with different power at the same drag: the clipping knee at constant throttle, ICE-only running after the battery empties, no deployment from 345 km/h (355 with Overtake), terminal speed. ICE power is a design target, not a rule | Each car's drag as a calibrated interval. At Barcelona it isn't resolved, per car or against cars with the same engine, and the bound from running above 345 km/h doesn't bind (measured, S4 below). Over 20 circuits, teams with the same engine are [told apart](team-drag.md) where the battery's power is known. A drag-to-power ratio across engines isn't built: it would cancel the engine the same way and leave the battery (estimate) |
| Deployment (S4) | Drag | As above | Where each team deploys, harvests and clips, per straight. Total energy as an interval |
| Fuel effect (S5) | Track evolution | Nothing in the data: both follow race lap for every car | Fixed from physics, labelled a model estimate. What's left of the race-lap trend is track evolution |
| Tyre degradation (S6) | Fuel and evolution within a stint, where tyre age and race lap rise together | Pit stops reset tyre age while race lap keeps rising; cars on the same compound at different points of the race | Performance loss per compound per team, net of the physics fuel effect. Thermal and wear are not separated (no temperatures), so it is one curve |

**Power-unit families in 2026.** Mercedes: Mercedes, McLaren, Williams, Alpine. Ferrari: Ferrari, Haas, Cadillac. Red
Bull Ford: Red Bull Racing, Racing Bulls. Honda: Aston Martin. Audi: Audi. Customers receive the same power-unit
specification, so comparing drag within a family cancels the engine power if the fuel is the same too. Suppliers can
differ within a family, so equal power is an assumption, carried as an interval. Even granted, it doesn't make
relative drag measurable from S4's windows: on the bench the engine is about a quarter of each car's drag error, and
most of the rest is its battery use, set by team strategy and driver, which doesn't cancel (measured, S4 below). At
Barcelona teams sharing an engine differ no more than teammates do. That could be equal drag, or battery use hiding a
difference. Reading cars only while the battery is off or at its limit leaves that out, and does
[tell teams with the same engine apart](team-drag.md). Across families, drag and engine power can't be told apart from
speed traces.

**Evidence at Barcelona.**

- Full-throttle acceleration on the back straight falls from 7.4 to 2.3 m/s² between 250 and 295 km/h, below the
  290 km/h MGU-K taper. That is deployment management, so drag can't be fitted on a straight alone (S3 finding).
- Coasting phases don't isolate drag either. Before Turn 1 Hamilton coasts 63 m (0.72 s) with no throttle and no
  brake, losing 322 → 299 km/h: about 0.9 g, where drag alone would give about 0.5 g at a drag area of 1.0 m²
  (estimate). The rest is most likely the MGU-K harvesting. Leclerc coasts 35 m, Verstappen 18 m; Russell, Norris
  and Albon go straight from throttle to brake (median of 15 green laps each).
- Fuel against tyre wear (estimate). The lap sim's mass sensitivity is 0.018 s per kg (+1% mass costs 0.14 s on the
  fitted car). Burn per lap is 0.6–0.9 kg, from full-throttle time (35% of a green lap) and throttle-weighted time
  against the 3,000 MJ/h fuel-energy cap. So fuel is worth 0.011–0.016 s a lap, against a raw within-stint Hard
  slope of +0.066 s a lap: 16–25% of the raw slope, which is why it's fixed from physics rather than fitted.
- Race corner speeds include what drivers hold back. Barcelona's race was 12.7% slower through the corners than its
  qualifying, the most of any 2026 weekend with a dry qualifying. The others run from 3.9% (Baku) to 11.9% (Spielberg). In
  corners qualified at over 150 km/h Barcelona's gap was 16.9%, against a median of 10.2% elsewhere. So S3's grip and
  downforce describe the car as it was raced there, not its limit.
- More circuits widen the spread of corner speeds, which helps separate tyre grip from downforce, but only under an
  assumption: teams change wing level from circuit to circuit, so downforce isn't constant across circuits. The
  split across circuits holds mechanical grip per team fixed within an upgrade window and lets downforce vary per
  circuit. The bench has to show that this recovers known values before it's used. Holding both fixed isn't enough: one tyre
  grip and one downforce fitted to 21 circuits at once (2.18 and 2.5 m²) miss the corner speeds of the one left out by
  12.9 km/h on average, on roads measured from photos and maps ([every circuit](circuits.md)).

## 2. The quasi-steady point-mass sim

It ignores load transfer, yaw inertia, the differential, and aero sensitivity to pitch, roll and ride height,
including the switch between straight and corner mode. [What the lap model leaves out](missing-effects.md) lists every
missing effect with its size in lap time.

**Evidence at Barcelona.** With each corner's window on the field's own apex, the fitted field car misses the nine
fitted corners' minimum speeds by 8.7 km/h rms. That is one draw: the line search stops short of the fastest line, at
a point its sweep order sets ([a steadier one](line-search.md) isn't used here yet). Over eight orders the misfit ran
from 7.6 to 8.8 km/h (mean 8.4 ± 0.5). The sim was too fast at Turn 1 on every draw (+11 ± 2 km/h) and too slow at Turn
14 (−20 ± 2 km/h) and at Turns 5 and 12 (−4 and −5 km/h, standard deviation at most 0.9), so those biases belong to the
point mass and the track, not to one line. Turn 9 moved most with the line (+6 ± 4 km/h). On the minimum-curvature line,
which no car shapes, the field car misses by only 4.4 km/h. Before S1 measured distance along the smoothed path (it ran
1.5% long), the same eight draws missed by 9.2 ± 0.8 km/h and Turns 3, 9 and 14 changed sign from draw to draw (standard
deviation 4 to 10 km/h). A
1e-5 change to the car doesn't move the line (README roadmap, S2). Straight-line braking plateaus at about 3.5 g
above 250 km/h, consistent with the wings still closing from straight mode.

**How it's handled.**

- Team comparisons are relative to the field at the same corner, so the sim's bias at a corner, which every car
  shares, cancels. A team-specific weakness, such as instability on brake release, doesn't cancel: it shows up as
  lower effective grip where it bites. So S3 reports effective cornering grip and says so.
- What doesn't cancel is each corner's downforce share, which comes from the field car's ClA. Nine corner speeds
  missed by 8 km/h fix that only loosely (±38% at Barcelona), so its standard error from the fit's own misses is
  carried through the shares into every team's intervals, and the identifiability bench checks that in a world with
  the same misfit.
- Corner phases. Each corner is split into entry (brake release to turn-in), apex (minimum speed) and exit
  (traction), from the corrected-distance traces already on the site. A car unstable on brake release loses on
  entry with a normal apex speed; a traction-limited car loses on exit.
- Model upgrades, each kept only if it measurably reduces the misfit: a g-g-v envelope from a quasi-steady
  two-track model (load transfer and aero balance) in place of the friction circle; the straight-to-corner mode
  change as a ramp, for the whole field; and a transient audit that drives engine-map-pinn's dynamic bicycle
  model with Pacejka tyres through Barcelona's corner types to measure the point mass's bias per corner type. The
  ramp is built and off by default: `simulate(..., wing_close_s=...)` closes the wings linearly in time from where
  the car leaves straight mode. The rules cap the closing at 0.4 s. At that cap it moves Barcelona's heavy-braking
  sections by +0.002 s and the lap by −0.011 s over eight line draws, and brings the sim's peak deceleration above
  250 km/h down to the drivers' 3.5 g plateau into Turns 4 and 10, though not into Turn 1
  ([energy split, step 4](barcelona-energy-split.md#4-the-heavy-braking-sections)). So the plateau is worth almost
  no time, and a ramp can't do much within the rules. Its effect on the corner-speed misfit isn't measured.
- Out of reach from this feed: kerb strikes, differential behaviour, detailed yaw dynamics. These stay inside the
  effective parameters and the per-corner learned correction (a side project) and are never claimed as measured.

## 3. On/off brake signal (S7)

In racing laps the brake channel is 0 or 100. The value 104, in the brake, the throttle or both, means the feed has no
new reading. It marks 10% of all samples. Of those, 80% are at 0 km/h, mostly from the four retired cars. The rest include
short gaps on about 130 of the 1,234 timed laps, where the speed only repeats the last reading. The pedals are treated
as missing, and the race pages, the corner speeds and S5's acceleration leave the repeated speeds out. Car systems shows
no acceleration, load or grip within 0.6 s of a gap.

**Some wrong speeds carry no mark.** The feed goes on repeating an old one, or drops by 60 to 120 km/h at full throttle
for a few readings and jumps back. So S4's straights and S5's acceleration never run across a step that full power
couldn't have made, even starting 0.3 s earlier, which is about one reading. S5 also shows nothing beyond 6.5 g of
braking, or beyond full power or 2 g forwards. One such step is enough to put a car's whole drag range near zero.

The brake flag marks pedal application. The S5 state estimator supplies the deceleration profile where needed,
with bench checks at feed-like sampling rates.

### Measured braking windows at Barcelona

`parc-ferme brakes 11307 --driver HAM --lap 44` writes the sampled windows to
`reports/11307/brakes_HAM_lap_44.csv`. Each row contains at least two consecutive zero-throttle,
brake-on samples. A separate work balance includes the uninterrupted zero-throttle coast immediately
before braking. Work uses the change in kinetic and potential energy, less rolling and aerodynamic losses.
The work ranges allow for speed rounding of ±0.5 km/h and a corner-mode drag area of 0.9–1.3 m²
in still air. The straight-mode drag area is 0.30 m² lower, using the difference between the car
model's nominal settings. Ferrari's wing positions and drag coefficients are unavailable in this feed.

| Hamilton, lap 44, 20 kg assumed fuel | Sampled brake-on speeds | Work removed at the wheels | Conditional friction work |
|---|---:|---:|---:|
| Turn 1, interrupted window | 285 → 200 km/h | 1.03–1.13 MJ | 0.67–1.13 MJ |
| Turn 10 | 274 → 108 km/h | 1.60–1.72 MJ | 0.66–1.72 MJ |

On a configured straight the CSV gives two cases. In `fixed_corner_*` the wings are already closed.
In `late_close_*` the effective drag area increases linearly over 0.400 s, starting at the first
observed zero throttle or brake application after full throttle in the modelled zone. This represents
late closure. A partial lift, a manual command or a distance cutoff can close the wings earlier.
Zone geometry screens the approach for eligibility. The feed provides no activation confirmation.
For a gap in approach coverage or an unknown zone the late case starts at the first supported
lift in the window. The main work and friction columns span both cases. The FIA limits the time
for each wing to move between its two positions. [FIA technical regulations, C3.10.10(o) and C3.11.6(d)](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_18_-_2026-05-07.pdf)
and [Formula 1's active-aero guide](https://www.formula1.com/en/latest/article/explained-the-new-key-terms-for-formula-1-s-new-for-2026-rules.3T5BU6TC9quGcIpGzoWkY0).

At Turn 10 Hamilton first reached zero throttle at 54.742 s on the lap clock. The late closure
finishes at 55.142 s, 0.039 s before the first brake-on sample at 55.181 s. The sampled brake-on
work is 1.602–1.722 MJ in both cases. Including the coast from 293 km/h raises wheel work from
1.763–1.937 MJ with the wings closed to 1.781–1.955 MJ with late closure. Lower drag during
the coast leaves about 18 kJ more of the observed energy loss to be accounted for at the wheels.
Starting the same transition at the preceding 1% throttle sample (54.541 s) gives a 4.5–4.6 kJ
increase over the same window. The public samples resolve neither the exact lift instant nor wing travel.

For the friction calculation, electrical recovery ranges from zero to the car model's 350 kW DC limit.
The conversion assumes 85% wheel-to-DC efficiency, zero propulsive work and negligible engine braking and
tyre scrub during the brake-on window. Engine braking or scrub can supply some of the inferred friction work.
At each pair of sample times the balance gives a lower bound on friction work after subtracting the largest
possible road losses and recovery during that span. The algorithm accumulates the largest bound from
non-overlapping spans. This captures high-power braking even when a gentler part of the window uses less
than the allowed recovery power. The CSV retains the whole-window comparison. Empty friction bounds identify
a subwindow lower bound above the whole-window upper bound under these assumptions. A shared lap-level battery history could narrow those ranges.

Hamilton and Leclerc each had six supported windows on lap 44. The command splits work at gaps over
0.8 s in car telemetry, unsupported position readings and invalid pedals. It labels the nearest corner
within 120 m of the last sample and records the offset. A gap in coverage ends Hamilton's Turn 1
window at 200 km/h.

For ventilated front discs the CSV brackets the brake-off time and distance to the next application.
At Turn 10 these are 4.121–4.641 s and 157–178 m. Integrating road speed gives a proxy for exposure
to cooling air. With `--disc-half-distance L` (metres), the model reports the fraction of excess
disc heat retained during that interval as `2^(-distance/L)`. This assumes cooling proportional to road
speed and temperature above ambient. The default leaves that fraction blank until a cooling distance
is supplied. Absolute temperature also requires the initial thermal state, disc heat capacity and
the share of braking heat entering the front discs. Ventilation dissipates heat locally. Electrical
recovery draws mechanical work through the rear drivetrain. [Brembo on disc ventilation](https://www.brembo.com/en/motorsport/formula1/ventilation-holes)
and [Brembo on 2026 rear-axle recovery](https://www.brembo.com/en/motorsport/formula1/f1-rules-2026).

The synthetic regression check samples and rounds 100 decelerations with known grade, drag and recovery.
Both reported work ranges enclosed the corresponding simulated work in all 100 cases. This checks the
calculation under its assumptions. The real feed supplies no independent friction-work measurement.

## 4. Scope

Aero CFD on a generic wing and steering angle from onboard video (once numbered S8 and S11) don't identify any
team's parameters. A team's downforce comes from the whole car, floor, wings and bodywork working together, so a
generic wing can't bound it. Both are side projects off the S1–S21 path, with no dependency either way, and the CFD
comes back only if it measurably narrows an interval on the bench. A map from CFD of a whole car was tested for its
worth and [parked](#the-cfd-map-tested-before-building-it-parked). The path is S1–S7, then the hybrid lap model
(S8, S9, S15), more circuits and the car vector (S10, S12), the race simulation (S19, with apex-forecast's race model),
the brake load index and anomalies (S18) and forward simulation (S21).

### The CFD map, tested before building it (parked)

The lap model holds one downforce area and one drag area in each wing mode. On a real car both change with speed,
because the car sinks as its downforce grows. A CFD map would supply that change, so on 21 December its worth was
measured before any runs were made for it. Corner-mode downforce was made to vary by a set amount between 60 and
300 km/h, and drag by half as much. Ride height moved a Formula Student car's downforce and drag in that ratio, by 20%
and 10%, in [Carreira's thesis](https://fenix.tecnico.ulisboa.pt/downloadFile/845043405586591/MiguelCarreira_Thesis.pdf).
Tyre grip and downforce were then refitted to the same nine Barcelona corner speeds, as S3 does.

| Change to the car | Barcelona lap |
|---|---|
| Downforce varies by up to 40% with speed, either way, refitted | within 0.03 s |
| The same, not refitted | within 0.11 s |
| Straight-mode drag 0.1 m² higher | 0.3 s slower |
| Downforce one standard error lower or higher (−31% or +44%) | 2.5 s slower or 3.1 s faster |

Corner speeds can't tell these maps apart. The misfit stayed between 7.5 and 7.8 km/h at Barcelona. A Spielberg lap
predicted with each refitted car moved by 0.18 s at most, and its misfit stayed at 17 km/h.

**Not covered.** The test changes speed only, on a fixed line, with no pitch, yaw or bumps. It measures lap time, so it
doesn't say whether the shape of a drag curve would help S9 separate drag from engine power. It also covers only two
circuits with corners up to 211 km/h, and downforce matters more in faster ones.

**The car.** The study on the Car page shares its case files, but its car can't supply a map. The road is at height zero,
the tyres touch it, and the middle of the floor sits up to 10 mm below it, in a strip up to 0.5 m wide and 2.8 m long.
No air passes under that strip. Our 2.1-million-cell run of the car gives 0.96 m² of drag and 0.54 m² of downforce,
which would make the lap 7 s slower. There is one rear wing, so no straight mode.

**Cost.** Carreira's map took over 100 runs, and his track test still found a significant difference from the CFD, with
wind as the largest unknown. [IBM and Dallara](https://arxiv.org/abs/2604.18491) trained a surrogate on 625 samples of
an LMP2 car. It is within 1% of its own CFD, and no track check is reported. Here 100 runs would take about 27 hours at
2 million cells, from the time one run took. Rented at the study's 38 million cells they would cost $5,000–15,000
(estimate).

## The identifiability bench (built)

`parc-ferme bench` runs every reported quantity on synthetic races with the confounders switched on and checks how
often its stated 95% interval holds the true value, and how the errors compare with the stated uncertainty (1 is
honest). It passes at 90% coverage and 1.25 or less. The results go to `src/parc_ferme/bench/coverage.json`, stamped
with the commit they were measured on, and Model health shows them with what each session resolves. A short run is
in the tests.

**Grip (S3).** A synthetic 13-corner circuit whose downforce share at the limit spans 0.14–0.54 (Barcelona's fitted
corners: 0.07–0.37 over line-search draws); 11 teams of two drivers; each driver's line differs by 1.5% in radius at
every corner and 0.8% from lap to lap, commitment by 0.7%; compounds, tyre wear that differs by team (25%), fuel from
70 kg, track evolution, 6% of downforce lost within 1 s of the car ahead, and ~4 Hz samples with dropouts. A second
world adds line error: each corner's radius 9.5% off the sim's line, the same for every car, so the fitted field car
misses corner speeds by 8.8 km/h (median of 30 races), near Barcelona's 8.4 over eight line-search draws. The 9.5%
was set when Barcelona's misfit was 9.2 km/h, before S1 measured distance along the smoothed path. It is kept because
it is the harsher test, and re-deriving it would only make the bench easier to pass. Model health quotes the worse of
the two worlds for each quantity.

- Found: dirty air made fast-corner intervals too narrow (85% coverage), because teams that spend more laps in
  traffic read as having less downforce. Fixed with a shared dirty-air term that scales with the corner's downforce
  share. Real numbers barely moved (Ferrari fast corners 3.8 → 3.9%).
- Found: leave-one-corner-out can't see the estimator's own error (linearising the corner equation, minima from
  ~4 Hz samples), about 0.2 points, so on clean laps intervals were 1.6–3.7 times too narrow. That error, measured
  on clean synthetic laps, is now added in quadrature.
- Found: the field car's ClA, which sets every corner's downforce share, was treated as exact. With line error on,
  it is off by −12 ± 27% and the shares by up to 0.17, and fast-corner intervals held the truth 80% of the time
  (errors 1.68 times the stated uncertainty), downforce 88% (1.29), as measured before S1 measured distance along the
  smoothed path. Fixed by carrying the fit's own standard error for ClA, from its corner misses, through the shares
  into every team's intervals: 94% (1.09) and 94% (1.07). The field car's own interval then holds its ClA 93% of the
  time (1.05). With no line error the fit's target, the median lap, sits 1.2% above the mean team's mu and 2.0% below
  its ClA, more than the fit's ± says (its intervals cover 30% and 50%), but that moves no share by more than 0.011
  and the team intervals stay calibrated.
- Now: tyre grip, downforce, slow- and fast-corner grip all calibrated with every confounder on (errors 1.10–1.21
  times the stated uncertainty, 91–92% coverage, fast corners nearest the 90% edge at 90.6%), with line error on top
  (1.07–1.12, 93–94%) and on clean laps (0.83–0.93, 94–98.5%). Before the S1 change the first world read 1.02–1.11
  and 92–95%. Measured before that change too: from no line error to 15% (misfits up to 14 km/h) they stay
  calibrated, at the edge at 15% (fast corners 1.21, 90%).
- Limit: if drivers took exactly the same line every time, corner-grip intervals would be about 1.3 times too
  narrow. Barcelona's own uncertainties before the field car's term (median 0.8 points) are nearer the realistic
  bench (0.5–0.6) than that case (0.15–0.2).

**Race pace.** A 20-car field as close at the front as Barcelona's, with tyre wear that differs by car (30%) and an
offset that holds for a whole stint (0.07 s per sector), both measured at Barcelona: a wear slope per car improves
the fit decisively (F = 4.0, p = 9e-9, about 30% from car to car), and stint averages vary twice as much as
lap-to-lap noise explains.

- Found: the bootstrap over laps treated laps as independent, and every car was given the same wear rate. Intervals
  were 2.7–3.7 times too narrow; a 95% interval on a lap gap held the truth 28% of the time.
- Fixed: a wear slope per car, with gaps reported at the race's median tyre age on the reference compound (on new
  tyres they would be an extrapolation); generalised least squares with a random offset per stint, its variance by
  restricted maximum likelihood (estimated from residuals it came out far too small, because each car's own terms
  absorb most of what its two or three stints differ by); and the winner's curse taken off by parametric bootstrap,
  since gaps are measured from the car that looks fastest, which usually got lucky.
- Found, last: with those fixes lap gaps still read 0.45 standard errors too large. Measured from a fixed car the
  average error was zero but rose with the wear difference: one extra wear slope per car, shared across compounds,
  overstated a hard-wearing car's extra wear on the Hard the gaps are read on, and picking the fastest-looking car
  as reference turned that into a bias. A car hard on its tyres is now hard on every compound in proportion, fitted
  linearly in two stages from the compounds' relative steepness (Barcelona: Hard 0.81, Medium 1.00, Soft 1.20).
- Now: lap and sector gaps calibrated (errors 1.03–1.05 times the stated uncertainty, 93–95% coverage over 40
  races of 20 cars).
- Barcelona changed: Russell +0.03 ± 0.17 s a lap to Hamilton (was +0.16 ± 0.07), Antonelli +0.16, Norris +0.21,
  Verstappen +0.40, Leclerc +0.50, all ± 0.17 s, at a tyre age of 9 laps on the Hard. The stint offset is about
  0.19 s a lap and the winner's curse 81 ms. Hamilton and Russell had race pace the data can't tell apart.

## Order

The build order is the [README roadmap](../README.md#roadmap). Every new model joins the identifiability bench before
it goes on the page.

### S4 straight-line diagnostic

`parc-ferme energy 11307 --fuel 20` writes `reports/11307/energy_windows.csv` for each
driver's fastest green lap. Each row gives two coefficients. For an assumed effective drag
area CdA in m², mean wheel power in kW is `base_kw + drag_kw_per_m2 × CdA`.
The intercept accounts for the change in kinetic and gravitational potential energy and
rolling loss. The slope integrates aerodynamic power at the session's air density in still
air. Fuel mass is an input shared across these laps. Wind, a tow and the actual wing state
can change the interpretation of the drag term.

Windows span at least 1.5 s inside a configured straight-mode zone, at continuous full
throttle or coast with the brake off. A pedal change, zone change or sample gap over
0.55 s breaks a window. The 181 Barcelona windows were all at full throttle. Short lifts
and coasting outside these zones therefore contribute no harvest measurement here.
The CSV is a diagnostic for the joint fit. Its coefficients do not identify combustion
power, electric power or battery charge individually. Synthetic forward-dynamics tests
check reconstruction at known drag. The multi-lap fit uses the same window balance.

### Joint drag and deployment fit

`parc-ferme energy 11307 --fit` takes all full-throttle green-lap windows from the four
configured zones. One effective straight-mode CdA is shared across each car's training
laps. Each window has its own signed electric shaft power. The model assumes 400 kW of
combustion power, 95% driveline efficiency, 20 kg of fuel by default, a 350 kW harvest
limit and the deployment cap against speed of FIA Art. C5.2.8 (`core/ers.py`), with Overtake on
the laps that may have it (next section). A 50 kW wheel-work allowance and a 15% aero-work
allowance represent sensitivity to fuel, shifts, wind, traffic and the engine map. These
allowances are modelling choices.

For each candidate CdA, the work balance determines the required signed electric power.
The electric limits bound the candidate area in each window. Take the tightest bounds
within a lap and trim the outer 5% of lap limits on each side. An empty range fails
the fit. The midpoint gives one admissible trade-off for prediction. The per-zone
quantity is time-weighted mean signed shaft kW over observed full-throttle training
windows. The battery balance constrains those windows using the rest of the lap.

### Laps close behind another car

Such a lap can be fast for two reasons besides the car's own drag.

**Overtake.** A car less than 1.0 s behind any other car at the Detection Line (Turn 13's apex at
Barcelona) may use Overtake from the Activation Line (the entry to Turn 14) until it next reaches that
line. It then has 350 kW up to 337 km/h, where the normal cap is down to 115 kW, and may recover 0.5 MJ
more (FIA Section B, B7.2, and each race's power unit information). The feed doesn't show who has it.
`models/overtake.py` measures the gap from the position feed, to about 0.1 s, and allows Overtake
unless the gap is over 1.3 s. Against Barcelona's timing loops this misses none of the 448 training-lap
crossings under 1.0 s and lets in 239 of the other 2,028. Over 17 races it misses 38 of 9,728, at most
1.3% at any of them, and lets in 3,796 of the other 29,795. Overtake is possible on at least part of 36%
of Barcelona's training laps.

**The tow.** At 330–345 km/h a car 1.0–1.6 s behind another shows about 7% less drag than on its own
clear laps, and under 15% less on 95% of laps, which the 15% allowance covers. Less than 0.5 s behind,
the cut passes 32% on one lap in 20. In the packed opening laps three cars showed 39–48%, two of them
read against other cars' clear laps because they had none of their own. Where Overtake is possible the
fit allows for 40%. On the bench it still holds 281 of 300 cars when tows reach 48%, but only 196 when
they reach 56%.

| Close laps taken as | Bench cars whose interval holds their drag | Median top of the interval at Barcelona |
| --- | ---: | ---: |
| Normal laps | 59/300 | 0.75 m² |
| Laps that may have Overtake | 166/300 | 1.13 m² |
| Laps that may have Overtake and a strong tow (as fitted) | 299/300 | 1.24 m² |

Every race of 2026 has its own lines, placed from its corners as the FIA's circuit map draws them.
Moving them 50 m either way changes a race's typical interval by at most 0.04 m². Without them every
lap gets both allowances, and the intervals come out 0.3 to 0.7 m² wider.

### Full-lap battery balance

The ledger covers the timing line to the timing line. At each segment the store gains
85% of harvested shaft work or spends deployed shaft work (unit discharge efficiency).
Charge stays within the configured 4 MJ window and recovered energy within the race's own limit, plus
the 0.5 MJ that Overtake may add, allowed on every lap (FIA Art. C5.2.9 and C5.2.10, Section B B7.2.1,
and each race's power unit information). The limit is 8.5 MJ at most circuits, 8.0 MJ at Melbourne,
Montreal, Spielberg, Silverstone, Interlagos, Las Vegas and Lusail, and 7.0 MJ at Monza. The independent-lap control has free start and end charges on every lap. The linked fit has
free endpoints only at the ends of a consecutive sequence. Inside it, the end charge of
one lap is the start charge of the next. The recovery budget resets at every timing line.

The signed work balance admits harvesting at full throttle. At a lift with both pedals
off, or during braking, the available kinetic and elevation loss bounds recovery. The
lower bound is zero because engine and friction braking are unobserved. Elsewhere on
throttle, the maximum assumed combustion power and the measured work give a lower bound
on electric power. A missing sample span or pedal transition can exchange energy within
the machine's power limits. Its full duration stays in the ledger.

A backward pass finds feasible charge ranges. A forward pass returns a minimum-harvest
trajectory. A candidate drag must admit a trajectory on at least 95% of the car's training
laps. Within the surviving drag range a linear programme bounds zone-average signed power
when a proposed extreme violates the battery balance. Allowing different windows to use
different points within that drag range makes these outer bounds conservative.
Separate optimisations at the representative CdA give upper limits on recovery in each
phase. These limits can correspond to different trajectories.

In the original independent-lap study at `bf8c778`, on Hamilton's lap 44 (80.122 s), the upper limits at the representative CdA were **1.09 MJ**
during the measured full-throttle straight windows, **0.45 MJ** during 2.12 s of lift-and-coast,
and **3.53 MJ** under braking. These are store-side model limits. The public feed does
not measure how Hamilton divided recovery between those phases.

`parc-ferme bench --energy-only` calibrates the intervals from 160 independent simulated
cars with hidden strategies (clipping, early taper, full-throttle harvest or partial
deployment). Each drives 8–45 synthetic laps with a hidden store carried through four
successive straights, lifts, braking zones and exits and across the timing line into the next lap. The generator clips its policy
at an empty or full store and at the recovery cap. Combustion power,
fuel burn, wind, tow, shifts, lift points and deployment vary. On anywhere from none to all of its laps
a car is within 1.0 s of another, with Overtake and a tow of 4–40% on every straight. The estimator sees
that gap with the position feed's error, and sampled, rounded speeds with timing jitter and dropouts.
Scoring uses the true shaft work over the exact time windows accepted by the estimator. For each quantity
the interval scales by the largest finite-sample 95% calibration quantile across the four strategies. For
deployment the calibration score is the worst of the car's four zone errors.

A disjoint 300-car audit includes 60 cars that switch strategy between straights and laps.
The independent and linked fits each covered drag on **299/300** cars and all four deployment
zones on **300/300**. That is above the stated 95%, because the hardest strategy sets the scale:
the intervals are wider than they need to be for most cars. Each fit has its own calibration on the
same cars. The truth for zone power is evaluated only over the windows used for the fit.
Per-strategy coverage, interval widths and signed errors are in
`src/parc_ferme/bench/energy_coverage.json`.

### Linked-lap test at Barcelona

Laps **7–9, 22–24, 37–39 and 52–54** were reserved for every car before fitting the
reference geometry, drag or deployment. A driver’s training sequence breaks at a missing
lap, a non-green lap (including pit-in and pit-out) or a held-out block. Within a
sequence the solver enforces the 4 MJ store continuously and the 9.0 MJ recovery cap
separately on each lap. A sequence counts as feasible only if every lap admits the same
trajectory; the drag fit requires feasible sequences covering at least 95% of the
training laps. The known-answer test includes three laps whose upper drag endpoint
would exhaust the store despite being feasible on each isolated lap.

21 cars supplied 823 training car-laps. All 142 sequences admitted a feasible trajectory
at their car’s representative drag, across **681 timing-line crossings**, with up to 12
laps in one sequence. Stroll had fewer than five training laps.

| Median calibrated 95% interval width | Independent laps | Linked laps | Intervals narrowed |
| --- | ---: | ---: | ---: |
| Effective drag area | 1.076 m² | 1.076 m² | 0/21 |
| Zone-average signed electric power | 344.4 kW | 344.4 kW | 0/84 |

The drag intervals start between 0.09 and 0.34 m² and end between 1.15 and 1.45 m², so all of
them overlap. In 80 of 84 driver-zone intervals, both harvest and deployment remain plausible.
Raw widths also agreed to numerical precision. Compare the two columns on this split: the earlier
individual-lap holdout at `bf8c778` used a different training sample and calibration.

| Held-out exit-speed check | Linked fit MAE | Local speed-gain MAE |
| --- | ---: | ---: |
| 1,643 window endpoints across 209 car-laps | 1.95 km/h | 2.02 km/h |
| 378 uninterrupted runs of two or more windows | 3.76 km/h | 4.09 km/h |

The independent-lap model also scored 1.95 km/h on the same endpoints. The prediction
starts from measured speed at entry and uses the observed full-throttle duration. The
speed test holds out blocks of laps; its prediction horizon is the straight-line window
or uninterrupted run.

Model health shows median 95% widths, the number narrowed, blind coverage and held-out
speed error. `parc-ferme energy 11307 --fit` writes the matched intervals, held-out
endpoints and rollouts to `reports/11307/`. In `energy_linked_balance.csv`, each row
records the sequence, start and end charge, and recovered and spent energy for **one
feasible history**. `energy_lap_balance.csv` retains the independent-lap phase limits at
the representative drag. The fit, split and exclusions are in `energy_fit.json`.
Intervals are from the bench at `3e15072`. Until 23 December every lap was taken as a normal one. The
published widths were 0.599 m² and 251.0 kW, and only 4 of the 21 drag intervals held the field's
0.98 m² (next section).

### S4 against the field's drag

The field's straight-mode drag can also be read at the moments when a car's battery power is known,
because it is off or at the FIA's limit. That gives [0.98 m² at Barcelona](straight-mode-drag.md) and 0.97 m² over 20 circuits,
with a 400 kW engine and the drivetrain's losses counted. S4 leaves those losses out, which makes drag
read [0.16 m² too high](missing-effects.md#what-real-laps-say-so-far), so the value to compare it with
is about 1.14 m². All 21 intervals hold both 0.98 and 1.14. Nothing in S4 was set from either.

**Known error.** 1.14 m² sits high in every interval: 91% of the way up in the median car, and never
below 74%. On the bench only 19 of 300 cars have their true drag as high as that median. So S4 may
still read low, or real cars may use more battery power than the bench's do. The more a bench car
uses, the higher its true drag sits: 68% of the way up for the quarter using least, 82% for the
quarter using most. S4's midpoints (0.65–0.85 m²) aren't estimates of drag: on the bench they read
0.21 m² low in the median car.

### Drag upper bound above the MGU-K cutoff (measured: not binding at Barcelona)

From 345 km/h the MGU-K may not propel the car (FIA C5.2.8 i), or from 355 km/h with Overtake
active (ii). At full throttle the wheels then get at most the combustion engine's power, so a
run's work balance gives an upper bound on effective straight-mode drag area that doesn't
depend on the battery model. Every unknown takes its loosening value: 430 kW engine (an
estimate: 51.6% brake efficiency on the 3000 MJ/h fuel flow), 97% driveline, rolling
coefficient 0.008, 768 kg (848 kg when the car slows), speeds 1 km/h off in the loosening
direction, and the station's highest wind within 3 minutes taken as a full tailwind. Runs
closer than 3 s behind any car on the road are left out, since a tow lowers drag below the
car's own. The Overtake curve is allowed unless the car's gap at the Detection Line rules it out,
as in the fit. `parc-ferme energy 11307 --fit` prints the check and writes
`reports/11307/drag_bound.csv`; `models/drag_bound.py` has the estimator and
`tests/test_drag_bound.py` checks it holds on 300 synthetic runs with harvest, part load, wind
and rounding, and is tight within 2% when every unknown sits at its limit.

Cars almost only exceed 345 km/h in a tow: of 1,656 samples, the median gap to the car ahead is
0.6 s and 12 are more than 3 s clear. Eight of those make the only run long enough to use, GAS on
lap 36, 11 s behind the next car. It had crossed the Detection Line 0.5 s behind LAW, who then
pitted, so Overtake is allowed and the bound is 1.44 m² (1.02 m² on the normal cap). S4's interval
for GAS ends at 1.22 m², so the bound narrows nothing here.

It can bind only where cars run untowed well above 345 km/h: Mexico City (676 race samples at
355 km/h or more) and Las Vegas (155) are the places to retry it. The FIA's power unit document for
each gives its Detection Line.

### Drag against same-engine cars (measured: not resolved at Barcelona)

**Since resolved over 20 circuits, another way.** What follows is S4's attempt, which has to guess how each car uses its
battery. Read only where the battery's power is known, teams that share an engine are [told apart](team-drag.md) to about
±0.016 m².

Two cars with the same engine, at the same point of a straight, satisfy

    m_A a_A v - m_B a_B v = eta (P_e,A - P_e,B) - rho/2 (CdA_A - CdA_B) v^3 + small terms

so the combustion power cancels (equal power within a family is an assumption: fuel suppliers differ) and
each car's battery power P_e does not. Families are in `core/rules_2026.toml`: Mercedes (Mercedes,
McLaren, Williams, Alpine), Ferrari (Ferrari, Haas, Cadillac), Red Bull Ford (Red Bull Racing, Racing Bulls),
Honda (Aston Martin) and Audi.

What the cancellation is worth, measured three ways:

- On the real fit, moving the assumed engine from 370 to 430 kW shifts the middle of each car's raw drag
  interval by 0.11–0.15 m², against a median raw width of 1.24 m². The rest of the width is mostly each
  car's battery freedom, which a difference carries from both cars.
- On the S4 bench, engine power explains 24% of the variance of the drag error and the hidden deployment
  strategy 44%: the midpoint reads 0.13 (harvest) to 0.27 m² (early taper) low depending on it.
  `parc-ferme bench --energy-only` also audits 150 same-engine pairs, each car with its own hidden
  strategy: the difference's interval, the two calibrated per-car intervals combined in quadrature, covered
  150/150 (error ÷ stated 0.34, median width 1.38 m²). The bench's actual 95% error on a difference is
  0.208 m².
- Teammates drive the same car. Their S4 midpoints differ by 0.003–0.072 m² (RMS 0.030), which puts the
  per-car noise at 0.021 m². That is less than the bench's, probably because teammates use their batteries
  alike and the bench's pairs don't. Teams sharing an engine differ no more than teammates do: the spread of
  team means about their family's mean is 0.016 m², F = 1.13 on 6 and 10 degrees of freedom, p = 0.41. If
  those teams also used their batteries alike, a true 5% spread in drag (0.06 m²) would have been found 96%
  of the time. S4 can't show that they do.

Between engine makers the midpoints do differ. Team means average 0.68 m² with Mercedes engines, 0.71 with Red
Bull Ford and 0.78 with Ferrari. Of the 1,260 ways to split those nine teams into groups of that size, this one
separates them best. S4 gives every car 400 kW, so a stronger engine, or more battery power late on the
straight, reads as less drag: 10 kW is worth about 0.02 m². This was noticed in the results, not predicted.

Model health's identifiability table carries both: "Drag area, each car" and "Drag area against same-engine
cars", each car's calibrated 95% interval read as ±1.96 standard errors, relative values with the reference
mean's own uncertainty and one degree of freedom lost per family. Both are not resolved (typical ± 0.27 and
0.25 m² against spreads of 0.06 and 0.02 m²). With the bench's actual pair error in place of the stated
intervals the second still isn't. The midpoints don't follow how fast each car got: their rank correlation with
the car's 95th-percentile window exit speed is 0.00.

More circuits would help S4 only if battery use changed between them. In a simulation with the bench's error drawn
afresh at each circuit, a 5% spread between teams is found 75% of the time after 5 circuits and 92% after 10, if
relative drag holds (changing wing levels break that). A battery habit that a team keeps would still look like
drag.

### S5 fuel and longitudinal acceleration

Each timed lap is cut at the timing lines. S5 integrates the RPM-dependent maximum fuel
energy flow against an assumed load map, then divides by fuel lower heating value.
The maximum is 3,000 MJ/h at 10,500 rpm and above and 0.27 × rpm + 165 MJ/h below.
The partial-load rule also depends on engine power, which OpenF1 lacks. Actual fuel flow,
the ECU map and each supplier's energy density are unobserved.
[FIA Section C, Issue 17, articles C5.2.3–6](https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_17_-_2026-04-28.pdf)

The central map uses 1.5% of the RPM ceiling at closed throttle and 95% at full throttle,
linear between them, with fuel at 39.5 MJ/kg, the middle of the 38–41 MJ/kg the rules allow
(FIA C16.2). Scenario maps use 38–41 MJ/kg and
vary the part-load shape, maximum flow and overrun fueling. A stopped engine consumes zero
in the model. Invalid pedal codes and spans over 0.8 s are missing. A lap needs direct
coverage of at least 95% of its duration. The centre fills short missing periods at the
observed mean; the scenario limits allow zero through maximum flow during those periods.

At Barcelona the model returned estimates on 1,224 of 1,234 timed car-laps. The median
of the 1,028 supported green car-laps was 0.977 kg (0.896 kg at the 43 MJ/kg used before `e27675b`). The fitted car at 20 kg fuel gives
0.01822 s/kg from its +1% mass test, or a 17.8 ms gain from that typical burn, all else
equal. Five-kilogram perturbations starting at 5, 35 and 60 kg give 0.01723–0.01842 s/kg.
The gain at lap start accumulates previous burn relative to the first timing line and
is withheld after any missing lap estimate. It is a first-order mass-only effect.
The pace estimator continues to fit the common race-lap trend shared by fuel and track
evolution. The race results do not independently identify absolute fuel mass.

Signed longitudinal acceleration is the slope of a local constant-acceleration model of
speed, in clock time. The Gaussian weighting bandwidth is 0.30 s, shortened to 0.16 s
when the weighted speed residual exceeds 0.20 m/s RMS. Each estimate requires samples
on both sides in the same uninterrupted segment. A gap over 0.8 s breaks the trace.
The brake flag supplies no quantitative input. The output measures rate of change of
road speed, including on grades. Brake pressure and lateral acceleration are outside
this channel.

`parc-ferme bench --state-only` checks fuel and signed acceleration. The synthetic laps
vary the hidden load map, fuel properties, shifts, low-load periods and braking onset
and release. The renderer jitters sample times, rounds speed, drops packets, inserts
outages and invalidates occasional pedal samples. Calibration uses 200 laps. A separate
300-lap audit checks fuel once per supported lap and acceleration pointwise, by sign.
The fuel interval covered 280/299 scored laps, with 0.136 kg mean absolute error; the synthetic
fuel's heating value is drawn from the rules' 38–41 MJ/kg.
Acceleration and deceleration coverage were both 95.2%, with mean absolute errors
of 0.027 g and 0.085 g. The raw central difference gave 0.038 g and 0.091 g on the same
samples. The pointwise bands do not describe uncertainty on a lap's maximum braking.

The debrief also calibrates the time-gain interval with 80 paired lap simulations on the
session's fitted car and audits another 160 cases. Each comparison runs the same line
at a hidden fuel load of 5–65 kg, then removes the known synthetic burn. This checks
the local seconds-per-kilogram approximation and fuel inference together, conditional on
the car model. Model health reports both audit results and a separate Barcelona check
which withholds every seventh measured speed. That speed check does not observe true
acceleration. Dashboard and JSON results are built by `parc-ferme debrief 11307`;
`state_fit.drivers` contains the burn and mass-only gain intervals (low, centre, high),
lap coverage and the smoother traces (elapsed milliseconds, signed hundredths of g).

The fuel workspace accumulates estimated mass from the first lap of the selected range.
Opening a lap keeps that origin. The overview reports each lap's mass divided by its
timed duration. Lap detail integrates the same flow model at one-second boundaries
and preserves the last partial second. A bin containing unsupported time has no rate
on the plot. The cumulative curve uses the same mean-flow allowance as the lap total.
An unsupported whole lap is excluded from the explicitly labelled covered-lap subtotal.
The 95% interval applies to a lap total. For the profile, the blind bench checks mean
absolute error in one-second flow and cumulative mass since the start of each lap.

A darker dashed curve joins the two smoothed G values around an internal gap of
up to 2 seconds. Its integral equals the observed change in speed divided by gravity.
The quadratic Bézier curve with those three constraints is unique. The hover value
follows the same curve. The band on the solid trace ends at the gap. Longer gaps and
lap boundaries stay open. The blind bench checks the interior against hidden true
acceleration at 20 points per gap and compares with linear interpolation. The dashed
curve estimates the shape. Individual braking peaks inside a dropout remain uncertain.
