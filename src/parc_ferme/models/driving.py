"""How the field drives, measured from its laps: battery power around the lap, the driver's foot and the car's losses.

The default lap spends 350 kW wherever the car is slow and asks for full power as soon as the tyres allow it. Real cars
do neither. `measure` reads what they do from training laps, before any line is searched, and the line search, the grip
fit and the lap all take the result, so they drive the same car.

Battery power isn't in the feed. It is what the acceleration at full pedal leaves over once the engine, the losses, drag
and the slope are accounted for, as the median of many laps in every 50 m. It is replayed without asking whether the
model recovers enough to pay for it.
"""

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from ..core import track as T
from ..core.car import Car, G, air_density
from ..core.track import Registration
from ..sim.drivetrain import DRAG, Drivetrain, engine_w, gear_at, tyre_drag
from ..sim.lapsim import VMAX, BrakingModel, RaceLoads, RearAxle, banked, road_press
from ..sim.pedal import Pedal
from ..telemetry import placed_samples
from . import grip, pedal
from .state import MAX_GAP_S

BIN_M, MIN_SAMPLES = 50.0, 40
FLAT_OUT, SLOWEST_MS = 99.0, 25.0
GEARS = "McLaren"  # one team's gears stand for the field's
SPIELBERG = 19     # circuit key: its battery use stays unread until S9's next test, written first, has run


@dataclass(frozen=True)
class Driving:
    """The car's losses, the driver's foot, and the share of the MGU-K's limit used at each lap fraction `at`."""

    train: Drivetrain
    pedal: Pedal
    at: np.ndarray
    share: np.ndarray

    def shares(self, reference, s=None) -> np.ndarray:
        """The battery's share at distances `s` along the reference track, by default at its own points."""
        f = reference.lap_distance(reference.s if s is None else s) / reference.length
        return np.interp(f, self.at, self.share, period=1)

    def loads(self, car: Car, share) -> RaceLoads:
        return RaceLoads(np.full(len(share), car.mass), rear_recovery=False, limit_deploy=False, cool_discs=False,
                         deploy_map=share, hold_store=False)

    def options(self, car: Car, share) -> dict:
        """What `simulate` needs to drive this way along a path with the battery's `share` at its points. Recovery is
        capped at 350 kW of electrical power, as FIA C5.2.7 has it."""
        return {"v_star": VMAX, "braking_model": BrakingModel(dc_cap=True), "loads": self.loads(car, share),
                "train": self.train, "pedal": self.pedal}

    def on(self, line, reference, car: Car) -> dict:
        """The same for a `line` over the reference track, which it is placed on by its nearest points."""
        s, _ = Registration.identity().project(reference, line.x, line.y, lap=True)
        return self.options(car, self.shares(reference, s))


def battery_kw(v, a, k, grade, rise, wings, car, train, bank=None):
    """MGU-K power [kW] that explains the acceleration `a` of a car at full pedal and speed `v` [m/s], on a path of
    curvature `k` and cross-slope `bank`, with the combustion engine at its limit and the wings open where `wings`.
    Negative means it charges."""
    rear, out = RearAxle(), np.empty(len(v))
    cda, cla = car.aero(np.asarray(wings))
    lean, rise = banked(k, bank, rise)
    turn = np.abs(k) - (0.0 if lean is None else lean / np.square(v))  # what the tyres have to do of the cornering
    for i, vv in enumerate(v):
        air = 0.5 * car.rho * vv * vv
        down = air * (cla[i] + road_press(car.mass, rise[i], car.rho))
        resist = air * cda[i] + car.mass * G * grade[i] + tyre_drag(vv, car.mass, turn[i], car.mass * G + down, train)
        g = gear_at(vv, train)
        force = (car.mass + train.front_kg) * a[i] + resist
        slip = force / (train.slip * (rear.weight * car.mass * G + rear.aero * down))
        push = force * (1 + slip) + (train.rear_kg + train.engine_kgm2 * train.rad_per_m[g] ** 2) * a[i]
        out[i] = (push * vv / train.gearbox - engine_w(vv, g, car.ice_w, train)) / train.motor / 1e3
    return out


def battery_map(samples, reference, wings, car, train):
    """Lap fractions and the share of the MGU-K's limit the field uses there at full pedal, with the wings open along
    the reference where `wings`. A sample counts only between two others at full pedal, because its acceleration spans
    them. The feed writes 104 where it has no pedal, and `lost` samples repeat an older speed. Places without enough
    samples are filled from their neighbours."""
    flat = samples.throttle.between(FLAT_OUT, 100)
    if "lost" in samples:
        flat &= ~samples.lost
    laps = flat.groupby([samples.driver_number, samples.lap_number])
    inside = laps.shift(1, fill_value=False) & laps.shift(-1, fill_value=False)
    w = samples[flat & inside & samples.a.notna() & samples.f.notna() & (samples.v > SLOWEST_MS)]
    f = reference.lap_distance(reference.s) / reference.length
    order = np.argsort(f)
    k = T.periodic_smooth(reference.kappa, T._window(reference.ds, 20.0))
    k, grade, rise, bank = (None if y is None else np.interp(w.f, f[order], y[order], period=1)
                            for y in (k, reference.grade(), reference.rise(), reference.bank))
    wide = np.interp(w.f, f[order], wings[order].astype(float), period=1) > 0.5
    kw = battery_kw(w.v.to_numpy(), w.a.to_numpy(), k, grade, rise, wide, car, train, bank)
    power = pd.DataFrame({"v": w.v, "kw": kw})
    n = round(reference.length / BIN_M)
    here = power.groupby((w.f.to_numpy() * n).astype(int) % n)
    found = here.median()[here.size() >= MIN_SAMPLES]
    share = np.interp(np.arange(n), found.index, 1e3 * found.kw / np.maximum(car.mguk_limit_w(found.v), 1.0), period=n)
    return (np.arange(n) + 0.5) / n, share.clip(0, 1)


def measure(session, laps, surveyed=(), car: Car | None = None) -> Driving:
    """How the field drives these `laps` of a session, placed on the road with its `surveyed` parts
    (`core.road.PARTS`), whose slopes and dips the battery's power is worked out on. `car` gives the drag and the
    weight it is worked out with, by default the field's in a race. A lap driven this way needs the same ones."""
    from ..sim.model import circuit_model

    if session.meta["circuit_key"] == SPIELBERG:
        raise ValueError("Spielberg's battery use stays unread until S9's next test there has run")
    model, wx = circuit_model(session, None, laps, surveyed=surveyed), session.weather
    reference, line = model.reference, model.line
    car = replace(car or Car(fuel_kg=grip.FUEL_AVG_KG, **DRAG),
                  rho=air_density(wx.pressure.median(), wx.air_temperature.median(), wx.humidity.median()))
    samples = placed_samples(session.car_data, session.location, laps, reference, max_location_gap_s=MAX_GAP_S)
    at, _ = Registration.identity().project(line, reference.x, reference.y, lap=True)
    wings = np.interp(at, line.s, model.zones.astype(float), period=line.length) > 0.5
    train = Drivetrain.team(GEARS, session.meta["date_start"])
    law = pedal.law(pedal.exits(session.car_data, session.laps.merge(laps[["driver_number", "lap_number"]])))
    return Driving(train, law, *battery_map(samples, reference, wings, car, train))
