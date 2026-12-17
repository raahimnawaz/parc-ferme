"""Step 10: Barcelona's corner shape from braking samples and corner minima, fitted jointly with each team's grip
(the proposal of steps 5 and 7). A diagnostic: nothing here feeds the backtest or the page.

    PYTHONPATH=src PARC_FERME_DATA=~/parc-ferme/data python out/investigation-2026-12/step10/barcelona_shape.py \
        OUT BACKTEST [BACKTEST ...]

Each BACKTEST folder gives the reference line (setup.npz, the line search's line for that draw), the training laps
(the backtest's own split), the gap to the car ahead at each corner (race_conditions.csv) and the revised path's
corner factors (corner_geometry.csv). The fit takes training laps in clean air only, no car ahead within 1 s at any
corner, as `line_fit` takes the bench's. Each corner's factor spreads along the line as the revised path spreads its
own, linearly between neighbouring corners, so the two compare corner for corner. Fuel is the backtest's declining
scenario; air density the backtest's.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from parc_ferme.bench import line_fit as lf
from parc_ferme.core.car import G, Car
from parc_ferme.models import grip
from parc_ferme.models.state import MAX_GAP_S
from parc_ferme.session import Session
from parc_ferme.sim.barcelona import RACE, fuel, load_setup
from parc_ferme.sim.barcelona_backtest import split_laps
from parc_ferme.telemetry import placed_samples

pd.set_option("display.width", 200)
U = (0.85, 0.90, 0.95)


@dataclass
class Circuit:
    track: object
    corner_m: np.ndarray  # each corner's distance from the timing line [m], ascending
    offset_m: dict  # S3's apex offsets: from a corner's marker to the field's slowest point, where it has one

    @property
    def corner_s(self):
        return np.mod(self.corner_m + self.track.start_s, self.track.length)

    @property
    def marker(self):
        return {k + 1: float(s) / self.track.length for k, s in enumerate(self.corner_s)}

    @property
    def apex(self):
        """Minimum windows on the field's apex, as S3 takes them."""
        return {n: (f + self.offset_m.get(n, 0.0) / self.track.length) % 1.0 for n, f in self.marker.items()}

    def corner_mask(self):
        d = self.track.lap_distance(self.track.s)
        eye = np.eye(len(self.corner_m))
        return np.array([np.interp(d, self.corner_m, e, period=self.track.length) for e in eye])


