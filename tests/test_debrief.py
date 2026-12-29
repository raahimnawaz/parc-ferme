import json
import re
import struct
from html.parser import HTMLParser
from io import BytesIO
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from cfd_run import GRAIN, LINES, SPEED
from parc_ferme import jolpica
from parc_ferme.bench import grip as grip_bench
from parc_ferme.bench import pace as pace_bench
from parc_ferme.core.car import Car
from parc_ferme.debrief import channels, summary, timeline
from parc_ferme.debrief.build import SCHEMA, brake_comparison, official, to_json
from parc_ferme.models import grip, pace
from parc_ferme.site import plan, render


def _records(df):
    return json.loads(df.to_json(orient="records"))


def test_race_classification_and_optional_brake_reports(tmp_path):
    results = pd.DataFrame(dict(driver_number=[1, 2, 3], position=[None, 1, 2], number_of_laps=[6, 64, 63],
                                gap_to_leader=[None, 0., None], gap_to_leader_laps=[0, 0, 1], dnf=[True, False, False]))
    session = SimpleNamespace(session_result=results, acronyms={1: "A", 2: "B", 3: "C"})
    rows = timeline.classification(session)
    assert rows[0]["driver"] == "B" and rows[1]["gap_laps"] == 1
    assert rows[2]["status"] == "DNF" and rows[2]["position"] is None
    (tmp_path / "replay_acceleration.json").write_text('{"fit":{"weight":0.4}}')
    assert brake_comparison(tmp_path) is None
    (tmp_path / "brake_blend.json").write_text('{"weight":0.5}')
    assert brake_comparison(tmp_path) is None
    (tmp_path / "brake_blend.json").write_text('{"weight":0.4}')
    assert brake_comparison(tmp_path)["synthetic"]["weight"] == .4
    for key in ("11307", "11315"):
        (tmp_path / key).mkdir()
    (tmp_path / "11307/replay_acceleration.json").write_text('{"fit":{"weight":0.4},"pooled":{}}')
    (tmp_path / "11315/brake_blend.json").write_text('{"weight":0.4}')
    assert "pooled" not in brake_comparison(tmp_path / "11315", transfer=True)["speed"]


def test_a_lap_is_traced_through_the_feeds_microsecond_dates():
    """129.682 s, a lap at Melbourne, isn't a whole number of nanoseconds in floating point."""
    dates = pd.date_range("2026-03-08 04:00", periods=600, freq="250ms", tz="UTC").as_unit("us")
    lap = {"driver_number": [1], "lap_number": [1]}
    timing = pd.DataFrame(lap | {"date_start": [dates[20]], "lap_duration": [129.682], "duration_sector_1": [40.0],
                                 "duration_sector_2": [40.0], "duration_sector_3": [49.682],
                                 "is_pit_out_lap": [False]})
    table = pd.DataFrame(lap | {"stint_number": [1], "compound": ["HARD"], "tyre_age": [1], "pit_in": [False],
                                "green": [True], "neutralisation": [""], "neutralised_s": [0.0]})
    session = SimpleNamespace(location=pd.DataFrame({"date": dates, "driver_number": 1, "x": 10, "y": range(600)}),
                              car_data=pd.DataFrame({"date": dates, "driver_number": 1, "speed": 180}),
                              laps=timing, acronyms={1: "AAA"}, circuit=SimpleNamespace(rotation=0.0))
    trace = timeline.race_timeline(session, table)["traces"]["AAA"][1]
    assert (trace["ms"][0], trace["ms"][-1]) == (0, 129500) and set(trace["speed"]) == {180}


def test_a_night_race_is_looked_up_by_its_utc_date(monkeypatch):
    """Las Vegas starts on Saturday evening, which is Sunday in the calendar."""
    entry = {"number": "44", "Driver": {"code": "HAM"}, "grid": "3", "position": "1", "positionText": "1",
             "status": "Finished", "laps": "50"}
    answers = {"2026": {"RaceTable": {"Races": [{"round": "20", "date": "2026-11-08"},
                                                {"round": "21", "date": "2026-11-22"}]}},
               "2026/21/results": {"RaceTable": {"Races": [{"Results": [entry]}]}}}
    monkeypatch.setattr(jolpica, "_get", answers.__getitem__)
    las_vegas = {"year": 2026, "date_start": "2026-11-22T04:00:00+00:00", "gmt_offset": "-08:00:00"}
    assert official(las_vegas) == (21, {44: 3})


