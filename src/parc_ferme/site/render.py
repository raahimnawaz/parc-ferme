"""The static site: a telemetry workstation for each session, and an index of sessions.

Each page is rendered from its session's debrief document alone. The race pace, car model and model health
workspaces are rendered here; the lap traces, track map and read-outs are drawn in the browser by static/dash.js,
with uPlot, from the telemetry embedded in the page.
"""

import hashlib
import re
import shutil
from html import escape
from pathlib import Path
from statistics import median

from ..debrief.build import to_json
from . import barcelona, plan, profiles, race, systems

REPO_URL = "https://github.com/raahimnawaz/parc-ferme"
STATIC = Path(__file__).parent / "static"
ASSETS = ("dash.css", "tabs.js", "dash.js", "pages.js", "cfd.js", "fuel.js", "stints.js", "timeline.js",
          "systems.js", "systems.css", "sessions.js", "race.css", "car3d.js", "cfd-car.glb", "cfd-flow.webp")
FONTS = ("https://fonts.googleapis.com/css2?family=Saira:wdth,wght@100..125,300..500"
         "&family=Martian+Mono:wdth,wght@75..112.5,300..400&display=swap")
UPLOT_CSS = ("https://cdn.jsdelivr.net/npm/uplot@1.6.32/dist/uPlot.min.css",
             "sha384-IfV0B7MIOYuO95kO9G5ySKPz/85zqFNOAs8iy4tkK5zd9izhJAB8b7lHrwYqqmYE")
UPLOT_JS = ("https://cdn.jsdelivr.net/npm/uplot@1.6.32/dist/uPlot.iife.min.js",
            "sha384-Gx3t0zdBAuQOuvvmaLZj7HKEiSgWTAs+VdtNY7wt19QDPTDQjFIwAuXDj0zeN00c")
MODEL_VIEWER = ("https://cdn.jsdelivr.net/npm/@google/model-viewer@4.1.0/dist/model-viewer.min.js",
                "sha384-T4vc5AP9W2o3EVVQC6Is5mbKqFE2eysxg1XHwaZLquK0SjtY+4cLHoN3j1mK/MmB")
ICON = ('<link rel="icon" href="data:image/svg+xml,'
        "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 8'%3E"
        """%3Cpath fill='%23ff1f1f' d='M1 1h6v6H1z'/%3E%3C/svg%3E">""")
SITE_PAGES = (("races", "Races", ""), ("season", "Season", "season/"), ("car", "Car", "car/"),
              ("model", "Model", "model/"))
TEAM_SHORT = {"Haas F1 Team": "Haas", "Red Bull Racing": "Red Bull"}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
FRONT_ROWS = 8

DISCLAIMER = ("parc-ferme is an independent project and is not associated in any way with the Formula 1 companies. "
              "F1, FORMULA ONE, FORMULA 1, FIA FORMULA ONE WORLD CHAMPIONSHIP, GRAND PRIX and related marks are "
              "trade marks of Formula One Licensing B.V.")

SOURCES = ('Data: <a href="https://openf1.org">OpenF1</a> (timing, car data, positions, weather), the F1 '
           'circuit-info service (corner positions), the <a href="https://github.com/TUMFTM/racetrack-database">'
           'TUMFTM racetrack database</a> (track widths, LGPL-3.0) and <a href="https://github.com/jolpica/jolpica-f1">'
           'Jolpica</a> (official classification).')

DATA_CHECK_NAMES = {
    "drivers": "Drivers", "lap_count": "Race distance", "sectors_sum_to_lap": "Sector times",
    "stints_contiguous": "Tyre stints", "stints_agree_with_pit_log": "Stints against the pit log",
    "pit_stops_match_stints": "Pit stops", "car_data_rate": "Car data rate", "lap_distance": "Lap distance",
    "speed_scale": "Speed channel", "centreline_matches_layout": "Track layout",
    "results_match_official": "Official result", "green_laps": "Green laps", "degradation_fits": "Tyre wear fits",
    "long_runs": "Long runs",
}


def e(x) -> str:
    return escape(str(x), quote=True)


def signed(x: float, nd: int = 2) -> str:
    if abs(x) < 0.5 * 10 ** -nd:
        x = 0.0
    return f"{'+' if x > 0 else '−' if x < 0 else ''}{abs(x):.{nd}f}"


def team(name: str) -> str:
    return TEAM_SHORT.get(name, name)


def slug(d: dict) -> str:
    s = d["session"]
    name = re.sub(r"[^a-z0-9]+", "-", f"{s['name']} {s['session_name']}".lower()).strip("-")
    rnd = f"{s['round']:02d}-" if s.get("round") else ""
    return f"{s['year']}/{rnd}{name}"


def race_path(r: plan.Race) -> str:
    """The URL a race's debrief will have, so links to it stay good once it is built."""
    return slug({"session": dict(year=plan.YEAR, round=r.round, name=r.name, session_name="Race")})


def date_text(iso: str) -> str:
    y, m, dd = (int(x) for x in iso.split("-"))
    return f"{dd} {MONTHS[m - 1]} {y}"


def place(s: dict) -> str:
    """The event's short name: Barcelona for the Barcelona Grand Prix."""
    return re.sub(r"\s+Grand Prix$", "", s["name"])


def _asset(name: str, prefix: str) -> str:
    version = hashlib.sha256((STATIC / name).read_bytes()).hexdigest()[:10]
    return f"{prefix}assets/{name}?v={version}"


def _head(title: str, description: str, prefix: str, plots: bool = False) -> str:
    uplot = (f'<link rel="stylesheet" href="{UPLOT_CSS[0]}" integrity="{UPLOT_CSS[1]}" crossorigin="anonymous">\n'
             f'<script src="{UPLOT_JS[0]}" integrity="{UPLOT_JS[1]}" crossorigin="anonymous"></script>\n'
             if plots else "")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{e(FONTS)}">
{uplot}<link rel="stylesheet" href="{_asset('dash.css', prefix)}">
<link rel="stylesheet" href="{_asset('race.css', prefix)}">
{ICON}</head>"""


def site_bar(prefix: str, current: str) -> str:
    """The site-wide pages. On a race page this scrolls away and the race's own tabs stay."""
    links = ""
    for key, label, path in SITE_PAGES:
        off = ' class="off"' if key == "season" else ""
        here = ' aria-current="page"' if key == current else ""
        links += f'<a data-page="{key}" href="{prefix + path or "./"}"{off}{here}>{label}</a>'
    return (f'<nav class="site" aria-label="Site">'
            f'<a class="logo" href="{prefix or "./"}" aria-label="Parc fermé · home"><i>'
            f'</i>Parc fermé</a>{links}<a class="repo-link" href="{REPO_URL}">GitHub ↗</a></nav>')


def _footer(code: dict | None = None) -> str:
    built = ""
    if code:
        built = (f' Built from <a href="{REPO_URL}/commit/{e(code["commit"])}">{e(code["commit"])}</a>'
                 + (" with uncommitted changes" if code["dirty"] else "") + ".")
    return (f'<footer class="foot"><p>{SOURCES} Code, models and test benches: <a href="{REPO_URL}">parc-ferme on '
            f'GitHub</a>, MIT licence.{built}</p><p>{DISCLAIMER}</p></footer>')


# ---------------- lap analysis (drawn by dash.js) ----------------

def car_order(d: dict) -> list[str]:
    """Cars with telemetry, in race-pace order, then the rest by fastest lap."""
    laps = d["telemetry"]["laps"]
    ranked = [r["driver"] for r in d["pace"]["cars"] if r["driver"] in laps]
    return ranked + sorted((c for c in laps if c not in ranked), key=lambda c: laps[c]["fastest"]["time"])


