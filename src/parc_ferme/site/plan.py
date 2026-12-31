"""What the full site holds: every tab, the season's races and the roadmap steps that fill them.

A tab without data behind it is still listed. Its panel says what it will show, the step it waits for and the test
that step must pass. It never shows a made-up number.
"""
from html import escape
from typing import NamedTuple


class Tab(NamedTuple):
    key: str
    label: str
    steps: tuple = ()      # the roadmap steps that fill it
    shows: str = ""
    until: tuple = ()      # (heading, text): what it needs first, or the test it must pass


class Race(NamedTuple):
    round: int
    name: str
    circuit: str
    date: str


class Step(NamedTuple):
    key: str
    name: str
    status: str
    builds: str
    test: str


EVERY_CIRCUIT = ("Needs first", "The data and track for this circuit (S10).")

SECTIONS = {
    "Weekend": (
        Tab("forecast", "Forecast", ("S19", "S20", "S21"),
            "The chance of each finishing position and the likely strategies. Out before the race, updated on race "
            "morning, then kept beside the result.",
            ("Needs first", "The season car (S12), qualifying (S14) and race pace (S16).")),
        Tab("qualifying", "Qualifying", ("S14",),
            "The predicted order and gaps from practice, beside the real session.",
            ("Passes when", "It beats assuming qualifying repeats final practice, on circuits left out of the fit.")),
        Tab("weather", "Weather", ("S11",),
            "Air and track temperature, air density, wind on each straight, rain and the drying line.",
            ("Passes when", "Each effect is checked on sessions where it varied.")),
        Tab("circuit", "Circuit", ("S10",),
            "The track outline, elevation, widths and straight-mode zones, with the weekend's tyre compounds and FIA "
            "energy limits.",
            ("Passes when", "The circuit passes its track checks, before any of its laps count.")),
    ),
    "Race": (
        Tab("overview", "Overview", ("S10",), "Classification, gaps and tyre stints.", EVERY_CIRCUIT),
        Tab("timeline", "Driver timeline", ("S10",), "One driver's race, lap by lap.", EVERY_CIRCUIT),
        Tab("pace", "Race pace", ("S10",), "Time lost per lap to the fastest car, by sector.", EVERY_CIRCUIT),
        Tab("strategy", "Strategy", ("S19",),
            "Stops, tyre sets left, pit-lane time and safety cars, with the choices each team had.",
            ("Needs first", "Race pace (S16).")),
        Tab("profiles", "Profiles", ("S10",),
            "Where each team and driver gains and loses time, corner by corner.", EVERY_CIRCUIT),
    ),
    "Telemetry": (
        Tab("lap", "Lap analysis", ("S10",), "Any two cars' laps against distance.", EVERY_CIRCUIT),
        Tab("systems", "Car systems", ("S10",),
            "The 3D car with tyre loads and front brake heat, played through a real lap.", EVERY_CIRCUIT),
        Tab("stint", "Tyres & brakes", ("S10",),
            "Tyre wear and braking through each stint, corner by corner.", EVERY_CIRCUIT),
        Tab("state", "Fuel & acceleration", ("S10",), "Fuel used and burn rate over the race.", EVERY_CIRCUIT),
    ),
    "Simulation": (
        Tab("car", "Car model", ("S10",),
            "The simulated car's numbers, where each comes from, and cornering grip by team.", EVERY_CIRCUIT),
        Tab("optimal", "Optimal lap", ("S8", "S9"),
            "The fastest lap the battery allows, and where to spend it.",
            ("Needs first", "The battery model to pass its test at Barcelona (S9), then this circuit (S10).")),
        Tab("detailed", "Detailed lap", ("S15",),
            "The lap driven again with a fuller car model, corner by corner.",
            ("Passes when", "It beats the simpler model on sector speeds at circuits it hasn't seen.")),
    ),
    "Validation": (
        Tab("health", "Model health", ("S10",),
            "Data checks, and which quantities this race can pin down.", EVERY_CIRCUIT),
        Tab("braking", "Braking study", ("S10",),
            "How well braking can be rebuilt between telemetry readings.", EVERY_CIRCUIT),
    ),
}

