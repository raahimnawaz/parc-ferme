"""The Barcelona lap benchmark and S6/S7 stint inspection workspace."""

from html import escape
from math import isfinite

HAM_REPLAY = "#ws=lap&amp;a=HAM&amp;b=LEC&amp;lap=fastest&amp;sim=1"


def table(headers, rows=(), body_id=None):
    heads = "".join(f'<th scope="col">{escape(h)}</th>' for h in headers)
    body = "".join("<tr>" + "".join(f'<td class="{"" if i == 0 else "n"}">{escape(str(c))}</td>'
                                    for i, c in enumerate(row)) + "</tr>" for row in rows)
    attr = f' id="{body_id}"' if body_id else ""
    return f'<div class="tbl-wrap"><table class="tbl"><thead><tr>{heads}</tr></thead><tbody{attr}>{body}' \
           '</tbody></table></div>'


def known_error(text):
    """A panel shown before it meets its test says where it is wrong, in the same place and style."""
    return f'<p class="sum-note"><strong>Known error.</strong> {text}</p>'


def conditions_card(study):
    if "conditions" not in study:
        return ""
    factors = study["conditions"]
    baseline = next(r for r in factors if r["factor"] == "baseline")
    rows = [[r["label"], f'{r["ham_s"]:.3f}', f'{r["ham_s"] - baseline["ham_s"]:+.3f}',
             f'{r["ham_harvest_mj"]:.3f}', f'{r["driver_mae_s"]:.3f}', f'{r["stint_mae_s"]:.3f}'] for r in factors]
    effects = table(["Input", "HAM 44 (s)", "Change (s)", "HAM recovery (MJ)", "Driver MAE (s)", "Stint MAE (s)"],
                    rows)
    brakes = table(["Input", "Driver work error (MJ)", "Stint work error (MJ)"],
                   [[r["label"], f'{r["driver_work_mj"]:.3f}', f'{r["stint_work_mj"]:.3f}'] for r in factors])
    fit = study["race_fit"]
    return f"""<div class="card span2" id="race-conditions">
      <div class="card-h">Race conditions · one at a time</div>
      <p>Each row switches on one change from the revised path. Positive time change means a slower Hamilton lap.
      “All together” reproduces the previous race replay, including interactions.</p>{effects}
      <p>Limiting recovery to the rear axle leaves less energy for the next acceleration.
      The corrected replay fits effective drag on powered straight-mode runs to {int(fit["laps"])} training laps.
      The fit selected {fit["cda"]:.2f} m². A continuous speed correction extends along each powered run,
      constrained by grip, power and the required speed at the next braking zone. Wheel braking work is preserved.</p>
      <details class="more"><summary>Braking error for each condition</summary>{brakes}</details></div>"""


def final_stints_card(study):
    if "final_sections" not in study:
        return ""
    sections = study["final_sections"]
    errors = table(["Section", "Timed laps", "Path MAE (s)", "Race MAE (s)", "Race bias (s)",
                    "Change MAE (s)", "Timed stints"],
                   [[r["section"], r["laps"], f'{r["path_mae_s"]:.3f}', f'{r["mae_s"]:.3f}', f'{r["bias_s"]:+.3f}',
                     f'{r["change_mae_s"]:.3f}', r["stints"]] for r in sections])
    driving = table(["Section", "Speed laps", "Entry / min / exit (km/h)", "Pedal laps", "≥95% throttle", "Brake on"],
                    [[r["section"], r["speed_laps"], " / ".join(f"{r[k]:.0f}" for k in ("entry_kph", "min_kph",
                      "exit_kph")), r["pedal_laps"], f'{r["full_throttle_pct"]:.0f}%', f'{r["brake_on_pct"]:.0f}%']
                     for r in sections])
    clocks = ("measured", "fixed", "calibrated", "pace")
    changes = table(["Driver", "Compound", "Observed (s)", "Revised path", "Corrected race", "Expected pace"],
                    [[r["driver"], r["compound"], *[f'{r[k]:+.3f}' for k in clocks]]
                     for r in study["final_changes"]])
    summary = {r["model"]: r["mae"] for r in study["scores"] if r["metric"] == "lap_change_s" and r["split"] == "stint"}
    audit = table(["Training split", "Fit", "Lap MAE (s)", "Change MAE (s)"],
                  [[r["fold"], r["model"], f'{r["lap_mae_s"]:.3f}', f'{r["change_mae_s"]:.3f}']
                   for r in study["pace_validation"]])
    return f"""<div class="card span2" id="final-stint-pace"><div class="card-h">Final-stint pace by driver</div>
      <p>The median difference between the physical race replay and the revised path on a final-stint lap is
      {study["median_final_time_added_s"]:+.3f} s. The table below ranks the physical timing errors by section.</p>
      <p>The physical replay uses one tyre-age response across compounds. On their earlier hard sets, Lawson and
      Colapinto slowed less than that response predicted. The expected lap time adds a correction fitted to 523
      training laps using compound, tyre age, opening versus post-stop running, race lap and driver.
      New drivers use the shared fit. The speed, braking and energy charts show the physical replay.</p>
      <p>Mean error in the early-to-late change was {summary["fixed"]:.3f} s for the revised path,
      {summary["calibrated"]:.3f} s for the corrected race replay and <strong>{summary["pace"]:.3f} s</strong>
      for expected pace. The correction brings {study["final_changes_improved"]} of {len(study["final_changes"])}
      individual stint changes closer to observation.</p>
      <p>Last-third minus first-third median lap time in seconds. {len(study["final_changes"])} final sets have at least
      three green laps in each third. Positive values mean the driver slowed as the stint progressed.</p>{changes}
      <details class="more"><summary>How the pace fit held up within training</summary>
      <p>Each check refits the pace correction while using the same training physics. Withholding every driver's
      last training set at once leaves fewer late-race examples and gives a worse result than the physical replay.</p>
      {audit}</details></div>
      <div class="card span2" id="final-stint-sections"><div class="card-h">Where the physical replay misses</div>
      <p>Physical section times on the same final stints, ranked by mean absolute error. Positive bias means
      the replay took longer than the cars. Change error compares the first and last thirds on matched gate crossings.
      The pace correction estimates a whole lap.</p>{errors}
      <details class="more"><summary>What the cars did in each section</summary>
      <p>Median recorded speeds at the entry gate, slowest point and exit gate. Pedal percentages give median
      time shares within each section. Speed requires continuous car data. Pedal shares require valid readings
      for at least 80% of the passage and use the valid duration as their denominator.</p>{driving}</details></div>"""


