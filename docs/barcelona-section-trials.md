# Barcelona FP2 | Where the Turn 9 error starts

The original simulation was already slow at **T9 bin 1 on 43 of 55 laps**. The average
shortfall grew from **1.98 km/h at bin 1 to 4.39 km/h at bin 20**. Drivers were still at
over 99% throttle on average across those bins. The distinct braking and lifting errors
emerge around **bins 21–25**. By bin 77 they have opposite signs.

![Signed speed errors from T7–T8 through T9, grouped by recorded action](barcelona-paired/fp2-sections-approach.png)

## Two errors overlap at T9

Each of the eleven timing sections has its own 100 equal-distance bins. T9 runs from
2,682.44 to 2,954.21 m on the reference, about 2.72 m per bin. Its first bin is on the
approach. The bend marker is near bin 64. For speed we compare bin centres. Earlier
[energy calculations](barcelona-t9-stint.md#where-the-speed-errors-start) use the downstream
edges at 20, 40 and 60. Negative speed errors mean the simulated car is slower.

| Original simulation | First sustained slow bin in T7–T8 | T9 bin 1 | T9 bin 20 | T9 bin 35 | T9 bin 77 |
|---|---:|---:|---:|---:|---:|
| Brake later, 38 laps | 98 | −0.93 | −3.65 | +1.10 | +5.19 |
| Lift later, 17 laps | 55 | −4.32 | −6.07 | −9.19 | −2.05 |
| All 55 laps | 86 | −1.98 | −4.39 | −2.08 | +2.95 |

1. **Approach.** Starting after T7, search for five consecutive bins with a negative
   mean speed error. At T7–T8 bin 86 the mean is only −0.025 km/h. A more useful marker
   is five bins more than 1 km/h slow, starting at **95**, about 15.5 m before the T9 gate.
   Restricting the comparison to the same 52 laps from T7–T8 bin 46 through T9 bin 20
   gives **93**, about 21 m before the gate. The updated forecast gives 95 and 94.
   Adjacent bins share interpolated measurements. The marker identifies a region.
2. **Braking or lifting.** At T9 bin 1, 26/38 braking laps and 17/17 lift laps are slow.
   In bins 1–20 no brake flag is present. Mean recorded throttle is 99.13% and 99.93%
   respectively. In 21–40 the original model sheds 86.5 kJ too little on braking laps and
   31.8 kJ too much on lift laps, comparing kinetic energy changes at a common 803 kg.
   The braking group crosses to too fast at bin **33**. The lift group is slowest relative
   to telemetry at **35**. Across individual laps, absolute speed error peaks at **38**
   (6.67 km/h). Group means can cancel.

**Would a perfect entry speed solve it?** For each lap substitute measured speed at the centre
of bin 20 and retain the simulated change in squared speed through 77. The braking bias at 77
rises from +5.19 to **+9.31 km/h**. The lift bias goes from −2.05 to **+4.65 km/h**.
The slow approach hides a second discrepancy in energy loss. This calculation holds work
fixed. A fresh simulation with a faster entry could change its pedal or path choices.
Measured entry speed is used only in this diagnostic.

**How much the T9 forecast fixed.** Weighting the energy correction by predicted braking
probability delays the braking crossover to bin 37 and reduces the two biases at 77 to
+4.25 and −1.65 km/h. Mean absolute error (MAE) at 77 falls from 5.649 to 5.185 km/h
(8.2%). Switching fully to one correction gives 5.152 (8.8%). Probability weighting
performs best across the turn in the [original T9 comparison](barcelona-t9-stint.md),
cutting average speed MAE from 5.436 to 5.172 km/h (4.9%) and timing MAE from 110.0 to
103.8 ms (5.6%). The entry shortfall remains at 1.94 km/h in the first bin.

## What this simulation predicts

The forward experiment predicts one flying lap at a time for a specific driver. It uses
personal and pooled histories of completed laps, team grip and downforce on a shared car
model, compound and age, weather and a continuous optimised guide. The solver can choose
a different path for each lap. It models roll, heat, wear, fuel and battery charge. The
[stint assumptions](barcelona-t9-stint.md#what-carries-between-laps) cover garage visits and
missing laps. These internal states are estimates.

The forecast has no target-lap speed, time, pedal measurements or live positions of other
cars. It does not simulate interactive traffic. A separate replay can use measured traffic
and controls, and trajectory reconstruction estimates a past path from observations.
The optimised guide alone also has a different purpose, finding a fast feasible path.

These tests reuse 28 earlier FP2 laps for calibration and the same 55 later laps from
17 drivers on nine teams for comparisons. The car, tyres and guide use Sunday training
data, so this Friday evaluation is retrospective. The two sections were selected after
seeing earlier scores. A new session is needed to measure future prediction performance.

## Testing the two largest timing errors

The baseline below includes the probability-weighted T9 forecast. Each change reruns
the whole lap for every driver, with its own history of simulated car states. The last
column sums the absolute errors of all eleven sections per lap before averaging, so
opposite errors cannot cancel. Each column reports seconds.

| Change | Start to T1 MAE (54) | T10–T12 MAE (53) | Lap MAE (55) | Lap bias (55) | Sum of section errors (48) |
|---|---:|---:|---:|---:|---:|
| Baseline | 0.5775 | 0.4225 | 0.9110 | −0.5835 | 2.7189 |
| Move existing deployment | 0.4181 | 0.4146 | 0.9875 | −0.7516 | 2.5545 |
| Use battery reserve | 0.4025 | 0.4325 | 1.0403 | −0.8692 | 2.4974 |
| Guide T10–T12 toward the public reference | 0.5775 | 0.1880 | **0.8612** | −0.1196 | 2.5174 |
| Reference guide and reserve | **0.4022** | **0.1856** | 0.8725 | −0.4039 | **2.2839** |

![Speed errors across the timing line and timing differences through T10–T12](barcelona-paired/fp2-sections-trials.png)

### T10–T12

All 55 laps have a brake flag in both windows. A brake versus lift classifier would have
no variation to learn here. We compared the first brake flag within each window to simulated
net braking above 0.1 g. In bins 1–30 (T10), the simulation begins braking about **13 m
early** and removes **148 kJ too little** on the 46 laps with complete energy coverage.
In bins 51–80 (T12), it begins about **6 m late** and removes **33 kJ too much** on 52 laps.
The windows truncate earlier braking. Flags and simulated forces differ in resolution and
meaning, and public telemetry supplies no brake pressure.

The largest time gains coincide with a short simulated path. We moved the preferred
lateral position toward the public reference through T10–T12, blending it over 60 m at each
end. The continuous solver still chose the path subject to track and dynamics limits.

| T10–T12 bins | Timed laps | Baseline bias | With guide | Baseline distance difference | With guide |
|---|---:|---:|---:|---:|---:|
| 21–40 | 47 | −226 ms | +54 ms | −9.63 m | −0.84 m |
| 61–80 | 53 | −135 ms | −76 ms | −7.82 m | −3.88 m |

The section MAE fell **55.5%**, improving 39/53 laps. Through the entire complex the
distance difference shrank from −24.48 to −4.06 m on 40 supported laps. Speed MAE improved
from 5.68 to 5.28 km/h. The guide overcorrected timing in 21–40 and left the T10 energy
shortfall largely unchanged. Distance is inferred by integrating speed between registered
gates. Sensor alignment, speed calibration and geometry can all influence that estimate.
Independent positions would help distinguish these effects.

### T14 exit to T1 braking

The baseline loses speed relative to telemetry before the start line. It is 3.3 km/h slow
at the beginning of the final 195 m, 22.8 km/h slow at the finish and deploys no electrical
energy in between. On the 28 earlier laps, the median shortfall in kinetic energy gain,
adjusted for driveline efficiency, implied a trial allocation of **316 kJ**.

* Moving that allocation from elsewhere held the plan at 1.143 MJ. The solver deployed
  1.143 MJ on average, including 0.316 MJ on the final run. Start-to-T1 MAE fell by 159 ms.
* Drawing on available charge raised the plan to 1.459 MJ and actual mean deployment to
  1.458 MJ. Start-to-T1 MAE fell by **175 ms (30.3%)** on average, improving all 54 timed
  laps. The finish deficit was still 9.4 km/h.

Both tests keep motor limits, regeneration and charge accounting. Speed is periodic within
each solved lap, so the finish plan affects starting speed. The experiment tests a possible
source of the shortfall. It cannot recover the actual map used by each car.

### Whole-lap trade-off

The slow straight had offset corners taken too quickly. Extra deployment alone worsened lap
MAE by 129 ms. The two changes together cut the summed absolute section errors **16.0%**,
but lap MAE fell by just 38 ms. Resampling drivers with replacement 10,000 times gave a
95% range for the combined change in lap MAE from **−104 to +25 ms**. The local improvements
are clearer, with ranges of −180 to −171 ms on the straight and −327 to −147 ms in T10–T12.
The trial settings remain experimental. The [T8 exit and T9 braking tests](barcelona-t9-approach.md)
vary power, braking onset, duration and effective force, and add lap-start traffic forecasts.

## Reproduce

After the [stint experiment](barcelona-t9-stint.md#reproduce), run

```sh
.venv/bin/python -m parc_ferme.bench.barcelona_section_trials --workers 5 --plot
```

Use `--resume` for interrupted runs with unchanged inputs or `--score-only` to audit
stored trajectories. The command writes to `reports/11301/driver-lines/seed-0-12m/tyres/stint/sections/`.
The original model is `forecast`, the T9 baseline is `predicted`, and the four trials are
`move`, `reserve`, `path` and `both`. Missing measurements are excluded per metric.

[100 bins per section](barcelona-paired/fp2-sections-bins.csv) ·
[Approach crossings](barcelona-paired/fp2-sections-transitions.csv) ·
[Entry speed diagnostic](barcelona-paired/fp2-sections-reset.csv) ·
[Braking windows](barcelona-paired/fp2-sections-brakes.csv) ·
[20-bin blocks](barcelona-paired/fp2-sections-blocks.csv) ·
[Sections](barcelona-paired/fp2-sections-sections.csv) ·
[Lap results](barcelona-paired/fp2-sections-laps.csv) ·
[Paired comparisons](barcelona-paired/fp2-sections-comparisons.csv) ·
[Summary](barcelona-paired/fp2-sections-summary.csv)
