"""The Barcelona lap benchmark and S6/S7 stint inspection workspace."""

from html import escape

HAM_REPLAY = "#ws=lap&amp;a=HAM&amp;b=LEC&amp;lap=fastest&amp;sim=1"


def table(headers, rows=(), body_id=None):
    heads = "".join(f'<th scope="col">{escape(h)}</th>' for h in headers)
    body = "".join("<tr>" + "".join(f'<td class="{"" if i == 0 else "n"}">{escape(str(c))}</td>'
                                    for i, c in enumerate(row)) + "</tr>" for row in rows)
    attr = f' id="{body_id}"' if body_id else ""
    return f'<div class="tbl-wrap"><table class="tbl"><thead><tr>{heads}</tr></thead><tbody{attr}>{body}' \
           '</tbody></table></div>'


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
    if ("lap_s", "driver", "published_pace") in scores:
        rows = []
        for metric, unit in (("lap_s", "lap time"), ("lap_change_s", "early-to-late change")):
            for split, group in (("driver", "Drivers"), ("stint", "Final stints")):
                values = [scores[metric, split, m] for m in
                          ("published_physics", "calibrated", "published_pace", "pace")]
                rows.append([f"{group} · {unit}", values[0]["n"], *[f'{r["mae"]:.3f}' for r in values]])
        matched = table(["Test", "Count", "Prior physics", "New physics", "Prior pace", "New pace"], rows)
        same_laps = f"""<details class="more" id="matched-release"><summary>Previous release on the same green laps
          </summary><p>Mean absolute error in seconds. Both releases use the same drivers, tyre sets and timed laps.
          The filter checks each car from lap start to finish against the race-control clock.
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
    return f"""<section class="ws" id="ws-stint" hidden>
  <div class="ws-grid">
    <div class="card"><div class="card-h">Held-out lap accuracy</div>
      <p>Mean absolute lap-time error in seconds. Each column uses the same test laps from
      six held-out drivers or 14 held-out final stints.</p>
      {accuracy("lap_s")}{same_laps}
      <p>The revised path uses measured section distances and corner speeds. The race replay adds observed weather,
      corner traffic, changing mass and rear-axle energy recovery.</p>
      <details class="more"><summary>Brake-work and stint-change errors</summary>
        <p>Mean distance outside the S7 work interval (MJ per sampled brake window).</p>{accuracy("work_mj")}
        <p>Mean absolute error in early-to-late lap-time change (s per qualifying stint).</p>{accuracy("lap_change_s")}
      </details>
    </div>
    <div class="card"><div class="card-h">Hamilton · lap 44</div>
      {table(["Timing", *labels],
             [[f'{ham[k]:.3f} s' for k in ("lap_time", *models)]])}
      <p>{ham_pace} <a href="{HAM_REPLAY}">Open Hamilton’s lap 44 with the revised sim</a></p>
      <details class="more"><summary>Where the sim gained and lost time</summary>
        <p>Official elapsed time minus simulated time. Positive values mean the sim was faster.</p>{sections}
      </details>
    </div>
    {final_stints_card(study)}
    {conditions_card(study)}
    <div class="card"><div class="card-h">S6 · tyre patterns outside Ferrari</div>
      <p>Last third minus first third of the same tyre set. Positive time means the corner took longer on older tyres.
      The gap filter uses the car ahead at that corner.</p>{field_table}
      <p>At Turn 10, {resets["faster"]} of {resets["count"]} qualifying changes to younger tyres of the same
      compound were faster after the stop. The median time change was {resets["median_s"]:+.3f} s.</p>
    </div>
    <div class="card"><div class="card-h">S7 · braking patterns outside Ferrari</div>
      <p>Turn 10 took more wheel braking work than Turn 7 on <strong>{b['a_greater']} of {b['pairs']}</strong>
      matched driver-laps at 20 kg fuel. The ranges overlapped on {b['overlap']} laps.
      Turn 7 was higher on {b['b_greater']}.</p>
      <p>The median margin favoured Turn 10 in {b['stints_positive_margin']} of {b['stints']} stints.
      Each pair uses two uninterrupted windows on the same lap. A corner wins when its lower bound exceeds
      the other corner’s upper bound.</p>
      <p>Across {fixed["count"]} qualifying stints, the median late-minus-early change in Turn 10’s lower
      wheel-work bound was {fixed["median"]:+.3f} MJ at fixed fuel and {declining["median"]:+.3f} MJ with declining
      fuel. The direction of this stint trend depends on the fuel assumption.</p>
    </div>
  </div>
  <div class="toolbar">
    <label class="sel"><span>Inspect driver</span><select id="stintDriver">{drivers}</select></label>
    <label class="sel"><span>Tyre set</span><select id="stintSet"></select></label>
    <span class="stint-coverage">{len(study["sets"])} drivers · {study["green_laps"]:,} green laps</span>
  </div>
  <div class="ws-grid">
    <div class="card"><div class="card-h">S6 · change through this stint</div>
      <label class="sel"><span>Traffic</span><select id="phaseTraffic"><option value="all">All gaps</option>
      <option value="clear">Gap ahead ≥2 s</option></select></label>
      <p>Entry ends and exit begins at the sampled speed minimum. Each change needs three passages in each third.
      Counts show how many passages support the total time and the split.</p>{phases}
    </div>
    <div class="card"><div class="card-h">S7 · sampled braking windows</div>
      <label class="sel"><span>Race lap</span><select id="brakeLap"></select></label>
      <label class="sel"><span>Fuel</span><select id="brakeFuel"><option value="declining">Race fuel estimate</option>
      <option value="fixed_20">Fixed 20 kg</option></select></label>
      <p id="brakeContext"></p>{windows}
      <p>These measured-window estimates use session-median air density. Wheel work includes electrical recovery
      and friction. The friction range allows up to 350 kW into the
      electrical system at 85% wheel-to-DC efficiency and assumes negligible engine braking and tyre scrub.
      A dash marks an unsupported estimate.</p>
    </div>
    <div class="card span2"><div class="card-h">What the replay accounts for</div>
      <p>The race replay uses the latest weather observation available at lap start for air density.
      It starts the race with an assumed 70 kg of fuel and burns 0.976 kg per lap, distributed by driven distance.
      Corner speeds respond to the observed gap to the car ahead. The response was fitted on training stints.
      Missing gaps use the training reference. This is a replay conditional on observed traffic.</p>
      <p>The model assumes the front axle takes 55% of wheel braking work. The rear MGU-K can send up to
      350 kW to the electrical system at 85% efficiency. Front discs shed heat to ambient air using an illustrative
      500 m cooling half-distance. The heat trace assumes a repeated lap and reports energy above ambient.
      Actual brake balance, disc temperatures, thermal fade and team battery strategy are unmeasured.</p>
    </div>
  </div>
</section>"""