def pace_clock_comparison(fit):
    if "offsets" not in fit:
        return ""
    clocks = ["shared_pace", "previous", "running", "corrected"]
    rows = [["Drivers" if r["split"] == "driver" else "Final stints", r["metric"], r["n"],
             *[f'{r[k]:.3f}' for k in clocks]] for r in fit["scores"] if r["metric"] != "Brake work"]
    scores = table(["Held out", "Metric (s)", "Count", "Shared pace", "Previous", "Running offset", "Fixed offset"],
                   rows)
    offsets = fit["offsets"]
    validation = fit["level_validation"]
    enabled = ", ".join(k.title() for k, v in validation.items() if v.get("approved"))
    gains = "; ".join(f'{k.title()} {v["mean"]:+.3f} ± {1.96*v["sem"]:.3f} s over {v["count"]:.0f} sets'
                      for k, v in validation.items() if v.get("sem") is not None and isfinite(v["sem"]))
    traffic = ""
    if "traffic_scores" in fit:
        comparison = table(["Held out", "Laps", "Actual corner gaps (s)", "Average traffic (s)"],
                           [["Drivers" if r["split"] == "driver" else "Final stints", r["n"],
                             f'{r["telemetry"]:.3f}', f'{r["typical"]:.3f}'] for r in fit["traffic_scores"]])
        traffic = f"""<h3>How much do the observed gaps help?</h3><p>Lap-time mean absolute error.
          The control replaces the gaps on held-out laps with the gap that gives each turn’s mean training
          exposure, keeping the weather and fuel inputs fixed. A median gap would sit above the two-second
          cut-off at every turn and so describe clear air. The replay uses each gap locally. The pace clock also
          uses average proximity around the lap. Both forecasts describe a lap with known conditions.</p>{comparison}"""
    return f"""<h3>Combining the two pace forecasts</h3>{scores}
      <p>A stint can start at the wrong predicted pace and still slow down by the right amount. On the final-stint
      laps, the average size of the previous forecast’s stint offset was {offsets["previous"]["level"]:.3f} s.
      Shared pace scored {offsets["pace"]["level"]:.3f} s and the fixed offset scored
      {offsets["forecast"]["level"]:.3f} s.
      Each offset is the median signed error on a set, weighted by lap count after taking its absolute value.
      These measured offsets are used to explain the errors after scoring.</p>
      <p>At a late start, the fixed-offset forecast uses comparable training sets to estimate how far apart
      the shared and compound clocks will run. A direction and size are estimated once for the set.
      The adjustment is enabled when its reduction in set-averaged lap error, in training folds that leave out
      one driver at a time and have at least two reference drivers, is more than 1.96 standard errors above
      zero. Validated gains: {gains or "none"}. This test selected {enabled or "no compound"}.
      A running offset can also change the predicted slowdown as the set progresses.</p>{traffic}"""


