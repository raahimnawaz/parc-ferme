"""Car systems markup and the recovery limits printed alongside each estimate."""
from html import escape

from .barcelona import known_error, table


def shows(d):
    fit = d.get("state_fit") or {}
    return bool(d.get("systems") and all(fit.get(k, {}).get("passed") for k in ("audit", "effect_audit")))


def _checks(data, grip):
    labels = {"cornering": "Corner grip", "braking": "Braking grip", "wheel_energy": "Wheel work",
              "peak_heat": "Peak heat per zone", "deposited": "Heat deposited per lap", "mean_heat": "Mean lap heat"}
    parts, failures = [], 0
    for key, report in data.get("checks", {}).items():
        for name, row in report["strata"].items():
            if (name in ("braking", "cornering")) != grip:
                continue
            unit = " pp" if grip else "%"
            test = "Sampled sim" if key == "sim" else "Replay"
            metrics = [f'{k} {row[k]:.2f}{unit} (target ≤ {target:g}{unit})'
                       for k, target in row["tolerance"].items() if row.get(k) is not None]
            text = f'{test} · {labels[name]} · ' + (", ".join(metrics) or "no supported observations")
            text += f' · {row["n"]} scored'
            if row.get("missing"):
                text += f' · {row["missing"]} unavailable'
            if row.get("coverage") is not None:
                text += f' · {row["coverage"]:.0%} inside band'
            failures += int(not row["passed"])
            parts.append(f'<p>{text}</p>' if row["passed"] else known_error(text))
    summary = "Grip error · percentage points" if grip else "Brake error · relative to simulation"
    if failures:
        summary += f' · {failures} of {len(parts)} checks outside target'
    return f'<details><summary>{summary}</summary>{"".join(parts)}</details>'


