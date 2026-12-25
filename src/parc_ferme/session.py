"""Offline access to an ingested session."""

import json
from functools import cached_property

import pandas as pd

from .circuit import Circuit, load_circuit
from .core.car import rules
from .laps import stops
from .paths import session_dir


class Session:
    def __init__(self, session_key: int):
        self.key = session_key
        self.dir = session_dir(session_key)
        if not (self.dir / "meta.json").exists():
            raise FileNotFoundError(f"session {session_key} is not ingested: run `parc-ferme ingest {session_key}`")
        self.meta = json.loads((self.dir / "meta.json").read_text())
        self._tables: dict[str, pd.DataFrame] = {}

    def table(self, name: str) -> pd.DataFrame:
        if name not in self._tables:
            self._tables[name] = pd.read_parquet(self.dir / f"{name}.parquet")
        return self._tables[name]

    def __getattr__(self, name: str) -> pd.DataFrame:
        """A stored table by its name. Python also asks here for `location` or `pit` when repairing it raised an
        AttributeError, and the feed's own table must not pass for the repaired one."""
        if name.startswith("_") or hasattr(type(self), name):
            raise AttributeError(name)
        return self.table(name)

    @property
    def name(self) -> str:
        meeting = self.meta["meeting"].get("meeting_name", self.meta["location"])
        return f"{self.meta['year']} {meeting} {self.meta['session_name']}"

    @cached_property
    def circuit(self) -> Circuit:
        return load_circuit(self.meta["circuit_key"], self.meta["year"])

    @cached_property
    def location(self) -> pd.DataFrame:
        """Car positions: the feed's, or for a race whose positions it lost, reckoned from speed along the line of the
        session circuits_2026.toml names."""
        other = rules()["circuits"].get(str(self.meta["circuit_key"]), {}).get("positions", {}).get(str(self.key))
        if other is None:
            return self.table("location")
        from .core.track import driven_line
        from .telemetry import moving_fixes, reckoned_positions
        from .warmup import laps

        healthy = Session(other)
        table = laps(healthy)
        line, _ = driven_line(self.circuit.name, moving_fixes(healthy.location), table[table.green])
        return reckoned_positions(self.car_data, self.laps, line)

    @cached_property
    def pit(self) -> pd.DataFrame:
        """The pit log; a race's is checked against the timing's out-laps (`laps.stops`)."""
        log = self.table("pit")
        return stops(log, self.table("laps")) if self.meta["session_name"] == "Race" and len(log) else log

    @cached_property
    def acronyms(self) -> dict[int, str]:
        d = self.table("drivers")
        return dict(zip(d.driver_number, d.name_acronym, strict=True))

    @cached_property
    def teams(self) -> dict[int, str]:
        d = self.table("drivers")
        return dict(zip(d.driver_number, d.team_name, strict=True))
