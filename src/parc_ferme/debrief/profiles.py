"""Barcelona car and teammate comparisons from measured, non-overlapping section times."""

import pandas as pd

from ..core.car import Car
from ..models.state import START_FUEL_KG
from ..sim.barcelona_sections import BOUNDARIES, LAP
from ..sim.race_conditions import exposure

SECTIONS = [name for name, _, _ in BOUNDARIES] + ["Run to finish"]
STRAIGHTS = ["Start to T1 braking", "Approach to T4", "Back straight", "Run to finish"]
CORNERS = [name for name in SECTIONS if name not in STRAIGHTS]


def timing_panel(out):
    timed = pd.concat([pd.read_csv(out / name, usecols=[*LAP, "section", "observed_s"])
                       for name in ("training_sections.csv", "section_predictions.csv")])
    wide = timed.pivot(index=LAP, columns="section", values="observed_s").reindex(columns=SECTIONS).dropna()
    wide = wide.loc[wide.gt(0).all(axis=1)]
    laps = pd.read_csv(out / "split.csv").set_index(LAP)
    traffic = pd.read_csv(out / "race_conditions.csv").set_index(LAP).filter(regex=r"^gap_t\d+$")
    laps["exposure"] = exposure(traffic).mean(axis=1).where(traffic.count(axis=1) >= 7)
    return laps.join(wide, how="inner", validate="one_to_one").reset_index()


def matched_pairs(wide):
    """Other-car observations on the same green race lap. Positive deltas mean slower."""
    pairs = wide.merge(wide, on="lap_number", suffixes=("", "_other"))
    pairs = pairs.loc[pairs.driver.ne(pairs.driver_other)].copy()
    pairs["matched"] = (pairs.compound.eq(pairs.compound_other) & (pairs.tyre_age-pairs.tyre_age_other).abs().le(5)
                        & (pairs.exposure-pairs.exposure_other).abs().le(.15))
    for section in SECTIONS:
        pairs[section] -= pairs[section + "_other"]
    return pairs


def time_budget(values):
    if values.empty:
        return None
    corners = float(values[CORNERS].sum())
    straights = float(values[STRAIGHTS].sum())
    return {"corners": corners, "straights": straights, "lap": corners+straights,
            "sections": values[SECTIONS].to_dict()}


def summarize_pairs(pairs):
    # One vote per target lap, irrespective of how many other cars are comparable on that lap.
    lap_deltas = pairs.groupby("lap_number")[SECTIONS].mean()
    return {"laps": len(lap_deltas), "budget": time_budget(lap_deltas.mean()) if len(lap_deltas) else None}


def study(session, out):
    wide = timing_panel(out)
    wide["team"] = wide.driver_number.map(session.teams)
    pairs = matched_pairs(wide)
    teams = []
    for team, roster in session.drivers.groupby("team_name", sort=True):
        drivers = []
        budgets = []
        for code in sorted(roster.name_acronym):
            own = pairs[pairs.driver.eq(code)]
            field = own[own.team.ne(own.team_other) & own.matched]
            result = summarize_pairs(field)
            if result["budget"]:
                budgets.append(result["budget"]["sections"])
            drivers.append({"code": code, "complete": int(wide.driver.eq(code).sum()), "field": result,
                            "shared": summarize_pairs(own[own.team.ne(own.team_other)])})
        teammate = pairs[pairs.team.eq(team) & pairs.team_other.eq(team) & pairs.driver.lt(pairs.driver_other)]
        teams.append({"team": team, "drivers": drivers, "field": time_budget(pd.DataFrame(budgets).mean()),
                      "cars_in_mean": len(budgets), "paired": summarize_pairs(teammate[teammate.matched]),
                      "shared": summarize_pairs(teammate)})
    return {"teams": teams, "sections": SECTIONS, "straights": STRAIGHTS, "complete_laps": len(wide),
            "assumed_start_mass_kg": Car(fuel_kg=START_FUEL_KG).mass, "assumed_start_fuel_kg": START_FUEL_KG}
