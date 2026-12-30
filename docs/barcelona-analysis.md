# Barcelona race analysis

OpenF1 session `11307`, 2026 Barcelona-Catalunya Grand Prix.

## Session data

OpenF1 places Bearman's second tyre change on lap 28,
while its own pit log and out-lap flag put it on lap 39. Stint boundaries are therefore rebuilt from the pit log, and
every correction is reported. Left in, that error put eleven Hard-tyre laps into the Soft wear fit and cut its slope
from +0.18 to +0.05 s/lap.

## Track and nominal car

The simulated lap is rendered
as OpenF1-shaped telemetry and run through the same code as real laps.

| Component | Barcelona model |
|---|---|
| Track geometry | The 2026 layout from the timing feed: every car's green-lap positions (1,035 laps) averaged by lap fraction, with elevation (30 m range), and distance measured along the smoothed path (4,612 m). The TUMFTM centreline is the pre-2021 layout at Turn 10 and the final sector, so it supplies track width only where it matches (67% of the lap). |
| Racing line | The offset from the reference is searched against the lap sim's own lap time, coarse to fine, from the minimum-curvature line. The gain is 1.6 s (2.1%) for the nominal car, 1.5–1.9 s over eight sweep orders, mostly at the Turn 1–2 sequence, Turn 9 onto the back straight and Turns 13–14. The search stops short of the fastest line, at a point its sweep order sets, so a seed draws that order and line-dependent results are checked over draws. |
| Car | 2026 rules from `core/rules_2026.toml` (768 kg, 400 kW ICE, 350 kW MGU-K tapering above 290 km/h to zero at 345, 8.5 MJ harvest per lap; values cite the FIA 2026 Section C articles), straight mode only in the FIA zones, road grade, air density from the session's weather. S3 fits grip and corner downforce. S4 bounds effective drag jointly with deployment. |
| Lap sim | Quasi-steady point mass, compiled with Numba (0.3 ms per lap). The MGU-K deploys below a threshold speed chosen so the lap spends exactly what it harvests, and stops where the speed crosses it, so lap time moves smoothly with the car. Grade enters driving and braking, but the grip limit uses flat-ground load, so crests and compressions are missing. On the nominal car they would move corner load by −5% (the T9 crest) to +6% (the T6 compression) and steady-state corner speed by −6.6 km/h (T3) to +5.3 km/h (T11), measured on elevation smoothed over 60 m, which softens sharp crests. S3's team-against-field grip comparison largely cancels it; the field car's absolute fit absorbs it. |

Against Hamilton's fastest race lap (lap 44, 80.122 s) the nominal car runs 74.13 s (73.87–74.19 s over eight
line-search draws) with a speed-trace correlation of 0.95. The gap is expected before S3: the nominal grip is too high
(corner minimum speeds 8.5 km/h above his), and the car harvests only under braking (3.8 MJ of the 8.5 MJ allowed),
so it cannot deploy at high speed and is 7 km/h down at the end of the main straight.

The largest corner miss is Turn 9, the fast right-hander onto the back straight: 34–46 km/h above Hamilton's
208 km/h over the eight draws (10–28 km/h before S1). The nominal car's downforce alone would hold it on a 197 m
radius (μ 1.75, ClA 3.8 m², 788 kg), so on Turn 9's 100–120 m lines its corner limit climbs steeply with the
radius: 219 km/h at 103 m and 255 km/h at 118 m, where it no longer lifts. Measuring distance along the smoothed
path (S1) widened the minimum-curvature line there from 88 to 97 m, and the searched lines from 103–110 m to
113–118 m. On the corrected track the new minimum-curvature line has the lower total curvature, so the wider Turn 9
is the better solution, not an error. The fitted field car, with less downforce, is 6 ± 4 km/h above the real
minimum there.

## Effective grip

The grip model estimates each team's slow- and fast-corner grip relative to the field from the lowest speed of every
green lap through the nine corners the drivers lift for that show an apex of their own (Turn 6 is flat out; the others
are below). Every car drives nearly the same radius, so comparing a team with the field at the same corner cancels
the radius, which the feed can't show. The test bench (synthetic teams with known grip and downforce, run
through the sim and rendered as OpenF1 telemetry) recovers mechanical grip to 0.45% and downforce to 1.0%.