def timeline_workspace(d: dict) -> str:
    if not d.get("timeline"):
        return ""
    order = sorted(d["timeline"]["drivers"], key=lambda c: d["cars"][c]["last"])
    options = "".join(f'<option value="{e(c)}">{e(d["cars"][c]["name"])}</option>' for c in order)
    return f"""<section class="ws race-timeline" id="ws-timeline"{" hidden" if d.get("classification") else ""}>
      <div class="toolbar"><label class="sel"><span>Driver</span><select id="timelineDriver">{options}</select></label>
        <label class="sel"><span>Track map</span><select id="timelineLap" aria-label="Pick a race lap"></select>
        </label></div>
      <div class="race-overview" id="raceOverview">
        <h1 id="raceDriverName"></h1><p id="raceStats"></p>
        <div class="card-h"><span>Lap time</span><span class="dim">Recorded · seconds</span></div>
        <div id="raceChart"></div><div id="raceSets" aria-label="Tyre stints"></div>
        <div class="race-legend"><span><i class="green-lap"></i>Race lap</span>
          <span><i class="pit-lap"></i>Pit in / out</span><span><i class="flag-lap"></i>Neutralised</span></div>
        <p class="dim">Pick a lap on the chart to open its track map.</p>
        <details class="more"><summary>Pit stops and race control</summary><div id="raceEvents"></div></details>
      </div>
      <div id="raceLapDetail" class="race-detail" hidden>
        <button class="link" id="raceBack">← Driver timeline</button>
        <h1 id="raceLapTitle" tabindex="-1"></h1><p id="raceLapMeta"></p>
        <div class="race-map-grid"><div><svg id="raceLapMap" role="img" aria-label="Recorded lap positions"></svg>
          <div id="raceMapLegend" class="race-legend"></div></div><div>
          <div class="card-h">Recorded timing</div><div id="raceLapTimes"></div><p id="raceMapStatus" role="status"></p>
          <a id="raceReplayLink" hidden>Compare this lap with the simulation →</a></div></div>
      </div></section>"""


def lap_workspace(d: dict) -> str:
    cars = d["cars"]
    options = "".join(f'<option value="{e(c)}">{e(cars[c]["last"])} · {e(team(cars[c]["team"]))}</option>'
                      for c in car_order(d))
    sim_label = "Revised lap sim" if d.get("barcelona") else "Own car, simulated" if d.get("own_cars") else "Lap sim"
    race_options = ('<option value="race">Corrected race</option><option value="previous">Previous race</option>'
                    if "race_fit" in (d.get("barcelona") or {}) else '<option value="race">Race conditions</option>')
    selector = ('<label class="sel" id="simModelControl" hidden><span>Replay</span><select id="simModel">'
                f'{race_options}<option value="path">Revised path only</option>'
                '</select></label>') if d.get("barcelona") else ""
    return f"""<section class="ws" id="ws-lap"{" hidden" if d.get("timeline") else ""}>
  <div class="toolbar">
    <label class="sel a"><i class="sw" id="swA"></i><span>Car A</span><select id="selA">{options}</select></label>
    <span class="vs">vs</span>
    <label class="sel b"><i class="sw" id="swB"></i><span>Car B</span><select id="selB">{options}</select></label>
    <div class="seg" role="group" aria-label="Lap">
      <button data-lap="fastest" class="on">Fastest lap</button><button data-lap="typical">Typical lap</button>
    </div>
    <label class="tog"><input type="checkbox" id="simOn"><span>{sim_label}</span></label>
    {selector}
    <div class="zoom" id="zoom"></div>
  </div>
  <div class="lap-grid">
    <div class="traces card" id="traces"></div>
    <aside class="side">
      <div class="card map-card">
        <div class="card-h"><span>Track</span>
          <div class="seg sm" role="group">
            <button data-map="gain" class="on">Who's faster</button><button data-map="sectors">Sectors</button>
          </div>
        </div>
        <svg id="map" role="img" aria-label="Track map"></svg><div class="map-legend" id="mapLegend"></div>
      </div>
      <div class="card">
        <div class="card-h"><span>Lap summary</span><span class="dim" id="lapNote"></span></div>
        <table class="sum" id="summary"></table>
        <div class="sum-legend" id="sumLegend">
          <span><i class="pp"></i>fastest of the race</span><span><i class="pg"></i>driver's best</span>
        </div>
        <div class="sum-note" id="sumNote" hidden></div>
        <div class="sum-note" id="replayNote" hidden></div>
      </div>
      <div class="card" id="windowCard">
        <div class="card-h"><span>Selected stretch</span><button class="link" id="clearRef" hidden>clear</button></div>
        <div id="window" class="dim">Click the traces to drop a reference cursor (red); the stretch between it and the
          cursor is measured here.</div>
      </div>
    </aside>
  </div>
</section>"""


def page_data(d: dict) -> str:
    """The telemetry dash.js draws, as JSON safe to embed in a script element."""
    t = d["telemetry"]
    data = {"L": t["L"], "dx": t["dx"], "n": t["n"], "sectors": t["sectors"], "corners": t["corners"],
            "zones": t["zones"], "map": {k: d["track"][k] for k in ("x", "y", "corners", "lines")},
            "cars": {c: {**d["cars"][c], **t["laps"][c]} for c in car_order(d)},
            "best": t["best"], "sims": t["sims"],
            "adjusted": {r["driver"]: [r["lap"], r["lap_se"]] for r in d["pace"]["cars"]}}
    if own := d.get("own_cars"):
        data["ownCars"] = own_cars_note(own)
    if tline := d.get("timeline"):
        data["timeline"] = tline["drivers"]
        data["raceWinner"] = next((r["driver"] for r in d["podium"] if r["position"] == 1), None)
        data["version"] = d["code"]["commit"]
    fit = d.get("state_fit")
    if fit and fit["audit"]["passed"] and fit["effect_audit"]["passed"]:
        data["stateFit"] = {"drivers": list(fit["drivers"]), "phases": fit["audit"]["phases"]}
        data["version"] = d["code"]["commit"]
    if systems.shows(d):
        data["systems"] = d["systems"] | {"drivers": list(d["systems"]["drivers"])}
    if study := d.get("barcelona"):
        data["barcelona"] = {k: study[k] for k in ("sets", "replays", "trends") if k in study}
        if exits := study.get("pit_exit"):
            data["barcelona"]["pitExits"] = exits["sets"]
        if forecast := study.get("compound_grip", {}).get("predictions"):
            data["barcelona"]["forecast"] = forecast
        if shared := study.get("compound_grip", {}).get("shared_predictions"):
            data["barcelona"]["sharedForecast"] = shared
        if gaps := study.get("compound_grip", {}).get("corner_gaps"):
            data["barcelona"]["cornerGaps"] = gaps
    return to_json(data).replace("<", "\\u003c")


# ---------------- race pace ----------------

def _scale(rows: list[dict]) -> tuple[float, float]:
    neg = min([0.0] + [sum(min(r[f"s{k}"], 0.0) for k in (1, 2, 3)) for r in rows])
    pos = max([0.0] + [sum(max(r[f"s{k}"], 0.0) for k in (1, 2, 3)) for r in rows])
    return min(-0.25, round(1.05 * neg - 0.05, 1)), max(0.5, round(1.05 * pos + 0.05, 1))


def _pace_rows(rows: list[dict], first: int, d: dict) -> str:
    cars, ref = d["cars"], d["pace"]["reference"]
    lo, hi = _scale(rows)

    def at(v):
        return 100 * (v - lo) / (hi - lo)

    out = []
    for pos, r in enumerate(rows, start=first):
        c = cars[r["driver"]]
        head = (f'<div class="pb-row"><span class="rk">{pos}</span>'
                f'<i class="chip" style="background:{e(c["colour"])}"></i>'
                f'<span class="nm">{e(c["last"])}<small>{e(team(r["team"]))}</small></span><div class="pb-bar">'
                f'<div class="z" style="left:{at(0):.2f}%"></div>')
        if r["driver"] == ref:
            out.append(f'{head}<span class="reftag" style="left:{at(0):.2f}%">reference</span></div>'
                       '<span class="vv">—</span></div>')
            continue
        segs, neg, posv = [], 0.0, 0.0
        for k in (1, 2, 3):
            v = r[f"s{k}"]
            a, b = (neg + v, neg) if v < 0 else (posv, posv + v)
            neg, posv = (neg + v, posv) if v < 0 else (neg, posv + v)
            if at(b) > at(a):
                segs.append(f'<i class="sg s{k}" style="left:{at(a):.2f}%;width:{at(b) - at(a):.2f}%" '
                            f'data-v="{signed(v)} s" '
                            f'data-l="{e(c["last"])} · sector {k} vs {e(cars[ref]["last"])}"></i>')
        segs.append(f'<i class="nt" style="left:{min(at(r["lap"]), 99.5):.2f}%"></i>')
        out.append(f'{head}{"".join(segs)}</div><span class="vv">{signed(r["lap"])} '
                   f'<small>± {r["lap_se"]:.2f}</small></span></div>')
    return "".join(out)


