"""Measured Barcelona time budgets and the paired S8 envelope validation for the session page."""

from html import escape
from math import ceil
from statistics import median

from .barcelona import PRE_S1, known_error, table


def delta(value):
    return "—" if value is None else f"{value:+.3f}"


def budget_cells(budget):
    return [delta(budget[key] if budget else None) for key in ("corners", "straights", "lap")]


def sample_note(teams, few=10):
    """The ranking has no intervals yet, so name the rows that rest on the fewest matched laps."""
    thin = []
    for team in teams:
        laps = [r["field"]["laps"] for r in team["drivers"]]
        timed = [n for n in laps if n]
        if timed and len(timed) < len(laps):
            thin.append(f'{escape(team["team"])} ({timed[0]} laps from one driver, none from the other)')
        elif timed and min(timed) < few:
            thin.append(f'{escape(team["team"])} (one driver has {min(timed)} laps)')
    rows = f' The thinnest rows are {"; ".join(thin)}.' if thin else ""
    return known_error("These are means without intervals yet, so the page can’t say which gaps are bigger than "
                       f"lap-to-lap noise.{rows}")


def overview(teams):
    """A common seconds scale in both time columns preserves their relative magnitude."""
    keys = ("corners", "straights")
    limit = max(1, ceil(max((abs(r["field"][k]) for r in teams if r["field"] for k in keys), default=0)))
    rows = []
    for team in teams:
        budget = team["field"]
        cells = []
        for key in keys:
            if not budget:
                cells.append('<td class="n">—</td>')
                continue
            value = budget[key]
            width = 50 * abs(value) / limit
            start = 50-width if value < 0 else 50
            direction = "gain" if value < 0 else "loss"
            cells.append(f'<td class="n">{delta(value)}<span class="profile-scale" aria-hidden="true">'
                         f'<i class="{direction}" style="left:{start:.2f}%;width:{width:.2f}%"></i></span></td>')
        rows.append(f'<tr><th scope="row">{escape(team["team"])}</th>'
                    f'<td class="n">{team["cars_in_mean"]}/{len(team["drivers"])}</td>{"".join(cells)}'
                    f'<td class="n">{delta(budget["lap"] if budget else None)}</td></tr>')
    labels = ("Team", "Cars matched", "Corners (s)", "Straights (s)", "Lap (s)")
    heads = "".join(f'<th scope="col">{h}</th>' for h in labels)
    return (f'<div class="tbl-wrap"><table class="tbl profile-ranking"><thead><tr>{heads}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>'
            f'<p>Bars share a ±{limit} s scale. Gains extend left and losses extend right.</p>')