@pytest.fixture(scope="module")
def debrief(bench_session):
    """A complete debrief document built from the test benches and the synthetic session, in the shape
    debrief.build writes and the site reads back."""
    p = pace.sector_pace(pace_bench.race())
    b = grip_bench.run()
    v_ref = b.minima.groupby("corner").v.median()
    w = pd.Series(grip.aero_share(v_ref, 1.5, 3.6, 803.0, 1.15), index=v_ref.index)
    rel = grip.relative_grip(b.minima, w)
    corners = [{"corner": int(c), "real_kph": 3.6 * v, "sim_kph": 3.6 * v + d, "diff_kph": d, "w": float(w[c])}
               for (c, v), d in zip(v_ref.items(), (6.0, -9.0, 2.0, -14.0), strict=True)]
    angle = np.linspace(0, 2 * np.pi, 200, endpoint=False)
    track = {"x": (600 * np.cos(angle)).round(1).tolist(), "y": (300 * np.sin(angle)).round(1).tolist(),
             "corners": [{"number": n, "label": str(n), "x": 600 * np.cos(a), "y": 300 * np.sin(a),
                          "lx": 660 * np.cos(a), "ly": 340 * np.sin(a), "kph": c["real_kph"], "w": c["w"],
                          "flat_out": False} for n, a, c in zip(range(1, 5), (0.5, 2.0, 3.5, 5.0), corners,
                                                                  strict=True)],
             "lines": [{"line": "start", "x": 600.0, "y": 0.0, "nx": 1.0, "ny": 0.0},
                       {"line": "S1/S2", "x": -300.0, "y": 260.0, "nx": -0.5, "ny": 0.87},
                       {"line": "S2/S3", "x": -300.0, "y": -260.0, "nx": -0.5, "ny": -0.87}]}
    rel = rel.assign(team=rel.team.map(lambda t: f"Team {t}"))
    sectors = [{"sector": 1, "from": 0.0, "to": 0.3, "corners": [1]},
               {"sector": 2, "from": 0.3, "to": 0.7, "corners": [2, 3]},
               {"sector": 3, "from": 0.7, "to": 1.0, "corners": [4]}]
    s = bench_session
    field = Car(fuel_kg=channels.SIM_FUEL_KG, mu=1.48, cla_corner=3.6, rho=1.15)
    d = {
        "schema": SCHEMA,
        "session": {"key": 1, "year": 2026, "round": 3, "name": "Test Grand Prix", "session_name": "Race",
                    "circuit": "Test Circuit", "date": "2026-03-01", "laps": 60},
        "conditions": {"air_c": 21.0, "track_c": 35.0, "humidity_pct": 40.0, "pressure_hpa": 1012.0,
                       "rain": False, "air_density": 1.19},
        "podium": [{"position": 1, "driver": "AAA", "team": "Team AAA", "grid": 2}],
        "cars": {c: {"name": f"Driver {c}", "last": c.title(), "team": f"Team {c}", "number": k,
                     "colour": "#e8002d"} for k, c in enumerate(pace_bench.CARS, start=1)},
        "sectors": sectors,
        "pace": {"reference": p.reference, "cars": _records(p.cars), "traffic": _records(p.traffic),
                 "holdout": p.holdout, "excluded": [], "min_laps": pace.MIN_LAPS},
        "grip": {"teams": _records(rel), "w_slow": rel.attrs["w_slow"], "w_fast": rel.attrs["w_fast"],
                 "laps": rel.attrs["laps"], "corners": corners, "flat_out": [],
                 "field": {"mu": 1.5, "cla": 3.6, "rms_kph": 9.4, "mass_kg": 803.0},
                 "clean_air": {"gap_s": 1.5, "laps": 30,
                               "teams": [{"team": r["team"], "slow": r["slow_corner_pct"] + 0.2,
                                          "fast": r["fast_corner_pct"] - 0.1} for r in _records(rel)]},
                 "sections": [{"from_m": 0.0, "to_m": 500.0, "driven_m": 510.0, "line_m": 500.0,
                               "line_short_m": 10.0},
                              {"from_m": 500.0, "to_m": 900.0, "driven_m": None, "line_m": 400.0,
                               "line_short_m": float("nan")}]},
        "track": track,
        "telemetry": channels.telemetry(s.car_data, None, s.laps, s.model, sectors, _records(rel), field,
                                        s.track.length),
        "car_model": channels.parameter_effects(s.model.line, s.model.zones, field),
        "bench": {"rows": _records(grip_bench.recovery(b)), "tolerance_pct": grip_bench.TOLERANCE_PCT,
                  "passed": True},
        "pace_bench": {"cars": 6, "laps": 60, "max_error_s": 0.03, "tolerance_s": 0.06, "passed": True},
        "checks": [{"name": "speed_scale", "passed": True, "gating": True, "detail": "median 1.0004",
                    "value": 1.0004},
                   {"name": "centreline_matches_layout", "passed": False, "gating": False, "detail": "67%",
                    "value": None}],
        "code": {"commit": "abc1234", "dirty": False},
        "generated_utc": "2026-03-01 18:00",
    }
    return json.loads(to_json(d))  # as the site reads it back from disk


class _Checker(HTMLParser):
    """Collects text and checks that every tag opened is closed in order."""

    VOID = {"meta", "br", "img", "input", "link", "path", "circle", "line"}

    def __init__(self):
        super().__init__()
        self.stack, self.text, self.errors = [], [], []

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"</{tag}> closes <{self.stack[-1] if self.stack else None}>")
        else:
            self.stack.pop()

    def handle_data(self, data):
        self.text.append(data)


def _embedded(html: str) -> dict:
    return json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1))


