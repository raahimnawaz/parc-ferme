# Why the model is too fast out of Barcelona's corners

The model floors the throttle as soon as the tyres allow, gives every exit the full 350 kW of battery, and loses too little
power on the way to the road. Real cars do none of these. On the [surveyed road](barcelona-road.md), putting all three right
cuts the speed miss 100 m past the apex from **33.6 to 9.3 km/h** on drivers the fit never saw. The parts are all options that
stay off for now.

## What real cars do

The laps scored are race laps. Qualifying (29 laps within 0.5% of each driver's best) shows the same pattern, so tyre saving,
fuel and traffic aren't the main cause.

| | Race | Qualifying | Model |
|---|---|---|---|
| Throttle 50 m past T7's apex | 76% | 99% | 100% |
| Throttle 50 m past T12's apex | 55% | 67% | 59% |
| Throttle 90 m past T12's apex | 75% | 90% | 100% |
| Battery power 70–120 m past T5 | 279 kW | 306 kW | 350 kW |
| Battery power 70–120 m past T7 | 216 kW | 307 kW | 350 kW |
| Battery power 120–170 m past T10 | none | 39 kW | 350 kW |

Battery power isn't in the feed. It is worked out from the acceleration at full pedal, with the engine at 400 kW, published
gearbox, tyre and spin losses, and 1.28 m² of drag with the wings closed, which is
[assumed](straight-mode-drag.md#what-isnt-known). At 1.10 m² these rows read 15 to 18 kW lower.

## Each cause on its own

Eight draws, on the lines saved by the [road test](barcelona-road.md), grip refitted to corner minimum speeds each time.
Battery power and the pedal ([how the foot moves](missing-effects.md#how-drivers-feed-the-power-in)) are measured on training
laps, and speeds are scored on laps kept out. The cases with the drivetrain losses use the
[drag area read with them](straight-mode-drag.md). Run it with `python -m parc_ferme.bench.exits ROAD_OUT`.

| Speed miss 100 m past the apex [km/h RMS] | Unseen drivers | Final stints |
|---|---|---|
| Surveyed road, default driving | 33.6 | 30.8 |
| Drivetrain losses | 27.5 | 25.7 |
| Measured battery power | 26.5 | 23.6 |
| Driver's pedal | 26.2 | 23.5 |
| Rear-axle traction limit | 21.4 | 18.4 |
| Losses and battery | 19.6 | 17.1 |
| Losses, battery and rear axle | 15.4 | 13.0 |
| **Losses, battery and pedal** | **9.3** | **8.3** |
| All four | 9.1 | 8.3 |

Every case beats the default driving on all 8 draws of both sets. The rear axle helps most alone, but adds only 0.2 km/h once the
pedal is in. Both hold the power back in the same place, and limited rear grip is a likely reason drivers feed it in (not
tested).

## Is it the drivers' line?

Partly, at some corners. The timing feed snaps every car onto one line, so it can't give a driver's own path. The rubber
on the aerial photo gives the path they share. Started at the real apex speed and driven along it, the model's miss goes from
32 to 23–25 km/h with the rubber line smoothed over 41 or 61 m. T1, T3 and T10 gain most, and T4, T5 and T12 change by
9 km/h or less. Smoothed over 21 m it looks better (18 km/h), but that is noise in the trace slowing the car, and the rubber
at T9 and T10 is too faint to trust. So the line alone doesn't explain the exits.

## Where the battery energy comes from

Every sample of 542 race training laps and 29 qualifying laps, sorted by what the driver is doing, with a drag area of
[0.98 m²](straight-mode-drag.md) when the wings are open.

| Energy per lap [MJ] | Race | Qualifying |
|---|---|---|
| Spent | 6.4 | 7.4 |
| Available under braking, if all of it reaches the MGU-K | 4.2 | 3.3 |
| Available while coasting | 0.2 | 0.2 |
| Charged at full throttle | 0.1 | 0.7 |
| Room to charge on part throttle, with the engine working harder than the pedal asks | up to 4.1 | up to 2.1 |

**In the race, braking can't pay for a lap.** With coasting and full throttle it gives back at most 4.5 MJ of the 6.4 spent.
The battery can't run down lap after lap, so the other 1.9 MJ has to be charged on part throttle, a bit under half the room there.
The replay charges only under braking, so it spends 6.7 MJ and recovers 4.3.

**In qualifying, cars charge at full throttle**, about 0.7 MJ a lap. The most is over the last 220 m or so of the main straight
before braking for Turn 1, then before Turns 4, 5 and 10. A car can start full and finish empty, so this lap doesn't have to
balance.

How sure this is:

- Part-throttle charging isn't seen. Speed and pedal alone can't show it, so it is what's left once the rest is counted.
- The race lap is 1.4 MJ short with a 430 kW engine and 2.2 short with 380 kW, each with the drag that goes with it.
- Drag with the wings closed is assumed. From 1.18 to 1.48 m² the race lap is 1.6 to 2.6 MJ short.
- The MGU-K drives the rear axle. If the front brakes take 55% of the braking, race braking gives 3.0 MJ and the lap is
  3.2 short.
- Nine of the 29 qualifying laps are by drivers kept out of the fits. Nothing is fitted to this table. Without them, charging at
  full throttle reads 0.6 MJ, not 0.7, and spending is the same.
- On two simulated laps with known energy, sampled like the feed, spending reads within 0.3 MJ and full-throttle charging
  reads 0.1 MJ where there is none.

The race and qualifying totals are in [barcelona-energy-account.csv](barcelona-energy-account.csv) with each assumption varied.

## What is left

- **The energy is 2.4 MJ short** in the replay, which charges only under braking ([above](#where-the-battery-energy-comes-from)).
- **Corner minimum speeds don't change** (8.4 and 9.5 km/h). T12 and T14 there are a separate error.
- T1, T3, T4 and T12 are still 11 to 16 km/h fast on the exit.
- Battery power is measured at this race, not predicted. Another circuit needs its own, or a rule for how teams spend it.
- These lines were not searched again with the effects on. [That test came next](barcelona-whole-model.md): the exits miss by
  12.0 and 10.0 km/h on the lines it finds, and T14 keeps the whole from passing.
- One team's gears stand for the field's.