def pace_workspace(d: dict) -> str:
    p, cars, s = d["pace"], d["cars"], d["session"]
    rows, ref = p["cars"], cars[p["reference"]]
    names = [f"S{x['sector']}" + (f" · T{x['corners'][0]}–{x['corners'][-1]}" if x["corners"] else "")
             for x in d["sectors"]]
    rest = rows[FRONT_ROWS:]
    more = (f'<details class="more"><summary>Show the other {len(rest)} cars <span class="dim">(own scale)</span>'
            f'</summary>{_pace_rows(rest, FRONT_ROWS + 1, d)}</details>' if rest else "")
    traffic = "".join(
        f'<tr><td>{e(x["gap"])}</td>'
        + "".join(f'<td class="n">{signed(x[f"s{k}"])} <small>± {x[f"s{k}_se"]:.2f}</small></td>' for k in (1, 2, 3))
        + f'<td class="n"><b>{signed(x["lap"])}</b> <small>± {x["lap_se"]:.2f}</small></td>'
        + f'<td class="n">{x["laps"]}</td></tr>'
        for x in p["traffic"])
    h = p["holdout"]
    excluded = ""
    if p["excluded"]:
        who = ", ".join(e(cars[c]["last"]) if c in cars else e(c) for c in p["excluded"])
        excluded = f" Not enough green laps for an estimate (fewer than {p['min_laps']}): {who}."
    age = p.get("ref_age")
    age_note = f" · at {age} laps' tyre age" if age is not None else ""
    method_note = ""
    if age is not None:
        method_note = (f" Gaps are at a tyre age of {age} laps on the {e(str(p.get('ref_compound', '')).lower())},"
                       f" with the fastest-looking car's luck ({1000 * abs(p.get('selection_bias_s', 0.0)):.0f} ms)"
                       " taken off.")
    return f"""<section class="ws" id="ws-pace" hidden>
  <div class="ws-grid">
    <div class="card span2">
      <div class="card-h"><span>Time lost per lap to {e(ref['last'])}'s {e(team(ref['team']))}, by sector</span>
        <span class="dim">all green laps · tyres, fuel and traffic taken out{age_note}</span></div>
      <div class="pb-legend"><span><i class="s1"></i>{e(names[0])}</span><span><i class="s2"></i>{e(names[1])}</span>
        <span><i class="s3"></i>{e(names[2])}</span><span><i class="t"></i>net gap</span>
        <span class="dim">left of the line = faster than the reference in that sector</span></div>
      {_pace_rows(rows[:FRONT_ROWS], 1, d)}
      {more}
    </div>
    <div class="card">
      <div class="card-h"><span>Cost of following, per lap</span>
        <span class="dim">smallest gap to the car ahead during the lap</span></div>
      <table class="tbl"><thead><tr><th>Gap ahead</th><th class="n">S1</th><th class="n">S2</th><th class="n">S3</th>
        <th class="n">Lap</th><th class="n">Laps</th></tr></thead><tbody>{traffic}</tbody></table>
    </div>
    <div class="card">
      <div class="card-h"><span>Pace model</span></div>
      <p class="dim">Each green lap's sector times at the {e(place(s))} {e(s['session_name'].lower())}, fitted with an
        effect and a tyre-wear slope per car plus tyre compound and age, lap number and traffic, allowing for an
        offset that holds through each stint.{method_note} Fitted on odd laps it predicts even ones to
        {h['model_err_s']:.2f} s (a car's own median lap: {h['baseline_err_s']:.2f} s). ± is one standard error;
        Model health shows how often the bench's intervals held the truth.{excluded}</p>
    </div>
  </div>
</section>"""


# ---------------- car model ----------------

def replay_car_note(d: dict) -> str:
    car = d.get("barcelona", {}).get("replay_car")
    if not car:
        return ""
    field = d["grip"]["field"]

    def pm(key):
        se = field.get(f"{key}_se")
        return "" if se is None else f" ± {100 * se:.0f}%"

    return (f'<p class="dim">This card uses the field car fitted to {d["grip"]["laps"]:,} laps: '
            f'μ {field["mu"]:.3f}{pm("mu")}, ClA {field["cla"]:.2f} m²{pm("cla")}. The Barcelona replays, overlay, '
            f'Tyres &amp; brakes and held-out scores drive the backtest car fitted to {car["laps"]:,} training laps: '
            f'μ {car["mu"]:.3f}, ClA {car["cla"]:.2f} m².</p>')


def own_cars_note(own: dict) -> str:
    """What isn't known about the drivers' own cars, in plain text."""
    gap = median(r["best_s"] - r["lap_s"] for r in own["rows"])
    road = (" This road's width here is a guess at most corners, so this circuit's laps are the least certain."
            if own["guessed_road"] else "")
    way = "quicker" if gap > 0 else "slower"
    return (f"The simulated laps are {abs(gap):.2f} s {way} than the drivers' fastest race laps here, in the middle "
            "of the field, so compare drivers with each other. In a race each car keeps "
            f"{100 * own['share']:.0f}% of their qualifying grip, which hasn't been tested on these cars. Battery "
            f"power is copied from practice laps, so the battery line doesn't balance over a lap.{road}")


def own_cars_card(d: dict) -> str:
    """Every driver's own car against the middle of the field, with 80% ranges, and its lap beside their fastest."""
    own, cars = d["own_cars"], d["cars"]

    def cell(r, part, end, digits, unit=""):
        return (f"{signed(r[f'{part}_{end}'], digits)}{unit} "
                f"({signed(r[f'{part}_low'], digits)} to {signed(r[f'{part}_high'], digits)})")

    rows = [(cars[r["driver"]]["last"], f"{r['lap_s']:.2f}", f"{r['best_s']:.2f}", cell(r, "grip", "pct", 1, "%"),
             cell(r, "downforce", "pct", 1, "%"), cell(r, "drag", "m2", 2), team(r["team"]))
            for r in sorted(own["rows"], key=lambda r: r["lap_s"])]
    heads = ["Driver", "Simulated lap · s", "Fastest race lap · s", "Tyre grip", "Downforce", "Drag · m²", "Team"]
    return f"""<div class="card span2">
      <div class="card-h"><span>Each driver's own car</span>
        <span class="dim">against the middle of the field · 80% ranges in brackets</span></div>
      {barcelona.table(heads, rows)}
      <p class="dim">Worked out from each driver's qualifying at the other circuits, never from this race. Grip includes
        the driver, and drag includes the engine and battery.</p>
      {barcelona.known_error(e(own_cars_note(own)))}
    </div>"""