def test_summary_states_only_what_the_uncertainty_supports(debrief):
    texts = [f["text"] for f in summary.findings(debrief)]
    assert len(texts) == 3
    assert texts[0].startswith("Aaa's Team AAA had the fastest race pace")
    level = json.loads(json.dumps(debrief))
    level["pace"]["cars"][1]["lap"] = 0.01
    assert "same race pace within the uncertainty" in summary.pace_finding(level)
    for row in level["grip"]["teams"]:
        row["fast_corner_se"] = 1000.
    assert "too uncertain" in summary.grip_finding(level)


def test_summary_measures_gaps_from_the_reference_when_another_car_sorts_first(debrief):
    """The reference is the raw fastest car. Taking its luck off can leave a close car's gap below zero."""
    d = json.loads(json.dumps(debrief))
    rows, ref = d["pace"]["cars"], d["pace"]["reference"]
    assert rows[0]["driver"] == ref
    rows[1].update(lap=-0.04, lap_se=0.2, s1=-0.04, s1_se=0.2, s2=0.25, s2_se=0.05, s3=-0.25, s3_se=0.2)
    close = rows[1]["driver"]
    rows.sort(key=lambda r: r["lap"])
    first, other = (f"{code.title()}'s Team {code}" for code in (ref, close))
    pace_text, sector_text = summary.pace_finding(d), summary.sector_finding(d)
    assert pace_text.startswith(f"{first} and {other} had the same race pace") and "(0.04 ± 0.20 s" in pace_text
    assert sector_text.startswith(f"{other} lost 0.25 s") and sector_text.endswith(f" to {first}.")


def test_leading_group_keeps_teams_the_uncertainty_cannot_separate():
    rows = [{"team": "A", "fast_corner_pct": 4.0, "fast_corner_se": 0.5},
            {"team": "B", "fast_corner_pct": 3.5, "fast_corner_se": 0.5},
            {"team": "C", "fast_corner_pct": 0.0, "fast_corner_se": 0.5}]
    assert [r["team"] for r in summary.leading_group(rows, "fast_corner_pct")] == ["A", "B"]
    assert [r["team"] for r in summary.leading_group(rows, "fast_corner_pct", lowest=True)] == ["C"]


def test_document_json_is_strict(debrief):
    assert to_json({"a": float("nan"), "b": [np.float64(1.5), np.int64(2)], "c": np.bool_(True)}) == \
        '{"a":null,"b":[1.5,2],"c":true}'
    json.loads(to_json(debrief), parse_constant=lambda c: pytest.fail(f"{c} in the document"))


def test_page_is_well_formed_and_carries_every_workspace(debrief):
    checker = _Checker()
    checker.feed(render.page(debrief))
    assert not checker.errors, checker.errors[:3]
    assert checker.stack == []
    text = " ".join(checker.text)
    for label in ("Lap analysis", "Race pace", "Car model", "Model health", "Cost of following, per lap",
                  "Car model parameters", "Cornering grip by team", "Data checks"):
        assert label in text
    for tile in ("Speed channel", "Grip model bench", "Pace model bench", "Grip in dirty air", "Racing line length"):
        assert tile in text
    assert "1.0004" in text and "−10 m" in text
    assert "not associated in any way with the Formula 1 companies" in text


def test_page_embeds_what_its_script_draws(debrief):
    html = render.page(debrief)
    data = _embedded(html)
    assert set(data) == {"L", "dx", "n", "sectors", "corners", "zones", "map", "cars", "best", "sims", "adjusted"}
    assert re.findall(r'<option value="([^"]+)">', html) == list(data["cars"]) * 2
    for car in data["cars"].values():
        assert car["colour"].startswith("#") and car["team"] and car["last"]
        for lap in ("fastest", "typical"):
            assert {len(a) for a in car[lap]["ch"].values()} == {data["n"]}
    for sim in data["sims"].values():
        assert {len(a) for a in sim["ch"].values()} == {data["n"]}
    assert data["adjusted"][debrief["pace"]["reference"]][0] == 0


def test_clean_air_comparison_allows_missing_teams(debrief):
    clean = debrief["grip"]["clean_air"]
    clean["teams"].pop()
    tiles = "".join(render.health_tiles(debrief))
    assert f'{len(clean["teams"])} of {len(debrief["grip"]["teams"])} teams' in tiles
    clean["teams"].clear()
    assert "Grip in dirty air" not in "".join(render.health_tiles(debrief))


def test_names_from_the_feed_cannot_break_out_of_the_page(debrief):
    hostile = json.loads(json.dumps(debrief))
    code = next(iter(hostile["telemetry"]["laps"]))
    hostile["cars"][code]["last"] = "</script><script>alert(1)</script>"
    html = render.page(hostile)
    assert "<script>alert(1)" not in html
    assert _embedded(html)["cars"][code]["last"] == "</script><script>alert(1)</script>"


