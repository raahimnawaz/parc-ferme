# A session, four sections and a shared selection

[Try the Barcelona navigation](https://raahimnawaz.github.io/parc-ferme/2026/07-barcelona-grand-prix-race/?layout=preview#ws=systems&driver=HAM&lap=typical).
The preview uses the existing workspaces and data. **Exit preview** restores the single row of tabs.

## Where each tool belongs

| Section | Question | In the preview | As the roadmap grows |
|---|---|---|---|
| Race | What happened and when? | Driver timeline, Race pace, Profiles | Race overview, pit stops, traffic and incidents |
| Telemetry | What did the car do here? | Lap analysis, Car systems, Tyres & brakes, Fuel & acceleration | Individual line estimates, confidence bands and sensor coverage |
| Simulation | What could happen under different assumptions? | Car model | Replay, optimal lap, next-lap prediction, race strategy and pre-race forecasts |
| Validation | Where can I trust the model? | Model health | T1 and T9 investigations, held-out errors by corner, coverage and forecast scores |

## How to move through it

Keep the session visible at the top. Select it to open the session list. The four section buttons stay
in place. The second row shows tools for one section and becomes a selector on smaller screens.
Each section remembers its last tool while the page is open. The preview shares the driver across Driver
timeline, Lap analysis and Car systems and keeps the fastest or typical choice between the latter two.
Typical in Lap analysis can be a composite, while Car systems uses a single representative lap.

## Next changes to try

1. Open a race on a compact overview of the finishing order, stint changes and biggest pace swings.
   Selecting a driver should open their timeline. Keep direct links to individual tools.
2. Make the lap number, stint and track location shareable. Clicking a Turn 1 braking event should open
   Car systems at that event. If a lap lacks coverage, say which data are missing and offer supported
   laps instead of silently switching to one.
3. Keep the measured trace visible when comparing a reconstruction with an ideal lap or a forecast.
   Identify which inputs were observed and when. Show uncertainty and the relevant failed check beside
   each estimate, with a link to its validation details.
4. Load only the active tool’s data and the selected cars. Add season and circuit filters to the session
   list as more races become available. Keep corner investigations inside Validation so adding a circuit
   never adds a new top-level tab.
