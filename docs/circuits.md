# Every circuit

What the lap model has for each 2026 circuit, where it came from, and what is missing. As of 2026-12-23 the track builds
at all 23 races. **The model has not been tested on the new circuits yet.**

## What is in

| Part | Source |
|---|---|
| Lap length, wing-opening lines, zone ends | The FIA's circuit map for each race. Only the numbers are kept here, in `core/circuits_2026.toml` |
| Road width, 16 circuits | [TUMFTM racetrack database](https://github.com/TUMFTM/racetrack-database) |
| Road width, one figure all round | Published: Baku 13 m, Lusail 12 m, [Madring](https://www.madring.com/en/circuit) 12 m. Assumed: Singapore and Las Vegas 12 m. **Placeholders: Miami 12 m, Monaco 10 m** |
| Corner positions at Madring and Sepang | The FIA map; no other source has them |

Zones are measured from the corner before, so they don't depend on where a session's laps start. Barcelona and Spielberg
keep their own zones and their laps are unchanged. Laps on wet tyres no longer count as green.

## Data checks

17 of the 23 races pass every gating check. The lap-distance check now compares with the driven line, not the road centre;
only eight races were re-run after that change.

| Race | What fails |
|---|---|
| Hungaroring | **Don't use the race.** 57% of its fast speed samples repeat the one before, and its positions freeze. Practice and qualifying are clean |
| Melbourne, Sepang, Mexico City | Pit entries don't match tyre changes |
| Spa | One pit stop too few for ANT; the soft tyre's wear is too uncertain |
| Interlagos | Only 56% green laps: it rained |

Monaco's race positions stop after six and a half minutes, so its cars are placed by speed along second practice's line.

## Roads measured from public photos

White lines found on aerial photos unrolled along the FIA map's centre. At Barcelona the finder lands 0.46 m (left) and
0.63 m (right) RMS from the hand-checked edges. Shadows, pit roads and walls were patched by eye.

| Circuit | Median width [m] | 5-95% [m] |
|---|---|---|
| Zandvoort | 12.1 | 8.8-14.9 |
| Spa | 9.9 | 9.2-14.6 |
| Monza | 9.6 | 8.5-12.0 |
| Spielberg | 11.6 | 11.4-12.2 |
| Interlagos | 12.9 | 9.4-16.4 |
| Suzuka | 10.0 | 8.9-15.9 |
| Miami | 12.0 | 9.8-15.2 |

These are in the data folder (`geo/road/*_final.npz`) and **the model doesn't read them yet**.

## Still to do

1. Write each road as `roads/road_<circuit>.csv` in the data folder, and replace the Miami and Monaco placeholders.
2. Photos: Austin and Las Vegas are part-fetched. Melbourne's strip lies on the wrong streets. Monaco's photo shows the
   everyday road, not the race barriers.
3. Heights: fetched for Zandvoort and Monaco, not checked. Montreal's file covers a tenth of the lap; try the 2023 one.
4. Run Barcelona's car, unchanged, on every new circuit and record the misses.
5. Tests for `circuits_2026.toml`.
