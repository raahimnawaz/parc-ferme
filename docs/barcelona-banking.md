# Barcelona's banking, measured and tested

Barcelona's corners lean into the turn by 1.3% to 5.5%. The lap model can now drive over that (`banking=True` on
`circuit_model` and `grip.analyse`), but it stays **off**: with grip refitted, it predicts corner speeds it wasn't fitted on
less well than the flat track does.

| Corner | Banking [%] | 2008–2011 survey [%] |
|---|---|---|
| T1 | 5.5 | 5.6 |
| T2 | 3.5 | 4.1 |
| T3 | 2.5 | 2.7 |
| T4 | 4.6 | 5.0 |
| T5 | 5.2 | 5.7 |
| T6 | 1.3 | 1.5 |
| T7 | 4.6 | 5.1 |
| T8 | 2.9 | 3.2 |
| T9 | 3.4 | 3.5 |
| T10 | 1.6 | −0.3 |
| T12 | 4.6 | 4.9 |
| T13 | 3.6 | 3.5 |
| T14 | 3.6 | 4.0 |

T11 is left out: it is the slight left where the road rolls over from T10's lean to T12's, and is close to level.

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

With the line and the car held fixed, the banking takes **2.42 s** off the 78.1 s race lap (1% in every corner takes
0.64 s). Half a point more or less everywhere moves that by about 0.33 s. 7.2% less tyre grip gives the flat lap time back, so the
fitted grip already hides most of it.

## The test

**Superseded in part, 2026-12-23.** This test ran on a road that was [laid in the wrong place](barcelona-t1-error.md), which is what makes T1 too fast. With the road moved and dips included, adding banking no longer hurts: the miss goes from 5.56 to 5.40 km/h on unseen drivers and from 6.82 to 6.48 on final stints. That is better on only 3 and 6 of 8 draws, so its own gain is not established.

The flat and the banked car were each refitted to the race's training laps, then scored on nine corner speeds from six
drivers and from final stints kept out of the fit, over eight draws of the line search. The rule was set before the first run:
on its own line the banked car had to lower the mean error in both holdouts and win at least six of eight draws in each,
and be no worse on a shared line.

| RMS miss [km/h], mean of 8 draws | Unseen drivers | Final stints | Draws better than flat |
|---|---|---|---|
| Flat | 6.40 | 8.14 | |
| Banked, on the line searched for it | 7.73 | 9.00 | 0 and 2 of 8 |
| Banked, on the flat car's line | 6.96 | 8.54 | 0 and 0 of 8 |
| Same average banking in every corner | 6.40 | 8.14 | no difference |

**It misses.** The last row is the control: even banking is the same as more grip, so the refit absorbs it. The loss comes from
how banking differs between corners.

| Miss on unseen drivers [km/h] | T1 | T3 | T4 | T5 | T7 | T9 | T10 | T12 | T14 |
|---|---|---|---|---|---|---|---|---|---|
| Flat | +9.5 | −1.8 | −4.5 | −5.3 | +4.9 | −1.4 | −3.7 | −6.8 | −10.3 |
| Banked, same line | +11.5 | −4.0 | −3.1 | −4.4 | +4.6 | −1.1 | −8.1 | −6.9 | −9.3 |

Five corners get slightly better. T1, T3 and T10 get worse, and T1 and T10 carry most of the loss:

- **T1** has the most banking, and the flat model was already 9.5 km/h too fast there
  ([its own error](barcelona-t1-error.md)). Banking adds to an error it didn't cause.
- **T10** has little banking, so the lower refitted grip slows it. Its survey is also the least certain.

This doesn't say the banking is wrong. It says the model has larger errors at single corners, and that the flat track was
hiding part of them. Corners were not dropped after seeing the scores. Run it again once T1 is explained:
`python -m parc_ferme.bench.banking OUT`.
