# Why the model is too fast out of Barcelona's corners

The model floors the throttle as soon as the tyres allow, gives every exit the full 350 kW of battery, and loses too little
power on the way to the road. Real cars do none of these. Putting all three right cuts the speed miss 100 m past the apex
from **33.6 to 9.8 km/h** on drivers the fit never saw. The parts are all options that stay off for now.

## What real cars do

The laps scored are race laps. Qualifying (29 laps within 0.5% of each driver's best) shows the same pattern, so tyre saving,
fuel and traffic aren't the main cause.

| | Race | Qualifying | Model |
|---|---|---|---|
| Throttle 50 m past T7's apex | 76% | 99% | 100% |
| Throttle 50 m past T12's apex | 55% | 67% | 59% |
| Throttle 90 m past T12's apex | 75% | 90% | 100% |
| Battery power 70–120 m past T5 | 264 kW | 291 kW | 350 kW |
| Battery power 70–120 m past T7 | 198 kW | 290 kW | 350 kW |
| Battery power 120–170 m past T10 | none | 22 kW | 350 kW |

Battery power isn't in the feed. It is worked out from the acceleration at full pedal, with the engine at 400 kW and
published gearbox, tyre and spin losses. Raising drag from 1.10 to 1.30 m² adds 10 to 50 kW, so read it to about that accuracy.

## Each cause on its own

Eight draws, on the lines saved by the [road test](barcelona-road.md), grip refitted to corner minimum speeds each time.
Battery power and the pedal are measured on training laps, and speeds are scored on laps kept out.
Run it with `python -m parc_ferme.bench.exits ROAD_OUT`.

| Speed miss 100 m past the apex [km/h RMS] | Unseen drivers | Final stints |
|---|---|---|
| Model now | 33.6 | 30.8 |
| Drivetrain losses | 28.5 | 26.5 |
| Driver's pedal | 26.3 | 23.6 |
| Measured battery power | 25.3 | 22.4 |
| Rear-axle traction limit | 21.4 | 18.4 |
| Losses and battery | 19.2 | 16.7 |
| Losses, battery and rear axle | 16.0 | 13.5 |
| **Losses, battery and pedal** | **9.8** | **8.7** |
| All four | 9.4 | 8.4 |

Every case beats the model now on all 8 draws of both sets. The rear axle helps most alone, but adds only 0.4 km/h once the
pedal is in. Both hold the power back in the same place, and limited rear grip is a likely reason drivers feed it in (not
tested).

## Is it the drivers' line?

Partly, at some corners. The timing feed snaps every car onto one line, so it can't give a driver's own path. The rubber
on the aerial photo gives the path they share. Started at the real apex speed and driven along it, the model's miss goes from
32 to 23–25 km/h with the rubber line smoothed over 41 or 61 m. T1, T3 and T10 gain most, and T4, T5 and T12 change by
9 km/h or less. Smoothed over 21 m it looks better (18 km/h), but that is noise in the trace slowing the car, and the rubber
at T9 and T10 is too faint to trust. So the line alone doesn't explain the exits.

## What is left

- **The energy doesn't balance.** With the measured battery power the model spends 6.0 MJ a lap and recovers 3.9. The rules allow 8.5 MJ of
  recovery, and the model only recovers while braking, so it probably misses recovery elsewhere on the lap.
- **Corner minimum speeds don't change** (8.4 and 9.5 km/h). T12 and T14 there are a separate error.
- T1, T3, T4 and T12 are still 11 to 15 km/h fast on the exit.
- Battery power is measured at this race, not predicted. Another circuit needs its own, or a rule for how teams spend it.
- The lines were not searched again with these effects on, and one team's gears stand for the field's.