def car_workspace(d: dict) -> str:
    cm, g, cars, own = d["car_model"], d["grip"], d["cars"], d.get("own_cars")
    whose, fitted = "the simulator's 2026 car", "to this session's corner speeds"
    if own:
        whose, fitted = f"{e(cars[own['shown']]['last'])}'s own car", "to practice and qualifying laps"
    badge = {"Rules": "rules", "Fitted": "fit", "Measured": "meas", "Nominal": "nom"}
    biggest = max(abs(p["effect_s"]) for p in cm["params"]) or 1.0
    params = []
    for p in cm["params"]:
        w = 50 * abs(p["effect_s"]) / biggest
        side = f"left:50%;width:{w:.1f}%" if p["effect_s"] > 0 else f"left:{50 - w:.1f}%;width:{w:.1f}%"
        note = f'<small class="warnnote">{e(p["note"])}</small>' if p.get("note") else ""
        value = f'{p["value"]:,.3f}'.rstrip("0").rstrip(".")
        source = "Fitted" if own and p["sym"] == "C_D·A" else p["source"]
        params.append(
            f'<tr><td>{e(p["name"])}<small class="sym">{e(p["sym"])}</small>{note}</td>'
            f'<td class="n">{value} <small>{e(p["unit"])}</small></td>'
            f'<td><span class="badge {badge[source]}">{e(source)}</span></td>'
            f'<td class="n">{signed(p["effect_s"], 3)} s</td><td class="effcell"><div class="eff"><i class="mid"></i>'
            f'<i class="bar {"slower" if p["effect_s"] > 0 else "faster"}" style="{side}"></i></div></td></tr>')

    rows = sorted(g["teams"], key=lambda r: -r["fast_corner_pct"])
    ends = [r[k] + sign * r[k.replace("pct", "se")] for r in rows for k in ("slow_corner_pct", "fast_corner_pct")
            for sign in (-1, 1)]
    lo, hi = min(ends + [0]) - 0.5, max(ends + [0]) + 0.5

    def gx(v):
        return 100 * (v - lo) / (hi - lo)

    colour = {c["team"]: c["colour"] for c in cars.values()}
    grip = []
    for r in rows:
        marks = []
        for key, cls, dy, label in (("slow_corner_pct", "gs", -5, "slow corners"),
                                    ("fast_corner_pct", "gf", 5, "fast corners")):
            v, se = r[key], r[key.replace("pct", "se")]
            marks.append(f'<i class="wh {cls}" style="left:{gx(v - se):.2f}%;width:{gx(v + se) - gx(v - se):.2f}%;'
                         f'top:calc(50% + {dy - 1}px)"></i><i class="dt {cls}" style="left:{gx(v):.2f}%;'
                         f'top:calc(50% + {dy}px)" data-v="{signed(v, 1)} ± {se:.1f}%" '
                         f'data-l="{e(team(r["team"]))} · {label}" tabindex="0"></i>')
        grip.append(f'<div class="gr-row"><span class="nm"><i class="chip" '
                    f'style="background:{e(colour.get(r["team"], "#8a8a8a"))}"></i>{e(team(r["team"]))}</span>'
                    f'<div class="gr-plot"><div class="z" style="left:{gx(0):.2f}%"></div>{"".join(marks)}</div></div>')
    ticks = [t for t in range(int(lo) - 1, int(hi) + 2) if lo <= t <= hi and t % 2 == 0]
    axis = "".join(f'<span style="left:{gx(t):.2f}%">{"avg" if t == 0 else f"{t:+d}%"}</span>' for t in ticks)
    slow = min(g["corners"], key=lambda c: c["w"])
    fast = max(g["corners"], key=lambda c: c["w"])
    return f"""<section class="ws" id="ws-car" hidden>
  <div class="ws-grid">
    {own_cars_card(d) if own else ""}<div class="card span2">
      <div class="card-h"><span>Car model parameters</span>
        <span class="dim">{whose} with {cm['fuel_kg']:g} kg fuel · lap-time effect of +1% on each,
          at {e(place(d['session']))}</span></div>
      <table class="tbl params"><thead><tr><th>Parameter</th><th class="n">Value</th><th>Source</th>
        <th class="n">+1% →</th><th>faster ← → slower</th></tr></thead><tbody>{''.join(params)}</tbody></table>
      <div class="badges dim"><span class="badge rules">Rules</span> 2026 regulations ·
        <span class="badge meas">Measured</span> from this session ·
        <span class="badge fit">Fitted</span> {fitted} ·
        <span class="badge nom">Nominal</span> not fitted yet</div>{replay_car_note(d)}
    </div>
    <div class="card span2">
      <div class="card-h"><span>Cornering grip by team</span>
        <span class="dim">against the average car · whiskers ± one standard error</span></div>
      <div class="gr-legend">
        <span><i class="gs"></i>Slow corners (Turn {slow['corner']}, {slow['real_kph']:.0f} km/h)</span>
        <span><i class="gf"></i>Fast corners (Turn {fast['corner']}, {fast['real_kph']:.0f} km/h)</span></div>
      <div class="gr">{''.join(grip)}
        <div class="gr-row axis"><span></span><div class="gr-axis">{axis}</div></div></div>
    </div>
  </div>
</section>"""


def optimal_workspace(d: dict) -> str:
    panels = profiles.energy_lap_panel(d) + profiles.envelope_panel(d)
    return f'<section class="ws" id="ws-optimal" hidden><div class="ws-grid">{panels}</div></section>' if panels else ""


def car_model(prefix: str) -> str:
    """Where car3d.js finds the 3D car and its viewer. Both load the first time a tab asks for them."""
    return (f'data-src="{_asset("cfd-car.glb", prefix)}" '
            f'data-viewer="{MODEL_VIEWER[0]}" data-integrity="{MODEL_VIEWER[1]}"')


def cfd_workspace(prefix: str) -> str:
    """The car from Toffoli's 2026 OpenFOAM study in 3D, plain or with air moving round it from our own smaller run.
    The study's own flow render is linked, and stands in where a browser can't show 3D."""
    cams = "".join(f'<button data-cam="{k}"{on}>{k.title()}</button>' for k, on in (
        ("overview", ' class="on"'), ("front", ""), ("side", ""), ("rear", ""), ("top", ""), ("floor", "")))
    render = _asset("cfd-flow.webp", prefix)
    return f"""<section class="ws" id="ws-cfd">
  <div class="toolbar">
    <div class="seg" role="group" aria-label="Show">
      <button data-cfd-view="geometry" class="on">Geometry</button><button data-cfd-view="flow">Flow</button>
    </div>
    <div class="seg" role="group" aria-label="Camera" id="cfdCams">{cams}</div>
    <span class="dim" id="cfdStatus" role="status"></span>
  </div>
  <div class="card cfd">
    <div class="cfd-stage" id="cfdStage" {car_model(prefix)}></div>
    <img class="cfd-render" id="cfdRender" data-src="{render}" width="1920" height="1080"
      alt="Surface pressure on the car and streamlines around it, rendered by the study's author" hidden>
    <div class="cfd-key" id="cfdKey" hidden>
      <button id="cfdPlay">Ⅱ Pause</button>
      <p>Air speed, shown 40 times slower than real. Undisturbed air passes at the car’s 330 km/h. The streaks travel
        through one settled flow, so its shape never changes.</p>
      <span class="cfd-scale">0 <i></i> 400 km/h</span>
    </div>
    <p class="cfd-credit"><span>Car and flow render from Massimiliano Toffoli,
      <a href="https://doi.org/10.5281/zenodo.23604411">simulation files for “Active Front Wing Deflection and
      Cooling-Inlet Capture on a 2026 F1 Car: An OpenFOAM Study”</a> (Zenodo, 2026),
      <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.
      Half-car surfaces mirrored, simplified and recoloured for display, with tyres split from wheels.
      Airflow lines from parc-ferme’s own, coarser run of the same case, also mirrored from half a car.
      The <a href="{render}">study’s own render</a> shows its air.</span>
      <span>The study · case C3 · OpenFOAM 13 · steady compressible RANS, k-ω SST · 91.7 m/s (330 km/h) ·
      about 38 M cells, mesh not shared · not used by the lap model.</span>
      <span>Our run · OpenFOAM v2606 · steady incompressible RANS, k-ω SST · same speed, moving ground and still
      wheels · 2.1 M cells.</span></p>
  </div>
</section>"""


# ---------------- model health ----------------

def _tile(status: str, name: str, value: str, detail: str) -> str:
    icon = {"ok": "✓", "warn": "!", "bad": "✕"}[status]
    return (f'<div class="ht {status}"><div class="hh"><i>{icon}</i>{e(name)}</div><div class="hv">{e(value)}</div>'
            f'<div class="hd">{e(detail)}</div></div>')