| Team | Slow corners | Fast corners |
|---|---|---|
| Mercedes | +5.3 ± 1.2% | +7.0 ± 1.9% |
| Ferrari | +4.1 ± 1.5% | +6.4 ± 2.0% |
| Red Bull Racing | +1.5 ± 0.8% | +4.4 ± 1.8% |
| McLaren | +2.3 ± 0.8% | +4.3 ± 1.8% |
| Alpine | −0.7 ± 0.9% | +0.1 ± 0.5% |
| Audi | −4.0 ± 0.7% | −1.0 ± 1.2% |
| Racing Bulls | −1.4 ± 1.1% | −2.1 ± 0.8% |
| Haas | −1.0 ± 0.5% | −2.3 ± 0.9% |
| Williams | +0.2 ± 2.0% | −4.7 ± 2.5% |
| Aston Martin | −3.3 ± 0.6% | −5.6 ± 1.8% |
| Cadillac | −2.9 ± 1.2% | −6.4 ± 2.2% |

Grip here is lateral force capacity relative to the mean team, with compound, tyre age and lap number (fuel burn,
track evolution) taken out. Slow and fast are the field's slowest and fastest fitted corners, where 10% and 37% of
the grip comes from downforce at the field car below (7–10% and 30–37% over eight line-search draws). Uncertainties
are leave-one-corner-out, so they include a team's drivers taking a different line at one corner, not only lap-to-lap
noise, plus the estimator's own error measured on clean synthetic laps; a shared term takes out the downforce lost in
dirty air. They also carry the field car's downforce, which the nine corner speeds fix only to ±38%: through each
corner's downforce share it is much of the fast-corner uncertainty. Over eight line-search draws the largest move
in a team's slow-corner figure was 0.19 points, and in a fast-corner figure 0.77. On the
identifiability bench, with driver lines, commitment, team-specific wear, fuel, track evolution and dirty air all
switched on, the 95% intervals hold the truth 91–92% of the time, and 93–94% with each corner's radius also 9.5%
off the sim's line, where the field car misses corner speeds by 8.8 km/h, about as here. Without the field car's
term, fast-corner intervals held the truth only 80% of the time there (measured before S1 measured distance along the
smoothed path). The split into tyre grip and downforce is in `grip_teams.csv` but is not resolved at one circuit: its
uncertainty is 0.7–2.7% per team for tyre grip and 3–10% for downforce. Only Audi stands out in both (downforce
+11 ± 4%, mechanical grip −5.1 ± 0.9%; +11.0 to +13.2% and −5.1% over eight draws). More circuits, with a wider
spread of corner speeds, can separate them, but only by assuming mechanical grip holds steady while teams change wing
level from circuit to circuit; see [model limits](limits.md) for that and for what the feed can't separate in S4–S7.

The field's absolute grip is fitted so the sim's corner minimum speeds match the real ones, at the race's air density.
Each corner's window is centred on the field's own apex. Turns 2 and 8 share Turns 1 and 7's apex, Turns 11 and 13
show none near their markers and Turn 6 is taken flat, so nine corners are fitted. Each fit scans a fixed grid of cars
and refines the best one, so it doesn't depend on a starting guess. It starts on the minimum-curvature line, which no
car shapes, is repeated on the minimum-time line searched for that car, and the line is then searched once more for
the result, which drives it: mu 1.90 ± 11% and ClA 2.38 m² ± 38%, with a misfit of 8.7 km/h rms. The ± come from the
fit's own corner misses, and the team intervals above carry the ClA one. The first fit, on the minimum-curvature line,
misses by only 4.4 km/h (mu 1.90, ClA 2.84 m²); the misses grow on the lines searched for the car. The sim is too fast
at Turns 1 and 9 (+12 and +11 km/h) and too slow at Turns 5 and 12 (−4.9, −4.3) and Turn 14 (−19), in the section
rebuilt since the width survey, where the widths are the database median.

These figures are one draw of a line search that stops short of the fastest line, at a point its sweep order sets.
Over eight orders, ClA ran from 1.7 to 2.4 m², mu from 1.90 to 2.04 and the misfit from 7.6 to 8.8 km/h (mean 8.4).
Turn 1 was too fast on every draw (+9 to +13 km/h) and Turn 14 too slow (−22 to −18), as were Turns 5 and 12 (−4 and
−5 on average, standard deviation at most 0.9); Turn 9 ran from +1.0 to +11.5 and the other four stayed within about 5 km/h.
Before S1 measured distance along the smoothed path, its distance ran 1.5% long on these laps, and the same eight
orders gave ClA 2.5–3.8 m², mu 1.63–1.82 and a misfit of 7.9–10.1 km/h (mean 9.2), with Turns 3, 9 and 14 changing
sign (Turn 14 from −21 to +7). Refitting the car on each new line until it settles was tried before that change:
seven rounds moved ClA between 2.5 and 3.6 m² and the misfit on each refitted car's own line between 8.3 and
11.6 km/h, so the fit stops after one refit and the spread is reported instead.

### Telemetry checks