def test_site_build_replaces_the_last_one(tmp_path, debrief):
    stale = tmp_path / "prototype" / "index.html"
    stale.parent.mkdir()
    stale.write_text("old")
    (tmp_path / "index.html").write_text("old index")
    pages = render.write(tmp_path, [debrief])
    assert pages == [tmp_path / "2026" / "03-test-grand-prix-race" / "index.html"]
    assert not stale.exists()
    refs = re.findall(r'(?:href|src|data-src)="(\.\./[^"?]*)', pages[0].read_text())
    for ref in refs:
        assert (pages[0].parent / ref.split("#")[0]).resolve().exists(), ref
    assert 'href="2026/03-test-grand-prix-race/"' in (tmp_path / "index.html").read_text()
    assert json.loads((pages[0].parent / "debrief.json").read_text())["session"]["name"] == "Test Grand Prix"


def test_session_archive_and_race_overview(tmp_path, debrief):
    code = debrief["podium"][0]["driver"]
    rows = [{"lap": n, "stint": 1, "compound": "HARD"} for n in (1, 2, 4)]
    race = debrief | {"classification": [dict(driver=code, position=1, status="", laps=4, gap_s=0., gap_laps=0)],
                      "timeline": {"drivers": {code: rows}, "traces": {}}}
    older = debrief | {"session": debrief["session"] | dict(year=2025, date="2025-03-01", key=888,
                                                           circuit="Other Circuit", session_name="Sprint")}
    pages = render.write(tmp_path, [older, race])
    archive = (tmp_path / "index.html").read_text()
    assert archive.count('<li data-year=') == 2 and "Other Circuit" in archive and 'name="circuit"' in archive
    assert archive.index(render.slug(race)) < archive.index(render.slug(older))
    assert 'id="data"' not in archive and "systems.js" not in archive
    html = pages[1].read_text()
    assert 'data-ws="overview" aria-selected="true"' in html
    assert html.count('class="rubber HARD"') == 2 and "raceLap=4" in html
    assert _planned(pages[0].read_text(), "overview") and _planned(html, "systems")
    for doc in (html, archive):
        parsed = _Checker()
        parsed.feed(doc)
        assert not parsed.errors and not parsed.stack
    with pytest.raises(ValueError, match="Duplicate session"):
        render.write(tmp_path, [race, race])
    assert (tmp_path / "index.html").read_text() == archive


def test_site_build_leaves_a_directory_that_is_not_a_site_alone(tmp_path, debrief):
    (tmp_path / "notes.txt").write_text("keep")
    with pytest.raises(RuntimeError, match="doesn't look like a site build"):
        render.write(tmp_path, [debrief])
    assert (tmp_path / "notes.txt").read_text() == "keep"


def _planned(html, key):
    """Whether a tab is listed as not built yet, with a panel that says so and nothing else behind it."""
    tab = re.search(rf'<button role="tab" data-ws="{key}"[^>]*>', html).group(0)
    panel = re.search(rf'<section class="ws([^"]*)" id="ws-{key}"', html).group(1)
    assert ("data-planned" in tab) == ("planned" in panel) and html.count(f'id="ws-{key}"') == 1
    return "data-planned" in tab


def test_every_race_page_has_the_same_tabs_in_the_same_order(tmp_path, debrief):
    built, = render.write(tmp_path, [debrief])
    unbuilt = tmp_path / "2026" / "01-australian-grand-prix-race" / "index.html"
    want = [key for tools in plan.SECTIONS.values() for key, *_ in tools]
    assert len(want) == 18 and list(plan.SECTIONS) == ["Weekend", "Race", "Telemetry", "Simulation", "Validation"]
    for html in (built.read_text(), unbuilt.read_text()):
        assert re.findall(r'role="tab" data-ws="(\w+)"', html) == want
        parsed = _Checker()
        parsed.feed(html)
        assert not parsed.errors and not parsed.stack
    html = built.read_text()
    assert [k for k in want if not _planned(html, k)] == ["pace", "lap", "car", "health"]
    assert 'data-ws="lap" aria-selected="true"' in html
    # a tab with nothing behind it says what it will show, the step it waits for and the test, and draws nothing
    start = html.index('id="ws-qualifying"')
    panel = html[start:html.index("</section>", start)]
    assert "S14" in panel and "final practice" in panel and "<svg" not in panel
    page = unbuilt.read_text()
    assert all(_planned(page, k) for k in want) and "Not built yet" in page and 'id="data"' not in page
    assert 'data-ws="forecast" aria-selected="true"' in page and "dash.js" not in page


def test_site_pages_are_linked_from_every_page(tmp_path, debrief):
    built, = render.write(tmp_path, [debrief])
    pages = {"races": tmp_path / "index.html", "season": tmp_path / "season/index.html",
             "car": tmp_path / "car/index.html", "model": tmp_path / "model/index.html", "race": built}
    for name, path in pages.items():
        html = path.read_text()
        parsed = _Checker()
        parsed.feed(html)
        assert not parsed.errors and not parsed.stack, name
        bar = html[html.index('<nav class="site"'):html.index("</nav>")]
        links = dict(re.findall(r'<a data-page="(\w+)" href="([^"]+)"', bar))
        assert list(links) == ["races", "season", "car", "model"]
        for target, href in links.items():
            assert (path.parent / href).resolve() == pages[target].parent.resolve()
        current = re.findall(r'<a data-page="(\w+)"[^>]*aria-current="page"', bar)
        assert current == ["races" if name == "race" else name]
        assert '<link rel="icon"' in html
        for ref in re.findall(r'(?:href|src|data-src)="((?:\.\./)*assets/[^"?]*)', html):
            assert (path.parent / ref).resolve().exists(), ref
    season = pages["season"].read_text()
    assert re.findall(r'data-ws="(\w+)"', season) == ["stats", "teams", "drivers", "scores"]
    assert all(_planned(season, k) for k in ("stats", "teams", "drivers", "scores"))


