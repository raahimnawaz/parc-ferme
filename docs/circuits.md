# Every circuit

What the lap model has for each 2026 circuit, where it came from, and how Barcelona's car does there. As of 2026-12-23
the track builds at all 23 races.

## Result

**Barcelona's car doesn't carry over yet.** A pass is a miss of 8.14 km/h or less over a circuit's corners. On the road
the model uses today it passes nowhere. On the measured roads it passes at 2 of the 22 circuits, Interlagos and Las
Vegas, and Monaco misses by 0.03 km/h. A better start for the line search, tried afterwards, makes it 4.

![How far Barcelona's car misses at each circuit](circuits.png)

| In the race | Needed | Today's road | Measured road | With dips and slopes | Measured road, finished start |
|---|---|---|---|---|---|
| Circuits passed | | 0 of 22 | 2 of 22 | 1 of 9 | 4 of 22 |
| Average miss [km/h] | 8.14 | 18.5 | 14.1 | 15.3 | 12.6 |
| The same with the car refitted at each circuit | | 12.3 | 8.8 | 8.8 | 7.2 |
| Closer than a car without downforce | 16 of 22 | 12 | **16** | 5 of 9 | **20** |
| Closer than on today's road | 16 of 22 | | **17** | 7 of 9, needs 8 | **18** |

The last column was added after the others had been read.

**The road caused the worst misses.** The timing feed gives the path the cars took, not the road, and today's road is
laid around that path as if it were the middle. So the model cuts every chicane a second time. At Montreal's T13 the
drivers' tightest radius is 43 m and the model's was 109 m, which made it 81 km/h too fast. On the measured road the
model's is 45 m and it is 9 km/h too slow. Fifteen corners were more than 25 km/h too fast on today's road, by 39 on
average. On the measured road those average 1 km/h too fast.

**What's left is fast corners.**

| Corner speed [km/h] | Corners | Average error on today's road | On the measured road |
|---|---|---|---|
| Under 90 | 53 | −2 | −1 |
| 90-120 | 49 | +4 | +2 |
| 120-160 | 40 | −4 | −9 |
| 160-200 | 24 | −17 | −20 |
| Over 200 | 13 | −9 | −31 |

So tyre grip carries over and downforce doesn't. With Barcelona's tyre grip, on the model's own lines, the real speeds
in corners over 160 km/h ask for 3.7 m² of downforce in the race and 4.2 in qualifying (medians, without Shanghai). The
[published range](barcelona-road.md#published-ranges-for-grip-and-downforce) is 3.2-4.3, and Barcelona's race car has
2.3. So a normal amount of downforce reaches those speeds on these lines and roads. The field also takes seven of these
corners flat out in qualifying (Austin T4, Las Vegas T4, Lusail T12 and T13, Shanghai T7, Silverstone T10, Spa T10), so
even its race speed there is a lower limit on the car. Barcelona's race car falls short of it at all seven, by 14 to 54
km/h.

At five circuits one corner makes at least 73% of the squared miss. Four are fast: Austin T4 (54 km/h too slow), Spa T10
(40), Madring T11 (36) and Miami T5 (32). The fifth is Montreal's T8, a chicane taken at 121 km/h (26 too slow). Even
the smoothest line between its white lines turns at 35 m, which at that speed needs a tyre grip of 2.6, where real tyres
have about 2. So the real cars must be using the kerbs.

The car isn't all of it. Refitted at each circuit it still misses by 8.8 km/h on the measured roads, and passes at 10 of
the 22. The rest is the line, the road and the model.

**Part of it is where the line search starts.** It starts from the smoothest line through the road, which was solved
only once and hugs the inside of hairpins. Solved to the end, at Barcelona too, the car misses by 12.6 km/h instead of
14.1, and by less at 17 of the 22 circuits (16 needed). It passes at Interlagos, Las Vegas, Monaco and Singapore, and
refitted at each circuit it passes at 15 instead of 10. Shanghai's slow corners go from 15 km/h too slow to 2. The
finished start is off by default, because it moves every published lap.

**The model's own clock doesn't prefer those lines, and its exits are why.** The same car is faster on them at only 11
of the 22 circuits. Driven with each race's own measured battery, pedal and drivetrain losses, it is faster on them at
20 (16 needed), by 0.7 s a lap on average. The default exits are too strong, so a slow, tight hairpin costs the model
too little.

**Qualifying isn't the fairer test.** On either road, Barcelona's qualifying car misses by less than its race car at 7
of the 21 circuits, where 15 were needed. On the measured roads that is 16.6 km/h against 14.5, with one pass, Spa. The
two cars have the same tyre grip (1.95 and 1.98) but not the same downforce: 4.7 m² from qualifying, 2.3 from the race.
In corners over 160 km/h elsewhere, the first is 13 km/h too fast on average and the second 24 too slow. Barcelona's
race reads low because its field held back most in the fast corners: T9 was 20% slower than in qualifying, T5 8%. One
circuit doesn't pin down downforce.

**One car for every circuit is closer, but doesn't pass either.** Fitted to all the others at once, tyre grip comes out
at 2.10 and downforce at 2.7 m². In the race on the measured roads that car misses the circuit left out by 12.4 km/h,
against 14.1 for Barcelona's, and passes at 4: Hungaroring, Interlagos, Las Vegas and Melbourne. It beats Barcelona's
car at 15 of 22, one short of the 16 needed. Silverstone alone holds its downforce down: without it the rest give 3.2
m². Fitted to qualifying instead, the one car has the same tyre grip, 2.07, and 3.6 m² of downforce, inside the
published 3.2-4.3. It misses by 13.6 km/h against 16.6 and beats Barcelona's qualifying car at 15 of 21, just enough,
but passes at only 3: Hungaroring, Monza and Spa. Both drive the lines found for Barcelona's car, not their own. On the
finished start's lines the race gives a grip of 1.84 and 3.4 m², both inside the published ranges, and a miss of 11.2,
but it beats Barcelona's car at only 14.

**Two predictions came out backwards.** Circuits given softer tyres don't need more grip (rank correlation −0.51, where
+0.36 was needed), and the car isn't too fast where the field held back most (−0.67). Both follow corner speed: at fast
circuits the field holds back more (0.85) and Pirelli brings harder tyres (0.55), and those are the circuits where the
car is short of downforce. At equal corner speed neither is larger than chance.

Every circuit's numbers are in [circuits.csv](circuits.csv).

### Which features, at which circuit

![Speed error by feature and circuit](circuits-features.png)

This is the race on the measured roads with the finished start, without slopes. A hairpin turns 130° or more below 110
km/h. A chicane has a bend the other way within 90 m.

- **Most right: the lowest speed in slow corners.** Of the 107 hairpins, chicanes and other slow corners, 59 are within
  5 km/h and 92 within 10. The furthest is Baku's T15, 32 too fast.
- **Top speed is close.** On each circuit's longest straight it is 7 km/h off (median), and within 1 at Baku, Melbourne,
  Mexico City and Miami. Madring is the furthest, 22 too slow.
- **Most wrong: corners over 160 km/h.** The car is too slow at 36 of the 37: by 50 km/h at Austin's T4, 43 to 49 at
  Lusail's T12 to T15 and 38 at Spa's T10. The exception is Silverstone's T9, 2 too fast at 250 km/h.
- **Wrong almost everywhere: leaving slow corners.** 60 m after them the car is 29 km/h too fast. Driven with each
  race's own measured battery power, pedal and drivetrain losses it is 12 too fast.

### Where in each corner

![Where in the corner Barcelona's car goes wrong](circuits-slices.png)

Each corner is cut into 100 slices of 3 m, 150 m either side of its apex. This is the race on the measured roads.

- **Slow corners go wrong on the way out.** Under 120 km/h the lowest speed is right, but 60 m after the apex the model
  is 33 km/h too fast. Between 15 and 60 m after it, it is too fast at 96 of those 102 corners. Barcelona has the [same
  error at the same size](barcelona-exits.md), from the battery's power, the driver's pedal and the drivetrain's losses.
  All three are built, and off here.
- **Fast corners go wrong at turn-in.** Over 160 km/h the model is 22 km/h too slow between 60 and 15 m before the apex,
  and 14 at the apex. Drivers lose 45 km/h on the way in (median) and the model loses 90, more than they do at all 37 of
  these corners.
- **It arrives too fast.** At 100 m before the apex it is 15 to 20 km/h too fast in every group of corners up to 200
  km/h.

Each corner's errors are in [circuits-corners.csv](circuits-corners.csv), on each road and with the finished start
(`settled`), with the downforce its real speed asks for in the race and in qualifying (`inf` where even 8 m² isn't
enough).

## Known errors

- **Dips and slopes hurt at the flatter circuits.** Barcelona's nine corners lean in by 4.2% on average, worth about a
  tenth more cornering. With slopes on, the fit gives that to the road instead of the tyres (grip 1.62, was 1.98), and
  the car loses it wherever corners lean less: 5 to 8 km/h at Austin, Las Vegas, Madring, Miami, Monaco and Montreal.
  Zandvoort's corners lean 8.6% and its miss falls from 20.5 to 13.4. Real cars don't lose that grip on the flat, and
  why isn't known. Fitting one car to the nine circuits together doesn't fix it: with slopes and dips the circuit left
  out is closer at 4 of the 9, and the average miss is 13.2 km/h against 11.6 without. The nine corners that lean more
  than 6%, five of them Zandvoort's, then come out 11 km/h too fast on average. By that fit the field gets about 40% of
  the speed the model gives for a slope, but nine circuits leave room for anything from none to 90%.
- **Drivers use more road than the model may.** By the feed's positions the field's own line has the car over a white
  line at 62 of the 172 corners outside Shanghai. The model stays 0.3 m inside them, and has no kerbs or track limits.
- **Lap times aren't scored.** On the measured roads the model's race lap is 1 s slow (Lusail) to 9.5 s fast (Sepang).
  It doesn't have traffic, tyre saving or each race's energy limit. With each race's own measured driving, on the
  finished start's lines, the median lap goes from 4.7 s too fast to 2.6.
- **The line depends on where its search starts.** The search moves one point at a time and stays near its start. The
  same car's laps from the two starts differ by 0.2 s at the median circuit and 1.3 s at Spielberg. [Barcelona's
  T14](barcelona-whole-model.md) sticks from both.
- **Some corners are out of reach.** With Barcelona's tyre grip, 21 of the 179 corners ask for more than 6 m² of
  downforce, most of them hairpins. With the finished start 10 do. One is Zandvoort's T3, whose 18% banking these roads
  leave out, and one is Montreal's T8. The other eight haven't been traced.
- **Five roads have one width almost all the way round**: Baku, Las Vegas, Lusail, Monaco and Singapore. At Baku's T15
  the model turns at 42 m where the feed's line turns at 23, and is 26 km/h too fast, the most of any corner on the
  measured roads.

## What is in

| Part | Source |
|---|---|
| Lap length, wing-opening lines, zone ends | The FIA's circuit map for each race. Only the numbers are kept here, in `core/circuits_2026.toml` |
| Road width, 16 circuits | [TUMFTM racetrack database](https://github.com/TUMFTM/racetrack-database) |
| Road width, one figure all round | Published: Baku 13 m, Lusail 12 m, [Madring](https://www.madring.com/en/circuit) 12 m. Measured on photos: Miami 11.9 m, Monaco 9.5 m from kerb to kerb. **Assumed: Singapore and Las Vegas 12 m** |
| Corner positions at Madring and Sepang | The FIA map; no other source has them |
| Tyre compounds, lowest running pressures, camber limits | Pirelli's sheet for each race, published by the FIA: `core/tyres_2026.csv` |

Zones are measured from the corner before, so they don't depend on where a session's laps start. Barcelona and Spielberg
keep their own zones and their laps are unchanged. Laps on wet tyres don't count as green.

## Data checks

18 of the 23 races pass every gating check.

| Race | What fails |
|---|---|
| Hungaroring | **Don't use the race.** 57% of its fast speed samples repeat the one before, and its positions freeze. The test below uses second practice; one car's positions also freeze in third practice and qualifying |
| Sepang | Only 56% green laps: it was wet. Two cars have a tyre change without a pit stop |
| Monza | The speed feed misses the second chicane for four cars (Gasly, Colapinto, Albon, Sainz) on 35-77% of their laps, so those laps come out 2-3% long |
| Spa | One pit stop too few for Antonelli; the soft tyre's wear is too uncertain |
| Interlagos | Only 56% green laps: it rained |

Two circuits pass every check with a fault in the feed's path, which the model uses as the drivers' line:

- **Shanghai's follows the middle of the road**, 0.2 m off it, where the others run 0.9 to 3.7 m to one side. Its
  positions also jump: between two samples they typically move 26% more or less than the car's speed says, where 4 to 7%
  is normal. So Shanghai has no drivers' line to compare with.
- **Spielberg's doubles back** on itself for 2 m on the pit straight. The modelled lap doesn't show it: 306 km/h there,
  and the real cars do 302.

Three races were repaired from other parts of the feed:

- **Pit stops at Melbourne and Mexico City.** The timing flags every out-lap, and at the other 21 races the pit log
  agrees with those flags exactly. Melbourne's log had 10 of its 26 entries on the wrong lap and lacked six stops.
  Mexico City's had nine entries from an hour before the start. Each entry now goes to the out-lap it was logged on
  (`laps.stops`).
- **Positions at Monaco** stop after six and a half minutes, so its cars are placed by speed along second practice's
  line.

## Measured roads

One file per circuit in the data folder (`roads/road_<circuit key>.csv`), which the model drives when asked for a
surveyed road. It is off by default. They are kept out of this repository because the photos and maps behind them belong
to others.

The centre of the road is the FIA map's, scaled to the official lap length. White lines were found on public aerial
photos unrolled along it. At Barcelona the finder lands 0.46 m (left) and 0.63 m (right) RMS from the hand-checked
edges. Shadows, pit roads and walls were patched by eye.

| Circuit | Width: median, 5-95% [m] | From | Climb [m] | Steepest cross-slope |
|---|---|---|---|---|
| Zandvoort | 12.1, 8.8-14.9 | Photo | 9 | 31% |
| Spa | 9.9, 9.2-14.6 | Photo | 102 | 8% |
| Spielberg | 11.6, 11.4-12.2 | Photo | 64 | 10% |
| Austin | 14.0, 12.8-18.1 | Photo | 31 | 8% |
| Miami | 12.0, 9.8-15.2 | Photo | 4 | 4% |
| Montreal | 9.5, 8.8-13.1 | Database | 5 | 3% |
| Monaco | 9.5 | Kerbs on 595 m of photo | 42 | 9% |
| Las Vegas | 12 | Assumed | 17 | 5% |
| Madring | 12.0, 11.4-16.9 | The circuit's own table | | 24% |
| Monza | 9.6, 8.5-12.0 | Photo | | |
| Interlagos | 12.9, 9.4-16.4 | Photo | | |
| Suzuka | 10.0, 8.9-15.9 | Photo | | |
| Melbourne | 12.1, 10.7-15.2 | Photo, 28% patched by eye | | |
| Shanghai | 13.2, 12.4-15.0 | Database | | |
| Silverstone | 14.2, 12.9-15.9 | Database | | |
| Hungaroring | 10.5, 8.5-13.2 | Database | | |
| Sepang | 15.0, 14.3-16.1 | Database | | |
| Mexico City | 12.0, 11.3-14.5 | Database | | |
| Yas Marina | 13.2, 10.8-15.1 | Database, 14% on the old layout | | |
| Baku | 13, and 7.6 from T8 to T11 | Published ([RaceFans](https://www.racefans.net/?p=311744), [Tilke](https://tilke.de/portfolio/baku-f1-city-circuit/)) | | |
| Singapore | 12 | Assumed | | |
| Lusail | 12 | [Published](https://www.motogp.com/en/calendar/2024/test/qatar-motogp-official-test/cdf63a66-46f9-4af5-bf3f-27a8ef674ea9) | | |

**The width database reads narrow.** At the nine circuits with both, it is 0.1 to 1.2 m narrower than the white lines on
the photo, typically 0.7 m, and the photo finder itself reads 0.25 m wide. So where there is no photo, these roads use
the database plus 0.5 m.

Heights are from the national laser surveys of the [Netherlands](https://www.pdok.nl/),
[Wallonia](https://geoservices.wallonie.be/arcgis/rest/services/RELIEF/WALLONIE_MNT_2021_2022/MapServer),
[Styria](https://gis.stmk.gv.at/arcgis/services/OGD/ALSGelaendeinformation_1m_UTM33N/MapServer/WCSServer?request=GetCapabilities&service=WCS),
the [United States](https://www.usgs.gov/3d-elevation-program),
[Canada](https://open.canada.ca/data/en/dataset/957782bf-847c-4644-a757-e383c0057995) and
[France](https://geoservices.ign.fr/), taken every 4 m along the lap. 17% of Monaco (the tunnel) and of Las Vegas (the
pit building) is bridged. The slopes lean into the corners at every circuit, as they should. Madring's banking is its
published figure.

## The test

Barcelona's car, unchanged, on the 22 circuits it has never seen. For each of eight draws of the line search the field
car is fitted to Barcelona's training laps, frozen, and driven on a line of its own at every circuit, in that race's
air. It is scored on the field's median lowest speed at each corner. The bench is `python -m parc_ferme.bench.circuits
OUT`.

The rules, written before the first run:

1. A circuit passes if the frozen car misses by no more than 8.14 km/h RMS, its miss on Barcelona's own final stints.
2. Its downforce earns its place if it misses by less than a car without any at 16 or more of the 22 circuits. A coin
   would do that 1 time in 38.
3. A measured road is better if the frozen car misses by less on it at that share of the circuits that have one.

A fourth check, written while the first run was going and before any of its results were read: if the grip a circuit
needs is about its tyres, it rises with the softer compounds Pirelli brought there (`core/tyres_2026.csv`). For 22
circuits that takes a rank correlation above 0.36, which chance gives 1 time in 20.

**A prediction, also written before any result was read: the frozen car will be too slow at most circuits.** It is
fitted to Barcelona's race, where the field held back more than at any other circuit. In the corners the race was 12.7%
slower than qualifying there, against 3.9% (Baku) to 11.9% (Spielberg) at the other 21 with a dry qualifying. If that is
what the misses are, the frozen car's error follows how much the field held back, with a rank correlation beyond 0.36.

So the test also runs on qualifying, where nobody saves tyres: the car is fitted to each driver's best lap at Barcelona
and scored on each driver's best lap elsewhere, with the same pass mark. Interlagos had a wet qualifying, which leaves
21. It is the fairer test if the frozen car misses by less there than in the race at 15 or more of them.

Three comparisons were added later:

- **Qualifying on the measured roads**, by the same rule against the race on those roads. It was added after the race
  had been read and before any qualifying lap was, because today's road lets the car cut chicanes.
- **One car for every circuit.** Tyre grip and downforce are fitted to all circuits but one and scored on that one, for
  each in turn. It has the same pass mark, and has to beat Barcelona's car by rule 2's count. It was added after the
  race on today's road had been read, and part of the race on the measured roads.
- **The line search with a finished start.** Added after everything above had been read. The search starts from the
  smoothest line through the road, and that was solved only once from the timing feed's path. In a hairpin one solve
  hugs the inside. This case solves it to the end, for Barcelona's own car too (`track.smoothest_offsets`, off by
  default). By rule 3 it is better if the frozen car misses by less than on the measured road at 16 or more circuits. By
  the search's own measure it did better if the laps are faster at 16 or more. Shanghai's corners under 120 km/h, 15
  km/h too slow on average, should come within the 9 km/h that every other circuit's are.

One more check was written after that run had been read. The same car was faster on the lines from the finished start at
only 11 circuits. If that is because the model leaves slow corners too fast, driving both sets of lines with each race's
own [battery power, pedal and drivetrain losses](barcelona-exits.md) should put the finished start ahead at 16 or more.

## Still to do

- **One car from every circuit.** One circuit doesn't pin down downforce, so the car should come from all of them: one
  tyre grip, and a downforce for each circuit, since teams change wings. That downforce can be read from practice and
  tested on the race. Drive it the way the field drives, from the finished start: driven that way, the model prefers the
  lines that match the real corner speeds better. This is S10's gate, the tyre and downforce split. Slopes stay out of
  it until they help at a circuit the car hasn't seen. Its rules are in [the season car](season-car.md).
- Use the roads. They stay off until a car that fits them exists.
- The FIA's energy limits for each race, engine-part use and penalties.
- Laps with car damage, which still count as green.
- One shared record of the car on each lap, which every model reads.
- The synthetic S9 test at every circuit.
- Heights at the 13 circuits without them, and white lines at Singapore and Las Vegas.
- Kerbs and track limits.