def workspace(d, car_model="", car_page=""):
    """The Car systems tab. `car_model` holds the attributes that tell car3d.js where the 3D car is, and `car_page` is
    the page that credits it."""
    if not shows(d):
        return ""
    data = d["systems"]
    options = "".join(f'<option value="{escape(k)}">{escape(k)} · {escape(d["cars"][k]["last"])}</option>'
                      for k in sorted(data["drivers"]))
    r = data["ranges"]
    assumptions = []
    for k, label in (("cg_height_m", "centre of gravity"), ("front_weight", "front weight"),
                     ("front_aero", "front aero"), ("front_roll", "front roll")):
        if k in r:
            a, b = r[k]
            band = f"{a:g}–{b:g} m" if k == "cg_height_m" else f"{a:.0%}–{b:.0%}"
            assumptions.append(f"{label} {band}")
    limits = ", ".join(assumptions)
    road = ""
    if "radius" in r:
        up, down = r["radius"]
        road = (f'Telemetry acceleration error ±{up:.3f} g under power and ±{down:.3f} g slowing down. '
                f'Rolling coefficient {r["crr"]:g}. ')
    line = ("Lateral acceleration uses the shared line. It misses Turns 2, 8 and 9 in the grip comparison "
            "and takes Turn 9 about 20 m later than the drivers.")
    return f"""
<section class="ws" id="ws-systems" hidden>
  <div class="toolbar">
    <label class="sel"><i id="sysSwatch" class="sw"></i><span>Driver</span>
      <select id="sysDriver">{options}</select></label>
    <div class="seg" id="sysLap"><button value="fastest">Fastest</button><button value="typical">Typical</button></div>
    <label class="sel" id="sysAxControl" hidden><span>Longitudinal g</span>
      <select id="sysAx"><option value="telemetry">Telemetry estimate</option>
        <option value="sim">Simulated replay</option></select></label>
    <span id="sysLapInfo"></span>
    <span class="sys-typical">Typical uses the green lap nearest the driver’s median time.</span>
  </div>
  <div id="sysCoverage" role="status" hidden></div>
  <div id="sysScenario" role="status" hidden><b>Replay comparison</b> · Simulated longitudinal acceleration
    drives wheel loads, grip and the acceleration plot. Bands exclude replay error.
    Speed, lateral acceleration, brake heat and stint history keep their original sources.</div>
  <p id="sysStatus" role="status" class="card">Loading…</p>
  <div id="sysBody" hidden>
    <div class="sys-stage">
      <div class="sys-instruments">
        <div class="sys-machine card">
          <div class="card-h">Wheel loads <span class="sys-tag">Model · kN</span>
            <div class="seg sm" id="sysCarView" role="group" aria-label="Car drawing">
              <button value="3d">3D</button><button value="flat" class="on">Flat</button></div></div>
          <div class="sys-car" id="sysCarStage" data-view="flat">
            <svg id="sysCar" viewBox="0 0 520 450" role="img" aria-label="Wheel load and front disc heat"></svg>
            <div id="sysCar3d" {car_model}></div>
          </div>
          <div class="sys-key"><span>Tyre load <i></i> 0–8 kN</span><span>Front brake heat <i></i> 0–2.5 MJ</span>
            <span>Tyre and rear brake heat: not modelled</span>
            <span id="sysCarCredit" hidden>Car shape: Toffoli 2026, CC BY 4.0, adapted. <a class="link"
              href="{car_page}">Source</a></span></div>
        </div>
        <div class="card" id="sysReadouts"></div>
      </div>
      <div class="sys-side">
        <div class="card"><div class="card-h">Acceleration <span class="sys-tag" id="sysGTag">Derived · g</span></div>
          <div class="sys-gg-row"><svg id="sysGG" role="img" aria-label="Longitudinal and lateral acceleration"></svg>
            <div><div id="sysGValues"></div><p>Shaded ring<br>Fitted grip range<br>at this speed</p></div></div>
        </div>
        <div class="card">
          <div class="card-h">Track position <select id="sysMapChannel" aria-label="Track colour">
            <option value="speed">Speed</option><option value="gear">Gear</option><option value="brake">Braking</option>
            <option value="grip">Grip used</option><option value="heat">Disc heat</option></select></div>
          <svg id="sysMap" role="img" aria-label="Barcelona lap and current position"></svg>
          <div id="sysMapKey"></div>
        </div>
      </div>
    </div>
    <div class="sys-transport">
      <button id="sysPlay">▶ Play</button><output id="sysClock"></output>
      <input type="range" min="0" value="0" id="sysScrub" aria-label="Lap position">
      <output id="sysLocation"></output>
    </div>
    <div id="sysSupport" hidden></div>
    <div class="sys-panels">
      <section class="card" id="sysLoads">
        <h2>Loads <small>Model · kN</small></h2>
        <div id="sysWheels"></div>
        <p id="sysAxNote" hidden>The solid line uses speed readings. The dashed line uses the simulator’s
        speed change and elapsed time at each step, aligned by distance. Braking can start at a different
        point in the replay. Narrower bands in replay mode omit this timing error.</p>
        {'<p><a class="link" href="#ws=braking">Compare braking reconstruction errors →</a></p>'
         if d.get("brake_comparison") else ""}
        <p>Each band covers the assumed balances and downforce range. Colours show band midpoints.
        A lower edge at zero means the wheel may lift. The public feed has no suspension sensors.</p>
        {known_error(f'The feed cannot check these assumptions. {limits.capitalize()}. '
                     'Track width is 1.60 m and wheelbase is 3.4 m. Transfer is quasi-static.')}
        {known_error(line)}
        <p>{road}Speed rounding ±0.5 km/h. Drag area 0.9–1.3 m², 0.30 m² lower in straight mode.
        Bands cover both wing states in active zones. Mass uses 768 kg plus estimated fuel at lap start.</p>
      </section>
      <section class="card" id="sysBrakes">
        <h2>Brakes <small>Work and stored heat · MJ</small></h2>
        <div id="sysHeat"></div><p id="sysCarry"></p>
        <p>Shading marks supported closed-throttle brake applications. Select a row to jump to braking.
        Work covers both axles. Friction work depends on the allowed recovery. A dash means the bounds
        are unavailable.</p>
        {table(["Turn", "Distance · m", "Wheel work · MJ", "Friction · MJ"], body_id="sysZones")}
        <div id="sysPeak"></div>
        {known_error("Stored heat is an energy index. We assume 55% of braking heats the front discs and "
                     "stored energy halves every 500 m. A 60% share raises the estimate by 9%. "
                     "The band varies drag only. Rear heat and disc temperatures are unavailable.")}
        <p>Heat uses the change in kinetic energy between speed samples, less drag, rolling resistance and
        grade. It includes the intervals around a brake switch transition. Gaps in acceleration during braking
        rule out the whole heat trace. The work table uses separate bounds on the original telemetry windows.</p>
        {_checks(data, False)}
      </section>
      <section class="card" id="sysTyres">
        <h2>Tyres <small>Derived · whole car</small></h2>
        <div id="sysGrip"></div>
        <label class="sel"><span>Apex</span><select id="sysCorner"></select></label>
        <div id="sysTrend"></div><p id="sysTeamFit"></p>
        <p>Grip use includes all four tyres. The feed cannot separate the axles. At each turn we use the lowest
        speed in the corner window. The horizontal line marks 100%. Values above it remain visible.</p>
        {known_error("The fit uses median corner minima, putting apexes near 100% by construction. "
                     "The ring shows the shared fit uncertainty. It largely cancels between laps at the same "
                     "corner but persists between corners at different speeds. "+line)}
        {_checks(data, True)}
      </section>
      <section class="card" id="sysPower">
        <h2>Power unit <small>Measured and modelled</small></h2>
        <div id="sysEngine"></div><div id="sysFuel"></div><div id="sysEnergy"></div>
        {known_error("The dashed battery traces follow the simulated strategy for this lap. "
                     "Charge is relative to the lap minimum. The team’s actual deployment and recovery are unknown.")}
        <p>Fuel uses the race estimate of 0.976 kg per lap. Vertical markers on the race charts show the selected lap.
        Gaps separate stints and missing green laps.</p>
      </section>
    </div>
  </div>
</section>"""
