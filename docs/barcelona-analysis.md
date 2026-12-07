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
| Track geometry | The 2026 layout from the timing feed: every car's green-lap positions (1,052 laps) averaged by lap fraction, with elevation (30 m range). The TUMFTM centreline is the pre-2021 layout at Turn 10 and the final sector, so it supplies track width only where it matches (67% of the lap). |
| Racing line | The offset from the reference is searched against the lap sim's own lap time, coarse to fine, from the minimum-curvature line. The gain is 2.0 s (2.6%) for the same car, concentrated at Turn 9 onto the back straight and the Turn 1–2 sequence. |
| Car | 2026 rules from `core/rules_2026.toml` (768 kg, 400 kW ICE, 350 kW MGU-K tapering above 290 km/h to zero at 345, 8.5 MJ harvest per lap; values cite the FIA 2026 Section C articles), straight mode only in the FIA zones, road grade, air density from the session's weather. S3 fits grip and corner downforce. S4 bounds effective drag jointly with deployment. |
| Lap sim | Quasi-steady point mass, compiled with Numba (0.3 ms per lap). The MGU-K deploys below a threshold speed chosen so the lap spends exactly what it harvests. |

Against Hamilton's fastest race lap (lap 44, 80.122 s) the nominal car runs 74.17 s with a speed-trace correlation
of 0.94. The gap is expected before S3: the nominal grip is too high (corner minimum speeds 5.6 km/h above his), and
the car harvests only under braking (4.0 MJ of the 8.5 MJ allowed), so it cannot deploy at high speed and is 7 km/h
down at the end of the main straight.

## Effective grip

The grip model estimates each team's slow- and fast-corner grip relative to the field from the lowest speed of every green lap through every corner the drivers lift for (13 of 14; Turn 6
is flat out). Every car drives nearly the same radius, so comparing a team with the field at the same corner
cancels the radius, which the feed can't show. The test bench (synthetic teams with known grip and downforce, run
through the sim and rendered as OpenF1 telemetry) recovers mechanical grip to 0.3% and downforce to 1.5%.

| Team | Slow corners | Fast corners |
|---|---|---|
| Ferrari | +4.1 ± 1.2% | +3.9 ± 0.9% |
| Mercedes | +4.9 ± 1.0% | +3.7 ± 1.4% |
| McLaren | +2.1 ± 0.7% | +3.0 ± 0.8% |
| Red Bull Racing | +1.7 ± 0.6% | +2.6 ± 0.7% |
| Alpine | −0.6 ± 0.6% | +0.2 ± 0.3% |
| Audi | −3.7 ± 0.5% | −0.2 ± 0.5% |
| Racing Bulls | −0.8 ± 1.0% | −0.7 ± 0.7% |
| Haas | −0.8 ± 0.4% | −1.7 ± 0.4% |
| Williams | −1.2 ± 1.9% | −3.3 ± 1.4% |
| Aston Martin | −3.1 ± 0.6% | −3.2 ± 0.8% |
| Cadillac | −2.8 ± 0.8% | −4.2 ± 0.6% |

Grip here is lateral force capacity relative to the mean team, with compound, tyre age and lap number (fuel burn,
track evolution) taken out. Slow and fast are the field's slowest and fastest lifted corners, where 18% and 57% of
the grip comes from downforce. Uncertainties are leave-one-corner-out, so they include a team's drivers taking a
different line at one corner, not only lap-to-lap noise, plus the estimator's own error measured on clean synthetic
laps; a shared term takes out the downforce lost in dirty air. On the identifiability bench, with driver lines,
commitment, team-specific wear, fuel, track evolution and dirty air all switched on, the 95% intervals hold the
truth 93% of the time. The split into tyre grip and downforce is in
`grip_teams.csv` but is not resolved at one circuit: its uncertainty is 1–7% per team, and only Audi stands out
(downforce +9 ± 2%, mechanical grip −5 ± 1%). More circuits, with a wider spread of corner speeds, can separate them,
but only by assuming mechanical grip holds steady while teams change wing level from circuit to circuit; see
[model limits](limits.md) for that and for what the feed can't separate in S4–S7.

The field's absolute grip is fitted so the sim's corner minimum speeds match the real ones, at the race's air density.
Each corner's window is centred on the field's own apex. Turns 2 and 8 share Turns 1 and 7's apex, Turns 11 and 13
show none near their markers and Turn 6 is taken flat, so nine corners are fitted. The fit starts on the
minimum-curvature line, which no car shapes, is repeated on the minimum-time line searched for that car, and the line
is then searched once more for the result, which drives it: mu 1.65 and ClA 3.59 m², with a misfit of 9.3 km/h rms.
The sim is too fast at Turn 1 (+15 km/h) and too slow at Turn 5 (−8) and at Turns 12 and 14 (−9 and −18), in the
section rebuilt since the width survey, where the widths are the database median. These figures are one draw: the
line search stops in local optima, and the fit's starting guess alone moved the misfit on the earlier windows between
10.3 and 13.7 km/h (README roadmap step 1b).

### Telemetry checks

- **The speed channel is right.** Two independent checks: speed from the position feed on straights agrees within
  0.1% from 150 to 360 km/h (the feed's positions register onto the surveyed centreline at scale 1.000), and the
  speed trap agrees within 0.1% at 332 km/h. This is now the gating check `speed_scale`. The 4,633 m lap is real.
- **The racing line is too short, in known places.** With the speed channel trusted, the distance driven between
  two points on straights is a measurement. The minimum-time line is 31 m short through Turns 1–4, 13 m through
  Turns 5–8, 33 m through Turns 10–13 and 9 m through Turn 14, and within a metre through Turn 9
  (`path_lengths.csv`). Forcing the line to those lengths was tried and didn't make corner grip consistent, so it
  is not used.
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
| Held-out laps | Fitted on odd laps, the model predicts even-lap times to 0.29 s (median error), against 0.71 s for each car's own median lap. |
| Test bench | A synthetic race with known sector gaps, tyre, fuel and traffic effects, noise and wrecked laps: every car's gap in every sector recovered within the tolerance (0.06 s). |
| Identifiability bench | On a 20-car synthetic field with car-specific wear and stint offsets as large as Barcelona's, the 95% intervals on sector and lap gaps hold the truth 93–95% of the time, with errors 1.03–1.05 times the stated uncertainty. |
| Grip in dirty air | Refitted on laps with no car within 1.5 s ahead, fast-corner grip moves at most 0.5 points; the largest move against its uncertainty is Haas in slow corners (0.9 points, 2.8 standard errors), shown as a warning. |
