"""Compact circuit outlines, the race classification and links into supported analyses."""
from html import escape
from itertools import groupby
from urllib.parse import urlencode


def track_svg(d, *, small=False):
    """Use the debrief's own geometry. No track assets or session payloads on the archive."""
    track = d["track"]
    step = max(1, len(track["x"])//(85 if small else 420))
    points = list(zip(track["x"][::step], track["y"][::step], strict=True))
    if len(points) < 3:
        return ""
    xs, ys = zip(*points, strict=True)
    left, top = min(xs), min(ys)
    scale = 450 / max(max(xs)-left, max(ys)-top, 1)
    pts = [((x-left)*scale, (y-top)*scale) for x, y in points]
    box = f'-18 -18 {max(x for x, _ in pts)+36:.1f} {max(y for _, y in pts)+36:.1f}'
    line = "M"+" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)+"Z"
    x, y = pts[0]
    mark = "" if small else f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="#ff3737" stroke="#fff" stroke-width="2"/>'
    return (f'<svg class="circuit" viewBox="{box}" aria-hidden="true" fill="none">'
            f'<path d="{line}" stroke="currentColor" stroke-width="{15 if small else 5}" stroke-linejoin="round"/>'
            f'{mark}</svg>')


def _route(**params):
    return "#"+escape(urlencode(params))


def _stints(rows, total, code):
    bars = []
    known = [r for r in rows if r.get("compound")]
    for _, group in groupby(enumerate(known), lambda pair: (
            pair[1].get("stint"), pair[1]["compound"], pair[1]["lap"]-pair[0])):
        laps = [row for _, row in group]
        a, b = laps[0]["lap"], laps[-1]["lap"]
        compound = laps[0]["compound"].upper()
        tyre = compound if compound in {"HARD", "MEDIUM", "SOFT", "INTERMEDIATE", "WET"} else "UNKNOWN"
        label = escape(f'{code} · {compound.title()} · L{a}–{b} · Open lap {a}')
        route = _route(ws="timeline", driver=code, raceLap=a)
        bars.append(f'<a class="rubber {tyre}" href="{route}" aria-label="{label}" title="{label}" '
                    f'style="left:{100*(a-1)/total:.3f}%;width:{100*(b-a+1)/total:.3f}%"></a>')
    return '<div class="stint-line">'+''.join(bars)+'</div>'


def _gap(row):
    if row["status"]:
        return escape(row["status"])
    if row["position"] == 1:
        return "Winner"
    if row["gap_laps"]:
        n = int(row["gap_laps"])
        return f'+{n} lap{"s" if n != 1 else ""}'
    return f'+{row["gap_s"]:.3f} s' if row["gap_s"] is not None else "—"


def overview(d, date):
    if not d.get("classification") or not d.get("timeline"):
        return ""
    s, conditions = d["session"], d["conditions"]
    rows = []
    compounds = set()
    for result in d["classification"]:
        code = result["driver"]
        car = d["cars"][code]
        laps = d["timeline"]["drivers"].get(code, [])
        compounds.update(r.get("compound") for r in laps)
        name = escape(car["name"])
        if laps:
            name = f'<a href="{_route(ws="timeline", driver=code)}">{name}</a>'
        team = escape(car["team"])
        colour = escape(car["colour"])
        pos = result["position"] or "—"
        count = result["laps"] if result["laps"] is not None else "—"
        rows.append(f'<tr><td class="n">{pos}</td><td><div class="class-name" style="--team:{colour}">'
                    f'{name}<small>{team}</small></div></td><td class="n">{_gap(result)}</td>'
                    f'<td class="n">{count}</td><td>{_stints(laps, s["laps"], code)}</td></tr>')
    key = " ".join(f'<span class="{c}">{c.title()}</span>' for c in ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET")
                   if c in compounds)
    weather = "Rain recorded" if conditions["rain"] else "Dry"
    return f"""<section id="ws-overview" class="ws">
    <div class="event-head"><div><p class="eyebrow">{escape(s["session_name"])} / {date}</p>
    <h1>{escape(s["name"])}</h1><p>{escape(s["circuit"])} · {s["laps"]} laps · {weather}
    · Track {conditions["track_c"]:.0f} °C</p></div>{track_svg(d)}</div>
    <div class="class-intro"><div><h2>Race classification</h2>
    <p>Select a driver for their timeline or a stint for its opening lap.</p></div>
    <div class="tyre-legend">{key}</div></div>
    <table class="classification"><thead><tr><th>Pos</th><th>Driver</th><th>Gap</th><th>Laps</th>
    <th>Tyre stints <span>L1 — L{s["laps"]}</span></th></tr></thead><tbody>{''.join(rows)}</tbody></table>
    </section>"""


def braking_study(d):
    study = d.get("brake_comparison")
    if not study:
        return ""
    speed, bench = study["speed"], study["synthetic"]
    braking = speed.get("pooled", {}).get("braking")
    speed_header, evidence = "", "This circuit tests transfer on simulated laps only."
    if braking:
        speed_header = "<th>Speed</th>"
        evidence = (f'Speed is mean absolute error at {braking["samples"]:,} hidden readings during braking on '
                    f'{braking["laps"]} held-out laps. The blend improved {braking["laps_improved"]["weighted"]} laps.')
    rows = []
    for method, label in (("linear", "Linear interpolation"), ("constrained", "Full replay shape"),
                          ("weighted", "Fitted blend")):
        scores = bench["errors"][method]
        speed_cell = f'<td>{braking["mae_kph"][method]:.2f} km/h</td>' if braking else ""
        rows.append(f'<tr><td>{label}</td>{speed_cell}'
                    f'<td>{scores["grip_pp"]["median"]:.2f} pp</td><td>{scores["peak_pct"]["median"]:.2f}%</td>'
                    f'<td>{scores["deposit_pct"]["median"]:.2f}%</td></tr>')
    limits = bench["errors"]["weighted"]
    return f"""<section id="ws-braking" class="ws" hidden><div class="study">
    <p class="eyebrow">Validation / {escape(d["session"]["circuit"])}</p><h1>Braking between speed readings</h1>
    <p>Each curve meets both recorded speeds. The simulator suggests when the car lost speed inside each
    interval. On {speed["fit"]["laps"]} Barcelona training laps the best fit kept {bench["weight"]:.1%}
    of that variation.</p>
    <div class="study-table"><table><thead><tr><th>Method</th>{speed_header}<th>Grip</th><th>Peak heat</th>
    <th>Heat deposited</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
    <h2>What the errors measure</h2>
    <p>{evidence} Grip and heat are median absolute errors against {bench["teams"]} synthetic cars sampled
    {bench["feeds"]} times in total. Grip uses percentage points across {limits["grip_pp"]["n"]:,}
    hard-braking points. Heat uses relative errors across {limits["peak_pct"]["n"]:,} braking zones on
    {limits["deposit_pct"]["n"]} complete traces.</p>
    <h2>Why the blend stays experimental</h2>
    <p>The 95th percentile of grip error is {limits["grip_pp"]["p95"]:.2f} pp against a 10 pp target.
    Peak heat missed by up to {limits["peak_pct"]["max"]:.2f}% against a 10% limit.
    The public feed cannot confirm the real forces or disc temperatures.</p>
    <a href="https://github.com/raahimnawaz/parc-ferme/blob/main/docs/car-systems.md#speed-constrained-replay">
    Method and timing sensitivity ↗</a></div></section>"""