def test_races_grid_lists_the_whole_season_once(debrief):
    html = render.index([debrief])
    grid = html[html.index('id="season"'):html.index('id="sessions"')]
    assert len(plan.CALENDAR) == 23 and [r.round for r in plan.CALENDAR] == list(range(1, 24))
    assert [r.date for r in plan.CALENDAR] == sorted(r.date for r in plan.CALENDAR)
    links = re.findall(r'<a class="([^"]*)" href="([^"]+)"', grid)
    assert len(links) == 23
    # the test session is round 3, so its own page stands in for the calendar's
    assert [href for cls, href in links if "off" not in cls] == ["2026/03-test-grand-prix-race/"]
    assert "23 races" in grid and "1 built" in grid


def test_steps_match_the_readme_roadmap():
    readme = (render.STATIC.parents[3] / "README.md").read_text()
    assert [s.key for s in plan.STEPS] == [f"S{n}" for n in range(1, 22)]
    roadmap = dict(re.findall(r"^\| (S\d+) \| \**([^|*]+?)\** \|", readme[readme.index("## Roadmap"):
                                                                    readme.index("The table below records")], re.M))
    assert list(roadmap) == [f"S{n}" for n in range(9, 22)]
    for s in plan.STEPS:
        assert s.key not in roadmap or s.name == roadmap[s.key].split(",")[0], s.key
    known = {s.key for s in plan.STEPS}
    tabs = [t for group in (*plan.SECTIONS.values(), plan.SEASON) for t in group]
    assert all(set(t.steps) <= known for t in tabs)
    assert not re.search(r"\b24 (?:races|circuits|weekends)|all 24", readme)
    html = render.model_page()
    assert all(f'id="{s.key.lower()}"' in html for s in plan.STEPS)


def test_optimal_lap_results_have_their_own_tab(debrief, monkeypatch):
    assert _planned(render.page(debrief), "optimal")
    monkeypatch.setattr(render.profiles, "energy_lap_panel", lambda d: '<div class="card">energy lap</div>')
    html = render.page(debrief)
    assert not _planned(html, "optimal")
    assert html.index('id="ws-optimal"') < html.index("energy lap") < html.index('id="ws-health"')
    assert "energy lap" not in render.car_workspace(debrief)


def test_cfd_has_one_page_and_old_links_reach_it(debrief):
    race, car = render.page(debrief), render.car_page()
    assert 'data-ws="cfd"' not in race and 'id="ws-cfd"' not in race and "car3d.js" not in race
    assert 'id="ws-cfd"' in car and 'id="cfdStage"' in car and car.index("car3d.js") < car.index("cfd.js")
    assert "=== 'cfd'" in (render.STATIC / "dash.js").read_text()
    assert all(s in car for s in ('href="https://doi.org/10.5281/zenodo.23604411"', "CC BY 4.0",
                                  "not used by the lap model"))


def test_cfd_page_credits_our_run_apart_from_the_study_without_a_warning():
    html = render.car_page()
    start = html.index('id="ws-cfd"')
    tab = " ".join(html[start:html.index("</section>", start)].split())
    key, credit = tab[tab.index('id="cfdKey"'):].split('class="cfd-credit"')
    assert "Known error" not in tab
    assert "400 km/h" in key and "330 km/h" in key and 'id="cfdPlay"' in key
    assert "own, coarser run of the same case" in credit and "half a car" in credit
    assert re.search(r'<a href="[^"]*assets/cfd-flow\.webp', credit)
    study, ours = credit[credit.index("The study ·"):].split("Our run ·")
    assert "steady compressible RANS" in study and "about 38 M cells" in study
    with np.load(LINES) as run:
        assert "steady incompressible RANS" in ours and f"{run['cells'] / 1e6:.1f} M cells" in ours


def _car_model():
    glb = (render.STATIC / "cfd-car.glb").read_bytes()
    magic, version, length = struct.unpack_from("<4sII", glb)
    assert magic == b"glTF" and version == 2 and length == len(glb) < 2_000_000
    size, kind = struct.unpack_from("<I4s", glb, 12)
    assert kind == b"JSON"
    return json.loads(glb[20:20 + size]), glb[28 + size:]


