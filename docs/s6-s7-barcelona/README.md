# Tyres and braking across the 2026 Barcelona field

The Turn 10 slowdown seen on Hamilton’s and Leclerc’s final sets recurred on 40 of 45 comparable stints outside Ferrari. Nine drivers made a usable Hard-to-Hard stop, and all nine went through Turn 10 faster on the younger set. Braking work at Turn 10 consistently exceeded Turn 7 on the same lap. The change in Turn 10 braking work over a stint was small and sensitive to assumed fuel mass.

![Within-stint corner time and same-lap braking comparisons](field-patterns.png)

## Field covered

The run included all 22 drivers, 68 sets with confirmed green laps, 1,023 laps and 14,322 corner passages. Of 70 reported sets, Bottas’s second had no eligible green laps and Bearman’s third lacked a matching pit visit. There were 7,365 sampled braking windows at the 20 kg fuel assumption. The field run reproduced the existing Hamilton and Leclerc final-stint measurements.

The comparisons below use the other **20 drivers, 61 stints and 912 green laps**. Of 12,768 corner passages, 11,070 supplied gate-to-gate times and 6,921 also supplied a usable speed minimum. At the reference fuel load, 6,731 of 6,737 brake windows had compatible friction bounds. All six incompatibilities were at Turn 7. Comparisons that depend on friction bounds exclude them.

## S6 tyre-set patterns

Each estimate is the last third’s median minus the first third’s median on the same driver, set and corner. The lap groups are fixed before filtering for corner coverage or traffic. Each side needs at least three measurements. The field median in the table weights qualifying stints equally. The driver count first takes each driver’s median across their qualifying stints. Stroll supplied three green laps in total, which could not support the Turn 10 early/late comparison.

| Corner | Median time change | Stints slower late | Drivers slower late | Stints slower with ≥2 s observed gap |
|---|---:|---:|---:|---:|
| Turn 4 | +0.099 s | 34/40 | 16/18 | 16/16 |
| Turn 5 | +0.100 s | 41/43 | 18/18 | 14/16 |
| Turn 6 | +0.010 s | 27/44 | 10/19 | 11/18 |
| Turn 10 | +0.095 s | 40/45 | 18/19 | 17/20 |
| Turn 12 | +0.121 s | 40/43 | 18/19 | 15/16 |

At Turn 10 the middle half of the stint changes ranged from +0.056 to +0.122 s. Requiring a gap of at least two seconds at the sampled corner gave a median of +0.098 s. On sets with at least 15 green laps, 28 of 30 slowed, with a median of +0.100 s. The slowdown appeared on 27/29 Hard, 9/12 Medium and 4/4 Soft sets. The four Soft sets give little leverage to compare compound wear rates.

**The entry loss repeated more often than the exit loss.** Turn 10 entry-to-minimum time rose on 34/45 sets, with a median change of +0.091 s. Exit time rose on 23/45, with a median change under 0.001 s. The minimum speed fell on 34/45, by a median 1.5 km/h across all 45. With the traffic filter, entry time rose on 15/20 and exit time rose on 14/20. The relative contribution varied by driver. Each phase has its own median, and the roughly 4 Hz sampling limits the precision of the split.

**Changing the set reversed the slowdown.** For each confirmed switch to a younger set of the same compound, we compared timed green laps in the seven race laps immediately before and after the set boundary. Nine changes met the three-passages-per-side rule, all Hard-to-Hard and each from a different driver. All nine were faster after the stop. The median improvement was 0.152 s, with a median tyre-age reduction of 13.5 laps between groups. All three changes that also met the two-second traffic criterion improved, by a median 0.112 s. Fuel burn, track evolution, pace management and post-stop conditions also affect these measurements. The pit comparisons strengthen the association with tyre age. Its precise contribution is unresolved.

### Drivers who stayed out during the Hard-to-Hard stops

For five of the nine changes, another non-Ferrari driver stayed on the same Hard set and supplied at
least three paired Turn 10 passages on each side. Within each pairing, both drivers are measured on
exactly the same race lap numbers. The table gives the stopping driver’s change minus the stay-out
driver’s change, taking the median across eligible stay-out drivers at each stop. Negative values
favour the tyre change.

