"""Data checks run on every ingested session. A session is usable only if all gating checks pass."""

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from . import jolpica, warmup
from .core import track
from .laps import reconcile_stints
from .session import Session
from .telemetry import lap_trace, moving_fixes

SECTOR_TOL_S = 0.01
DISTANCE_TOL = 0.02
LINE_TO_LAP = (0.97, 1.01)  # the driven line over the official lap: 0.979 to 0.999 at the 2026 races
LAYOUT_SHARE = 0.9
SAMPLE_DT_RANGE = (0.15, 0.40)
MAX_GAP_S = 1.0
SPEED_SCALE_TOL = 0.01


@dataclass
class Check:
    name: str
    passed: bool
    detail: str
    gating: bool = True
    value: float | None = None  # the check's headline number, where it has one

    def __post_init__(self):
        self.passed = bool(self.passed)

    def as_dict(self) -> dict:
        return asdict(self)


def drivers(s: Session) -> Check:
    n = s.drivers.driver_number.nunique()
    missing = set(s.session_result.driver_number) - set(s.drivers.driver_number)
    return Check("drivers", n == 22 and not missing, f"{n} drivers; {len(missing)} results without a driver entry")


def lap_count(s: Session) -> Check:
    winner = s.session_result.sort_values("position").iloc[0]
    timed = s.laps[s.laps.lap_duration.notna()]  # some races list the slowing-down lap too, without a time
    laps_done = int(timed[timed.driver_number == winner.driver_number].lap_number.max())
    ok = laps_done == int(winner.number_of_laps)
    return Check("lap_count", ok,
                 f"winner #{winner.driver_number}: {laps_done} laps timed, {winner.number_of_laps} classified")


def sectors(s: Session) -> Check:
    lp = s.laps.dropna(subset=["duration_sector_1", "duration_sector_2", "duration_sector_3", "lap_duration"])
    err = (lp.duration_sector_1 + lp.duration_sector_2 + lp.duration_sector_3 - lp.lap_duration).abs()
    bad = int((err > SECTOR_TOL_S).sum())
    return Check("sectors_sum_to_lap", bad <= 0.01 * len(lp),
                 f"{len(lp)} complete laps, {bad} off by more than {SECTOR_TOL_S} s (max {err.max():.3f} s)")


def stints(s: Session) -> list[Check]:
    fixed, moved = reconcile_stints(s.stints, s.pit, s.laps)
    problems = []
    completed = s.laps.dropna(subset=["lap_duration"]).groupby("driver_number").lap_number.max()
    for drv, g in fixed.sort_values("stint_number").groupby("driver_number"):
        starts, ends = g.lap_start.to_numpy(), g.lap_end.to_numpy()
        if starts[0] != 1 or np.any(starts[1:] != ends[:-1] + 1) or ends[-1] < completed.get(drv, 0):
            problems.append(s.acronyms.get(drv, drv))
    listed = ", ".join(map(str, problems)) or "none"
    corrections = "; ".join(f"{s.acronyms.get(d, d)} stint ends {old} → {new}" for d, (old, new) in moved.items())
    return [
        Check("stints_contiguous", not problems,
              f"{fixed.driver_number.nunique()} drivers, after reconciling with the pit log; "
              f"gaps or overlaps: {listed}"),
        Check("stints_agree_with_pit_log", not moved,
              f"OpenF1 stint boundaries corrected from the pit log: {corrections or 'none'}", gating=False),
    ]


def pits(s: Session) -> Check:
    log = s.table("pit")
    stops = pd.Series(dtype=int) if s.pit.empty else s.pit.groupby("driver_number").size()
    changes = s.stints.groupby("driver_number").size() - 1
    diff = stops.reindex(changes.index, fill_value=0) - changes
    off = {s.acronyms.get(d, d): int(v) for d, v in diff.items() if v != 0}
    rebuilt = "" if s.pit is log else f"; log rebuilt from the out-laps, the feed's has {len(log)} entries"
    return Check("pit_stops_match_stints", not off,
                 f"{int(stops.sum())} pit entries, {int(changes.sum())} tyre changes; mismatched: {off or 'none'}"
                 + rebuilt)