def compound_panel(study):
    fit = study.get("compound_grip")
    if not fit:
        return ""
    curves = fit["curves"]
    low = min(min(c["mu"]) for c in curves.values())
    high = max(max(c["mu"]) for c in curves.values())
    span = max(high-low, .001)
    last = max(c["age"][-1] for c in curves.values())
    def x(age):
        return 44 + 292*(age-1)/max(1, last-1)

    def y(mu):
        return 132 - 112*(mu-low)/span

    svg = []
    for value in [low, low+span/2, low+span]:
        svg.append(f'<path d="M44 {y(value)}h292" stroke="var(--line)"/>'
                   f'<text x="39" y="{y(value)+4}" text-anchor="end">{value:.3f}</text>')
    for age in sorted({1, 5, 10, 15, 20, last}):
        if age <= last:
            svg.append(f'<text x="{x(age)}" y="151" text-anchor="middle">{age}</text>')
    keys = []
    for name, colour, dash in [("SOFT", "var(--s1)", ""), ("MEDIUM", "var(--s3)", "7 3"),
                               ("HARD", "var(--ink)", "2 3")]:
        c = curves[name]
        points = " ".join(f"{x(a):.2f},{y(mu):.2f}" for a, mu in zip(c["age"], c["mu"], strict=True))
        svg.append(f'<polyline points="{points}" fill="none" stroke="{colour}" stroke-width="2.5" '
                   f'stroke-dasharray="{dash}"><title>{name.title()} effective grip</title></polyline>')
        keys.append(f'<li style="--compound:{colour}"><b>{name.title()}</b> · ages {c["age"][0]:g}–{c["age"][-1]:g}'
                    f'<br>μ {c["mu"][0]:.3f} → {c["mu"][-1]:.3f} · {c["sets"]} training sets'
                    f'<br>Grip loss {c["loss_pct"]:.2f}% per lap</li>')
    forecast = "final_sets" in fit
    corrected = ["Corrected pace"] if forecast else []
    rows = []
    for r in fit["scores"]:
        digits = 5 if r["metric"] == "Brake work" else 3
        models = ["shared", "compound"] + (["corrected"] if forecast else [])
        rows.append(["Drivers" if r["split"] == "driver" else "Final stints", r["metric"], r["n"],
                     *[f"{r[k]:.{digits}f}" for k in models]])
    scores = table(["Held out", "Metric", "Count", "Shared μ", "Compound μ", *corrected], rows)
    checks = table(["Held out", "Compound", "Laps", "Shared μ (s)", "Compound μ (s)", *corrected],
                   [["Drivers" if r["split"] == "driver" else "Final stints", r["tyre"].title(), r["n"],
                     f'{r["shared"]:.3f}', f'{r["compound"]:.3f}', *([f'{r["corrected"]:.3f}'] if forecast else [])]
                    for r in fit["by_compound"]])
    diagnosis = ""
    if forecast:
        shared_pace = next(r["shared_pace"] for r in fit["scores"]
                           if r["split"] == "stint" and r["metric"] == "Lap time")
        rows = [[g["driver"], g["tyre"].title(), g["start"], g["n"],
                 *[f'{g[k]:+.3f}' for k in ("lap_time", "calibrated", "level", "compound_s", "forecast")]]
                for g in fit["final_sets"]]
        breakdown = table(["Driver", "Tyre", "First green lap", "Laps", "Recorded", "Shared", "Level only",
                           "Compound", "Corrected"], rows)
        diagnosis = f"""<h3>Why the final stints changed</h3><p>Each number is the median of the last third
          minus the first third, in seconds. Positive means the driver slowed down. At least three laps per
          third are required. “Level only” changes the grip at the compound’s reference age while retaining the
          shared age slope. Adding the compound slope flattened the predicted slowdown for both final medium sets.</p>
          {breakdown}<p>The last medium training set began its green sample on lap
          {fit["latest_training_start"]["MEDIUM"]}. The forecast fits elapsed pace to the compound replay on training
          laps using tyre age, compound, driver, opening stint, race progress and proximity to cars ahead.
          For sets whose first supported lap is later than any training start on that compound, it averages
          the subsequent predicted changes from the shared physics and the fitted pace clock. Both start at
          the same predicted time. Brake windows use the compound physics trace.</p>
          {pace_clock_comparison(fit)}
          <p>For context, the existing shared-grip elapsed-pace forecast scores {shared_pace:.3f} s per lap
          on the final-stint holdout. This comparison reuses the Barcelona benchmark.</p>"""
    sensitivity = table(["Compound", "Estimated loss per lap", "Leaving out one set"],
                        [[name.title(), f'{c["loss_pct"]:.2f}%',
                          f'{c["loss_range"][0]:.2f}% to {c["loss_range"][1]:.2f}%']
                         for name, c in curves.items()])
    return f"""<section class="stint-panel compound-panel"><div class="stint-heading"><h2>Grip by compound</h2>
      <span>Estimated · field reference car</span></div><div class="compound-layout"><figure>
      <figcaption>Effective friction coefficient (μ)</figcaption>
      <svg role="img" aria-label="Effective friction coefficient versus tyre age for soft, medium and hard sets"
        viewBox="0 0 354 158">{''.join(svg)}</svg><figcaption>Tyre age in laps</figcaption></figure>
      <ul>{''.join(keys)}</ul></div><details><summary>Fit and held-out comparison</summary>
      <p>Five corner sections supply measured traversal times. The fit adjusts the shared grip curve for each
      compound using training laps, accounting for the model’s team, fuel, traffic and weather inputs.
      Persistent timing offsets are removed by section. Pace management and racing-line differences can still
      affect the estimates. Absolute μ depends on the assumed car and aerodynamic load.</p>
      <p>Curves span observed training ages. Beyond that range the test keeps the nearest fitted correction
      and continues the shared ageing rate. The tyre-wear and brake-heat charts use the shared curve.</p>
      <p>Mean absolute errors on the same held-out laps. Timing errors are in seconds.
      Brake-work error is the distance outside the telemetry-derived interval in MJ.</p>{scores}
      {diagnosis}<h3>Lap-time error by compound</h3>{checks}
      <h3>Sensitivity to the training sets</h3><p>Range of estimated grip loss per lap when each
      training set of that compound is omitted in turn, keeping the shared calibration fixed.</p>
      {sensitivity}</details></section>"""


