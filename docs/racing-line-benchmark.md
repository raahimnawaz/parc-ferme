# Barcelona racing-line benchmark

On the 2026 Barcelona race, the racing-line search took **9.86 s** after the change, down from **18.15 s**.
The search evaluated the same 18,135 candidates and produced exactly the same lateral offsets, track geometry
and simulated speed trace. The nominal car's simulated lap was **74.173871 s** in both versions.

These are the figures of the 2026-11-28 build. Since [roadmap step 1b](../README.md#roadmap) a 1e-5 change to the
car leaves the line where it was, but the search still stops short of the fastest line, at a point set by its sweep
order, so a change to the code or a larger change to the car can end it on a different line after a different number
of candidates. On 2026-12-06 it took 10.9 s and 19,811 candidates for the field car then fitted (μ 1.65, ClA
3.59 m²). Searching on until no step helps reached a lap 0.17 s faster after 135,612 candidates and 72.7 s, so it
isn't used. The comparison held everything else fixed.

Once S1 measured distance along the smoothed path (also 2026-12-06), the nominal car's search took 11.5 s for 18,609
candidates, against 10.6 s for 19,624 on the commit before (medians of four runs each, alternated, by the method
below): each candidate costs 15% more, for the spline that places the smoothed points evenly.

| Timed operation | Before (median) | After (median) | Speedup | Wall time saved |
|---|---:|---:|---:|---:|
| Racing-line search, `min_time_line` | 18.15 s | 9.86 s | 1.84× | 45.7% |
| Circuit model, `circuit_model`, including the search | 22.10 s | 12.66 s | 1.75× | 42.7% |

Each candidate now supplies both lap time and steering activity from one speed profile. The circuit model
also reuses the search's minimum-curvature starting track for its baseline simulation.

## Measurements

Wall-clock seconds, in execution order, on 27 November 2026. The baseline was commit `025ddd0`. The optimized
code was committed as `ce72464`. The model column includes the search.

| Run | Version | Search (s) | Model (s) |
|---:|---|---:|---:|
| 1 | Before | 18.114132 | 22.104214 |
| 2 | After | 9.861755 | 12.664814 |
| 3 | After | 9.779031 | 12.539442 |
| 4 | Before | 18.148190 | 21.882769 |
| 5 | Before | 18.723125 | 22.513569 |
| 6 | After | 12.987659 | 16.163206 |

## Method

- **Input.** Both versions used the same cached OpenF1 session (`11307`), the nominal `Car(fuel_kg=20.0)`
  and the default search spacings of 80, 40 and 20 m.
- **Environment.** Apple M5, macOS 26.6.2, Python 3.12.13, NumPy 2.5.5, SciPy 1.18.1 and Numba 0.68.1.
  Each run used a fresh process with `OPENBLAS_NUM_THREADS`, `OMP_NUM_THREADS` and `VECLIB_MAXIMUM_THREADS`
  set to 1.
- **Timing.** Warm the Numba `qss_speed` kernel, then use `time.perf_counter()` around
  `circuit_model(Session(11307), car)`, with the session and car created before the timer starts.
  Time the call to `min_time_line` inside that model build for the search column. Run the final
  `simulate(model.line, car, model.zones)` after both timers stop.
- **Output checks.** Compare each run with the first baseline using exact equality for the offsets, both tracks,
  corner locations, aero zones, model statistics, search and simulated lap times, and simulated speeds.
  The optimized line measured 4,550.126682 m in all six runs.
