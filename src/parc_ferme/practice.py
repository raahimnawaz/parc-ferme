"""Practice's long runs and push laps, and a weekend's sessions read as one.

Practice mixes push laps, cool-down laps and long runs. The long runs are driven the way a race is, and the push laps
the way qualifying is.
"""

from types import SimpleNamespace

import numpy as np
import pandas as pd

from .core.track import whole_laps
from .laps import OUTLIER_FACTOR, lap_table
from .session import Session
from .telemetry import lasting, moving_fixes

MIN_RUN = 4       # laps in a row that make a long run
PUSH = 1.015      # a push lap is within this factor of the driver's best in that part of the session
LAPS_APART = 100  # between the lap numbers of one session and the next, which all start from 1


def silent(car_data, laps) -> pd.Series:
    """Which of these laps have a speed of zero somewhere. No car stops on a long run, so there the feed had no data."""
    zeros = {d: g.date for d, g in car_data[car_data.speed == 0].groupby("driver_number")}
    return pd.Series([w.driver_number in zeros and
                      zeros[w.driver_number].between(w.date_start, w.date_start + lasting(w.lap_time)).any()
                      for w in laps.itertuples()], laps.index, dtype=bool)


def _named(session) -> pd.DataFrame:
    """A session's lap table with the drivers' and teams' names."""
    t = lap_table(session.laps, session.stints, session.pit, session.race_control, reconcile=False)
    t.insert(1, "driver", t.driver_number.map(session.acronyms))
    t.insert(2, "team", t.driver_number.map(session.teams))
    return t


def _followed(session, table, laps) -> pd.DataFrame:
    """`table` with only those of its `laps` green that the position feed (`core.track.whole_laps`) and the telemetry
    (`silent`) follow from start to end."""
    followed = whole_laps(moving_fixes(session.location), laps) & ~silent(session.car_data, laps)
    return table.assign(green=table.index.isin(laps.index[followed]))


def parts(race_control, laps) -> pd.Series:
    """Which part of qualifying each lap was started in, from 1 to 3. Other sessions have one part. Whatever comes
    before the first numbered message is part 1, which the feed doesn't number at every session."""
    if "qualifying_phase" not in race_control:
        return pd.Series(1, laps.index)
    begun = race_control.dropna(subset="qualifying_phase").groupby("qualifying_phase").date.min().sort_index()
    return pd.Series(np.append(1, begun.index)[np.searchsorted(begun, laps.date_start, side="right")], laps.index
                     ).astype(int)


def push_laps(session) -> pd.DataFrame:
    """A practice or qualifying session's lap table, with the `part` each lap was started in (`parts`) and only its push
    laps green: laps that are green anyway, within PUSH of the driver's best in that part, and followed from start to
    end by both feeds."""
    t = _named(session)
    t["part"] = parts(session.race_control, t)
    laps = t[t.green]
    best = laps.groupby(["driver_number", "part"]).lap_time.transform("min")
    return _followed(session, t, laps[laps.lap_time < PUSH * best])


def long_runs(session) -> pd.DataFrame:
    """A practice session's lap table with only its long-run laps green: laps that are green anyway, not the first or
    last of a set of tyres, at least MIN_RUN in a row, within OUTLIER_FACTOR of the median of all such laps, and
    followed from start to end by the position feed (`core.track.whole_laps`) and the telemetry (`silent`)."""
    t = _named(session)
    tyres = ["driver_number", "stint_number"]
    ends = t[tyres].merge(session.stints.drop_duplicates(tyres), on=tyres, how="left")
    laps = t[t.green & (t.lap_number > ends.lap_start) & (t.lap_number < ends.lap_end)]
    run = (laps.groupby(tyres).lap_number.diff() != 1).cumsum()
    laps = laps[laps.groupby(run).lap_number.transform("size") >= MIN_RUN]
    return _followed(session, t, laps[laps.lap_time < OUTLIER_FACTOR * laps.lap_time.median()])


def weekend(keys, kind=long_runs) -> tuple[SimpleNamespace, pd.DataFrame]:
    """The sessions of one weekend that have laps of this `kind` (`long_runs` or `push_laps`), read as one session, and
    its lap table. The k-th session's lap numbers go up by LAPS_APART a time, so no two laps of a driver share one."""
    held = [(s, table) for s, table in ((s, kind(s)) for s in map(Session, keys)) if table.green.any()]
    if not held:
        raise ValueError(f"no {kind.__name__.replace('_', ' ')} in practice {tuple(keys)}")
    first = held[0][0]

    def joined(tables, numbered=False):
        if numbered:
            tables = [t.assign(lap_number=t.lap_number + LAPS_APART * k) for k, t in enumerate(tables)]
        return pd.concat(tables, ignore_index=True)

    feeds = {name: joined([getattr(s, name) for s, _ in held]) for name in ("car_data", "location", "weather")}
    pooled = SimpleNamespace(meta=first.meta, circuit=first.circuit, laps=joined([s.laps for s, _ in held], True),
                             **feeds)
    return pooled, joined([table for _, table in held], True)