- **The speed channel is right.** Two independent checks: speed from the position feed on straights agrees within
  0.1% from 150 to 360 km/h (the feed's positions register onto the surveyed centreline at scale 1.000), and the
  speed trap agrees within 0.1% at 332 km/h. This is now the gating check `speed_scale`. The 4,633 m lap is real.
- **The racing line is too short, in known places.** With the speed channel trusted, the distance driven between
  two points on straights is a measurement. The minimum-time line is 32 m short through Turns 1–4, 13 m through
  Turns 5–8, 32 m through Turns 10–13 and 8 m through Turn 14, and within 1.1 m through Turn 9 (`path_lengths.csv`;
  one line-search draw, and the lap's length varies by 1.4 m over eight). Forcing the line to those lengths was tried
  and didn't make corner grip consistent, so it is not used.
- **Air density.** 1.142 kg/m³ on race day (1000.5 hPa, 30.5 °C, 29% humidity), 4.8% under the 1.20 assumed in step
  2. It now comes from the session's weather.
- **Drag can't be fitted from straights in 2026.** Full-throttle acceleration on the back straight collapses from
  7.4 to 2.3 m/s² between 250 and 295 km/h, below the 290 km/h point where the rules start tapering the MGU-K. That
  is teams cutting deployment to manage energy. Drag and deployed power trade off one for one, so drag is fitted
  together with the energy model (S4).
- **Straight-line braking is no clean grip measure either.** Peak deceleration flattens above 250 km/h at about
  3.5 g. Wing closure is one possible explanation. The public feed leaves the trigger unresolved.
  [Brake timing and the lap 44 onboard](s7-barcelona/README.md)
- **Lateral position.** The feed places every car on one reference line (Hamilton's positions sit within 6 cm of
  it), so it says where a car is around the lap, not across the track.

## Race pace

Distance is corrected distance, as MoTeC and ATLAS build it: speed integrated over the lap and scaled to the lap
length, so every car's laps line up corner for corner (the speed channel is right to 0.1%, while the position feed's
timestamps jitter). A typical lap is the median of a car's green laps point by point, scaled to its median lap time,
and is labelled as not adjusted for tyres, fuel or traffic: on raw medians Hamilton led Russell by 0.97 s a lap,
with those taken out by 0.03 ± 0.17 s.

Race pace is compared car by car, sector by sector, against the fastest car. Each green lap's three sector times
are fitted with an effect and a tyre-wear slope per car, and shared terms for tyre compound, tyre age (a slope per
compound), lap number (fuel burn and track evolution) and traffic (the smallest gap to the car ahead during the lap).
A car hard on its tyres is taken to be hard on every compound in proportion, and gaps are read at the race's median
tyre age on the reference compound. Laps within a stint share an offset (about 0.19 s a lap at Barcelona), so the fit
is generalised least squares with a random offset per stint, and the winner's curse of measuring from the
fastest-looking car is taken off. Per car, not per team: pooling both drivers put Mercedes
ahead of Ferrari on pace in a race Hamilton won by 19.6 s, because Leclerc had a much slower race.

| Check | Result |
|---|---|
| Barcelona | Hamilton and Russell level within the uncertainty: Russell +0.03 ± 0.17 s a lap, Antonelli +0.16, Norris +0.21, Verstappen +0.40, Leclerc +0.50 (all ± 0.17 s), at a tyre age of 9 laps on the Hard. An earlier version said Russell +0.16 ± 0.07: it gave every car the same wear rate and treated laps as independent, and the identifiability bench showed its intervals 2.7–3.7 times too narrow (see [model limits](limits.md)). |
| Traffic | Running within 1 s of the car ahead cost 0.19 ± 0.05 s a lap; between 1 and 2 s it cost nothing measurable. 41% of green laps had a car within 1.5 s at some point, so the term is fitted rather than those laps dropped. |
| Held-out laps | Fitted on odd laps, the model predicts even-lap times to 0.29 s (median error), against 0.70 s for each car's own median lap. |
| Test bench | A synthetic race with known sector gaps, tyre, fuel and traffic effects, noise and wrecked laps: every car's gap in every sector recovered within the tolerance (0.06 s). |
| Identifiability bench | On a 20-car synthetic field with car-specific wear and stint offsets as large as Barcelona's, the 95% intervals on sector and lap gaps hold the truth 93–95% of the time, with errors 1.03–1.05 times the stated uncertainty. |
| Grip in dirty air | Refitted on laps with no car within 1.5 s ahead, fast-corner grip moves at most 0.7 points; the largest move against its uncertainty is Haas in slow corners (1.2 points, 2.8 standard errors), shown as a warning. |
