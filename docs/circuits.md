# Every circuit

What the lap model has for each 2026 circuit, where it came from, and how Barcelona's car does there. As of 2026-12-29
the track builds at all 23 races.

## Result

**Barcelona's car doesn't carry over.** One car fitted to practice at 19 circuits does better, and passes at 9 of 18: [the
season car](season-car.md). This page is about Barcelona's.

A pass is a miss of 8.14 km/h or less over a circuit's corners. On the road the model uses today it passes nowhere. On
the measured roads it passes at 1 of the 22 circuits, Interlagos, and Las Vegas, Mexico City and Monaco miss the mark by
less than 0.4 km/h. A better start for the line search, tried afterwards, adds Las Vegas.

![How far Barcelona's car misses at each circuit](circuits.png)

| In the race | Needed | Today's road | Measured road | With dips and slopes | Measured road, finished start |
|---|---|---|---|---|---|
| Circuits passed | | 0 of 22 | 1 of 22 | 0 of 9 | 2 of 22 |
| Average miss [km/h] | 8.14 | 18.4 | 15.3 | 17.0 | 14.1 |
| The same with the car refitted at each circuit | | 12.3 | 9.3 | 9.9 | 7.9 |
| Closer than a car without downforce | 16 of 22 | 12 | 14 | 4 of 9 | **17** |
| Closer than on today's road | 16 of 22 | | 15 | 5 of 9, needs 8 | **17** |

The last column was added after the others had been read. The measured road alone isn't enough: the car is closer than
on today's road at 15 circuits and than a car without downforce at 14, short of the 16 that luck wouldn't give. With the
finished start it passes both, at 17.

**The road caused the worst misses.** The timing feed gives a line around the lap, not the road, and today's road is laid
around that line as if it were the middle. So the model cuts every chicane a second time. At Montreal's T13 the feed's
line turns at 43 m and the model's was 110 m, which made it 80 km/h too fast. On the measured road the model's is 45 m
and it is 8 km/h too slow. Fifteen corners were more than 25 km/h too fast on today's road, by 39 on
average. On the measured road those average 2 km/h too slow.

**What's left is fast corners.**

| Corner speed [km/h] | Corners | Average error on today's road | On the measured road |
|---|---|---|---|
| Under 90 | 53 | −2 | 0 |
| 90-120 | 49 | +4 | 0 |
| 120-160 | 40 | −4 | −11 |
| 160-200 | 24 | −16 | −23 |
| Over 200 | 13 | −8 | −35 |

So tyre grip carries over, but the car is too slow in fast corners. With Barcelona's tyre grip, on the model's own
lines, the real speeds in corners over 160 km/h ask for 3.9 m² of downforce, in the race and in qualifying (medians,
without Shanghai). The [published range](barcelona-road.md#published-ranges-for-grip-and-downforce) is 3.2-4.3, and
Barcelona's race car has 2.1. The field also takes seven of these corners flat out in qualifying (Austin T4, Las Vegas
T4, Lusail T12 and T13, Shanghai T7, Silverstone T10, Spa T10), so even its race speed there is a lower limit on the
car. Barcelona's race car falls short of it at all seven, by 15 to 59 km/h.

**Part of that is the line, not the car.** The line search stops short at 16 of those 37 corners, at 10 circuits:
started there from an even curve instead, the same search finds a lap more than 0.02 s quicker on at least 7 of 8 draws.
With the quicker lap kept, on the finished start's lines, the 37 average 17 km/h too slow instead of 25. So they ask for
less downforce than the medians above. The season car's search [starts from both](season-car.md#changed-on-28-december).

At five circuits one corner makes at least 70% of the squared miss. Four are fast: Austin T4 (59 km/h too slow), Spa T10
(39), Madring T11 (36) and Interlagos T6 (11). The fifth is Montreal's T8, a chicane taken at 121 km/h (26 too slow).
Even the smoothest line between its white lines turns at 35 m, which at that speed needs a tyre grip of 2.6, where real
tyres have about 2. So the real cars must be using the kerbs.

The car isn't all of it. Refitted at each circuit it still misses by 9.3 km/h on the measured roads, and passes at 8 of
the 22. The rest is the line, the road and the model.

**Where the line search starts matters too.** It starts from the smoothest line through the road, which was solved only
once and hugs the inside of hairpins. Solved to the end, at Barcelona too, the car misses by 14.1 km/h instead of 15.3.
It is closer at 14 of the 22 circuits, short of the 16 needed. It passes at Interlagos and Las Vegas, and refitted at
each circuit it passes at 10 instead of 8. Shanghai's slow corners go from 15 km/h too slow to under 2. The finished
start is off by default, because it moves every published lap.

**The model's own clock doesn't prefer those lines, and its exits are why.** The same car is faster on them at only 9 of
the 22 circuits. Driven with each race's own measured battery, pedal and drivetrain losses, it is faster on them at 19
of 21 (15 needed, [Spielberg left out](#the-test)), by 0.6 s a lap on average. The default exits are too strong, so a
slow, tight hairpin costs the model too little.

**Qualifying carries over better on the measured roads, but short of the rule.** There Barcelona's qualifying car misses
by 14.3 km/h against its race car's 15.8. It is closer at 12 of the 21 circuits, where 15 were needed, and passes at
Mexico City and Spa. It does beat a car without downforce, at 19. On today's road it is closer than the race car at only
5. The two cars have nearly the same tyre grip (2.11 and 2.02) but not the same downforce: 3.9 m² from qualifying, 2.1
from the race. In corners over 160 km/h elsewhere, the first is 2 km/h too fast on average and the second 27 too slow.
Barcelona's race reads low because its field held back most in the fast corners: T9 was 20% slower than in qualifying,
T5 8%. One circuit doesn't pin down downforce.

**One car for every circuit is closer, but doesn't pass either.** Fitted to all the others at once, tyre grip comes out
at 2.18 and downforce at 2.5 m². In the race on the measured roads that car misses the circuit left out by 12.9 km/h,
against 15.3 for Barcelona's, and passes at Interlagos and Melbourne. It beats Barcelona's car at 14 of 22, where 16
were needed. Silverstone alone holds its downforce down: without it the rest give 3.0 m². On the finished start's lines
it does beat Barcelona's car at 16, just enough. There it misses by 11.7, passes at Las Vegas as well, and has a grip of
1.94 and 3.1 m². Fitted to qualifying instead, the one car has a grip of 2.23 and 3.2 m². It misses by 14.0 km/h against
14.3, beats Barcelona's qualifying car at 12 of 21, where 15 were needed, and passes only at Spa. All three drive the
lines found for Barcelona's car, not their own.

**Two predictions came out backwards.** On the measured roads, circuits given softer tyres don't need more grip (rank
correlation −0.38, where +0.36 was needed), and the car isn't too fast where the field held back most (−0.67). Both
follow corner speed: at fast circuits the field holds back more (0.85) and Pirelli brings harder tyres (0.55), and those
are the circuits where the car is short of downforce. At equal corner speed neither is larger than chance.

Every circuit's numbers are in [circuits.csv](circuits.csv).

### Which features, at which circuit

![Speed error by feature and circuit](circuits-features.png)

This is the race on the measured roads with the finished start, without slopes. A hairpin turns 130° or more below 110
km/h. A chicane has a bend the other way within 90 m.

- **Most right: the lowest speed in slow corners.** Of the 107 hairpins, chicanes and other slow corners, 65 are within
  5 km/h and 93 within 10. The furthest is Baku's T15, 32 too fast.
- **Top speed is close.** On each circuit's longest straight it is 7 km/h off (median), and within 1 at Baku, Melbourne,
  Mexico City and Miami. Madring is the furthest, 22 too slow.
- **Most wrong: corners over 160 km/h.** The car is too slow at 36 of the 37: by 51 km/h at Austin's T4, 45 to 53 at
  Lusail's T12 to T15 and 34 at the Hungaroring's T4. The exception is Sepang's T7, 1.5 too fast at 168 km/h.
- **Wrong almost everywhere: leaving slow corners.** 60 m after them the car is 28 km/h too fast. Driven with each
  race's own measured battery power, pedal and drivetrain losses it is 11 too fast.

### Where in each corner

![Where in the corner Barcelona's car goes wrong](circuits-slices.png)

Each corner is cut into 100 slices of 3 m, 150 m either side of its apex. This is the race on the measured roads.

- **Slow corners go wrong on the way out.** Under 120 km/h the lowest speed is right, but 60 m after the apex the model
  is 32 km/h too fast. Between 15 and 60 m after it, it is too fast at 96 of those 102 corners. Barcelona has the [same
  error at the same size](barcelona-exits.md), from the battery's power, the driver's pedal and the drivetrain's losses.
  All three are built, and off here.
- **Fast corners go wrong at turn-in.** Over 160 km/h the model is 25 km/h too slow between 60 and 15 m before the apex,
  and 17 at the apex. Drivers lose 45 km/h on the way in (median) and the model loses 90, more than they do at 36 of
  these 37 corners.
- **It arrives too fast.** At 100 m before the apex it is 13 to 20 km/h too fast in every group of corners up to 200
  km/h.

Each corner's errors are in [circuits-corners.csv](circuits-corners.csv), on each road and with the finished start
(`settled`), with the downforce its real speed asks for in the race and in qualifying (`inf` where even 8 m² isn't
enough).

## Known errors

- **Dips and slopes hurt at the flatter circuits.** Barcelona's nine corners lean in by 4.2% on average, worth about a
  tenth more cornering. With slopes on, the fit gives that to the road instead of the tyres (grip 1.63, was 2.02), and
  the car loses it wherever corners lean less: 6 to 8 km/h at Austin, Las Vegas, Madring, Miami, Monaco and Montreal.
  Zandvoort's corners lean 8.6% and its miss falls from 19.6 to 13.6.
- **About two thirds of that loss comes from fitting one circuit.** On practice's long runs, with the battery and pedal
  measured there, slopes cost a car fitted to Barcelona alone 3.4 km/h at those six circuits. They cost a car fitted to
  the other eight circuits 1.1. That car is closer with slopes at 4 of the 9, where 8 were needed, though its average
  miss falls from 9.4 to 8.9. Fitted to the nine races instead, it is also closer at 4, and the average gets worse, from
  12.5 to 14.2. So slopes stay off.
- **The model seems to give steep banking too much.** With slopes on, that car goes from 11 km/h too slow at Zandvoort
  to 7 too fast. The shared grip falls to make up for it, and the six flatter circuits go from 1.5 too fast to 2.8 too
  slow. Why hasn't been traced.
- **How much of the kerbs drivers use isn't known.** The model stays 0.3 m inside the white lines, and has no kerbs or
  track limits. The feed can't show what drivers do, since it [puts every car on one line](#data-checks). A metre of road
  past the white lines would be enough at 11 of the 12 corners where [the season car](season-car.md#what-was-checked) is
  furthest too slow. A better line is enough at 4 of them.
- **Lap times aren't scored.** On the measured roads the model's race lap is 1.4 s slow (Lusail) to 9.4 s fast (Sepang).
  It doesn't have traffic, tyre saving or each race's energy limit. With each race's own measured driving, on the
  finished start's lines, the median lap goes from 4.1 s too fast to 1.6.
- **The line depends on where its search starts.** The search moves one point at a time and stays near its start. The
  same car's laps from the two starts differ by 0.2 s at the median circuit and 1.6 s at Spielberg. From an even curve
  it finds a quicker line at [16 of the 37 fast corners](#result), and at [Barcelona's T14](barcelona-whole-model.md).
  The season car's search joins the two. It still stops 0.5 to 1.6 s short of what [moving the whole line at
  once](line-search.md) finds.
- **Some corners are out of reach.** With Barcelona's tyre grip, 21 of the 179 corners ask for more than 6 m² of
  downforce, 18 of them hairpins, chicanes or other slow corners. With the finished start 16 do. One is Zandvoort's T3,
  whose 18% banking these roads leave out, and one is Montreal's T8. The other 14 haven't been traced.
- **Five roads had one width almost all the way round** in these runs: Baku, Las Vegas, Lusail, Monaco and Singapore.
  Monaco's kerbs have been measured since, on a quarter of the lap, and Baku, Singapore and part of Las Vegas [from
  satellite photos](#three-street-circuits-from-satellite-photos). At Baku's T15 the car is 26 km/h too fast, the most of
  any corner on the measured roads. The road there was taken as 13 m wide, and it is about 9. The season car leaves Baku,
  Las Vegas and Singapore out of its fit.
- **Fourteen measured roads sat 1 to 6 m out of place** in these runs, Monza's the furthest. They [have been moved
  since](#where-the-roads-sit). The model got their shape right to about 0.1 m either way.
- **The line search's corner speeds depend on where its control points start** in these runs. Slide them 6 to 16 m along
  Monza's, Yas Marina's or Austin's road, with nothing else changed, and corner speeds change by 1.8 to 5.8 km/h
  typically, and by up to 16 at one corner (Monza's T11). Moving the road does no more (2.0 to 5.0), because it slides
  them too. [A steadier search](line-search.md) has been built since. It changes them by 0.1 to 0.7 typically, and nothing
  on this page uses it yet.

## What is in

| Part | Source |
|---|---|
| Lap length, wing-opening lines, zone ends | The FIA's circuit map for each race. Only the numbers are kept here, in `core/circuits_2026.toml` |
| Overtake's Detection and Activation Lines, the most energy a lap may recover | The FIA's circuit map and power unit information for each race, in the same file. Spielberg's are in `core/rules_2026.toml` |
| Road width, 16 circuits | [TUMFTM racetrack database](https://github.com/TUMFTM/racetrack-database) |
| Road width, one figure all round | Published: Las Vegas 13 m ([the FIA's list of licensed circuits](https://www.fia.com/sites/default/files/circuits_fia20260331_0.pdf)), Lusail 12 m, [Madring](https://www.madring.com/en/circuit) 12 m. The median of what photos show: Baku 11.2 m, Miami 11.9 m, Monaco 9.5 m from kerb to kerb, Singapore 13.8 m |
| Corner positions at Madring and Sepang | The FIA map; no other source has them |
| Tyre compounds, lowest running pressures, camber limits | Pirelli's sheet for each race, published by the FIA: `core/tyres_2026.csv` |

Zones are measured from the corner before, so they don't depend on where a session's laps start. Barcelona and Spielberg
keep their own zones. Laps on wet tyres don't count as green.

## A page for each race

Besides Barcelona and Spielberg, 16 races pass the data checks and have a full page. On those, every driver laps in
[their own car](car-profiles.md), on the measured roads, and nothing about the simulated cars is fitted to the race. A
driver's part comes from qualifying at the other circuits, and race pace is 90% of the qualifying grip, which hasn't been
tested on these cars.

Tyre grip is then 1.66 to 1.80 at every circuit. The middle car misses the field's corner speeds by 8.7 km/h on
average. A car fitted to each race alone misses by 13.5, trades grip for downforce freely and ends far outside the
[published ranges](barcelona-road.md#published-ranges-for-grip-and-downforce) at most circuits. The middle car is closer
at 14 of 16. This isn't a test: 2026's races had all been read before these cars were put together.

| Race | Drivers' downforce [m²] | Middle car's miss [km/h] | Miss of a car fitted to this race [km/h] | Simulated lap against the fastest race lap, middle driver [s] |
|---|---|---|---|---|
| Melbourne | 2.7 to 3.1 | 8.7 | 16.2 | 0.1 quicker |
| Shanghai | 3.5 to 4.0 | 7.7 | 8.6 | 1.7 quicker |
| Suzuka | 2.9 to 3.4 | 9.0 | 11.6 | 1.0 slower |
| Miami | 2.9 to 3.3 | 7.3 | 8.9 | 3.3 quicker |
| Montreal | 3.0 to 3.4 | 4.5 | 18.5 | 0.5 quicker |
| Monaco | 2.9 to 3.3 | 9.3 | 12.8 | 2.6 quicker |
| Silverstone | 3.0 to 3.4 | 11.3 | 18.6 | 0.1 slower |
| Zandvoort | 3.1 to 3.5 | 18.3 | 13.5 | 0.1 quicker |
| Madring | 2.8 to 3.2 | 9.0 | 29.7 | 1.1 quicker |
| Baku | 2.6 to 3.1 | 8.9 | 13.9 | 2.7 quicker |
| Singapore | 2.9 to 3.3 | 8.4 | 12.8 | 4.2 quicker |
| Austin | 2.9 to 3.5 | 7.2 | 7.1 | 1.8 quicker |
| Mexico City | 2.9 to 3.3 | 3.8 | 7.3 | 1.8 quicker |
| Las Vegas* | 3.0 to 3.4 | 12.2 | 18.2 | 2.4 quicker |
| Lusail | 3.5 to 4.2 | 7.7 | 11.1 | 1.5 slower |
| Yas Marina | 3.1 to 3.5 | 5.8 | 7.4 | 0.4 slower |

\* Las Vegas's road width is a guess past T3.

The simulated laps are for comparing drivers. They copy the battery power used in practice, so the battery doesn't balance
over a lap. Wheel loads, grip used and brake heat are on Barcelona's page only.

## Data checks

18 of the 23 races pass every gating check.

| Race | What fails |
|---|---|
| Hungaroring | **Don't use the race.** 57% of its fast speed samples repeat the one before, and its positions freeze. The test below uses second practice; one car's positions also freeze in third practice and qualifying |
| Sepang | Only 56% green laps: it was wet. Two cars have a tyre change without a pit stop |
| Monza | The speed feed misses the second chicane for four cars (Gasly, Colapinto, Albon, Sainz) on 35-77% of their laps, so those laps come out 2-3% long |
| Spa | One pit stop too few for Antonelli; the soft tyre's wear is too uncertain |
| Interlagos | Only 56% green laps: it rained |

**The position feed puts every car on one line.** In the races 90% of the positions are within 0.09 m of the same line, at
every circuit. Real cars differ by metres when they pass, defend or run wide. So the feed says where a car is along the
lap, never how far across the road, and its line isn't the drivers'. At Melbourne's T6 it runs along the outside of the
road, and at Shanghai's T16 a car on it would pull 5.5 g.

**The speed feed runs about 0.09 s behind the positions**, from 0.05 (Montreal) to 0.21 (Suzuka). That is 5 m at 200
km/h. It is off everywhere but Monaco, where the positions are rebuilt from the speeds. Nothing here is corrected for it.

At two circuits that line has a fault of its own, though they pass every check:

- **Shanghai's follows the middle of the road**, 0.2 m off it, where the others run 0.9 to 3.7 m to one side. Its
  positions also jump: between two samples they typically move 26% more or less than the car's speed says, where 4 to 7%
  is normal.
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

The centre of the road is the FIA map's, scaled to the official lap length. At Baku, Singapore and Las Vegas it isn't
scaled, because the photos put the map's own size within 0.15% of the ground. At Yas Marina and Mexico City the scaled
map is 0.60 and 0.24% larger than OpenStreetMap's circuit, so it is taken down to that size (laps of 5,249 and 4,293 m).
On Singapore's approach to T1 the centre is the photo's, up to 4.5 m from the map's. White lines were found on public
aerial photos unrolled along it. At Barcelona the finder lands 0.46 m (left) and 0.63 m (right) RMS from the
hand-checked edges. Shadows, pit roads and walls were patched by eye.

| Circuit | Width: median, 5-95% [m] | From | Climb [m] | Steepest cross-slope |
|---|---|---|---|---|
| Zandvoort | 12.1, 8.8-14.9 | Photo | 9 | 31% |
| Spa | 9.9, 9.2-14.6 | Photo | 102 | 8% |
| Spielberg | 11.6, 11.4-12.2 | Photo | 64 | 10% |
| Austin | 14.0, 12.8-18.1 | Photo | 31 | 8% |
| Miami | 12.0, 9.8-15.2 | Photo | 4 | 4% |
| Montreal | 9.5, 8.8-13.1 | Database | 5 | 3% |
| Monaco | 9.3, 8.4-10.6 | Kerbs on 792 m of photo. The runs above had 9.5 all round | 42 | 9% |
| Las Vegas | 13.0, 13.0-15.1 | Satellite photos on 11% of the lap, the FIA's 13 m elsewhere | 17 | 5% |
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
| Baku | 11.2, 8.2-20.2 | Satellite photos, 61% of the lap. 7.6 from T8 to T11 is published ([Tilke](https://tilke.de/portfolio/baku-f1-city-circuit/)) | | |
| Singapore | 13.8, 9.5-16.8 | Satellite photos, 50% of the lap | | |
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
published figure. **Las Vegas's heights are misplaced:** they were read 4 m to the side of the road's middle on average,
and 8 m at worst, on an older fit of the map that came out 0.44% too large. The tests with slopes above used them. The
season car has no slopes.

### Where the roads sit

A road's shape and width don't say where it lies under the timing feed's positions. The first placement was up to 6 m out,
for three reasons: the fit of the FIA map to the cars' line stopped early (Monza was still 4.7 m short), nothing placed a
road again after its photo was read, and the two maps above were too big. Three clues now place each road:

- **The cars' line**, across the road all round the lap: the road's middle plus a fitted share of its racing path.
- **The timing lines**, along the lap: when the feed has a car crossing the lines drawn on the FIA map, against when timing
  has it there, once one delay per circuit is taken out.
- **The pit lane**, across it: cars at the limiter against OpenStreetMap's pit lane, its circuit laid on the road by shape.

Each clue counts by how well it agrees with the others over all circuits. Only positions and clock times go in, never
the model's speeds. A road moves only when the answer is over 1 m and over twice its own error. Barcelona's was checked
by hand and stays; it asks for 0.4 m.

| Circuit | Moved [m] | Pit lane off [m] | Timing lines off [m] |
|---|---|---|---|
| Monza | 5.7 ± 0.6 | 0.7 → 0.2 | 7.4 → 2.5 |
| Yas Marina | 5.2 ± 1.0 | 2.7 → 0.2 | 1.2 → 0.3 |
| Miami | 3.7 ± 0.9 | 2.3 → 0.1 | 0.6 → 1.8 |
| Austin | 3.5 ± 0.7 | 0.8 → 0.3 | 0.7 → 1.0 |
| Interlagos | 3.1 ± 0.4 | 2.1 → 0.1 | 1.7 → 4.3 |
| Suzuka | 2.5 ± 0.5 | 2.5 → 0.5 | 2.1 → 0.4 |
| Mexico City | 2.1 ± 0.5 | 0.3 → 0.6 | 1.6 → 0.0 |
| Melbourne | 1.8 ± 0.5 | | 1.1 → 2.1 |
| Singapore | 1.7 ± 0.4 | | 1.3 → 0.5 |
| Spa | 1.5 ± 0.5 | 0.5 → 0.1 | 0.5 → 0.6 |
| Silverstone | 1.5 ± 0.5 | | 1.7 → 1.4 |
| Sepang | 1.4 ± 0.6 | 1.5 → 0.2 | 3.7 → 2.9 |
| Spielberg | 1.4 ± 0.5 | | |
| Monaco | 1.0 ± 0.3 | | 2.6 → 1.9 |

The other nine ask for 0.4 to 1.4 m, too little or too uncertain to act on, and stay where they are.

**Checks.** The rubber on the aerial photos, which no clue uses, is darker under the cars' line after the move at all
nine of these circuits that have one, and darker than after most moves of the same length in other directions. Each clue
was also left out and predicted from the others: pit lanes go from 1.42 m off to 0.93. Timing lines hardly improve, from
2.34 to 2.23, and they still disagree by 2.5 to 4.3 m at Interlagos, Sepang, Montreal and Monza. Why isn't known.

**Still from the old places:** the season car and its races. The straight-mode zones, which every page uses, were read
off the old placement too, and sit up to 13 m out along the lap at Yas Marina. At the three circuits tested that changes
a lap by less than 1 ms and no speed by more than 0.6 km/h, so they were left.

### Three street circuits from satellite photos

No drawing or press figure was found that gives the race road's width along the lap at Baku, Singapore or Las Vegas. The
FIA's list of licensed circuits has one "reference width" for each: 9, 9 and 13 m. At 15 circuits whose width along the
lap is known here, that figure is typically 1.3 m from the median.

So both edges were read by eye on dated satellite photos (Esri's World Imagery archive), always as a pair on the same day.
The edge is the painted race line where one shows, else the race barrier's inner face, else the edge of the tarmac or the
street's kerb. Only the numbers are kept. The photos stay with Esri.

| | Baku | Singapore | Las Vegas |
|---|---|---|---|
| Photos | October and March 2025, 2023 and 2021 | May 2025, August 2022, February 2018 | September 2025 |
| Lap with both edges read | 61% | 50% | 11%, from after the last corner to just before T4 |
| Corners read at the corner itself | 9 of 20, and T9 and T10 are published | 8 of 19 | T1 to T3, of 17 |
| The rest | Filled in between, and the published 7.6 m past the old town | Filled in between | The FIA's 13 m |
| Average width [m] | 12.2 | 13.5 | 13.9 where read |
| Second reading on another photo: average, typical difference [m] | +0.7, 1.0 | +0.2, 0.7 | -0.1, 0.3 |

- **How good the readings are.** In 12 stretches of Melbourne picked at random, 35 readings made before the measured road
  was opened were 0.25 m narrow on average and 0.7 m off typically, with 34 within 1 m. A flat 12 m is 1.7 m off there.
- **How good the filled parts are.** Hidden and filled in the same way, the corners of ten measured circuits come out 0.7 m
  off typically, with 92% within 1 m. Interlagos is the worst, at 1.2 m.
- **Baku's streets were rebuilt between 2023 and 2025**, so only the 2025 photos count wherever the road changed. After T12
  it is about 8 m wide. The avenue after T16 is 20 m.
- **Baku may still read 1 to 2 m wide at some corners.** Going from one side of the road to the other, the cars leave
  4.0 m of it unused, not counting the avenue. At ten measured circuits they leave 2.4 m on average (-0.3 to 3.4), and at
  Singapore 2.9. Between T4 and T6 at Baku no photo shows both race edges.
- **Las Vegas needs a photo from race week.** Its build starts in September, and the closest photo, from 12 September 2025,
  shows race paint or walls on both sides only from after the last corner to just before T4. Past that only the everyday
  kerbs show, and the race road is narrower than those.
- **The new roads fit the cars better.** The cars' own line, which wasn't used to read the widths, is over a white line on
  0, 7 and 2% of the lap at Baku, Singapore and Las Vegas. On the guessed roads it was 1, 10 and 4%.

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
only 11 circuits (9 in the second run). If that is because the model leaves slow corners too fast, driving both sets of
lines with each race's own [battery power, pedal and drivetrain losses](barcelona-exits.md) should put the finished
start ahead at 16 or more.

**Spielberg no longer counts in that check.** Its battery use is kept for S9's next test there, and this bench shouldn't
have read it. It was read twice on 23 December: by this check, which gave only lap times, and by a one-off script that
also saved modelled speeds along its corners. The bench now leaves it out, so the check covers 21 circuits and needs 15.

**These laps had been read before.** The results above are from the second run, on 28 December. The first, on 23
December, gave 2 passes on the measured roads and 4 with the finished start, and there the measured road passed rules 2
and 3. Faults in the code were fixed in between, and no rule changed. The main one let the line leave the road wherever
the timing feed's path did: at every circuit but Shanghai, for 5% of the lap on average and by up to 5.7 m, at Monza.
Every line now stays inside the white lines. The heights and slopes also sat up to 14 m along the lap from their place,
and past Suzuka's T9, where the track crosses itself, the road's edges were read off the wrong pass.

## Still to do

- **Measure how far over the white lines drivers go**, from the rubber on the aerial photos, at the corners where [the
  season car](season-car.md#where-it-still-goes-wrong) is furthest too slow.
- **Find why the model gives steep banking too much.** Slopes stay off until they help at circuits the car hasn't seen.
- **Switch the roads on.** They are off by default, because Barcelona's car doesn't fit them. The season car does.
- **Test [every driver's own car](car-profiles.md) at race pace**, on a race that hasn't been read.
- Engine-part use and penalties for each race, from the FIA's documents.
- Laps with car damage, which still count as green.
- One shared record of the car on each lap, which every model reads.
- The synthetic S9 test at every circuit.
- Heights at the 13 circuits without them, Las Vegas's heights again, and its race road past T4.