def observations(session, folder):
    cal, line, _ = load_setup(folder / "setup.npz")
    corners = pd.read_csv(folder / "corner_geometry.csv")
    c = Circuit(line, np.asarray(cal.path.corner_m, float), {})
    if not np.all(np.diff(c.corner_m) > 0) or len(c.corner_m) != len(corners):
        raise ValueError("corner positions must ascend from the timing line")
    laps = split_laps(session)
    split = pd.read_csv(folder / "split.csv")
    keys = ["driver_number", "lap_number"]
    laps = laps.drop(columns="split").merge(split[keys + ["split"]], on=keys, validate="one_to_one")
    gaps = pd.read_csv(folder / "race_conditions.csv")
    gap = gaps.set_index(keys)[[k for k in gaps if k.startswith("gap_t")]].min(axis=1)
    laps = laps[laps.split.eq("train")].copy()
    laps["min_gap_s"] = gap.reindex(pd.MultiIndex.from_frame(laps[keys])).to_numpy()
    clean = laps[laps.min_gap_s >= grip.DIRTY_AIR_GAP_S].copy()
    clean["fuel_kg"] = fuel(clean.lap_number.to_numpy())
    smp = placed_samples(session.car_data, session.location, clean, line, max_location_gap_s=MAX_GAP_S)
    smp = smp.sort_values(keys + ["t"]).reset_index(drop=True)
    c.offset_m.update(grip.apex_offsets(smp, c.marker, line.length))
    n = len(c.corner_m)
    b = smp[lf.braking_rows(smp) & np.isfinite(smp.s.to_numpy())]
    ahead = np.searchsorted(c.corner_m, line.lap_distance(b.s.to_numpy())) % n
    m = grip.grip_limited(grip.corner_minima(smp, c.apex))
    m = m[m.corner.isin(c.offset_m)]
    rows = pd.concat([
        pd.DataFrame({"driver_number": b.driver_number, "lap_number": b.lap_number, "s": b.s, "v": b.v,
                      "minimum": False, "corner": ahead}),
        pd.DataFrame({"driver_number": m.driver_number, "lap_number": m.lap_number, "s": np.nan, "v": m.v,
                      "minimum": True, "corner": m.corner.to_numpy() - 1})], ignore_index=True)
    rows = rows.merge(clean[keys + ["team", "fuel_kg"]], on=keys, validate="many_to_one")
    teams = sorted(clean.team.unique())
    loads = np.sort(clean.fuel_kg.unique())
    drivers = sorted(clean.driver_number.unique())
    group = rows.team.map(teams.index).to_numpy() * len(loads) + np.searchsorted(loads, rows.fuel_kg.to_numpy())
    obs = lf.Obs(c, rows.s.to_numpy(float), rows.v.to_numpy(float), rows.minimum.to_numpy(bool),
                 rows.corner.to_numpy(int), group, rows.driver_number.map(drivers.index).to_numpy(), loads,
                 len(teams), rho=cal.rho)
    info = dict(laps=len(laps), clean_laps=len(clean), drivers=len(drivers), teams=teams,
                braking_rows=int((~obs.minimum).sum()), minima_rows=int(obs.minimum.sum()),
                own_apex=sorted(c.offset_m), fuel_kg=float(clean.fuel_kg.mean()))
    return obs, corners, info, deceleration(smp, lf.braking_rows(smp))


def deceleration(smp, rows):
    """The drivers' deceleration [g] in braking runs, by speed: central differences of the feed's speed within each
    lap, on the rows the fit takes."""
    lap = smp.driver_number.to_numpy() * 1000 + smp.lap_number.to_numpy()
    v, t = smp.v.to_numpy(), smp.t.to_numpy()
    same = (lap[2:] == lap[:-2]) & (t[2:] - t[:-2] > 0)
    a = np.full(len(v), np.nan)
    a[1:-1] = np.where(same, -(v[2:] - v[:-2]) / np.where(same, t[2:] - t[:-2], 1.0), np.nan)
    bins = pd.cut(v[rows] * 3.6, [75, 100, 125, 150, 175, 200, 225, 250])
    return pd.Series(a[rows] / 9.81).groupby(bins, observed=True).agg(["size", "median"])


def car_decel(mu, cla, rho, fuel_kg, u, kph):
    """A car's braking deceleration [g] on a straight at speed, at utilisation u, as `line_fit.envelope` brakes."""
    car = Car(fuel_kg=fuel_kg, rho=rho)
    v = np.asarray(kph) / 3.6
    q = 0.5 * rho * v ** 2
    return (u * mu * (car.mass * G + q * cla) + q * car.cda_corner + car.crr * car.mass * G) / car.mass / G


def subset(obs, keep):
    return lf.Obs(obs.circuit, obs.s[keep], obs.v[keep], obs.minimum[keep], obs.corner[keep], obs.group[keep],
                  obs.driver[keep], obs.fuel_kg, obs.teams, obs.rho)