def team_card(d, profile, sections, straights):
    team = profile["team"]
    drivers = profile["drivers"]
    names = [r["code"] for r in drivers]
    title = " − ".join(names)
    rows, source = [], []
    for driver in drivers:
        code = driver["code"]
        timed = driver["field"]
        comparison = timed if timed["laps"] else driver["shared"]
        label = "Matched field" if timed["laps"] else "Same-lap field only"
        state = d.get("state_fit", {}).get("drivers", {}).get(code, [])
        burn = [lap["burn"][1] for lap in state if lap["phase"] == "green" and lap["burn"]]
        rows.append([d["cars"][code]["name"], label, comparison["laps"], *budget_cells(comparison["budget"]),
                     f"{median(burn):.2f}" if burn else "—"])
        source.append(comparison["budget"])
    driver_table = table(["Driver", "Reference", "Laps", "Corners (s)", "Straights (s)", "Lap (s)", "Burn (kg/lap)"],
                         rows)
    pairs = []
    for label, key in (("Matched teammates", "paired"), ("All shared green laps", "shared")):
        comparison = profile[key]
        pairs.append([label, comparison["laps"], *budget_cells(comparison["budget"])])
    pair_table = table([title, "Pairs", "Corners (s)", "Straights (s)", "Lap (s)"], pairs)
    section_rows = []
    for section in sections:
        values = [*source, profile["paired"]["budget"], profile["shared"]["budget"]]
        section_rows.append([section, "Straight" if section in straights else "Corner complex",
                             *[delta(b["sections"][section]) if b else "—" for b in values]])
    detail = table(["Section", "Type", *[f"{n} − field" for n in names], f"{title} matched", f"{title} all"],
                   section_rows)
    grip = next((r for r in d["grip"]["teams"] if r["team"] == team), None)
    grip_line = ""
    if grip:
        aero = grip["downforce_pct"]
        uncertainty = 1.96 * grip["downforce_se"]
        low, high = aero-uncertainty, aero+uncertainty
        resolution = " The interval includes the field mean." if low <= 0 <= high else ""
        grip_line = (f'<p>Effective grip versus field · slow {grip["slow_corner_pct"]:+.1f} ± '
                     f'{grip["slow_corner_se"]:.1f}% · fast {grip["fast_corner_pct"]:+.1f} ± '
                     f'{grip["fast_corner_se"]:.1f}% (one standard error).</p>'
                     f'<p>Estimated downforce relative to the mean team {aero:+.1f}% '
                     f'(approximate 95% interval {low:+.1f}% to {high:+.1f}%).{resolution}</p>')
    return f"""<details class="profile-team"><summary><strong>{escape(team)}</strong>
      <span>{escape(" / ".join(names))}</span></summary><div class="stint-fold">{grip_line}
      {driver_table}<h3>Teammate comparison</h3>{pair_table}<h3>Time by section · seconds</h3>
      {detail}</div></details>"""


def workspace(d):
    profiles = d.get("profiles")
    if not profiles:
        return ""
    teams = sorted(profiles["teams"], key=lambda r: r["field"]["lap"] if r["field"] else float("inf"))
    ranking = overview(teams)
    mass = ""
    if "assumed_start_mass_kg" in profiles:
        mass = (f' The replay assumes a starting mass of {profiles["assumed_start_mass_kg"]:.0f} kg for every entry, '
                f'including {profiles["assumed_start_fuel_kg"]:.0f} kg of fuel.')
    details = "".join(team_card(d, r, profiles["sections"], profiles["straights"]) for r in teams)
    return f"""<section class="ws profiles" id="ws-profiles" hidden><div class="ws-grid">
      <div class="card"><div class="card-h">Barcelona · car profiles</div><h2>Time gained and lost</h2>
      <p>Seconds per lap against comparable cars from other teams. Negative is faster.
      The two drivers carry equal weight when both have field matches.</p>{sample_note(teams)}{ranking}
      <details class="more"><summary>Lap selection and assumptions</summary><p>{profiles["complete_laps"]} green laps
      had timings at all eleven section gates. A match requires the same race lap and compound, tyre ages within
      five laps and average traffic exposure within 0.15 on a 0–1 scale. Exposure uses at least seven corner gaps.
      Each target lap carries equal weight. The four straight sections cover the start, approach to T4, back
      straight and run to the finish. Corner complexes include their short connecting sections. Fuel burn comes from
      the throttle/RPM estimate.{mass}
      Individual starting loads, wing settings and tow contributions remain uncertain.</p></details></div>
      <div class="card"><div class="card-h">Driver profiles</div><h2>Teammates by section</h2>
      <p>Open a team for both drivers’ field comparisons and their head-to-head on shared laps.
      Each signed teammate delta is the first listed driver’s time minus the second’s.
      Some pairs share only one comparable lap. The wider sample can include differences in tyres and traffic.</p>
      {details}</div>
      {energy_attribution_panel(d)}</div></section>"""