| Driver changing Hards | Stay-out comparisons | Relative change at Turn 10 |
|---|---:|---:|
| Albon | 2 | −0.295 s |
| Alonso | 8 | −0.188 s |
| Hadjar | 1 | −0.235 s |
| Pérez | 2 | +0.019 s |
| Sainz | 5 | −0.066 s |

Four of five improved more than the contemporaneous controls, with a median relative change of
−0.188 s across stops. Restricting the prior tyre-age difference to five laps left Albon and
Sainz, both still favourable. Requiring a two-second observed gap for both cars left only Sainz,
with one comparison. The controls help account for race-wide conditions. Differences in traffic,
fuel loads and individual race plans still limit attribution.

## S7 braking patterns

On each matched driver-lap, both corners had one assigned closed-throttle braking window with continuous coverage at the boundaries and compatible friction bounds. Wheel work is the energy removed at the wheels over the sampled interval. For a directional win, one window’s lower bound had to exceed the other window’s upper bound.

| Comparison at 20 kg fuel | First corner higher | Overlapping bounds | Second corner higher | Matched laps |
|---|---:|---:|---:|---:|
| Turn 1 vs Turn 10 | 514 | 123 | 72 | 709 |
| Turn 10 vs Turn 7 | 622 | 7 | 9 | 638 |
| Turn 1 vs Turn 7 | 648 | 4 | 5 | 657 |

The median margin between the Turn 10 lower bound and the Turn 7 upper bound was positive within each of the 61 stints with a matched lap. The 622/638 result held under fixed 5 kg, 20 kg and 60 kg loads and under a declining-fuel scenario. Turn 1 versus Turn 10 varied more. At 20 kg, the corresponding median margin was positive in 47/61 stints and for 16/20 drivers after weighting their stints equally. The counts describe the sampled brake application and its modelled road loads. Actual full-zone energy and disc temperatures are unobserved.

**The tighter friction floor transferred to every driver.** Applying the motor recovery cap within each window raised the floor by more than 1 kJ in 4,612/6,731 compatible windows. The median increase was 0.118 MJ and exceeded 1 kJ in the median window of 60/61 stints. Each of the 20 drivers had a positive median above that threshold when their stints received equal weight. At Turn 10 alone, 869/966 windows gained more than 1 kJ and the median gain was 0.244 MJ. Restricting all corners to intact boundaries yielded a median gain of 0.135 MJ over 6,016 windows. Fixed 5 kg and 60 kg fuel assumptions gave all-window median gains of 0.121 and 0.110 MJ. This gain measures how much the calculation narrows a bound. Actual friction work depends on the unobserved recovery and assumes 85% wheel-to-DC efficiency and negligible engine braking and tyre scrub.

**Turn 10 braking did not show a consistent change with tyre age.** Among 44 stints with at least three usable windows in each lap group, the sampled wheel-work lower bound increased on 23 and fell on 21 with 20 kg assumed throughout. Its median change was +0.015 MJ. Starting from an assumed 70 kg and subtracting 0.976 kg per completed lap changed the median to −0.023 MJ, with 20 increases and 24 decreases. Actual fuel loads were unavailable.

The Barcelona lap-model test applies these patterns to held-out drivers and entire stints. [First model comparison](lap-model.md) · [Hamilton lap 44 and the revised path](lap-time-budget.md)

## Reproduction

With session 11307 ingested, run these commands from the repository root.

```sh
.venv/bin/python docs/s6-s7-barcelona/field_study.py
.venv/bin/python docs/s6-s7-barcelona/summarize.py
```

The files in `reports/11307/stint_field/` include the roster, every corner passage and status, the per-stint changes, same-compound stop comparisons, braking windows at each fuel assumption, early/late braking changes and matched corner pairs. The summary CSVs cover every turn for S6, the three matched pairs for S7 and individual results for each of the 20 non-Ferrari drivers. The reset-controls CSV contains each matched stop and stay-out comparison. The figure shows the median and interquartile range across drivers’ median changes. All comparisons describe this race.
