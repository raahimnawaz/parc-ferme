# Barcelona braking handoff

**26 November 2026 · OpenF1 race session 11307 · Lewis Hamilton, car 44**

**Open question.** Did the wings start closing on Hamilton’s first throttle lift or on brake application at Turn 7? The lap 44 onboard and the public telemetry leave that timing unresolved. The best follow-up is lap 46, from the same hard-tyre stint, where the two pedal inputs are farther apart.

## What changes on lap 44

The comparison uses the same speed trace, 20 kg of assumed fuel, a 0.30 m² difference in effective drag area and a linear 0.400 s transition. The transition duration is the rulebook maximum. Both the duration and the start time are scenario assumptions. The differences below are extra work at the wheels relative to entering the window in corner mode. Friction and rear-axle regeneration both contribute to the wheel balance. [Work balance, sources and assumptions](../limits.md#measured-braking-windows-at-barcelona)

| Turn | During zero-throttle braking | From first brake-on sample, including partial throttle | What determined the result |
|---|---:|---:|---|
| 1 | 0 kJ | 0 kJ | Modelled closure finished 0.601 s before the first brake-on sample. Including the coast raises the upper estimate by 22.0 kJ. A telemetry gap truncates the zero-throttle braking window. |
| 4 | 0 kJ | +13.3–13.4 kJ | Braking first registered at 267 km/h and 2% throttle, 22.821 s into the lap. Zero throttle came 0.440 s later. |
| 5 | 0 kJ | 0 kJ | Outside the configured straight-mode approaches. |
| 7 | +10.9–11.1 kJ | +10.9–11.1 kJ | Zero throttle and brake-on first registered together at 249 km/h. Late closure shifts the brake-on range from 0.879–0.994 MJ to 0.890–1.005 MJ. |
| 10 | 0 kJ | 0 kJ | Zero throttle came 0.439 s before sampled braking. Including the coast raises both limits by about 18 kJ. |
| 12 | 0 kJ | 0 kJ | Outside the configured straight-mode approaches. |

Turn 4 has the largest correction over the full brake application. Its partial-throttle portion may include propulsive work. Keep that portion visible when studying wing timing and use the zero-throttle window for conditional friction estimates. [Full-pedal versus zero-throttle comparison](brakes_HAM_lap_44_aero_comparison.csv)

At Turn 10 the two scenarios give the same 1.602–1.722 MJ during sampled braking, with conditional friction work of 0.656–1.722 MJ using the recovery limit within the window. From lift to brake end, the fixed-wing range is 1.763–1.937 MJ. Closing from the first zero-throttle sample gives 1.781–1.955 MJ. Starting at the preceding 1% throttle sample gives a smaller 4.5–4.6 kJ increase. The brake-off interval after Turn 10 spans 4.121–4.641 s and 157–178 m. With an illustrative 500 m cooling half-distance the front discs retain 78–80% of their excess heat in the ventilation model. Ferrari’s cooling rate is unknown. The default reports time and distance. Ventilation dissipates heat locally, while the MGU-K recovers mechanical energy through the rear drivetrain. [Lap 44 model output](brakes_HAM_lap_44.csv)

## What the onboard shows

The official 50 fps cockpit video has an onscreen lap clock. At video time 48.000 s the clock reads 39.840 s. The Turn 7 frames spanning the lift and brake samples show the halo and front tyres. I could not identify front-flap movement in that angle, and the rear wing is outside the frame. The public car feed has zero populated wing-channel samples across Hamilton’s race, including all 305 samples on lap 44. The cross-lap timing results below describe pedal use. A camera-based comparison across race laps is still open. [Official lap 44 onboard at Turn 7](https://www.youtube.com/watch?v=kiw-f7itYQk&t=47s) · [Official race replay](https://tv.apple.com/us/sporting-event/barcelona-catalunya-race/umc.cse.2r30wldfm3ahgwbyv9asw37rk)

Hamilton was at 100% throttle and off the brake at 39.380 s, at 49% and off the brake at 39.821 s, then at zero and on the brake at 40.141 s. Starting the ramp at the 49% sample predicts closure by 40.221 s and adds 0.45 kJ during braking. Starting at the brake-on sample predicts closure by 40.541 s and adds 10.99 kJ. The **0.320 s** gap describes the first observed samples. The preceding samples bracket the actual lift-to-brake interval between approximately 0 and 0.761 s.

## Hamilton varied the lift-to-brake gap

The timing snapshot has one row for each of the 66 race laps. Of 56 green laps, 51 had an identifiable Turn 7 brake application and a supported full-throttle approach. Among the **50 comparable laps other than lap 44**, the first observed lift preceded braking on **43**, appeared in the same sample on **6**, and followed braking on **1**. The median sampled gap was **0.500 s**, with a range of **−0.240 to +2.040 s**. Variation is consistent with Hamilton choosing different approaches. His intent and the wing command are both unobserved. [Per-lap pedal timings and coverage](ham_turn7_pedal_timing.csv)

| Lap | Stint and tyre | First observed lift | First zero throttle | First brake-on | Lift to brake | Zero throttle to brake |
|---:|---|---:|---:|---:|---:|---:|
| 44 | 4, hard | 39.821 s | 40.141 s | 40.141 s | 0.320 s | 0.000 s |
| 46 | 4, hard | 39.691 s | 40.132 s | 41.091 s | 1.400 s | 0.959 s |
| 5 | 1, soft | 41.151 s | 41.391 s | 42.511 s | 1.360 s | 1.120 s |
| 9 | 1, soft | 41.293 s | 41.653 s | 43.333 s | 2.040 s | 1.680 s |

The audit identifies a unique brake-on edge from 250 m before to 10 m after the projected Turn 7 apex. It requires position coverage at the edge and continuous, valid pedals back to the last full-throttle sample. “First lift” means the first sampled throttle below 100% after that point. The CSV preserves the preceding timestamps, first full lift, brake onset, input overlap and sampling bounds for each supported lap. A negative gap means braking registered first.

## Where to resume

Look for a time-synchronised rear-facing or trackside view with an identifiable moving flap, or a recorded wing-position channel. Start with lap 46 around **39.4–41.6 s**. If closure starts on full lift, even the 0.400 s ramp ends before its first brake-on sample. Score each candidate timing against observed flap motion, with frame and telemetry timing uncertainty. Cross-check on laps 5 and 9, and keep each lap’s measured pedal gap in the comparison. The full race replay prompted for a subscription or sign-in. The review of the public highlights for an alternate angle remains unfinished.

With session 11307 ingested, this command reproduces the six-window report from the repo root.

```sh
.venv/bin/parc-ferme brakes 11307 --driver HAM --lap 44 --fuel 20
```

That command writes the wheel-work and cooling results to `reports/11307/`. The three CSVs alongside this note preserve the session’s outputs, including the two follow-up comparisons that were calculated separately.

## Friction work across Hamilton’s final set

`parc-ferme brakes 11307 --driver HAM --stint 4 --fuel 20` found 127 sampled windows across 21 green
laps. Fuel is fixed at 20 kg for this comparison. Applying the motor recovery cap to disjoint portions
of each window raised the conditional friction lower bound by more than 1 kJ in 99 windows. The median
increase over all 127 windows was 0.110 MJ. Unobserved braking between samples is outside these totals.

| Sampled Turn 10 window | Whole-window lower bound | Subwindow lower bound | Upper bound |
|---|---:|---:|---:|
| Lap 44 | 0.334 MJ | 0.656 MJ | 1.722 MJ |
| Lap 46 | 0.339 MJ | 0.608 MJ | 1.622 MJ |

The CSV carries both lower bounds for each window. These numbers depend on fuel, road loads, recovery
efficiency, and negligible engine braking and tyre scrub. The telemetry does not measure hydraulic pressure.

[Barcelona field braking comparisons](../s6-s7-barcelona/README.md#s7-braking-patterns)