def run(session, folder):
    obs, corners, info, decel = observations(session, folder)
    revised = np.log(corners.effective_curvature_ratio.to_numpy())
    out, fits = [], []
    for variant, (braking, minima) in lf.VARIANTS.items():
        part = subset(obs, (~obs.minimum & braking) | (obs.minimum & minima))
        for u in U:
            t0 = time.perf_counter()
            f = lf.fit(part, u, free_scale=braking)
            q = lf.readouts(f.C, f.T, f.fitted)
            curvature = -f.line  # the fit's factor is on radius; the revised path's on curvature
            w = f.fitted / f.fitted.sum()
            shape = np.where(f.fitted, curvature - curvature @ w, np.nan)
            rev_shape = np.where(f.fitted, revised - revised @ w, np.nan)
            res = f.resid * 3.6
            fits.append(dict(draw=folder.name, variant=variant, u=u, rows=len(part.v), fitted=int(f.fitted.sum()),
                             scale=float(curvature @ w) if braking else np.nan,
                             rms_kph=float(np.sqrt(np.mean(res ** 2))),
                             braking_resid_kph=float(res[~part.minimum].mean()) if braking else np.nan,
                             minima_resid_kph=float(res[part.minimum].mean()) if minima else np.nan,
                             mu_field=float(np.exp((q["mu_field"] @ f.theta)[0])),
                             cla_field=float(np.exp((q["cla_field"] @ f.theta)[0])), nfev=f.nfev,
                             seconds=time.perf_counter() - t0))
            for k in range(f.C):
                out.append(dict(draw=folder.name, variant=variant, u=u, corner=k + 1,
                                rows=int(np.sum(part.corner == k)), shape=shape[k], revised_shape=rev_shape[k],
                                revised_ratio=float(np.exp(revised[k]))))
            for t, team in enumerate(info["teams"]):
                out.append(dict(draw=folder.name, variant=variant, u=u, team=team,
                                mu_rel=float((q["mu_rel"] @ f.theta)[t]), cla_rel=float((q["cla_rel"] @ f.theta)[t])))
    fits = pd.DataFrame(fits)
    mid = [87.5, 112.5, 137.5, 162.5, 187.5, 212.5, 237.5][-len(decel):]
    decel = decel.assign(kph=mid)
    for variant in lf.VARIANTS:
        r = fits[fits.variant.eq(variant) & np.isclose(fits.u, 0.90)].iloc[0]
        decel[f"{variant} car"] = car_decel(r.mu_field, r.cla_field, obs.rho, info["fuel_kg"], 0.90, decel.kph)
    print(f"{folder.name}: measured deceleration [g] in braking runs against each fitted field car at u = 0.90:\n"
          f"{decel.round(2).to_string()}\n", flush=True)
    return pd.DataFrame(out), fits, info


def one(folder):
    t, f, info = run(Session(RACE), Path(folder))
    print(Path(folder).name, info, flush=True)
    return t, f


def main(out, folders):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=4) as pool:
        tables, fits = zip(*pool.map(one, folders), strict=True)
    t, f = pd.concat(tables, ignore_index=True), pd.concat(fits, ignore_index=True)
    t.to_csv(out / "shape.csv", index=False)
    f.to_csv(out / "fits.csv", index=False)
    print("\nFits:\n", f.round(4).to_string(index=False))
    c = t[t.corner.notna()]
    for variant in lf.VARIANTS:
        v = c[c.variant.eq(variant) & np.isclose(c.u, 0.90)]
        table = v.groupby("corner").agg(rows=("rows", "median"), shape=("shape", "mean"),
                                        shape_min=("shape", "min"), shape_max=("shape", "max"),
                                        revised_shape=("revised_shape", "mean"),
                                        revised_ratio=("revised_ratio", "mean"))
        table["shape_ratio"] = np.exp(table["shape"])
        table["revised_shape_ratio"] = np.exp(table.revised_shape)
        table["gap"] = table.revised_shape - table["shape"]
        print(f"\n{variant}, u = 0.90: each corner's log-curvature factor against the fitted corners' mean, "
              f"mean (min to max) over the draws, beside the revised path's\n")
        print(table.round(3).to_string())
        moved = c[c.variant.eq(variant)].pivot_table(index=["draw", "corner"], columns="u", values="shape")
        print("largest shape change from u = 0.85 to 0.95:", float((moved[0.95] - moved[0.85]).abs().max().round(4)))
    g = t[t.team.notna() & np.isclose(t.u, 0.90)]
    print("\nTeam grip against the field, u = 0.90, mean over the draws [log]:\n")
    print(g.pivot_table(index="team", columns="variant", values=["mu_rel", "cla_rel"]).round(3).to_string())


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
