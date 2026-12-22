# Parc fermé site layout

[Find a session](https://raahimnawaz.github.io/parc-ferme/#sessions) ·
[Barcelona](https://raahimnawaz.github.io/parc-ferme/2026/07-barcelona-grand-prix-race/) ·
[Austria](https://raahimnawaz.github.io/parc-ferme/2026/08-austrian-grand-prix-race/)

## Finding a race

Four pages cover the whole site: **Races** (the homepage), **Season**, **Car** and **Model**. Their row scrolls away on a
race page, where the race's own two rows stay.

The homepage features the latest published session. Its circuit outline comes from the debrief geometry. Below it,
the season grid lists all 23 races of 2026 and marks those not built yet. Each already has its page, at the URL its
debrief will take, with every tab planned. The archive below that lets you combine a season, circuit, session type and search terms.
Filter selections survive reload in the URL. The logo returns home and the event name opens the season grid.

Each session gets a stable year, round and event URL. The overview shows the classification, gaps, laps
and tyre stints. Select a driver to inspect their race. Select a tyre segment to inspect the first recorded
lap in that segment. Unclassified entries keep their reported status. Missing tyre information leaves a gap.

## Where the tools belong

Anything about one race goes on that race's page. Anything true of the whole season gets one page for the site.

| Site page | Tabs |
|---|---|
| Races | The season grid and the session archive |
| Season | Stats (not a roadmap step yet), Teams (S12), Drivers (S14, S16), Forecast scores (S19, S21). None built yet |
| Car | The CFD study car. It is one car with one wing setup, so it is the same at every race |
| Model | Steps S1–S21, with their tests and status. A short form of the README's roadmap |

Every race page lists the same 18 tabs in the same order:

| Section | Question | Built | Planned |
|---|---|---|---|
| Weekend | What will happen, and in what conditions? | | Forecast (S19–S21), Qualifying (S14), Weather (S11), Circuit (S10) |
| Race | What happened and when? | Overview, Driver timeline, Race pace, Profiles | Strategy (S19) |
| Telemetry | What did the car do here? | Lap analysis, Car systems, Tyres & brakes, Fuel & acceleration | |
| Simulation | What could happen under different assumptions? | Car model, Optimal lap (S8, S9) | Detailed lap (S15) |
| Validation | Where can I trust the model? | Model health, Braking study | |

S13, S16, S17 and S18 add to tabs that already exist. A planned tab is dimmed, with a hollow ring. It says what it will
show, the step it waits for and the test that step must pass. It never shows a made-up chart. A tab built only at
Barcelona is planned at the other races.

The section row stays the same size as new circuits arrive. A second row shows the tools in
one section and becomes a selector on phones. Each section remembers its last tool while the page is open.
The shared selection follows the driver where data permit. Lap analysis and Car systems also pass the
fastest or typical choice and a pinned distance between them. A typical trace in Lap analysis can be a
composite. Car systems always uses a single representative lap.

## Adding a circuit or tool

- Generate the debrief only after the data checks pass. The archive reads session metadata and compact
  circuit outlines. It never embeds lap telemetry. Duplicate session paths fail before the build clears the
  previous site. An archive test covered 360 synthetic entries across three seasons, 24 circuits and five
  session types. These test entries stay out of the published archive.
- Tabs are registered in `site/plan.py`. `render.page` shows a tab's panel when its data is there, and the planned
  panel when it isn't. Keep a tab's key: links use it. `#ws=cfd` links still work and open the Car page.
- A session without team-specific replay calibration can still offer race results, the driver timeline,
  measured lap comparisons and the field model. Barcelona has 12 built tabs and Austria eight. Car systems,
  Tyres & brakes, Profiles and Optimal lap currently require the Barcelona analysis.
- Load the selected driver's fuel trace, lap maps and systems data on demand. `debrief.json` stays
  out of the published site, because no page loads it and it is half of each race's size. Barcelona still
  embeds the lap comparison, replay and stint data. Split these by tool and driver as they grow.
- Keep model comparisons in Validation and link to them beside the corresponding estimate. Mark which
  channels are measured, reconstructed or simulated. State what was available at forecast time.
  A synthetic recovery score cannot establish the real tyre forces or temperatures.
- Before adding championship tables, use official season-wide results including missing rounds. The calendar in
  `site/plan.py` comes from Jolpica's schedule. The next season needs its own.
