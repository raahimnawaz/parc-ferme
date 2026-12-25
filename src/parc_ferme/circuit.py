"""Circuit geometry: corners and outline from the timing feed, centreline and width from TUMFTM, lap length from the
FIA's circuit maps."""

import json
from dataclasses import dataclass
from io import StringIO

import numpy as np
import pandas as pd
import requests

from .core.car import rules
from .paths import centreline_path, circuit_path

CIRCUIT_INFO = "https://api.multiviewer.app/api/v1/circuits/{key}/{year}"
TUMFTM = "https://raw.githubusercontent.com/TUMFTM/racetrack-database/master/tracks/{name}.csv"
TUMFTM_NAMES = {2: "Silverstone", 4: "Budapest", 7: "Spa", 9: "Austin", 10: "Melbourne", 12: "Sepang", 14: "SaoPaulo",
                15: "Catalunya", 19: "Spielberg", 23: "Montreal", 39: "Monza", 46: "Suzuka", 49: "Shanghai",
                55: "Zandvoort", 65: "MexicoCity", 70: "YasMarina"}
FEED_UNITS_PER_M = 10.0


def fetch_circuit(circuit_key: int, year: int) -> dict:
    path = circuit_path(circuit_key, year)
    if not path.exists():
        r = requests.get(CIRCUIT_INFO.format(key=circuit_key, year=year),
                         headers={"User-Agent": "parc-ferme/0.1"}, timeout=60)
        r.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(r.text)
    return json.loads(path.read_text())


def fetch_centreline(circuit_key: int) -> pd.DataFrame | None:
    """The centreline database's table, or None for a circuit it doesn't cover."""
    if circuit_key not in TUMFTM_NAMES:
        return None
    name = TUMFTM_NAMES[circuit_key]
    path = centreline_path(name)
    if not path.exists():
        r = requests.get(TUMFTM.format(name=name), timeout=60)
        r.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(r.text)
    df = pd.read_csv(StringIO(path.read_text().lstrip("# ")))
    return df.rename(columns=str.strip)


def closed_length(x: np.ndarray, y: np.ndarray) -> float:
    dx = np.diff(np.append(x, x[0]))
    dy = np.diff(np.append(y, y[0]))
    return float(np.hypot(dx, dy).sum())


@dataclass(frozen=True)
class Circuit:
    key: int
    year: int
    name: str
    corners: pd.DataFrame
    outline: pd.DataFrame | None
    centreline: pd.DataFrame | None
    pit_loss: dict
    rotation: float
    fia_length_m: float | None = None

    @property
    def outline_length_m(self) -> float:
        o = self.outline
        return closed_length(o.x.to_numpy(), o.y.to_numpy())

    @property
    def centreline_length_m(self) -> float:
        c = self.centreline
        return closed_length(c.x_m.to_numpy(), c.y_m.to_numpy())

    @property
    def length_m(self) -> float | None:
        """One lap: the FIA's length where circuits_2026.toml has it, otherwise the centreline database's. None for a
        circuit in neither."""
        return self.fia_length_m or (None if self.centreline is None else self.centreline_length_m)


def load_circuit(circuit_key: int, year: int) -> Circuit:
    """A circuit's geometry. Corners go by number, so lettered ones (Hungaroring's 1A and 12A) are left out."""
    table = rules()["circuits"].get(str(circuit_key), {})
    if "corners" in table:  # MultiViewer has no file for these
        info = {"circuitName": table["name"]}
        corners = pd.DataFrame(table["corners"], columns=["number", "x_m", "y_m"]).assign(letter="", angle_deg=0.0)
        outline = None
    else:
        info = fetch_circuit(circuit_key, year)
        corners = pd.DataFrame(
            {
                "number": c["number"],
                "letter": c.get("letter", ""),
                "angle_deg": c["angle"],
                "x_m": c["trackPosition"]["x"] / FEED_UNITS_PER_M,
                "y_m": c["trackPosition"]["y"] / FEED_UNITS_PER_M,
            }
            for c in info["corners"] if not c.get("letter")
        )
        outline = pd.DataFrame(
            {"x": np.asarray(info["x"]) / FEED_UNITS_PER_M, "y": np.asarray(info["y"]) / FEED_UNITS_PER_M}
        )
    return Circuit(
        key=circuit_key,
        year=year,
        name=info["circuitName"],
        corners=corners,
        outline=outline,
        centreline=fetch_centreline(circuit_key),
        pit_loss=info.get("pitLoss") or {},
        rotation=float(info.get("rotation", 0.0)),
        fia_length_m=table.get("length_m"),
    )