SEASON = (
    Tab("stats", "Stats", (),
        "Points, podiums, grid and finish, and each driver against their teammate, from the official results.",
        ("Needs first", "The official results of all 23 races, including those without a debrief.")),
    Tab("teams", "Teams", ("S12",),
        "One car per team, fitted across every circuit: drag, downforce, engine wear and upgrades through the season.",
        ("Passes when", "It predicts a circuit left out of the fit, with drag within 0.05 m².")),
    Tab("drivers", "Drivers", ("S14", "S16"),
        "How each driver brakes, qualifies and uses tyres across the season.",
        ("Needs first", "Qualifying (S14) and race pace (S16).")),
    Tab("scores", "Forecast scores", ("S19", "S21"),
        "Every forecast beside what happened, and how often its chances came true.",
        ("Passes when", "It beats grid order over the season, and its chances hold up against bookmaker odds.")),
)

# The races held in 2026, from Jolpica's schedule. OpenF1 also lists Sakhir and Jeddah, both cancelled.
CALENDAR = tuple(Race(n, *row) for n, row in enumerate((
    ("Australian Grand Prix", "Albert Park", "2026-03-08"),
    ("Chinese Grand Prix", "Shanghai", "2026-03-15"),
    ("Japanese Grand Prix", "Suzuka", "2026-03-29"),
    ("Miami Grand Prix", "Miami", "2026-05-03"),
    ("Canadian Grand Prix", "Montreal", "2026-05-24"),
    ("Monaco Grand Prix", "Monaco", "2026-06-07"),
    ("Barcelona Grand Prix", "Barcelona-Catalunya", "2026-06-14"),
    ("Austrian Grand Prix", "Red Bull Ring", "2026-06-28"),
    ("British Grand Prix", "Silverstone", "2026-07-05"),
    ("Belgian Grand Prix", "Spa-Francorchamps", "2026-07-19"),
    ("Hungarian Grand Prix", "Hungaroring", "2026-07-26"),
    ("Dutch Grand Prix", "Zandvoort", "2026-08-23"),
    ("Italian Grand Prix", "Monza", "2026-09-06"),
    ("Spanish Grand Prix", "Madring", "2026-09-13"),
    ("Azerbaijan Grand Prix", "Baku", "2026-09-26"),
    ("Bahrain Grand Prix in Malaysia", "Sepang", "2026-10-04"),
    ("Singapore Grand Prix", "Marina Bay", "2026-10-11"),
    ("United States Grand Prix", "Circuit of the Americas", "2026-10-25"),
    ("Mexico City Grand Prix", "Hermanos Rodríguez", "2026-11-01"),
    ("Brazilian Grand Prix", "Interlagos", "2026-11-08"),
    ("Las Vegas Grand Prix", "Las Vegas Strip", "2026-11-22"),
    ("Qatar Grand Prix", "Lusail", "2026-11-29"),
    ("Abu Dhabi Grand Prix", "Yas Marina", "2026-12-06")), start=1))
YEAR = 2026