def car_data_rate(s: Session) -> Check:
    start = pd.Timestamp(s.laps.date_start.min())
    end = start + pd.to_timedelta(float(s.session_result.duration.max()), unit="s")
    cd = s.car_data[(s.car_data.date >= start) & (s.car_data.date <= end)]
    dts, worst = [], ("", 0.0)
    for drv, g in cd.groupby("driver_number"):
        dt = g.date.sort_values().diff().dt.total_seconds().dropna()
        dts.append(dt.median())
        frac = float((dt > MAX_GAP_S).mean())
        if frac > worst[1]:
            worst = (s.acronyms.get(drv, drv), frac)
    med = float(np.median(dts))
    ok = SAMPLE_DT_RANGE[0] <= med <= SAMPLE_DT_RANGE[1] and worst[1] < 0.01
    return Check("car_data_rate", ok,
                 f"median sample interval {med:.3f} s ({1 / med:.1f} Hz); worst gaps >{MAX_GAP_S:.0f} s: "
                 f"{worst[0] or 'none'} {100 * worst[1]:.2f}% of samples", value=1 / med)


def lap_distances(s: Session, t: pd.DataFrame) -> pd.Series:
    out = {}
    for drv, g in t[t.green].groupby("driver"):
        lap = g.loc[g.lap_time.idxmin()]
        cd = s.car_data[s.car_data.driver_number == lap.driver_number]
        tr = lap_trace(cd, lap.date_start, lap.lap_time)
        if len(tr):
            out[drv] = float(tr.distance.iloc[-1])
    return pd.Series(out, name="distance_m")


def lap_distance(s: Session, t: pd.DataFrame, line: track.Track) -> Check:
    """Each driver's fastest lap by its speeds against the driven line, and that line against the official lap: the
    first two both come from the feed, so on their own they would agree in a feed of the wrong scale or circuit."""
    ref, official = line.length, s.circuit.length_m
    dist = lap_distances(s, t)
    rel = (dist - ref).abs() / ref
    share = ref / official if official else np.nan
    ok = (rel <= DISTANCE_TOL).mean() >= 0.9 and LINE_TO_LAP[0] <= share <= LINE_TO_LAP[1]
    held_to = f"{100 * share:.1f}% of the official {official:.0f} m" if official else "no official length to hold it to"
    return Check("lap_distance", ok,
                 f"speed integrated over each fastest lap: median {dist.median():.0f} m, "
                 f"range {dist.min():.0f}–{dist.max():.0f} m, vs {ref:.0f} m along the driven line; "
                 f"{int((rel <= DISTANCE_TOL).sum())}/{len(rel)} within {100 * DISTANCE_TOL:.0f}%; the line: {held_to}",
                 value=float(dist.median()))


def speed_scale(s: Session) -> Check:
    """The speed channel against speed from the position feed, on straights at over 150 km/h. The feed's positions
    are in true metres (they register onto the surveyed centreline at scale 1.000), so on a straight their spacing
    over time is an independent speed. Pairs with a timestamp glitch fall outside +-10% and are dropped; the
    median of the rest is the scale. Always the feed's own positions: ones reckoned from speed would agree with it."""
    loc = moving_fixes(s.table("location"))
    ratios = []
    for drv, cd in s.car_data.groupby("driver_number"):
        p = loc[loc.driver_number == drv].sort_values("date")
        cd = cd.sort_values("date")
        if len(p) < 100:
            continue
        t0 = min(p.date.iloc[0], cd.date.iloc[0])
        tp = (p.date - t0).dt.total_seconds().to_numpy()
        tc = (cd.date - t0).dt.total_seconds().to_numpy()
        x, y = p.x.to_numpy() / track.FEED_UNITS_PER_M, p.y.to_numpy() / track.FEED_UNITS_PER_M
        dist, dt = np.hypot(np.diff(x), np.diff(y)), np.diff(tp)
        heading = np.arctan2(np.diff(y), np.diff(x))
        straight = np.abs(np.angle(np.exp(1j * np.diff(heading)))) < 0.01
        straight = np.r_[False, straight] & np.r_[straight, False]
        v = np.interp(0.5 * (tp[1:] + tp[:-1]), tc, cd.speed.to_numpy(float))
        ok = straight & (dt > 0.15) & (dt < 0.45) & (v > 150)
        r = dist[ok] / dt[ok] * 3.6 / v[ok]
        ratios.append(r[(r > 0.9) & (r < 1.1)])
    r = np.concatenate(ratios)
    scale = float(np.median(r))
    return Check("speed_scale", abs(scale - 1) <= SPEED_SCALE_TOL,
                 f"speed from positions / speed channel on straights: median {scale:.4f} over {len(r)} sample pairs "
                 f"(tolerance {100 * SPEED_SCALE_TOL:.0f}%)", value=scale)