def envelope_panel(d):
    study = d.get("ggv")
    if not study:
        return ""
    labels = {"full field": "Full-field fit", "driver": "Held-out drivers", "stint": "Held-out final sets"}
    models = {"point_mass": "Point mass", "point_mass_refit": "Point mass, refitted",
              "two_track": "Two-track", "two_track_refit": "Two-track, refitted"}
    rows = [[labels[r["sample"]], models[r["model"]],
             r["corners"], f'{r["rms_kph"]:.2f}', f'{r["focus_rms_kph"]:.2f}'] for r in study["summary"]]
    corners = [[labels[r["sample"]], f'T{r["corner"]}', r["laps"], f'{r["observed_kph"]:.1f}',
                f'{r["point_mass"]-r["observed_kph"]:+.1f}', f'{r["two_track"]-r["observed_kph"]:+.1f}',
                f'{r["two_track_refit"]-r["observed_kph"]:+.1f}' if "two_track_refit" in r else "—"]
               for r in study["corners"]]
    turn_headers = ["Sample", "Turn", "Laps", "Measured (km/h)", "Point mass error", "Two-track error", "Refit error"]
    rms = {(r["sample"], r["model"]): r["rms_kph"] for r in study["summary"]}
    pairs = [(labels[s].lower(), rms[s, "two_track_refit"], rms[s, "point_mass_refit"]) for s in labels
             if (s, "two_track_refit") in rms and (s, "point_mass_refit") in rms]
    note = "" if all(four < point for _, four, point in pairs) else known_error(
        "Refitted on the same line, the two-track car doesn’t beat the point mass (RMS error, two-track vs point "
        "mass): " + ", ".join(f"{name} {four:.2f} vs {point:.2f} km/h" for name, four, point in pairs)
        + ". S8 hasn’t met its test, so the four-wheel model isn’t shown to improve corner speeds yet.")
    return f"""<div class="card span2"><div class="card-h">S8 · grip envelope</div><h2>Corner minimum speed</h2>
      <p>The first two solvers use the same line, grip and aero. The four-wheel model adds load-sensitive tyres,
      front/rear and left/right load transfer, and rear drive. Geometry and tyre shape are assumed.
      The refits estimate field grip and corner-mode downforce separately for each solver on the same line.
      The held-out groups use a car and line fitted only on training laps.</p>{note}
      {table(["Sample", "Solver", "Turns", "RMS error (km/h)", "T2, T8, T9 RMS (km/h)"], rows)}
      <details class="more"><summary>Measured speeds and signed errors by turn</summary>
      {table(turn_headers, corners)}
      </details></div>"""


def energy_lap_panel(d):
    report = d.get("optimal_energy")
    if not report:
        return ""
    scenarios = report["scenarios"]
    ref = next(r for r in scenarios if r["study"] == "grid" and r["cda_m2"] == .5 and r["harvest_cap_mj"] == 8.5)
    labels = {"speed rule": "Speed-gated deployment", "fine mesh": "Finer mesh",
              "fine mesh speed rule": "Speed-gated, finer mesh", "light fuel": "Light fuel", "heavy fuel": "Heavy fuel",
              "fresh set": "Younger tyres", "older set": "Older tyres"}
    headings = ["Policy or sensitivity", "Fuel (kg)", "Tyre age (laps)", "Lap (s)", "Straights (s)", "Deployed (MJ)"]
    sensitive = [(labels[s["study"]], s) for s in scenarios
                 if s["study"] in labels and s["cda_m2"] == .5 and s["harvest_cap_mj"] == 8.5]
    note = known_error(f"These numbers come from a run on 6 December, {PRE_S1}, so lap and straight times rest on "
                       "the old track distances.")
    rows = [[name, f'{r["fuel_kg"]:.0f}', f'{r["tyre_age"]:.0f}', f'{r["lap_s"]:.3f}',
             f'{r["straight_s"]:.3f}', f'{r["deploy_mj"]:.2f}'] for name, r in
            [("Energy-optimal", ref)] + sensitive]
    return f"""<div class="card span2" id="optimal-lap"><div class="card-h">Barcelona · energy-optimal lap</div>
      <h2>Where to spend the battery</h2>{note}<p>The solver uses the QSS line and two-track tyre limits.
      It chooses speed, engine power, electric power and braking around a flying lap. The battery returns to its
      starting charge. Every row assumes 0.50 m² of straight-mode drag. The Barcelona race limits include
      an 8.5 MJ recharge allowance and the three 250 kW deployment zones, with Overtake inactive.</p>
      {table(headings, rows)}
      <p>The speed-gated comparison allows deployment in the part of the lap selected by the QSS speed threshold.
      The optimiser can also harvest with the engine running. Its simplified controls omit the FIA power
      reduction ramp and resets. MPCC corner dynamics are a later stage.</p></div>"""