# A short form of the README's roadmap, which stays the order of record.
STEPS = tuple(Step(f"S{n}", *row) for n, row in enumerate((
    ("Track", "Built", "The 2026 layout from the timing feed, with elevation and surveyed widths where they match.",
     "The track matches the laps driven on it."),
    ("2026 car, lap sim and racing line", "Built",
     "A point-mass car under the 2026 rules, and a search for its fastest line.",
     "The same car gives the same line, within 1 cm, after a 1e-5 change to the car. Met."),
    ("Effective grip", "Built", "Slow- and fast-corner grip for each team.",
     "Its intervals hold the truth on synthetic races."),
    ("Energy, battery and drag", "Not resolved", "Each car's drag area and battery use on the straights.",
     "Not met at one circuit: battery use trades off against drag. It waits for S8 and more circuits."),
    ("Fuel and acceleration", "Built", "Fuel burn and acceleration through the race.",
     "Its fuel interval covered 280 of 299 audit laps."),
    ("Tyres and whole-stint forecast", "Stopped, known errors",
     "How much a stint will slow down, forecast at the stop.",
     "Its intervals cover real held-out stints. Partly met: 12 of 13 at Barcelona, 19 of 27 at Spielberg."),
    ("Brakes", "Built at Barcelona", "Braking work at each corner, across a lap or a stint.",
     "Checked against hidden speeds and synthetic braking in the Braking study."),
    ("g-g-v envelope", "In progress", "A two-track car with tyre load transfer in place of the point mass.",
     "It lowers the corner-speed error against the point mass on the same lines. Not met yet."),
    ("Energy-optimal lap", "Now", "Where to spend the battery, and each team's drag and engine from qualifying and "
     "race laps together.", "Drag is recovered on test cars whose battery strategy is hidden, then on real laps. "
     "Not met yet."),
    ("Every circuit", "Planned", "One command per weekend: sessions, track, line, checks and clean laps, with tyre "
     "compounds and FIA limits.", "Each circuit passes the track checks and the synthetic S9 test before its laps "
     "count."),
    ("Weather", "Planned", "Temperature, air density, wind on each straight, rain and the drying line.",
     "Each effect is checked on sessions where it varied."),
    ("Season car", "Planned", "One car per team across all circuits: drag, downforce, engine wear and upgrades.",
     "It predicts a circuit left out of the fit, with drag within 0.05 m²."),
    ("Tyre temperature and pressure", "Planned", "A simplified thermal model of each tyre, feeding S14, S16 and Car "
     "systems.",
     "The parameters it keeps are recovered on synthetic laps within a stated error."),
    ("Qualifying", "Planned", "Each driver's qualifying lap from practice.",
     "It predicts order and gaps better than \"same as FP3\" on circuits left out."),
    ("Detailed lap model", "In progress", "A dynamic car driven through every corner of a qualifying "
     "lap, with steering, wheel slip and suspension travel.",
     "It beats the simpler model on sector speeds at circuits left out, or it stays a reference only."),
    ("Race pace", "Planned", "Stint pace from tyre work, temperature, fuel and traffic.",
     "Its 80% bands hold about 80% of race stints, forecast from practice."),
    ("Wet running", "Planned", "Intermediate and wet tyres, and the switch between tyres.",
     "Wet stints and crossover laps from 2026 races."),
    ("Brake load index and anomalies", "Planned", "Braking energy per zone, and laps that don't fit their own model.",
     "Brembo's corner ranking, race control and retirements."),
    ("Race weekend forecast", "Planned", "Thousands of simulated races, with strategy, pit loss, safety cars and "
     "reliability.", "Over all 23 weekends it beats grid order and is calibrated against bookmaker odds."),
    ("Race-morning weather", "Planned", "Weather forecasts fed into S19 on race morning.",
     "It beats the weather assumed without it on 2026 race mornings."),
    ("Forward simulation", "Planned", "S19 published before each race, stored with its model version and inputs.",
     "Published before the race, scored after."),
), start=1))


# What the built steps already show. The tabs above only name the steps they still wait for.
FEEDS = {"S1": ("Overview", "Lap analysis"), "S2": ("Car model", "Lap analysis"), "S3": ("Car model", "Model health"),
         "S4": ("Model health",), "S5": ("Fuel & acceleration",), "S6": ("Tyres & brakes", "Race pace"),
         "S7": ("Tyres & brakes", "Car systems", "Braking study")}


def feeds(key: str) -> list[str]:
    """The tabs a roadmap step fills. S10 also brings every live tab to the other circuits."""
    tabs = [t.label for group in (*SECTIONS.values(), SEASON) for t in group if key in t.steps]
    return ["Every race page"] if key == "S10" else [*FEEDS.get(key, ()), *tabs]


def planned(tab: Tab, prefix: str, hidden: bool = True) -> str:
    """The panel of a tab with nothing behind it yet."""
    steps = ", ".join(f'<a href="{prefix}model/#{s.lower()}">{s}</a>' for s in tab.steps)
    heading, text = tab.until
    return (f'<section class="ws planned" id="ws-{tab.key}"{" hidden" if hidden else ""}><div class="plan">'
            f'<p class="plan-status">Not built yet{" · " + steps if steps else ""}</p><h1>{escape(tab.label)}</h1>'
            f'<dl><dt>Shows</dt><dd>{escape(tab.shows)}</dd><dt>{escape(heading)}</dt><dd>{escape(text)}</dd></dl>'
            '</div></section>')
