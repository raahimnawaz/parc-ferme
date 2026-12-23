# Why the model is too fast out of Barcelona's corners

The model floors the throttle as soon as the tyres allow, gives every exit the full 350 kW of battery, and loses too little
power on the way to the road. Real cars do none of these. On the [surveyed road](barcelona-road.md), putting all three right
cuts the speed miss 100 m past the apex from **33.6 to 8.7 km/h** on drivers the fit never saw. The parts are all options that
stay off for now.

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
Battery power and the pedal ([how the foot moves](missing-effects.md#how-drivers-feed-the-power-in)) are measured on training
laps, and speeds are scored on laps kept out.
Run it with `python -m parc_ferme.bench.exits ROAD_OUT`.

| Speed miss 100 m past the apex [km/h RMS] | Unseen drivers | Final stints |
|---|---|---|
| Surveyed road, default driving | 33.6 | 30.8 |
| Drivetrain losses | 28.5 | 26.5 |
| Driver's pedal | 26.2 | 23.5 |
| Measured battery power | 25.1 | 22.3 |
| Rear-axle traction limit | 21.4 | 18.4 |
| Losses and battery | 19.1 | 16.6 |
| Losses, battery and rear axle | 15.5 | 13.0 |
| **Losses, battery and pedal** | **8.7** | **7.9** |
| All four | 8.4 | 7.7 |

Every case beats the default driving on all 8 draws of both sets. The rear axle helps most alone, but adds only 0.3 km/h once the
pedal is in. Both hold the power back in the same place, and limited rear grip is a likely reason drivers feed it in (not
tested).

## Is it the drivers' line?

Partly, at some corners. The timing feed snaps every car onto one line, so it can't give a driver's own path. The rubber
on the aerial photo gives the path they share. Started at the real apex speed and driven along it, the model's miss goes from
32 to 23–25 km/h with the rubber line smoothed over 41 or 61 m. T1, T3 and T10 gain most, and T4, T5 and T12 change by
9 km/h or less. Smoothed over 21 m it looks better (18 km/h), but that is noise in the trace slowing the car, and the rubber
at T9 and T10 is too faint to trust. So the line alone doesn't explain the exits.

## Where the battery energy comes from

Every sample of 542 race training laps and 29 qualifying laps, sorted by what the driver is doing. Straight-mode drag is
0.65 m², midway between the values this project uses.

| Energy per lap [MJ] | Race | Qualifying |
|---|---|---|
| Spent | 4.3 | 5.4 |
| Available under braking, if all of it reaches the MGU-K | 4.3 | 3.3 |
| Available while coasting | 0.3 | 0.2 |
| Charged at full throttle | 0.3 | 1.6 |
| Room to charge on part throttle, with the engine working harder than the pedal asks | up to 4.3 | up to 2.2 |

**In the race, braking can pay for nearly all of it.** Coasting and a little full-throttle charging cover the rest, and the
replay that charges only under braking is short by about their size: it spends 4.8 MJ and recovers 4.3.

**In qualifying, cars charge at full throttle.** The strongest is over the last 350 m or so of the main straight before
braking for Turn 1, then before Turns 4, 5 and 10.

How sure this is:

- On two simulated laps with known energy, sampled like the feed, spending reads within 0.3 MJ and full-throttle charging
  reads 0.1 MJ where there is none.
- Drag of 0.50 to 0.80 m² moves the race's spending from 3.8 to 5.0 MJ. An engine 20 kW stronger or weaker moves it by 0.7.
  The unmerged `s9-sessions` branch reads 0.98 m². At that drag the replay spends 5.8 MJ against 4.3 recovered, so the
  balance holds only at a lower one. Which value is right is still open.
- The MGU-K drives the rear axle. If the front brakes take 55% of the braking, race braking gives 3.0 MJ and the lap is
  0.7 short. Charging on part throttle could cover that, but speed and pedal alone can't show whether it happens.
- In qualifying a car can start full and finish empty, so its lap doesn't have to balance.

The race and qualifying totals are in [barcelona-energy-account.csv](barcelona-energy-account.csv) with each assumption varied.

## What is left

- **The energy is 0.4 MJ short** in the replay, which charges only under braking ([below](#where-the-battery-energy-comes-from)).
- **Corner minimum speeds don't change** (8.4 and 9.5 km/h). T12 and T14 there are a separate error.
- T1, T3, T4 and T12 are still 10 to 14 km/h fast on the exit.
- Battery power is measured at this race, not predicted. Another circuit needs its own, or a rule for how teams spend it.
- These lines were not searched again with the effects on. [That test came next](barcelona-whole-model.md): the exits miss by
  10.5 and 8.6 km/h on the lines it finds, and T14 keeps the whole from passing.
- One team's gears stand for the field's.