def health_tiles(d: dict) -> list[str]:
    checks = {c["name"]: c for c in d["checks"]}
    gating = [c for c in d["checks"] if c["gating"]]
    tiles = [_tile("ok" if all(c["passed"] for c in gating) else "bad", "Data checks",
                   f'{sum(c["passed"] for c in gating)}/{len(gating)}', "Gating checks on the session's timing data")]
    for name, title, fmt, detail in (
            ("speed_scale", "Speed channel", "{:.4f}",
             "Speed from positions ÷ speed channel, on straights (target 1.000 ± 1%)"),
            ("car_data_rate", "Telemetry rate", "{:.1f} Hz", "Median car-data sample rate")):
        c = checks.get(name)
        if c:
            value = "—" if c.get("value") is None else fmt.format(c["value"])
            tiles.append(_tile("ok" if c["passed"] else "bad", title, value, detail))
    b, pb, h, g = d["bench"], d["pace_bench"], d["pace"]["holdout"], d["grip"]
    tiles.append(_tile("ok" if b["passed"] else "bad", "Grip model bench",
                       f'{max(abs(r["mech_err"]) for r in b["rows"]):.2f} / '
                       f'{max(abs(r["downforce_err"]) for r in b["rows"]):.2f}',
                       f'Largest error on tyre grip / downforce, points (limits {b["tolerance_pct"]["mech"]:g} / '
                       f'{b["tolerance_pct"]["downforce"]:g})'))
    tiles.append(_tile("ok" if pb["passed"] else "bad", "Pace model bench", f'{pb["max_error_s"]:.3f} s',
                       f'Largest sector-gap error on a synthetic race (limit {pb["tolerance_s"]:.2f} s)'))
    tiles.append(_tile("ok" if h["model_err_s"] < h["baseline_err_s"] else "bad", "Pace model, held-out laps",
                       f'{h["model_err_s"]:.2f} s',
                       "Median lap-time error on unseen laps; a car's own median lap gives "
                       f'{h["baseline_err_s"]:.2f} s'))
    ca = g.get("clean_air")
    if ca and ca["teams"]:
        fitted = {r["team"]: r for r in g["teams"]}
        moves = []
        for r in ca["teams"]:
            f = fitted[r["team"]]
            for key in ("slow", "fast"):
                delta = abs(r[key] - f[f"{key}_corner_pct"])
                # Both fits use the same downforce shares, so the field car's share of the error cancels.
                se = max(f[f"{key}_corner_se"] ** 2 - f.get(f"{key}_corner_field_se", 0.0) ** 2, 0.0) ** 0.5
                moves.append((delta / max(se, 1e-9), delta, key, team(r["team"])))
        z, delta, key, who = max(moves)
        tiles.append(_tile("ok" if z <= 2 else "warn", "Grip in dirty air", f"{z:.1f} SE",
                           f"Largest change when refitted on laps with no car within {ca['gap_s']:g} s ahead: "
                           f"{who}, {key} corners, {delta:.1f} points. "
                           f'{len(ca["teams"])} of {len(fitted)} teams have both fits.'))
    tiles.append(_tile("warn", "Lap sim corner fit", f'{g["field"]["rms_kph"]:.0f} km/h',
                       "RMS miss on corner minimum speeds; the racing line is the main error"))
    short = sum(x["line_short_m"] for x in g["sections"] if x["line_short_m"] is not None)
    tiles.append(_tile("warn", "Racing line length", f"−{short:.0f} m",
                       "Modelled line against the distance the cars drove, per lap"))
    energy = d.get("energy_fit")
    if energy and energy["audit_passed"]:
        label = "Drag unresolved" if energy["drag_common_overlap"] else "Interval estimates"
        tiles.append(_tile("warn", "Drag & energy", label,
                           f'{energy["deployment_includes_zero"]} of {energy["deployment_intervals"]} zone power '
                           'intervals include both harvest and deployment'))
    else:
        detail = d.get("energy_unavailable", "Interval coverage check unavailable")
        tiles.append(_tile("warn", "Drag & energy", "Unchecked" if energy else "Unavailable", detail))
    return tiles


STATUS_TEXT = {"resolved": "resolved", "interval only": "interval only", "not resolved": "not resolved"}


def identifiability_card(d: dict) -> str:
    """What the bench says of each reported quantity's intervals, and what this session's estimates resolve."""
    idf = d.get("identifiability")
    if not idf:
        return ""
    rows = []
    for r in idf["rows"]:
        kind = "ok" if r["status"] == "resolved" else ("bad" if not r["calibrated"] else "warn")
        if r["unit"] == "s":
            def fmt(v):
                return f'{v:.2f}<small> s</small>'
        elif r["unit"] == "m²":
            def fmt(v):
                return f'{v:.2f}<small> m²</small>'
        else:
            def fmt(v):
                return f'{v:.1f}<small> pts</small>'
        cover = "—" if r["bench_cover_95"] is None else f'{100 * r["bench_cover_95"]:.0f}<small> %</small>'
        ratio = "—" if r["bench_sd_z"] is None else f'{r["bench_sd_z"]:.2f}'
        rows.append(f'<tr><td><span class="st {kind}">{kind}</span></td><td>{e(r["label"])}</td>'
                    f'<td class="n">{cover}</td><td class="n">{ratio}</td><td class="n">± {fmt(r["median_se"])}</td>'
                    f'<td class="n">{fmt(r["spread"])}</td><td>{e(STATUS_TEXT[r["status"]])}</td></tr>')
    b = idf.get("bench")
    if b:
        commit = b["commit"].rstrip("+")
        note = (f'{b["grip_races"]} synthetic races for grip, {b["pace_races"]} for pace · measured on '
                f'<a href="{REPO_URL}/commit/{e(commit)}">{e(b["commit"])}</a>')
        fit = d.get("energy_fit") or {}
        drag = (fit.get("bench") or {}).get("drag_m2")
        pairs, version = fit.get("bench_family"), fit.get("bench_version")
        if drag and pairs and version:
            label = version["commit"] + ("+" if version["dirty"] else "")
            note += (f' · {drag["cars"]} cars and {pairs["pairs"]} same-engine pairs for drag · measured on '
                     f'<a href="{REPO_URL}/commit/{e(version["commit"])}">{e(label)}</a>')
    else:
        note = "bench not run: intervals unchecked"
    field, line_note = (b or {}).get("field_car"), ""
    if field and b.get("line_error_sd"):
        here = ((d.get("grip") or {}).get("field") or {}).get("rms_kph")
        line_note = (f' Grip rows quote the worse of that and a second bench with each corner also '
                     f'{100 * b["line_error_sd"]:.1f}% off the sim\'s line in radius, where the fitted field car '
                     f'misses corner speeds by {field["misfit_kph"]:.0f} km/h'
                     + ("" if here is None else f' (this session: {here:.0f})')
                     + f'. There its ClA is off by {field["cla"]["err_sd_pct"]:.0f}% (1 sd), its stated ± holds '
                     f'{100 * field["cla"]["cover_95"]:.0f}% of the time, and the grip intervals carry it through '
                     f'each corner\'s downforce share.')
    pace = idf.get("pace", {})
    return f"""<div class="card"><div class="card-h"><span>Identifiability</span><span class="dim">{note}</span></div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th></th><th>Quantity</th><th class="n">95% covers</th>
      <th class="n">Error ÷ ±</th><th class="n">Typical ±</th><th class="n">Spread</th>
      <th>This session</th></tr></thead>
      <tbody>{''.join(rows)}</tbody></table></div>
    <p class="dim">Each model is run on synthetic races with the confounders the feed carries switched on: different
      lines and commitment per driver, tyre wear that differs by team, fuel, track evolution, dirty air and ~4 Hz
      sampling for grip; car-specific wear and offsets that hold for a whole stint for pace; hidden battery
      strategies, tows, wind and engine power for drag, where same-engine rows compare each car with the others
      using its engine (Mercedes, Ferrari, Red Bull Ford, Honda, Audi): their engine power cancels, but each car's
      battery use doesn't.{line_note} Drag rows read each car's 95% interval as ±1.96 standard errors.
      <b>95% covers</b>: how often the stated 95% interval held the true value (pass at 90% or more).
      <b>Error ÷ ±</b>: spread of the errors over the stated uncertainty (1 is honest; pass at 1.25 or less). A
      quantity is resolved when the bench backs its intervals and a typical ± is under a third of the spread between
      teams or cars; interval only when the differences are real but rankings are uncertain; not resolved when the
      data can't tell them apart. Pace gaps
      are at a tyre age of {pace.get("ref_age", "—")} laps on the {e(str(pace.get("ref_compound", "")).lower())}, with
      the fastest-looking car's flattering luck ({1000 * abs(pace.get("selection_bias_s", 0.0)):.0f} ms) taken off.</p>
  </div>"""