def final_medium_panel(d):
    fit = d["barcelona"].get("compound_grip", {})
    forecasts = fit.get("predictions", {})
    changes = {r["driver"]: r for r in fit.get("final_sets", []) if r["tyre"] == "MEDIUM"}
    series = {}
    for code, rows in d.get("timeline", {}).get("drivers", {}).items():
        assigned = [r for r in rows if r.get("stint") is not None]
        if not assigned or assigned[-1]["compound"] != "MEDIUM":
            continue
        final_set = assigned[-1]["stint"]
        forecast = {int(n): v for n, v in forecasts.get(code, {}).items()}
        matched = [(r["lap"], r["time"], forecast[r["lap"]]) for r in assigned
                   if r["stint"] == final_set and r.get("green") and r["time"] is not None and r["lap"] in forecast]
        if matched:
            series[code] = sorted(matched)
    if not series:
        return ""
    from math import ceil, floor

    points = [p for laps in series.values() for p in laps]
    lo = floor(min(min(p[1:]) for p in points))
    hi = max(lo+1, ceil(max(max(p[1:]) for p in points)))
    start, end = min(p[0] for p in points), max(p[0] for p in points)

    def x(n):
        return 34 + 220*(n-start)/max(1, end-start)

    def y(seconds):
        return 89 - 72*(seconds-lo)/(hi-lo)

    cards = []
    for code, laps in series.items():
        svg = []
        for v in [lo, (lo+hi)/2, hi]:
            svg.append(f'<path d="M34 {y(v)}h220" stroke="var(--line)"/>'
                       f'<text x="29" y="{y(v)+3}" text-anchor="end">{v:g}</text>')
        for n in (start, (start+end)//2, end):
            svg.append(f'<text x="{x(n)}" y="108" text-anchor="middle">L{n}</text>')
        for index, colour, dash in [(1, "var(--ink)", ""), (2, "var(--s3)", "4 3")]:
            path = []
            previous = None
            for point in laps:
                n = point[0]
                path.append(f'{"L" if previous == n-1 else "M"}{x(n):.1f} {y(point[index]):.1f}')
                svg.append(f'<circle cx="{x(n):.1f}" cy="{y(point[index]):.1f}" r="1.6" fill="{colour}"/>')
                previous = n
            svg.append(f'<path d="{" ".join(path)}" fill="none" stroke="{colour}" stroke-width="1.6" '
                       f'stroke-dasharray="{dash}"/>')
        change = changes.get(code)
        note = (f'Recorded <b>{change["lap_time"]:+.3f} s</b> · forecast <b>{change["forecast"]:+.3f} s</b>'
                if change else "Too few laps for an early-to-late comparison.")
        name = escape(d["cars"][code]["last"])
        cards.append(f'<article><h3>{name}</h3><small>{len(laps)} matched green laps</small>'
                     f'<svg viewBox="0 0 268 115" role="img" aria-label="{name} recorded and forecast lap times">'
                     f'{"".join(svg)}</svg><p>{note}</p><button type="button" data-medium-driver="{escape(code)}" '
                     f'data-start="{laps[0][0]}">Inspect {name}’s laps</button></article>')
    return f"""<section class="stint-panel medium-finals"><div class="stint-heading"><h2>Final medium stints</h2>
      <div class="plot-key"><span class="actual-key">Recorded</span>
      <span class="forecast-key">Corrected forecast</span></div></div>
      <p class="stint-caption">Lap time in seconds. Gaps mark laps outside the comparison.
      The change below each chart compares the last third with the first third.</p>
      <div class="medium-grid">{''.join(cards)}</div></section>"""


def trend_panels():
    return """<div class="stint-charts stint-trends">
      <section class="stint-panel wear-panel" aria-labelledby="wearHeading">
        <div class="stint-heading"><h2 id="wearHeading">Tyre wear</h2><span class="trace-source">Estimated</span></div>
        <p class="trend-metric"><strong id="wearValue">—</strong> <span>grip lost vs fresh</span></p>
        <p class="stint-caption" id="wearLap"></p>
        <div class="trend-plot" id="wearPlot"></div>
        <p class="trend-note">Compound and tyre age come from the stint record. Tread depth is unavailable.</p>
      </section>
      <section class="stint-panel heat-panel" aria-labelledby="heatHeading">
        <div class="stint-heading"><h2 id="heatHeading">Brake heat</h2><span class="trace-source">Simulated</span></div>
        <p class="trend-metric"><strong id="heatValue">—</strong> <span>peak front-disc heat</span></p>
        <p class="stint-caption" id="heatLap"></p>
        <div class="trend-plot" id="heatPlot"></div>
        <p class="trend-note">Stored energy above ambient for both front discs. Gaps mark laps without a simulation.</p>
      </section>
    </div>"""


def pit_exit_panel(study):
    if "pit_exit" not in study:
        return ""
    scores = study["pit_exit"]["scores"]
    rows, changes = [], []
    for key, label in (("driver", "Held-out drivers"), ("stint", "Final stints"), ("early_held", "Early · held out")):
        r = scores[key]
        band = f'{r["in_band"]}/{r["band_laps"]}'
        rows.append([label, r["laps"], f'{r["baseline"]["lap"]:.3f}', f'{r["pace"]["lap"]:.3f}', band])
        changes.append([label, r["changes"], f'{r["baseline"]["change"]:.3f}', f'{r["pace"]["change"]:.3f}'])
    times = table(["Sample", "Count", "Usual traffic", "Rejoin", "Inside band"], rows)
    trends = table(["Sample", "Count", "Usual traffic", "Rejoin"], changes)
    horizon = table(["Sample", "Laps since exit", "Count", "Inside band", "Usual traffic", "Rejoin"],
                    [[label if i == 0 else "", b["since"], b["laps"], f'{b["in_band"]}/{b["band_laps"]}',
                      f'{b["history_error"]:.3f}', f'{b["traffic_error"]:.3f}']
                     for key, label in (("driver", "Held-out drivers"), ("stint", "Final stints"),
                                        ("early_held", "Early · held out"))
                     for i, b in enumerate(scores[key].get("by_since", []))])
    early, driver = scores["early_all"], scores["driver"]
    return f"""<section class="stint-panel pit-exit" id="pit-exit">
      <div class="stint-heading"><h2>Forecast at pit exit</h2>
        <button type="button" class="exit-example" id="earlyExit">Inspect HAM’s first stop</button></div>
      <p class="stint-figure" id="exitTitle"></p><p class="stint-caption" id="exitContext"></p>
      <div id="exitVisual"><div class="plot-key"><span class="recorded-key">Recorded green lap</span>
        <span class="forecast-key">Usual-traffic forecast</span><span class="exit-band-key">Unbenched 90% band</span>
        <label class="shared-pace-key"><input id="exitRejoin" type="checkbox"> Rejoin forecast</label></div>
        <div id="exitPlot"></div><p id="exitSelected" class="stint-caption" aria-live="polite"></p>
        <h3>Traffic through the stint</h3><div id="exitTraffic"></div>
        <p class="stint-caption">Brighter cells mean closer running. Exposure averages how close the car was
          inside a two-second gap at each timed turn. A dash marks missing telemetry.</p></div>
      <details class="more"><summary>Held-out results and forecast method</summary><div class="stint-fold">
        <h3>Lap-time error · seconds</h3>{times}
        <h3>Early-to-late change error · seconds</h3>{trends}
        <h3>Band coverage and traffic-exposure error by laps since exit</h3>{horizon}
        <p>The tables show mean absolute error. Both forecasts use the same pace fit.
          The usual-traffic forecast uses the driver’s earlier average exposure and is the one drawn by default.
          The rejoin forecast adds the estimated gap to the car ahead and recent available pace, then lets that
          signal fade. A car that catches the one ahead is taken to pass it.
          The unweighted exit projection scored {scores["driver"]["raw"]["lap"]:.3f} s on unseen drivers and
          {scores["stint"]["raw"]["lap"]:.3f} s on final stints. Weighting uses earlier corner telemetry and
          completed training laps after earlier stops.</p>
        <p>All {driver["eligible_laps"]} original driver-holdout laps were checked. {driver["opening"]} were on
          starting tyres. The final-stint comparison includes all {scores["stint"]["laps"]} laps.
          Early means a first replacement set started before lap 17. Across the field,
          {early["issued"]}/{early["eligible_sets"]} early stops received forecasts and {early["sets"]} had scored
          green laps. The early held-out row overlaps the main comparison.</p>
        <p>Each forecast is fixed at pit exit for green running on that set. Pace is fitted to completed training
          laps, pooling teams and compounds when a driver or tyre has little history. No synthetic bench covers
          this forecast yet, so the shaded band is provisional. It combines the 90th percentiles of earlier
          cross-driver pace errors and of their trends per lap, so it widens with laps since exit. Its observed
          coverage is shown above. On early held-out laps the usual-traffic forecast averaged
          {scores["early_held"]["baseline"]["bias"]:+.2f} s per lap against the recorded time (positive is slower).
          The fit has no term for the step onto a fresh set, and the laps before the first stops cannot identify one.
          Stops, out-laps and neutralised laps have no recorded comparison point.</p></div></details>
      </section>"""


def phase_backtest_panel(study):
    summary = study.get("phase_backtest", {})
    if not summary:
        return ""
    labels = {"pace": "Pace alone", "s6": "Original S6", "pooled": "Pooled grip", "phases": "Pooled grip with phases"}

    def seconds(value):
        return "—" if value is None else f"{value:.2f}"

    rows, audits = [], []
    for circuit, results in summary.items():
        for row in results:
            if row["group"] == "all stops":
                continue
            sample = f'{circuit} · {row["group"]}'
            model = labels[row["model"]]
            rows.append([sample, model, f'{row["issued"]}/{row["stops"]}', seconds(row["median_lap_error_s"]),
                         seconds(row["median_observed_span_error_s"]),
                         f'{row["covered_20lap_stints"]}/{row["observed_20lap_stints"]}',
                         row["observed_20lap_stints"] - row["tested_20lap_stints"],
                         seconds(row["median_interval_width_s"])])
            audits.append([sample, model, row["audit_failures"],
                           f'{row["audit_covered"]}/{row["audit_races"]}',
                           seconds(row["median_stop_audit_error_s"])])
    observed = table(["Sample", "Model", "Forecasts", "Lap error (s)", "Observed-span trend error (s)",
                      "20-lap coverage", "Without finite interval", "Median interval width (s)"], rows)
    synthetic = table(["Sample", "Model", "Failed fits", "Audit races covered", "Median trend error (s)"], audits)
    fallback = sum(row.get("air_fallback_stops", 0) for results in summary.values() for row in results
                   if row["group"] == "all stops" and row["model"] == "pooled")
    air_note = (f"<p>Pre-stop telemetry left the local dirty-air correction unresolved at {fallback} stops. "
                "The pooled versions estimated grip with a zero local correction and kept the traffic term "
                "in the pace model.</p>" if fallback else "")
    early = [row for results in summary.values() for row in results
             if row["group"] == "first stop before lap 17" and row["model"] == "pooled"]
    held, scored = (sum(row[k] for row in early) for k in ("covered_20lap_stints", "tested_20lap_stints"))
    share = f"all {scored}" if held == scored else f"{held} of {scored}"
    early_note = (f" The pooled fit held {share} early first stops it could score over 20 laps, too few to judge "
                  "95% coverage." if scored else "")
    note = known_error("The 95% intervals are calibrated on synthetic races whose tyres lose pace in a straight line. "
                       "Real sets lose it fast for about nine laps and then level off, so at early stops the "
                       f"intervals are sized for errors the real races don't make.{early_note}")
    return f"""<details class="stint-panel more" id="stint-phase-backtest">
      <summary>20-lap tyre forecast validation</summary><div class="stint-fold">{note}
        <p>Forecasts use laps and telemetry available at the stop. Pace alone and both pooled fits let tyre age
          change slope once, at the break (4–12 laps) that best fits the laps before the stop. The phase variant
          adds measured entry and exit times from completed laps to the same pooled grip fit. Original S6 uses the
          full lap solver anchored to race pace at the start of the set. Errors are median absolute errors.</p>
        <h3>Real stints</h3>{observed}
        <p>Shorter stints test the trend over the observed span. A 95% interval is scored only when the stint has
          timing through lap 20 of the forecast. Coverage counts stints held by a finite interval.</p>
        {air_note}
        <h3>Synthetic audit at the same stops</h3>{synthetic}
        <p>A calibration fit failure contributes an unbounded error. Width is reported for finite issued intervals.</p>
      </div></details>"""


def workspace(d):
    study = d.get("barcelona")
    if not study:
        return ""
    scores = {(r["metric"], r["split"], r["model"]): r for r in study["scores"]}
    models = ["current", "combined", "fixed", "race"]
    labels = ["Team sim", "S6/S7", "Revised path", "Race conditions"]
    if "race_fit" in study:
        models.append("calibrated")
        labels[-1:] = ["Previous race", "Corrected race"]

    def accuracy(metric):
        forecast = "final_changes" in study and metric in ("lap_s", "lap_change_s")
        row_models = models + (["pace"] if forecast else [])
        rows = []
        for split, label in (("driver", "Drivers"), ("stint", "Final stints")):
            results = [scores[metric, split, model] for model in row_models]
            rows.append([label, results[0]["n"], *[f'{r["mae"]:.3f}' for r in results]])
        return table(["Held out", "Count", *labels, *(["Expected pace"] if forecast else [])], rows)

    same_laps = ""
    if ("lap_s", "driver", "pace_same_laps") in scores:
        rows = []
        for metric, unit in (("lap_s", "lap time"), ("lap_change_s", "early-to-late change")):
            for split, group in (("driver", "Drivers"), ("stint", "Final stints")):
                values = [scores[metric, split, m] for m in
                          ("published_physics", "calibrated_same_laps", "published_pace", "pace_same_laps")]
                rows.append([f"{group} · {unit}", values[0]["n"], *[f'{r["mae"]:.3f}' for r in values]])
        matched = table(["Test", "Count", "Prior physics", "New physics", "Prior pace", "New pace"], rows)
        unscored = sum(scores["lap_s", split, "calibrated"]["n"] - scores["lap_s", split, "published_physics"]["n"]
                       for split in ("driver", "stint"))
        left_out = (f"{unscored} held-out laps are left out: they come from tyre sets whose boundaries the pit log "
                    "has since corrected, which the previous release never forecast. " if unscored else "")
        same_laps = f"""<details class="more" id="matched-release"><summary>Previous release on the same green laps
          </summary><p>Mean absolute error in seconds. Both releases use the same drivers, tyre sets and timed laps.
          {left_out}The filter checks each car from lap start to finish against the race-control clock.
          Both sides use the first and last thirds of the remaining laps.</p>{matched}</details>"""

    ham = study["ham44"]
    ham_pace = f'The stint pace fit predicts {ham["pace"]:.3f} s.' if "pace" in ham else ""
    section_rows = [[r["section"], *[f'{r[m]:+.3f}' for m in models[1:]]]
                    for r in study["ham_sections"]]
    sections = table(["Section", *[f"{label} (s)" for label in labels[1:]]], section_rows)
    tyres = {(r["corner"], r["traffic"]): r for r in study["tyres"]}
    field = []
    for corner in sorted({n for n, _ in tyres}):
        all_gaps, clear = tyres[corner, "all"], tyres[corner, "clear"]
        field.append([f"T{corner}", f'{all_gaps["stint_median"]:+.3f} s', f'{all_gaps["up"]}/{all_gaps["stints"]}',
                      f'{clear["up"]}/{clear["stints"]}'])
    field_table = table(["Turn", "Median change", "Slower stints", "Slower with ≥2 s gap"], field)
    b, resets = study["brakes"], study["tyre_resets"]
    fixed, declining = (study["braking_change"][k] for k in ("fixed_20", "declining"))
    drivers = "".join(f'<option value="{escape(code, quote=True)}">{escape(code)} · {escape(d["cars"][code]["last"])}'
                      '</option>' for code in sorted(study["sets"]))
    phases = table(["Turn", "Timed early/late", "Split early/late", "Total (s)", "Entry (s)", "Exit (s)",
                    "Minimum (km/h)"], body_id="phaseRows")
    windows = table(["Turn", "Wheel work (MJ)", "Friction (MJ)", "Window edges"], body_id="brakeRows")
    field_bar = "".join(
        f'<span class="{cls}" style="flex:{count}" title="{text} · {count} laps"></span>'
        for cls, text, count in (("t10", "T10 higher", b["a_greater"]), ("t7", "T7 higher", b["b_greater"]),
                                 ("overlap", "Ranges overlap", b["overlap"])) if count)
    forecast_key = ('<span class="forecast-key">Estimated compound pace</span>'
                    if "predictions" in study.get("compound_grip", {}) else "")
    shared_toggle = ('<label class="shared-pace-key"><input id="sharedPaceToggle" type="checkbox"> '
                     'Compare shared-grip pace</label>'
                     if "shared_predictions" in study.get("compound_grip", {}) else "")
    traffic_chart = """<div class="subchart"><h3>Traffic at each turn</h3><p id="trafficLap" class="stint-caption"></p>
      <div id="trafficTurns"></div><p class="stint-caption">Seconds since the car ahead passed the same turn,
      estimated from position telemetry. Amber marks a gap under 2 s. A dash means no usable crossing.</p></div>""" \
        if "corner_gaps" in study.get("compound_grip", {}) else ""
    trends = trend_panels() if "trends" in study else ""
    sources = """<details><summary>How wear and heat are estimated</summary><div class="stint-fold">
      <h3>Tyre grip</h3><p>Compound and starting tyre age come from the stint record. Each race lap adds one
      lap of age, including neutralised laps. A used set keeps its previous mileage. The line shows the fitted
      reduction in effective mechanical grip relative to age zero. The same age curve applies to all
      compounds. Tread depth and remaining tyre life are unmeasured.</p>
      <h3>Front-disc heat</h3><p>The corrected lap simulation estimates braking input and cooling around
      the whole circuit. It assigns 55% of wheel braking to the front pair and halves retained heat every
      500 metres. Each point is the highest stored energy above ambient on that lap. Heat carries over
      between consecutive modelled laps. At the start of a run or after a gap, the model starts in thermal
      equilibrium for that lap. Disc temperatures in degrees are unavailable from public telemetry.</p>
      </div></details>""" if trends else ""
    return f"""<section class="ws" id="ws-stint" hidden>
  <div class="stint-board">
    <header class="stint-head"><div><h1>Tyres &amp; brakes</h1>
      <p id="stintSubtitle"></p></div>
      <div class="stint-pickers">
        <label>Driver<select id="stintDriver">{drivers}</select></label>
        <label>Tyre set<select id="stintSet"></select></label>
        <label>Race lap<select id="brakeLap"></select></label>
      </div>
    </header>
    <section class="strategy-band" aria-label="Race tyre strategy">
      <div class="stint-heading"><h2>Tyre strategy</h2><span id="stintSpan"></span></div>
      <div id="tyreStrip" role="group" aria-label="Select a tyre stint"></div>
      <div class="stint-axis" id="tyreAxis"></div>
    </section>
    {pit_exit_panel(study)}
    {phase_backtest_panel(study)}
    {final_medium_panel(d)}
    {trends}
    {compound_panel(study)}
    <div class="stint-charts">
      <section class="stint-panel pace-panel">
        <div class="stint-heading"><h2>Stint pace</h2><span>Lap time · seconds</span></div>
        <p class="stint-figure" id="paceFigure"></p>
        <p class="stint-caption" id="paceCaption"></p>
        <div id="stintPacePlot"></div>
        <div class="plot-key"><span class="recorded-key">Recorded pace</span>
          <span class="median-key">Early / late median</span>
          <span class="period-key">Neutralised laps</span>{forecast_key}{shared_toggle}</div>
        <p class="stint-caption" id="paceSelection"></p>{traffic_chart}
        <div class="stint-heading subchart"><h3>Time change by corner</h3>
          <label class="stint-filter">Traffic<select id="phaseTraffic"><option value="all">All gaps</option>
            <option value="clear">Gap ≥2 s</option></select></label></div>
        <div id="phaseBars"></div>
        <p class="stint-caption">Last third versus first third of the set. Bars to the right show slower corners.</p>
      </section>
      <section class="stint-panel brake-panel">
        <div class="stint-heading"><h2>Brake work</h2><span>Estimated from telemetry</span></div>
        <p class="stint-figure" id="brakeVerdict"></p><p class="stint-caption" id="brakeContext"></p>
        <svg id="stintBrakeMap" role="img" aria-label="Barcelona circuit with turns 7 and 10 marked"></svg>
        <div class="stint-heading subchart"><h3>Energy under braking</h3>
          <label class="stint-filter">Fuel<select id="brakeFuel"><option value="declining">Race estimate</option>
            <option value="fixed_20">Fixed 20 kg</option></select></label></div>
        <div id="brakeRanges"></div>
        <p class="stint-caption">Bands show the estimated range. Circle area on the map shows the lower bound.</p>
      </section>
    </div>
    <section class="stint-field"><div><h2>Across the field</h2>
      <p>Turn 10 took more braking work on <strong>{b["a_greater"]} of {b["pairs"]}</strong> matched laps
        outside Ferrari, at fixed 20 kg fuel.</p></div>
      <div><div class="field-strip" aria-hidden="true">{field_bar}</div><div class="field-key">
        <span class="t10">T10 higher · {b["a_greater"]}</span><span class="t7">T7 higher · {b["b_greater"]}</span>
        <span class="overlap">Overlap · {b["overlap"]}</span></div></div>
    </section>
    <div class="stint-details"><h2>Detailed analytics</h2>
      {sources}
      <details><summary>Corner timing and braking windows</summary>
        <div class="stint-fold"><h3>Corner changes on this set</h3>
          <p>Each third needs three timed passages. Entry and exit meet at the sampled speed minimum.</p>{phases}
          <h3>Brake windows on the selected lap</h3>{windows}
          <p>Wheel work includes friction and electrical recovery. The friction range allows up to 350 kW
          of recovery at 85% efficiency. The comparison above requires one continuous window per corner
          with compatible bounds. These are energy estimates. Disc temperature and tread depth are unmeasured.</p>
        </div></details>
      <details><summary>Tyre and brake patterns across drivers</summary><div class="stint-fold">
        <p>{len(study["sets"])} drivers contributed {study["green_laps"]:,} green laps to the study.
        Field comparisons below exclude Ferrari.</p>{field_table}
        <p>At Turn 10, {resets["faster"]} of {resets["count"]} qualifying changes to younger tyres of the same
        compound were faster after the stop. Median change {resets["median_s"]:+.3f} s.</p>
        <p>Turn 10’s median braking margin over Turn 7 was positive in {b['stints_positive_margin']} of
        {b['stints']} stints. Across {fixed["count"]} qualifying stints, the late-minus-early change in Turn 10’s
        lower work bound was {fixed["median"]:+.3f} MJ at fixed fuel and {declining["median"]:+.3f} MJ
        with declining fuel.</p></div></details>
      <details><summary>Model accuracy and held-out comparisons</summary><div class="stint-fold">
        <h3>Mean absolute lap-time error</h3><p>Seconds per lap on six held-out drivers or 14 held-out final sets.</p>
        {accuracy("lap_s")}{same_laps}
        <h3>Braking and pace change</h3><p>Mean error outside the S7 work interval in MJ per window.</p>
        {accuracy("work_mj")}<p>Mean absolute early-to-late change error in seconds per stint.</p>
        {accuracy("lap_change_s")}{final_stints_card(study)}</div></details>
      <details><summary>Hamilton lap 44 and race-model assumptions</summary><div class="stint-fold">
        {table(["Timing", *labels], [[f'{ham[k]:.3f} s' for k in ("lap_time", *models)]])}
        <p>{ham_pace} <a href="{HAM_REPLAY}">Open Hamilton’s lap 44 with the revised sim</a></p>
        <p>Official elapsed time minus simulated time in each section. Positive values mean the sim was faster.</p>
        {sections}{conditions_card(study)}
        <p>The revised path uses measured section distances and corner speeds. The race replay adds lap-start
        weather, corner gaps and a 70 kg starting fuel load with 0.976 kg burned per lap by distance.
        Missing gaps use the training reference.</p>
        <p>The front axle takes an assumed 55% of braking work. The rear MGU-K can send up to 350 kW to the
        battery at 85% efficiency. The front discs cool with an illustrative 500 m half-distance.
        The heat trace reports excess energy above ambient on a repeated lap.</p>
      </div></details>
    </div>
  </div>
</section>"""