def test_cfd_key_shows_the_colours_the_lines_were_drawn_in():
    doc, data = _car_model()
    lines, = next(m for m in doc["meshes"] if m["name"] == "air")["primitives"]
    assert lines["mode"] == 1  # one-pixel lines, not tubes
    colours = doc["accessors"][lines["attributes"]["COLOR_0"]]
    start = doc["bufferViews"][colours["bufferView"]]["byteOffset"]
    linear = np.frombuffer(data, np.uint8, 4 * colours["count"], start).reshape(-1, 4)[:, :3]
    drawn, uses = np.unique(linear, axis=0, return_counts=True)

    bar = re.search(r"\.cfd-scale i \{[^}]*linear-gradient\(90deg, ([^)]*)\)", (render.STATIC / "dash.css").read_text())
    stops = [(float(at), [int(c[k:k + 2], 16) for k in (0, 2, 4)])
             for c, at in re.findall(r"#(\w{6}) ([\d.]+)%", bar.group(1))]
    at = np.linspace(0, 100, 401)
    key = np.stack([np.interp(at, [s for s, _ in stops], [rgb[k] for _, rgb in stops]) for k in range(3)], 1)
    gap = np.abs(255 * (drawn[:, None] / 255) ** (1 / 2.2) - key).max(2)
    assert gap.min(1).max() < 14  # 8-bit linear colour is this coarse near black
    # most of the air is undisturbed, so its colour sits at the car's 330 km/h on a key that ends at 400
    assert at[gap[uses.argmax()].argmin()] == pytest.approx(330 / 4, abs=3)


def _air_and_script():
    """Where each air point sits on the streak picture, the picture's opacity, and the numbers car3d.js slides it by."""
    doc, data = _car_model()
    air = next(m for m in doc["materials"] if m["name"] == "air")
    lines, = next(m for m in doc["meshes"] if m["name"] == "air")["primitives"]
    place = doc["accessors"][lines["attributes"]["TEXCOORD_0"]]
    at = np.frombuffer(data, "<f4", 2 * place["count"], doc["bufferViews"][place["bufferView"]]["byteOffset"])
    texture = doc["textures"][air["pbrMetallicRoughness"]["baseColorTexture"]["index"]]
    assert air["alphaMode"] == "BLEND"
    sampler = doc["samplers"][texture["sampler"]]
    assert (sampler["wrapS"], sampler["wrapT"]) == (10497, 33071)  # repeats along a line, and stops at its two ends
    view = doc["bufferViews"][doc["images"][texture["source"]]["bufferView"]]
    picture = Image.open(BytesIO(data[view["byteOffset"]:view["byteOffset"] + view["byteLength"]]))
    script = (render.STATIC / "car3d.js").read_text()
    numbers = {k: float(re.search(rf"\b{k} = ([\d.]+)", script).group(1))
               for k in ("SLOWER", "STREAK", "SHEET", "STEADY", "STILL")}
    return at.reshape(-1, 2), np.asarray(picture)[..., 3], SimpleNamespace(**numbers)


def test_cfd_streaks_move_at_the_speed_the_run_gave_the_air():
    at, _, script = _air_and_script()
    with np.load(LINES) as run:
        points, ends = run["points"] / GRAIN, np.cumsum(run["count"])
        first, last = ends - run["count"], ends - 1
    crossing = (points[last, 0] - points[first, 0]) / SPEED * 1000  # ms at the car's own speed
    streaks, arrival = (at[last] - at[first]).T * [[script.STREAK], [-script.SHEET]]
    assert streaks == pytest.approx(arrival, rel=1e-3)  # both count the air's own time, in ms
    outer = points[first, 1].argmax()  # the car barely disturbs the air this far out
    assert streaks[outer] == pytest.approx(crossing[outer], rel=.02)
    assert streaks.max() > 1.5 * crossing.max()  # air slowed behind the car takes longer
    assert not at[first, 1].any()  # every line starts upstream, so the wind reaches them all at once
    assert f"{script.SLOWER:.0f} times slower" in render.car_page()


def test_cfd_wind_arrives_then_streaks_and_still_lines_are_solid():
    at, alpha, script = _air_and_script()
    height = len(alpha)
    before, blowing, still = (np.clip(at[:, 1] + v, 0, 1) * height for v in (0, script.STEADY, script.STILL))
    assert not alpha[0].any() and before.max() == 0  # no air until the wind comes on
    streaks = alpha[int(blowing.min() - .5):int(blowing.max() - .5) + 2]  # a point blends the two rows beside it
    assert (streaks == streaks[0]).all()  # once it has arrived, no line fades out or turns solid
    assert .25 < streaks.min() / 255 < .5 and streaks.max() > 250  # faint tail, bright head
    assert still.min() == height and (alpha[-1] == 255).all()


def test_cfd_car_is_small_credited_and_mirrored():
    doc, _ = _car_model()
    assert "10.5281/zenodo.23604411" in doc["asset"]["copyright"] and "CC BY 4.0" in doc["asset"]["copyright"]
    assert doc["extensionsRequired"] == ["KHR_mesh_quantization"]  # model-viewer reads it without a decoder
    halves = {}
    for node in doc["nodes"]:
        part, = doc["meshes"][node["mesh"]]["primitives"]
        halves.setdefault(part["attributes"]["POSITION"], []).append((node["translation"], node["scale"]))
    for (place, scale), (mirrored, flipped) in halves.values():
        assert mirrored == [-place[0], *place[1:]] and flipped == [-scale[0], *scale[1:]]