def energy_card(d: dict) -> str:
    fit = d.get("energy_fit")
    if not fit or not fit["audit_passed"]:
        return ""
    rows = []
    for key, label, precision, unit in (("drag_m2", "Effective drag area", 3, "m²"),
                                        ("deployment_kw", "Mean signed zone power", 1, "kW")):
        width = fit["interval_comparison"][key]
        audit = fit["bench"][key]
        rows.append(f'<tr><td>{label}</td><td class="n">{width["per_lap_median"]:.{precision}f} {unit}</td>'
                    f'<td class="n">{width["linked_median"]:.{precision}f} {unit}</td>'
                    f'<td class="n">{width["narrower"]}/{width["pairs"]}</td>'
                    f'<td class="n">{audit["covered_cars"]}/{audit["cars"]}</td></tr>')
    speed = fit["window_scores"]
    return f"""<div class="card"><div class="card-h"><span>Energy and drag</span>
      <span class="dim">Median 95% interval width</span></div><div class="tbl-wrap"><table class="tbl">
      <thead><tr><th>Quantity</th><th class="n">Independent laps</th><th class="n">Linked laps</th>
      <th class="n">Narrowed</th><th class="n">Bench cars covered</th></tr></thead>
      <tbody>{''.join(rows)}</tbody></table></div>
      <p class="dim">Charge carries across {fit["linked_boundaries"]} timing-line crossings.
      {fit["feasible_chains"]}/{fit["chains"]} training sequences admit a battery history.
      Power coverage requires all four synthetic zones to contain their true mean.</p>
      <p class="dim">Held-out exit speed · {speed["joint"]["mae_kph"]:.2f} km/h mean absolute error
      across {fit["scored_windows"]:,} full-throttle windows. Local speed-gain baseline
      {speed["local_speed_gain"]["mae_kph"]:.2f} km/h. {e(fit["split"])}.</p></div>"""


def state_workspace(d: dict) -> str:
    fit = d.get("state_fit")
    if not fit or not fit["audit"]["passed"] or not fit["effect_audit"]["passed"]:
        return ""
    codes = list(dict.fromkeys([*car_order(d), *fit["drivers"]]))
    options = "".join(f'<option value="{e(c)}">{e(c)}</option>' for c in codes if c in fit["drivers"])
    return f"""<section class="ws" id="ws-state" hidden>
    <div class="toolbar"><label class="sel"><span>Driver</span><select id="s5-driver">{options}</select></label>
    <div class="seg"><button id="s5-race">Full race</button></div>
    <label class="sel"><span>Zoom</span><select id="s5-lap" aria-label="Zoom to lap"></select></label></div>
    <div id="s5-status" role="status" class="card" hidden></div>
    <div id="s5-body" hidden>
    <div class="card"><div class="card-h"><span>Tyre stints</span>
    <span class="dim">Select a stint or drag across laps</span></div>
    <div id="s5-stints" role="group" aria-label="Select laps on the race timeline"></div>
    <div id="s5-selection" class="dim"></div></div>
    <div class="card s5-readings"><div class="card-h"><span id="s5-at"></span>
    <span class="dim" id="s5-coverage"></span></div>
    <dl class="s5-values">
    <div><dt id="s5-used-label">Fuel used so far</dt><dd id="s5-used"></dd></div>
    <div><dt id="s5-rate-label">Mean burn rate</dt><dd id="s5-rate"></dd></div>
    <div><dt id="s5-lap-label">Fuel this lap</dt><dd id="s5-lap-used"></dd></div>
    <div><dt id="s5-g-label">Longitudinal G</dt><dd id="s5-g"></dd></div></dl></div>
    <div class="card"><div class="card-h"><span>Estimated fuel used · kg</span>
    <span class="dim" id="s5-origin"></span></div>
    <div id="s5-fuel-chart"></div></div>
    <div class="card"><div class="card-h"><span>Estimated burn rate · g/s</span>
    <span class="dim" id="s5-rate-note"></span></div><div id="s5-rate-chart"></div></div>
    <div class="card"><div class="card-h"><span>Longitudinal acceleration · g</span>
    <span class="dim"><i class="s5-dash"></i> Estimated G across gaps up to 2 s</span></div>
    <div id="s5-accel-chart"></div><p class="dim">Shading gives the pointwise 95% interval on the smoothed trace.
    Dashed curves join the surrounding G estimates and integrate to the measured change in speed.</p></div>
    <div class="card"><div class="card-h"><span>Lap fuel estimate</span><span class="dim" id="s5-typical"></span></div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Lap</th><th class="n">Fuel used · 95% range</th>
    <th class="n">Lap-time gain from fuel used · 95% range</th><th class="n">Gain at lap start vs race start</th></tr>
    </thead><tbody id="s5-lap-values"></tbody></table></div>
    <p class="dim">Throttle and RPM estimate fuel flow. Each kilogram removed is worth
    {1000*fit["mass_s_per_kg"]:.1f} ms per lap on the fitted car at its reference load. The 95% fuel range applies to a
    whole lap. Within a supported lap the cumulative estimate assigns its mean flow to missing time.</p></div></div>
    </section>"""


def state_health(d: dict) -> str:
    fit = d.get("state_fit")
    if not fit:
        return ""
    audit = fit["audit"]
    if not audit["passed"] or not fit["effect_audit"]["passed"]:
        return '<div class="card">S5 interval coverage check failed.</div>'
    phases = audit["phases"]
    held = fit["held_speed_mae_kph"]
    speed_check = "" if held is None else (
        f'With every seventh speed sample withheld, mean absolute speed error was {held:.2f} km/h '
        f'on {fit["held_speed_samples"]:,} supported observations. Linear interpolation gave '
        f'{fit["held_linear_mae_kph"]:.2f} km/h on those observations.')
    profile_check = ""
    if checks := audit.get("profile_checks"):
        profile_check = (f'<p class="dim">On the blind synthetic laps, the one-second burn rate averaged '
                         f'{checks["flow"]["mae"]:.2f} g/s absolute error. Fuel used since lap start averaged '
                         f'{checks["used"]["mae"]:.3f} kg absolute error. Inside masked speed gaps, the dashed G curve '
                         f'averaged {checks["gap_g"]["mae"]:.3f} g absolute error. A straight line between the same '
                         f'endpoints gave {checks["linear_g"]["mae"]:.3f} g.</p>')
    return f"""<div class="card"><div class="card-h"><span>Fuel and acceleration checks</span>
      <span class="dim">{audit["calibration_laps"]} calibration laps · {audit["audit_laps"]} blind synthetic laps</span>
      </div><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Quantity</th>
      <th class="n">95% interval coverage</th><th class="n">Mean absolute error</th></tr></thead><tbody>
      <tr><td>Fuel burn per lap</td><td class="n">{audit["fuel_covered"]}/{audit["fuel_scored"]}</td>
      <td class="n">{audit["fuel_mae_kg"]:.3f} kg</td></tr>
      <tr><td>Mass-only lap-time gain</td>
      <td class="n">{fit["effect_audit"]["covered"]}/{fit["effect_audit"]["audit"]}</td>
      <td class="n">{fit["effect_audit"]["mae_ms"]:.1f} ms</td></tr>
      <tr><td>Acceleration samples</td><td class="n">{phases["acceleration"]["coverage"]:.1%}</td>
      <td class="n">{phases["acceleration"]["mae_g"]:.3f} g</td></tr>
      <tr><td>Deceleration samples</td><td class="n">{phases["deceleration"]["coverage"]:.1%}</td>
      <td class="n">{phases["deceleration"]["mae_g"]:.3f} g</td></tr></tbody></table></div>
      {profile_check}<p class="dim">{speed_check} Peak braking was attenuated by a median
      {audit["median_peak_braking_attenuation_g"]:.2f} g on the bench. The feed lacks a fuel-flow channel.</p></div>"""


