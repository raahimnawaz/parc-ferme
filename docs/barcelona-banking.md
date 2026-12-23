# Barcelona's banking, measured

Every corner at Barcelona leans into the turn, by 1.3% to 5.5%. The lap model treats the track as flat. Nothing in the
model uses these numbers yet.

| Corner | Banking [%] | 2008–2011 survey [%] | Speed left over once grip is refitted [km/h] |
|---|---|---|---|
| T1 | 5.5 | 5.6 | +4.6 |
| T2 | 3.5 | 4.1 | +2.6 |
| T3 | 2.5 | 2.7 | −1.5 |
| T4 | 4.6 | 5.0 | +3.6 |
| T5 | 5.2 | 5.7 | +1.8 |
| T6 | 1.3 | 1.5 | flat out |
| T7 | 4.6 | 5.1 | +2.0 |
| T8 | 2.9 | 3.2 | −1.7 |
| T9 | 3.4 | 3.5 | +0.5 |
| T10 | 1.6 | −0.3 | −2.6 |
| T11 | 4.6 | 4.9 | −5.1 |
| T12 | 4.6 | 4.9 | +2.0 |
| T13 | 3.6 | 3.5 | +1.3 |
| T14 | 3.6 | 4.0 | +1.0 |

Banking is the mean over the part of the corner with at least half its peak curvature. The profile every 2 m is in
[barcelona-banking.csv](barcelona-banking.csv): positive means the left side is higher.

## How it was measured

- **Heights:** 438,393 cells of the 0.5 m ground model from the Institut Cartogràfic i Geològic de Catalunya (ICGC),
  flown 2021–2023, CC BY 4.0, read from its public map service.
- **Track position:** the centreline is mapped by OpenStreetMap contributors (ODbL). It matches the surveyed centreline
  the model uses to 0.44 m (median). Aerial photos show the sections on the asphalt at every corner.
- **Slope:** at each point, a surface fitted to the cells within 4 m either side and 5 m along.

## How far to trust it

- The cells sit 1.4 cm (median) from the fitted surface.
- Moving the sections 1 m sideways, or making them 3 or 5 m wide each side, changes a corner by at most 0.12 points.
- A separate survey from 2008–2011, on a 2 m grid, agrees within 0.6 points everywhere but T10, where the layout has
  changed since. T10's mapped centreline also has a kink, so it is the least certain.
- The survey is older than the 2026 race. No resurfacing since 2018 was found, but that isn't proof there was none.

## What it does to the lap

With the line and the car held fixed, the measured banking takes **2.27 s** off the 78.1 s race lap (1% in every corner
takes 0.60 s in the same calculation). Half a point more or less everywhere moves that by 0.30 s.

Most of this is already hidden in the fitted grip: 6.8% less tyre grip gives the flat model's lap time back. What a
single grip number can't absorb is the difference between corners, the last column above: the flat model is too slow
through T1 and T4 and too fast through T11, relative to a banked one. Whether that lowers the misfit against real corner speeds
has not been tested, and the racing line was not searched again.

The calculation gives each point the curvature at which a flat road would have the same corner-speed limit. It is exact
at the limit and approximate under braking and power.
