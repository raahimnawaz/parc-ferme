# Qualifying simulator • five circuits

**Experimental. It does not yet beat a driver's best FP3 time.** It predicts one flying lap per driver from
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

| Circuit | Drivers | Simulator, s | Best FP3 time, s | Simulator bias, s |
|---|---:|---:|---:|---:|
| Barcelona | 7 | 2.53 | 1.77 | +2.53 |
| Spielberg | 8 | 1.73 | 1.51 | +1.73 |
| Budapest | 5 | 2.81 | 2.68 | +2.81 |
| Monza | 5 | 0.62 | 0.71 | +0.40 |
| Mexico City | 6 | 1.49 | 2.51 | +1.49 |
| **All** | **31** | **1.86** | **1.82** | **+1.82** |

It is closer than the FP3 time for 11 of the 31. Over all 73 drivers with a scored qualifying lap the error is
1.84 s and 7.5 km/h. It orders drivers better than FP3 does (mean rank correlation within a circuit 0.87
against 0.62), but on only 5–8 drivers per circuit.

## Battery plan

A race lap steers the charge back towards half full. A flying lap has no reason to, so `allocate` takes
`empty_store=True` here and may spend everything above a 10% floor. On the 31 matched laps, the race reserve
gives 2.44 s and 10.0 km/h; the emptying plan gives 1.86 s and 7.6 km/h, and is closer on 30 of them.
The race replay keeps the reserve.

## Known errors

- **Laps are about 1.8 s slow, mostly because the cars have too little grip.** Each driver's grip is set relative
  to the field, and nothing sets the field's own level. See the test below.
- **The maps let cars cut chicanes.** Every map is 6 m wide each side of a smoothed FP3 line. The pull towards
  FP3 speeds hides this. Without it the car takes Monza's T4 about 170 km/h too fast.
- **Charge is still left over.** Laps end with 1.0–1.9 MJ on average by circuit, above the 0.4 MJ floor.
  The plan counts only 78% of the recovery it expects.
- **Spielberg's position feed crosses the line about 1.2 s before the recorded lap start** in qualifying.
  Sector checks are aligned to the crossing; lap-time scores use the official time.

## Why the laps are slow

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
different line could act the same way. The next step is to set the field's grip level from FP3 corner speeds alone,
then score qualifying once. The chicane limits need fixing before the pull can be reduced.

## Run

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python -m parc_ferme.bench.qualifying_inputs     # downloads FP3 and qualifying, builds the maps
python -m parc_ferme.bench.qualifying --workers 6
python -m parc_ferme.bench.qualifying_audit      # checks and scores
python -m parc_ferme.bench.qualifying_sensitivity
```

Outputs go to `reports/driver-weekends`, which Git ignores.