def energy_attribution_panel(d):
    report = d.get("optimal_energy")
    if not report:
        return ""
    scores, timing = report["validation"], report["held_times"]
    headers = ["Team", "Driver", "Laps", "Measured (s)", "Deployment (s)", "Drag (s)", "Remainder (s)"]

    def driver_table(sample):
        group = sorted((r for r in report["drivers"] if r["sample"] == sample), key=lambda r: (r["team"], r["driver"]))
        return table(headers, [[r["team"], r["driver"], r["matched_laps"], *[delta(r[k]) for k in
                                ("observed_s", "deployment_s", "drag_s", "residual_s")]] for r in group])

    joint, equal = timing["joint_mae_s"], timing["zero_delta_mae_s"]
    note = known_error(
        "The per-driver split between deployment and drag is not resolved. "
        + (f"On held-out laps this model’s error ({joint:.3f} s) is larger than predicting equal times "
           f"({equal:.3f} s), and at one circuit " if joint >= equal else "At one circuit ")
        + "battery use trades off against drag. The split won’t resolve until S8 and more circuits (S11) are in. "
        f"These numbers also come from the 6 December run, {PRE_S1}.")
    fine = report.get("fine_held_times")
    sensitivity = (f'At 12 m spacing the error is {fine["joint_mae_s"]:.3f} s. '
                   'The individual deployment and drag shares remain unresolved.' if fine else "")
    finer = table(["Driver", "Deployment (s)", "Drag (s)", "Remainder (s)"],
                  [[r["driver"], *[delta(r.get(k)) for k in ("fine_deployment_s", "fine_drag_s", "fine_residual_s")]]
                   for r in report["drivers"] if r["sample"] == "held"])
    return f"""<div class="card span2" id="energy-attribution"><div class="card-h">Barcelona · powered straights</div>
      <h2>How much of each car’s gain can the battery and drag explain?</h2>{note}
      <p>Four straight sections, in seconds per lap against matched drivers on other teams. Negative is faster.
      The measured column uses timing gates. The model columns vary straight-mode drag and the amount of energy
      a car cycles through the battery. They split the interaction equally. The remainder includes corner exits,
      traffic, wind, engine differences and model error.</p>
      <h3>Held-out race laps</h3><p>Both model inputs were frozen from training laps. Across {timing["matches"]}
      matched driver-laps the mean absolute error moved from {timing["zero_delta_mae_s"]:.3f} s for a prediction
      of equal times to {timing["joint_mae_s"]:.3f} s on the 24 m mesh. {sensitivity}</p>
      {driver_table("held")}
      <p>Each car needs five training laps for its own fit and a matched peer for a time comparison.
      The analysis uses gaps, compound and tyre age to match cars. The real battery trace, drag, wing setting
      and starting fuel are unknown.</p>
      <details class="more"><summary>Same held-out drivers with half the mesh spacing</summary>
      <p>Repeats the entire drag and deployment fit with a 12 m mesh. Changes in the individual
      contributions show how strongly the split depends on the numerical solution.</p>{finer}</details>
      <details class="more"><summary>All comparable laps, including fitted laps</summary>{driver_table("all")}</details>
      <details class="more"><summary>Held-out exit-speed checks</summary><p>Mean absolute error across
      {report["held_windows"]} full-throttle windows, in km/h. The local speed comparison uses past entry speeds,
      locations and acceleration.</p>
      {table(["Model", "Error (km/h)"], [[name, f"{scores[key]:.2f}"] for key, name in ENERGY_MODEL_LABELS])}
      </details></div>"""


ENERGY_MODEL_LABELS = (("shared", "Shared drag and deployment"), ("deployment_only", "Car-specific deployment"),
                       ("drag_only", "Car-specific drag"), ("joint", "Car-specific drag and deployment"),
                       ("local_speed", "Local speed history"))