def layout(s: Session, line: track.Track) -> Check:
    """Share of the raced layout that the centreline database matches. The rest (sections rebuilt since the
    survey) gets its widths from the database median, and its geometry from the timing feed."""
    if s.circuit.centreline is None:
        return Check("centreline_matches_layout", False, "the centreline database doesn't have this circuit; one width "
                     "is used all round", gating=False)
    _, share = track.transfer_widths(line, track.from_centreline("db", s.circuit.centreline))
    return Check("centreline_matches_layout", share >= LAYOUT_SHARE,
                 f"centreline database matches {100 * share:.0f}% of the raced layout; geometry comes from the "
                 f"timing feed and unmatched widths from the database median", gating=False)


def results(s: Session) -> Check:
    rnd = jolpica.race_round(s.meta["year"], s.meta["date_start"][:10])
    off = jolpica.race_results(s.meta["year"], rnd).set_index("driver_number")
    ours = s.session_result.set_index("driver_number")
    classified = off[off.classified].index
    mism = [f"{off.code[d]} {ours.position.get(d)}≠{off.position[d]}"
            for d in classified if ours.position.get(d) != off.position[d]]
    return Check("results_match_official", not mism,
                 f"R{rnd}: {len(classified)} classified drivers compared with Jolpica; "
                 f"mismatches: {', '.join(mism) or 'none'}")


def warmups(t: pd.DataFrame) -> list[Check]:
    deg = warmup.degradation(t)
    used = deg[deg.green_laps >= 30]
    long_runs = warmup.best_long_run(t)
    return [
        Check("green_laps", t.green.mean() > 0.6,
              f"{int(t.green.sum())}/{len(t)} laps green ({100 * t.green.mean():.0f}%)"),
        Check("degradation_fits", bool(len(used)) and used.slope_s_per_lap.notna().all()
              and (used.stderr < 0.05).all(),
              "; ".join(f"{r.compound} {r.slope_s_per_lap:+.3f}±{r.stderr:.3f} s/lap (n={r.green_laps})"
                        for r in deg.itertuples())),
        Check("long_runs", len(long_runs) >= 10,
              f"{len(long_runs)} drivers with a {warmup.LONG_RUN}-lap green run", gating=False),
    ]


def run(s: Session) -> tuple[list[Check], pd.DataFrame]:
    """The checks on a race, and its lap table. One gating check fails where the rest can't be made: on any other
    session, and on a race without the green laps to draw the driven line from, such as a wet one."""
    t, name = warmup.laps(s), s.meta["session_name"]
    if name != "Race":
        return [Check("race", False, f"the checks are for races, and this is {name}")], t
    feed = [drivers(s), lap_count(s), sectors(s), *stints(s), pits(s), car_data_rate(s)]
    try:
        line, _ = track.driven_line(s.circuit.name, moving_fixes(s.location), t[t.green])
    except ValueError as err:
        return [*feed, speed_scale(s), results(s),
                Check("green_laps", False, f"{int(t.green.sum())}/{len(t)} laps green: {err}")], t
    return [*feed, lap_distance(s, t, line), speed_scale(s), layout(s, line), results(s), *warmups(t)], t
