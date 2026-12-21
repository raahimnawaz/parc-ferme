# Parc fermé site layout

[Find a session](https://raahimnawaz.github.io/parc-ferme/#sessions) ·
[Barcelona](https://raahimnawaz.github.io/parc-ferme/2026/07-barcelona-grand-prix-race/) ·
[Austria](https://raahimnawaz.github.io/parc-ferme/2026/08-austrian-grand-prix-race/)

## Finding a race

The homepage features the latest published session. Its circuit outline comes from the debrief geometry.
The archive below it lets you combine a season, circuit, session type and search terms. Filter selections
survive reload in the URL. The logo returns home and the event name opens the archive.

Each session gets a stable year, round and event URL. The overview shows the classification, gaps, laps
and tyre stints. Select a driver to inspect their race. Select a tyre segment to inspect the first recorded
lap in that segment. Unclassified entries keep their reported status. Missing tyre information leaves a gap.

## Where the tools belong

| Section | Question | Available now | As the roadmap grows |
|---|---|---|---|
| Race | What happened and when? | Overview, Driver timeline, Race pace, Profiles | Pit stops, traffic, pace swings and incidents |
| Telemetry | What did the car do here? | Lap analysis, Car systems, Tyres & brakes, Fuel & acceleration | Individual line estimates, confidence bands and sensor coverage |
| Simulation | What could happen under different assumptions? | Car model, CFD | Optimal laps, next-lap prediction, race strategy and pre-race forecasts |
| Validation | Where can I trust the model? | Model health, Braking study | Corner investigations, error by circuit, calibration and forecast scores |

The section row stays the same size as new circuits arrive. A second row shows the available tools in
one section and becomes a selector on phones. Each section remembers its last tool while the page is open.
The shared selection follows the driver where data permit. Lap analysis and Car systems also pass the
fastest or typical choice and a pinned distance between them. A typical trace in Lap analysis can be a
composite. Car systems always uses a single representative lap.

## Adding a circuit or tool

- Generate the debrief only after the data checks pass. The archive reads session metadata and compact
  circuit outlines. It never embeds lap telemetry. Duplicate session paths fail before the build clears the
  previous site. An archive test covered 360 synthetic entries across three seasons, 24 circuits and five
  session types. These test entries stay out of the published archive.
- Add a tool to the section registry in `site/render.py` and gate it on the data its panel needs.
  Use its existing workspace key for deep links. Desktop and mobile share the same registry.
- A session without team-specific replay calibration can still offer race results, the driver timeline,
  measured lap comparisons and the field model. Barcelona has 11 workspaces. Austria has eight. Car systems,
  Tyres & brakes and Profiles currently require the Barcelona analysis.
- Load the selected driver's fuel trace, lap maps and systems data on demand. The complete downloadable
  debrief stays alongside the page for reproducibility. Barcelona still embeds the lap comparison, replay
  and stint data. Split these by tool and driver as they grow.
- Keep model comparisons in Validation and link to them beside the corresponding estimate. Mark which
  channels are measured, reconstructed or simulated. State what was available at forecast time.
  A synthetic recovery score cannot establish the real tyre forces or temperatures.
- Before adding championship tables, use official season-wide results including missing rounds. Before
  listing future races, add a schedule source with a clear distinction between scheduled and published
  sessions. Current navigation only lists published debriefs.