def health_workspace(d: dict) -> str:
    rows = []
    for c in d["checks"]:
        kind = "ok" if c["passed"] else ("bad" if c["gating"] else "warn")
        mark = {"ok": "✓", "bad": "✕", "warn": "!"}[kind]
        rows.append(f'<tr><td><span class="st {kind}">{mark}</span></td>'
                    f'<td>{e(DATA_CHECK_NAMES.get(c["name"], c["name"].replace("_", " ")))}</td>'
                    f'<td class="dim">{e(c["detail"])}</td></tr>')
    code = d["code"]
    build = (f'build <a href="{REPO_URL}/commit/{e(code["commit"])}">{e(code["commit"])}</a>'
             + (" with uncommitted changes" if code["dirty"] else ""))
    return f"""<section class="ws" id="ws-health" hidden>
  <div class="ht-grid">{''.join(health_tiles(d))}</div>
  {state_health(d)}
  {energy_card(d)}
  {identifiability_card(d)}
  <div class="card"><div class="card-h"><span>Data checks</span><span class="dim">{build}</span></div>
    <table class="tbl">{''.join(rows)}</table></div>
</section>"""


# ---------------- pages ----------------

def _tab(tab: plan.Tab, landing: str, built: bool, group: str = "", hidden: bool = False) -> str:
    off = "" if built else ' class="off" data-planned'
    note = "" if built else '<span class="sr"> · not built yet</span>'
    return (f'<button role="tab" data-ws="{tab.key}" aria-selected="{str(tab.key == landing).lower()}" '
            f'aria-controls="ws-{tab.key}" data-group="{group}"{off}{" hidden" if hidden else ""}>'
            f'{e(tab.label)}{note}</button>')


def navigation(built: set, landing: str) -> str:
    """Every section and tab, on every race page. Tabs outside `built` are marked as planned. The mobile picker uses
    the same buttons."""
    groups, tabs = [], []
    for section, tools in plan.SECTIONS.items():
        active = any(t.key == landing for t in tools)
        off = "" if any(t.key in built for t in tools) else ' class="off"'
        groups.append(f'<button data-group="{section}" aria-pressed="{str(active).lower()}"{off}>{section}</button>')
        tabs += [_tab(t, landing, t.key in built, section, not active) for t in tools]
    return (f'<nav class="sections" aria-label="Sections">{"".join(groups)}</nav>'
            f'<nav class="ws-tabs" role="tablist" aria-label="Workspace">{"".join(tabs)}</nav>'
            '<select id="workspacePicker" aria-label="Workspace"></select>')


def page(d: dict) -> str:
    s, c, cars = d["session"], d["conditions"], d["cars"]
    prefix = "../" * (slug(d).count("/") + 1)
    rnd = f"R{s['round']} · " if s.get("round") else ""
    weather = f'{"wet" if c["rain"] else "dry"} · air {c["air_c"]:.0f} °C · track {c["track_c"]:.0f} °C'
    podium = " · ".join(f'P{p["position"]} {e(cars[p["driver"]]["last"])}' for p in d["podium"])
    state_panel = state_workspace(d)
    stint_panel = barcelona.workspace(d)
    systems_panel = systems.workspace(d, car_model(prefix), f"{prefix}car/")
    timeline = timeline_workspace(d)
    overview = race.overview(d, date_text(s["date"]))
    braking = race.braking_study(d)
    profile_panel = profiles.workspace(d)
    panels = {"lap": lap_workspace(d), "timeline": timeline, "stint": stint_panel, "systems": systems_panel,
              "state": state_panel, "pace": pace_workspace(d), "profiles": profile_panel, "car": car_workspace(d),
              "optimal": optimal_workspace(d), "health": health_workspace(d), "overview": overview, "braking": braking}
    built = {key for key, panel in panels.items() if panel}
    default_tab = "overview" if overview else "timeline" if timeline else "lap"
    tabs = navigation(built, default_tab)
    body = "\n".join(panels.get(t.key) or plan.planned(t, prefix) for tools in plan.SECTIONS.values() for t in tools)
    head = _head(f"{s['name']} · {s['session_name']} · parc-ferme",
                 f"Telemetry and engineering debrief of the {s['year']} {s['name']} ({s['session_name'].lower()}): "
                 "every car's laps against distance, race pace by sector, the car model and its checks.",
                 prefix, plots=True)
    if systems_panel:
        css = f'<link rel="stylesheet" href="{_asset("systems.css", prefix)}">'
        head = head.replace("</head>", css + "</head>")
    return f"""{head}<body>
{site_bar(prefix, "races")}
<header class="top grouped">
  <div class="sess"><b><a href="{prefix}#season" title="Change race">
    {s['year']} · {rnd}{e(place(s))} · {e(s['session_name'])} ▾</a></b>
    <span>{e(date_text(s['date']))} · {s['laps']} laps · {weather} · {podium}</span></div>
  {tabs}
</header>
<main>
{body}
</main>
{_footer(d["code"])}
<div class="tip" id="tip" hidden></div>
<script id="data" type="application/json">{page_data(d)}</script>
{f'<script src="{_asset("fuel.js", prefix)}"></script>' if state_panel else ""}
{f'<script src="{_asset("stints.js", prefix)}"></script>' if stint_panel else ""}
{f'<script src="{_asset("car3d.js", prefix)}"></script>' if systems_panel else ""}
{f'<script src="{_asset("systems.js", prefix)}"></script>' if systems_panel else ""}
{f'<script src="{_asset("timeline.js", prefix)}"></script>' if timeline else ""}
<script src="{_asset('tabs.js', prefix)}"></script>
<script src="{_asset('dash.js', prefix)}"></script>
</body></html>
"""


def _simple_page(title: str, description: str, prefix: str, current: str, body: str, scripts: tuple = ()) -> str:
    """A page with no session behind it."""
    loads = "".join(f'<script src="{_asset(name, prefix)}"></script>\n' for name in scripts)
    return f"""{_head(f"{title} · parc-ferme", description, prefix)}<body>
{site_bar(prefix, current)}
{body}
{_footer()}
{loads}</body></html>
"""


def unbuilt_page(r: plan.Race) -> str:
    """A race with no debrief yet: the same tabs as every other race, all of them planned."""
    prefix = "../../"
    panels = "\n".join(plan.planned(t, prefix, hidden=t.key != "forecast")
                       for tools in plan.SECTIONS.values() for t in tools)
    body = f"""<header class="top grouped">
  <div class="sess"><b><a href="{prefix}#season" title="Change race">
    {plan.YEAR} · R{r.round} · {e(r.circuit)} · Race ▾</a></b>
    <span>{e(r.name)} · {e(date_text(r.date))} · Not built yet</span></div>
  {navigation(set(), "forecast")}
</header>
<main>
{panels}
</main>"""
    return _simple_page(r.name, f"What the debrief of the {plan.YEAR} {r.name} will hold. Not built yet.", prefix,
                        "races", body, ("tabs.js", "pages.js"))


def season_page() -> str:
    first = plan.SEASON[0].key
    tabs = "".join(_tab(t, first, False) for t in plan.SEASON)
    panels = "\n".join(plan.planned(t, "../", hidden=t.key != first) for t in plan.SEASON)
    body = f"""<header class="top grouped season">
  <div class="sess"><b>{plan.YEAR} season</b><span>{len(plan.CALENDAR)} races</span></div>
  <nav class="ws-tabs" role="tablist" aria-label="Season">{tabs}</nav>
  <select id="workspacePicker" aria-label="Season"></select>
</header>
<main>
{panels}
</main>"""
    return _simple_page(f"{plan.YEAR} season", "Season-wide results, teams, drivers and forecast scores.", "../",
                        "season", body, ("tabs.js", "pages.js"))


def car_page() -> str:
    return _simple_page("The car in CFD", "A 2026 Formula 1 study car in 3D, with the air moving round it.", "../",
                        "car", f'<main>\n<h1 class="sr">The car in CFD</h1>\n{cfd_workspace("../")}\n</main>',
                        ("car3d.js", "cfd.js"))