def test_cfd_car_names_each_wheel_on_its_own_side():
    """The pages paint wheels by name, so a swapped side would show another wheel's load."""
    (doc, _), where = _car_model(), {}
    for node in doc["nodes"]:
        part, = doc["meshes"][node["mesh"]]["primitives"]
        where.setdefault(doc["materials"][part["material"]]["name"], []).append(node["translation"])
    for name, side, axle in (("tyre-FL", 1, 0), ("tyre-FR", -1, 0), ("tyre-RL", 1, -3.4), ("tyre-RR", -1, -3.4)):
        (x, _, z), = where[name]  # the nose points along +z and up is +y, so the car's left is +x
        assert x * side > .6 and z == pytest.approx(axle, abs=.1)
    assert len(where["wheel-front"]) == len(where["wheel-rear"]) == 2


def test_cfd_air_has_no_size_until_flow_asks_for_it():
    """car3d.js shows the air by moving to the animation's end. The viewer can't hide lines by their material."""
    doc, data = _car_model()
    clip, = doc["animations"]
    assert clip["name"] == "air" and len(clip["channels"]) == 2

    def values(accessor, size):
        a = doc["accessors"][accessor]
        return np.frombuffer(data, "<f4", size * a["count"], doc["bufferViews"][a["bufferView"]]["byteOffset"])

    shown = []
    for channel in clip["channels"]:
        node, sampler = doc["nodes"][channel["target"]["node"]], clip["samplers"][channel["sampler"]]
        assert doc["meshes"][node["mesh"]]["name"] == "air" and node["scale"] == [0, 0, 0]
        assert channel["target"]["path"] == "scale" and sampler["interpolation"] == "STEP"
        assert values(sampler["input"], 1).tolist() == [0, 1, 2]
        size = values(sampler["output"], 3).reshape(3, 3)
        assert not size[0].any() and (size[1] == size[2]).all()
        shown.append(size[2])
    assert shown[0][0] > 0 and shown[1].tolist() == [-shown[0][0], *shown[0][1:]]  # the car's right, mirrored


def test_energy_card_displays_paired_full_widths_and_checked_speeds():
    width = dict(per_lap_median=.532, linked_median=.501, narrower=1, pairs=21)
    covered = dict(covered_cars=287, cars=300)
    fit = dict(audit_passed=True, interval_comparison=dict(drag_m2=width, deployment_kw=width),
               bench=dict(drag_m2=covered, deployment_kw=covered), linked_boundaries=10,
               feasible_chains=2, chains=2, scored_windows=20, split="Held-out blocks",
               window_scores=dict(joint=dict(mae_kph=2.), local_speed_gain=dict(mae_kph=2.1)))
    html = render.energy_card(dict(energy_fit=fit))
    assert all(value in html for value in ("0.532 m²", "0.501 m²", "1/21", "287/300", "2.00 km/h", "2.10 km/h"))
    assert render.energy_card({}) == "" and render.energy_card(dict(energy_fit=fit | {"audit_passed": False})) == ""


def test_state_workspace_requires_both_audits_and_embeds_lap_data(debrief):
    fixture = dict(drivers={"AAA": []}, timed_laps=7, estimated_laps=6, mass_s_per_kg=.028,
                   mass_checks={"5": .027, "35": .028, "60": .029}, audit={"passed": True},
                   effect_audit={"passed": True})
    d = debrief | {"state_fit": fixture}
    assert 'id="ws-state"' in render.state_workspace(d)
    fixture["audit"]["phases"] = {}
    assert json.loads(render.page_data(d))["stateFit"]["drivers"] == ["AAA"]
    fixture["effect_audit"]["passed"] = False
    assert render.state_workspace(d) == "" and "stateFit" not in json.loads(render.page_data(d))


