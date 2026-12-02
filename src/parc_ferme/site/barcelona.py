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
      The corrected replay fits effective drag on powered straight-mode runs to 523 training laps.
      The fit selected {fit["cda"]:.2f} m². Each run rejoins the original entry speed for the next braking
      or cornering segment. The per-segment wheel braking work is preserved.</p>
      <details class="more"><summary>Braking error for each condition</summary>{brakes}</details></div>"""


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
        rows = []
        for split, label in (("driver", "Drivers"), ("stint", "Final stints")):
            results = [scores[metric, split, model] for model in models]
            rows.append([label, results[0]["n"], *[f'{r["mae"]:.3f}' for r in results]])
        return table(["Held out", "Count", *labels], rows)

    ham = study["ham44"]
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
      {accuracy("lap_s")}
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
      <p><a href="{HAM_REPLAY}">Open Hamilton’s lap 44 with the revised sim</a></p>
      <details class="more"><summary>Where the sim gained and lost time</summary>
        <p>Official elapsed time minus simulated time. Positive values mean the sim was faster.</p>{sections}
      </details>
    </div>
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