def model_page() -> str:
    kinds = {"Built": "ok", "Built at Barcelona": "ok", "Planned": "later"}
    rows = "".join(
        f'<tr id="{s.key.lower()}"><th scope="row"><span>{s.key}</span>{e(s.name)}</th>'
        f'<td><span class="step-status {kinds.get(s.status, "open")}">{e(s.status)}</span></td>'
        f'<td>{e(s.builds)}</td><td>{e(s.test)}</td><td>{e(", ".join(plan.feeds(s.key)) or "—")}</td></tr>'
        for s in plan.STEPS)
    body = f"""<main class="steps">
<h1>Steps and tests</h1>
<p>The model is built in {len(plan.STEPS)} steps, S1 to S{len(plan.STEPS)}. Each has a test written before it runs.
A step that misses its test ships with a note saying where the error is. The
<a href="{REPO_URL}#roadmap">README</a> has each step in full.</p>
<div class="tbl-wrap"><table><thead><tr><th>Step</th><th>Status</th><th>What it builds</th><th>Its test</th>
<th>Fills</th></tr></thead><tbody>{rows}</tbody></table></div>
</main>"""
    return _simple_page("Steps and tests", "The 21 steps of the parc-ferme model, their tests and where each stands.",
                        "../", "model", body)


def featured(d):
    s = d["session"]
    podium = []
    for row in d["podium"]:
        car = d["cars"][row["driver"]]
        podium.append(f'<div style="--team:{e(car["colour"])}"><span>P{row["position"]}</span>'
                      f'<strong>{e(car["name"])}</strong><small>{e(team(car["team"]))}</small></div>')
    rnd = f' / Round {s["round"]:02d}' if s.get("round") else ""
    return f"""<section class="featured">
    <div class="feature-main">
      <div class="feature-copy"><p class="eyebrow">Latest debrief / {s["year"]}{rnd}</p>
        <h1>{e(s["name"])}</h1><p>{e(date_text(s["date"]))} · {e(s["circuit"])} · {s["laps"]} laps</p>
        <div class="feature-actions"><a class="primary" href="{e(slug(d))}/">Open {e(s["session_name"].lower())}
          <span>→</span></a><a href="{e(slug(d))}/#ws=lap">Lap analysis ↗</a></div>
      </div>
      <div class="feature-map">{race.track_svg(d)}</div>
    </div>
    <div class="podium">{''.join(podium)}</div></section>"""


def season_grid(debriefs: list[dict]) -> str:
    """All the season's races. The ones without a debrief are marked."""
    built = {d["session"].get("round"): d for d in debriefs
             if d["session"]["year"] == plan.YEAR and d["session"]["session_name"] == "Race"}
    cells = []
    for r in plan.CALENDAR:
        d = built.get(r.round)
        name, circuit, date = ((d["session"][k] for k in ("name", "circuit", "date")) if d
                               else (r.name, r.circuit, r.date))
        cells.append(f'<li><a class="race{"" if d else " off"}" href="{e(slug(d) if d else race_path(r))}/">'
                     f'<span>R{r.round:02d} · {e(date_text(date))}</span><b>{e(name)}</b><small>{e(circuit)}'
                     f'{"" if d else " · not built yet"}</small></a></li>')
    done = sum(r.round in built for r in plan.CALENDAR)
    return (f'<section id="season"><h2>{plan.YEAR} season <span>{len(plan.CALENDAR)} races · {done} built</span></h2>'
            f'<ul>{"".join(cells)}</ul></section>')


def index(debriefs: list[dict]) -> str:
    """The season archive stays independent of the weight of each debrief."""
    ordered = sorted(debriefs, key=lambda d: (d["session"]["date"], d["session"]["key"]), reverse=True)
    rows = []
    for d in ordered:
        s = d["session"]
        first = next((p for p in d["podium"] if p["position"] == 1), None)
        winner = e(d["cars"][first["driver"]]["last"]) if first else "—"
        rnd = f'R{s["round"]:02d}' if s.get("round") else "—"
        rows.append(f'<li data-year="{s["year"]}" data-circuit="{e(s["circuit"])}" data-kind="{e(s["session_name"])}">'
                    f'<a class="event-row" href="{e(slug(d))}/">'
                    f'<span class="event-date">{e(date_text(s["date"]))}</span>'
                    f'<span class="event-name">{race.track_svg(d, small=True)}'
                    f'<span><b>{e(s["name"])}</b><small>{e(s["circuit"])}</small></span></span>'
                    f'<span class="event-kind">{rnd} · {e(s["session_name"])}</span>'
                    f'<span class="event-laps">{s["laps"]} laps</span><span class="event-p1">{winner}</span>'
                    '<span class="arrow" aria-hidden="true">→</span></a></li>')

    def options(field, reverse=False):
        values = sorted({d["session"][field] for d in ordered}, reverse=reverse)
        return "".join(f'<option>{e(value)}</option>' for value in values)

    head = _head("Parc fermé · Session archive", "Race results, telemetry, simulations and checks by circuit.", "")
    count = f'{len(ordered)} session{"" if len(ordered) == 1 else "s"}'
    return f"""{head}<body class="archive">
{site_bar("", "races")}
<main>
{featured(ordered[0]) if ordered else ""}
{season_grid(debriefs)}
<section id="sessions">
  <h2>Session archive <span id="resultCount" aria-live="polite">{count}</span></h2>
  <form class="filters" role="search">
    <input type="search" aria-label="Search events" placeholder="Search Grand Prix or circuit" name="q">
    <select name="year" aria-label="Season"><option value="">All seasons</option>{options("year", True)}</select>
    <select name="circuit" aria-label="Circuit"><option value="">All circuits</option>{options("circuit")}</select>
    <select name="kind" aria-label="Session type"><option value="">All sessions</option>
    {options("session_name")}</select>
    <button type="reset">Reset</button>
  </form>
  <div class="event-row event-labels" aria-hidden="true"><span>Date</span><span>Event</span>
    <span>Session</span><span>Distance</span><span>P1</span><span></span></div>
  <ul>{''.join(rows)}</ul>
  <p id="noResults"{" hidden" if ordered else ""}>{"No matching sessions." if ordered else "No sessions published."}</p>
</section></main>
{_footer()}
<script src="{_asset("sessions.js", "")}"></script>
</body></html>
"""


def _clear(out: Path) -> None:
    """Empty a previous build out of `out`, refusing a directory that isn't one."""
    if not out.exists():
        return
    entries = list(out.iterdir())
    if entries and not ((out / "index.html").exists() or (out / ".nojekyll").exists()):
        raise RuntimeError(f"{out} doesn't look like a site build, so it isn't cleared")
    for p in entries:
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p)
        else:
            p.unlink()


def write(out: Path, debriefs: list[dict]) -> list[Path]:
    """Build the site into `out`, replacing the previous build: the index, one page per session with its debrief
    document beside it, and the shared stylesheet and script. Returns the pages written."""
    paths = [slug(d) for d in debriefs]
    if len(set(paths)) != len(paths):
        raise ValueError("Duplicate session URL. Check for duplicate debriefs before rebuilding.")
    _clear(out)
    (out / "assets").mkdir(parents=True)
    for name in ASSETS:
        shutil.copyfile(STATIC / name, out / "assets" / name)
    written = []
    for d in debriefs:
        path = out / slug(d) / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page(d))
        (path.parent / "debrief.json").write_text(to_json(d))
        fit = d.get("state_fit")
        if fit and fit["audit"]["passed"] and fit["effect_audit"]["passed"]:
            folder = path.parent / "fuel"
            folder.mkdir()
            for code, laps in fit["drivers"].items():
                (folder / f"{code}.json").write_text(to_json(laps))
        if systems.shows(d):
            folder = path.parent / "systems"
            folder.mkdir()
            for code, driver in d["systems"]["drivers"].items():
                (folder / f"{code}.json").write_text(to_json(driver))
        if timeline := d.get("timeline"):
            maps = path.parent / "laps"
            maps.mkdir()
            for driver, traces in timeline["traces"].items():
                (maps / f"{driver}.json").write_text(to_json(traces))
        written.append(path)
    rounds = {d["session"].get("round") for d in debriefs
              if d["session"]["year"] == plan.YEAR and d["session"]["session_name"] == "Race"}
    extra = {race_path(r): unbuilt_page(r) for r in plan.CALENDAR if r.round not in rounds}
    for name, text in (extra | {"season": season_page(), "car": car_page(), "model": model_page()}).items():
        folder = out / name
        folder.mkdir(parents=True)
        (folder / "index.html").write_text(text)
    directory = index(debriefs)
    (out / "sessions.html").write_text(directory)
    (out / "index.html").write_text(directory)
    (out / ".nojekyll").write_text("")
    return written