def test_barcelona_workspace_publishes_scores_and_links_driver_replays(debrief):
    scores = [dict(metric=metric, split=split, model=model, n=9, mae=0.12345)
              for metric in ("lap_s", "lap_change_s", "work_mj") for split in ("driver", "stint")
              for model in ("current", "combined", "fixed", "race")]
    code = next(iter(debrief["cars"]))
    dataset = dict(sets={code: {}}, replays={code: {}},
                   ham44=dict(lap_time=81., current=79., combined=80., fixed=81.1, race=81.2),
                   tyre_resets=dict(count=4, faster=3, median_s=-.1),
                   braking_change={f: dict(count=4, median=.01) for f in ("fixed_20", "declining")},
                   scores=scores, ham_sections=[dict(section="T1–T3", combined=1., fixed=-.3, race=-.1)],
                   tyres=[], green_laps=1,
                   brakes=dict(pairs=7, a_greater=4, b_greater=2, overlap=1, stints_positive_margin=3, stints=4))
    html = render.page(debrief | {"barcelona": dataset})
    parsed = _Checker()
    parsed.feed(html)
    assert not parsed.errors and not parsed.stack
    assert all(s in html for s in ('data-ws="stint"', "Revised lap sim", "81.100 s", "0.123", "T1–T3", "stints.js"))
    workspace = render.barcelona.workspace(debrief | {"barcelona": dataset})
    overview, analytics = workspace.split('<div class="stint-details">')
    assert all(marker in overview for marker in ("tyreStrip", "stintPacePlot", "stintBrakeMap", "brakeRanges"))
    assert "<table" not in overview
    assert all(marker in analytics for marker in ("<details><summary>", "brakeRows", "phaseRows", "0.123"))
    assert _embedded(html)["barcelona"] == {k: dataset[k] for k in ("sets", "replays")}
    assert _planned(render.page(debrief), "stint")
    dataset["trends"] = {code: {44: {"grip_loss_pct": .55, "peak_mj": 1.65, "finish_mj": .69}}}
    html = render.page(debrief | {"barcelona": dataset, "timeline": {"drivers": {code: []}}})
    assert all(marker in html for marker in ("wearPlot", "heatPlot", "Estimated", "Simulated"))
    assert _embedded(html)["barcelona"]["trends"][code]["44"]["peak_mj"] == 1.65
    assert html.index('data-ws="timeline"') < html.index('data-ws="pace"') < html.index('data-ws="lap"')
    assert html.index('data-ws="lap"') < html.index('data-ws="stint"')
    assert 'data-ws="timeline" aria-selected="true"' in html


def test_race_timeline_lands_on_driver_and_writes_maps_outside_page(debrief, tmp_path):
    code = debrief["podium"][0]["driver"]
    trace = {"ms": [500, 1500], "x": [3, 6], "y": [4, 9], "speed": [160, 170], "breaks": []}
    rows = [{"lap": 7, "time": 82.0}]
    d = debrief | {"timeline": {"drivers": {code: rows}, "traces": {code: {7: trace}}}}
    path, = render.write(tmp_path, [d])
    html = path.read_text()
    assert 'data-ws="timeline" aria-selected="true"' in html and 'id="ws-lap" hidden' in html
    assert _embedded(html)["timeline"] == {code: rows}
    assert json.loads((path.parent / "laps" / f"{code}.json").read_text()) == {"7": trace}
    assert 'http-equiv="refresh"' not in (tmp_path / "index.html").read_text()
    assert render.slug(d) in (tmp_path / "sessions.html").read_text()


def test_systems_gate_driver_files_and_known_errors(debrief, tmp_path):
    code = next(iter(debrief["cars"]))
    driver = dict(team="A", mu=[1., 1.5, 2.], cla=[1., 2., 3.], laps={}, stint=[])
    fit = dict(drivers={code: []}, timed_laps=7, estimated_laps=6, mass_s_per_kg=.028,
               mass_checks={"5": .027, "35": .028, "60": .029}, audit={"passed": True, "phases": {}},
               effect_audit={"passed": True})
    fit.update(held_speed_mae_kph=None, effect_audit=dict(passed=True, covered=8, audit=9, mae_ms=2.))
    phases = dict.fromkeys(("acceleration", "deceleration"), dict(coverage=.95, mae_g=.02))
    fit["audit"].update(phases=phases, calibration_laps=10, audit_laps=9, fuel_covered=8, fuel_scored=9,
                        fuel_mae_kg=.05, median_peak_braking_attenuation_g=.2)
    failed = dict(n=9, median=7.1, p95=12., tolerance=dict(median=5, p95=10), passed=False)
    checks = {"sim": {"strata": {"braking": failed}, "passed": False}}
    systems = dict(corners=[1, 2], ranges={}, checks=checks, drivers={code: driver})
    d = debrief | {"state_fit": fit, "systems": systems}
    html = render.page(d)
    assert all(v in html for v in ('data-ws="systems"', 'id="sysCar"', 'id="sysAx"', 'id="sysScenario"',
                                   'systems.js', "Known error", "7.1"))
    # the 3D car shares the Car page's model, and says which wheel colours have no model behind them
    model = "../" + re.search(r'id="cfdStage" data-src="([^"]+)"', render.car_page()).group(1)
    assert 'href="../../car/"' in html
    assert f'id="sysCar3d" data-src="{model}"' in html and html.index("car3d.js") < html.index("systems.js?")
    assert "Tyre and rear brake heat: not modelled" in html
    parsed = _Checker()
    parsed.feed(html)
    assert not parsed.errors and not parsed.stack
    assert _embedded(html)["systems"]["drivers"] == [code]
    assert "systems" not in _embedded(render.page(debrief | {"state_fit": fit}))
    assert len(to_json(_embedded(html)["systems"])) < 5000
    path, = render.write(tmp_path, [d])
    assert json.loads((path.parent / "systems" / f"{code}.json").read_text()) == driver
    assert json.loads((path.parent / "fuel" / f"{code}.json").read_text()) == []
    for key in ("audit", "effect_audit"):
        fit[key]["passed"] = False
        assert _planned(render.page(d), "systems") and "systems" not in _embedded(render.page(d))
        path, = render.write(tmp_path, [d])
        assert not (path.parent / "systems").exists()
        assert not (path.parent / "fuel").exists()
        fit[key]["passed"] = True
