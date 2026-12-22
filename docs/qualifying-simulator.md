# Qualifying simulator • five circuits

**Experimental. With grip fitted on FP3 it beats a driver's best FP3 time on 26 of 31 laps.** It predicts one flying lap per driver from
FP3 data at Barcelona, Spielberg, Budapest, Monza and Mexico City. Nothing on the site or in the race model uses it.

## What it does

Each driver gets a grip level, a preferred line, and speed and pedal histories, taken from their FP3 laps and
shrunk towards their team and the field. The full-lap MPCC then solves one lap with these states fed back into it:
fuel burn, battery charge, tyre surface and core temperature, tyre wear, brake heat, roll, pitch, heave and ride height,
wheel inertia, and wind. Qualifying laps are only used for scoring.

The suspension, ride-height, wake and thermal constants are assumptions. The public feed cannot check them.
The starting state is assumed too: 5 kg of fuel, 3.8 MJ of charge, soft tyres one lap old.

## Results

All 110 laps solve and pass the energy, fuel, work and track-limit checks. Scores are mean absolute errors against
each driver's fastest qualifying lap without close traffic. The first table uses the 31 drivers who also have
such a lap in FP3, so the baseline sees the same laps.

| Circuit | Drivers | Grip level | Simulator, s | Best FP3 time, s | Simulator bias, s |
|---|---:|---:|---:|---:|---:|
| Barcelona | 7 | 1.137 | 0.60 | 1.77 | +0.60 |
| Spielberg | 8 | 1.146 | 0.61 | 1.51 | +0.61 |
| Budapest | 5 | 1.090 | 0.98 | 2.68 | +0.82 |
| Monza | 5 | not set | 0.62 | 0.71 | +0.40 |
| Mexico City | 6 | not set | 1.49 | 2.51 | +1.49 |
| **All** | **31** | | **0.84** | **1.82** | **+0.78** |

Before the grip fit the 31-lap error was 1.86 s with a +1.82 s bias. All 20 laps at the three fitted circuits improved.
Over all 73 drivers with a scored qualifying lap the error is 0.77 s. Driver order did not change: the mean rank
correlation within a circuit stays 0.86 to 0.87, because one level per circuit moves every car together.

## Field grip

Driver grip is relative to the field, so `bench.qualifying_grip` fits one level per circuit. It takes minimum speeds
within 50 m of each corner where most drivers lift, from each driver's fastest FP3 lap, and reads the simulated lap at
the same points. The level is where the median speed error crosses zero on a grid of 1.00, 1.08 and 1.16.

Monza and Mexico City have no crossing. Their tight corners are too fast at every level, while Monza's T6 and T11
are too slow. Those two circuits keep the relative grip alone.

**This is not a blind test.** The fit reads no qualifying data and was scored once, but we built it after seeing that
10% more grip helped on these same qualifying laps. The level can also absorb missing downforce or a wrong line. A new
circuit would be the fair check.

## Battery plan

A race lap steers the charge back towards half full. A flying lap has no reason to, so `allocate` takes
`empty_store=True` here and may spend everything above a 10% floor. On the 31 matched laps, the race reserve
gives 2.44 s and 10.0 km/h; the emptying plan gives 1.86 s and 7.6 km/h, and is closer on 30 of them.
The race replay keeps the reserve.

## Known errors

- **Laps are still about 0.8 s slow.** FP3 laps may be below the limit, and Mexico City's grip is not set.
- **Tight corners are too fast at Monza and Mexico City.** The cars stay within about 2 m of the preferred line there, so
  the smoothed maps may round these corners off. This has not been tested. The maps are also a constant 6 m wide each
  side, and without the pull towards FP3 speeds the car takes Monza's T4 about 170 km/h too fast.
- **Charge is still left over.** Laps end with 1.0–1.9 MJ on average by circuit, above the 0.4 MJ floor.
  The plan counts only 78% of the recovery it expects.
- **Spielberg's position feed crosses the line about 1.2 s before the recorded lap start** in qualifying.
  Sector checks are aligned to the crossing; lap-time scores use the official time.

## Why the laps were slow

These runs came before the grip fit.

FP3 speeds enter in two places: a soft pull in the solver's cost, and the motor request. We switched each off and
separately raised every car's grip by 10%. Entries are mean lap-time bias in seconds, simulator minus qualifying.

| Circuit | As built | No pull | Motor request not tied to FP3 | 10% more grip |
|---|---:|---:|---:|---:|
| Barcelona | +2.53 | +4.36 | +2.71 | +0.92 |
| Spielberg | +1.72 | +3.16 | +2.06 | +0.83 |
| Budapest | +2.81 | +2.40 | +3.19 | +0.68 |
| Monza | +0.63 | −5.30 | +0.92 | −0.14 |
| Mexico City | +1.49 | +0.97 | +1.78 | +0.66 |

The first three columns use 30 laps, because one Monza lap failed without the pull. The last uses all 31, where
Monza is +0.40 as built. Removing the pull leaves mean absolute error worse (3.16 s against 1.90 s) and freeing
the motor request slows every circuit. More grip takes the 31-lap error from 1.86 to 0.77 s.

**The 10% is a diagnostic, not a setting.** It was tried after seeing the qualifying times, and extra downforce or a
different line could act the same way. The chicanes need fixing before
the pull can be reduced.

## Run

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python -m parc_ferme.bench.qualifying_inputs     # downloads FP3 and qualifying, builds the maps
python -m parc_ferme.bench.qualifying --workers 6   # uses the saved grip levels
python -m parc_ferme.bench.qualifying_audit      # checks and scores
python -m parc_ferme.bench.qualifying_sensitivity
```

To refit the grip, delete `bench/qualifying_grip.json`, run `bench.qualifying`, then `bench.qualifying_grip`, then
`bench.qualifying` again.

Outputs go to `reports/driver-weekends`, which Git ignores.
