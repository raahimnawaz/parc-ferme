import pandas as pd
import pytest

from parc_ferme.debrief.profiles import CORNERS, SECTIONS, STRAIGHTS, matched_pairs, summarize_pairs


def lap(driver, lap_number, section_time, *, compound="HARD", age=10, exposure=.1):
    return {"driver": driver, "lap_number": lap_number, "tyre_age": age, "exposure": exposure, "compound": compound,
            **dict.fromkeys(SECTIONS, section_time)}


def test_profile_matches_require_comparable_tyres_and_supported_traffic():
    wide = pd.DataFrame([lap("A", 6, 8), lap("B", 6, 9, age=15, exposure=.24), lap("C", 6, 9, age=16),
                         lap("D", 6, 8, exposure=.27), lap("E", 6, 8, compound="SOFT"),
                         lap("F", 6, 8, exposure=float("nan")), lap("G", 7, 8)])
    pairs = matched_pairs(wide)
    own = pairs.loc[pairs.driver.eq("A")]
    assert set(own.driver_other) == set("BCDEF")
    assert list(own.loc[own.matched, "driver_other"]) == ["B"]
    assert summarize_pairs(pairs[pairs.driver.eq("G")]) == {"laps": 0, "budget": None}


def test_profile_weights_each_lap_equally_and_signed_sections_add_to_total():
    wide = pd.DataFrame([lap("A", 6, 8), lap("B", 6, 10), lap("C", 6, 12), lap("A", 7, 12), lap("B", 7, 10)])
    pairs = matched_pairs(wide)
    own = pairs[pairs.driver.eq("A") & pairs.matched]
    result = summarize_pairs(own)
    assert result["laps"] == 2
    budget = result["budget"]
    # First-lap peer mean is -3 s per section. The second lap is +2 s per section.
    assert budget["corners"] == pytest.approx(-.5*len(CORNERS))
    assert budget["straights"] == pytest.approx(-.5*len(STRAIGHTS))
    assert budget["lap"] == pytest.approx(sum(budget["sections"].values()))
    assert summarize_pairs(own[own.driver_other.eq("B")])["budget"]["lap"] == pytest.approx(0.)
