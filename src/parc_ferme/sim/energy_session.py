"""A Barcelona lap under one session's own rules: the FIA's limits for that session, published losses, and the field's
measured speed where grip rather than power sets it."""

from dataclasses import dataclass

import numpy as np

from .optimal_energy import ALT1_GATES_M, BARCELONA_LENGTH_M

# FIA Barcelona-Catalunya 2026, metres on the official 4,657 m centreline.
WING_LINES_M = (1378., 2263., 3011., 4463.)   # Doc 8: the flaps may open here (normal grip), after T3, T5, T9 and T14
CUT_THRESHOLDS_KPH = ((1000., 1200., 260.), (2800., 2950., 260.), (3980., 4400., 270.))   # Doc 31; 210 elsewhere
# Straight on the FIA map, but the racing line weaves here (down to 200 m radius before the finish).
STRAIGHTS_M = ((1452., 1592.), (3022., 3354.), (4473., 685.))
# How far past the FIA's control line our path starts: OpenF1 stamps lap starts about 0.4 s late. Measured on the drawn
# line, and on where the car feed shows the sector loops' own speeds.
PATH_START_M = 40.
# From the line until the flaps are half open. The driver has to ask for them inside the zone (B7.1.1, C3.10.10w), taken
# as 0.25 s, and they may take 0.4 s to move (C3.10.10o). In the race, drag settles 0.7-1.2 s past the lines.
WINGS_OPEN_S = .45


@dataclass(frozen=True)
class Losses:
    """Published losses the backtest car leaves out, from pre-2026 cars except the motor's."""

    rolling: float = .03     # share of the total tyre load, downforce included (TUM laptime-simulation)
    gearbox: float = .96     # TUM laptime-simulation
    motor: float = .97       # FIA C5.2.21, in both directions
    inertia: float = 1.08    # rotating parts as a factor on mass (TUM: 1.07-1.16 by gear)
    slip: float = 39.        # drive force per unit slip and load (Limebeer, Perantoni & Rao tyre data)
    corner: float = 29.7     # side force per radian and load (same source)

    def force(self, vertical, down, lateral, drive, geometry):
        """Rolling, cornering and driven-wheel slip resistance, in the force unit of the arguments."""
        load = vertical + down
        rear = ((1-geometry.front_weight)*vertical + (1-geometry.front_aero)*down
                + drive*geometry.cg_height/geometry.wheelbase)
        return self.rolling*load + lateral**2/(self.corner*load) + drive**2/(self.slip*rear)


def inside(x, spans):
    """Whether each place is inside any span; a span that ends before it starts runs over the lap's start."""
    x, out = np.asarray(x, float), np.zeros(len(x), bool)
    for start, end in spans:
        out |= (x >= start) & (x < end) if start < end else (x >= start) | (x < end)
    return out


@dataclass(frozen=True)
class LapSession:
    """One session's limits, and a speed profile: the training laps' median speed by path distance and whether the
    median driver is at full throttle there.

    Off full throttle a lap may not beat the profile, so corners, braking and traction come from the drivers and not
    the tyre model. At full throttle only power, drag and the rules decide."""

    qualifying: bool
    length_m: float            # path length the distances are on
    distance_m: np.ndarray
    speed_kph: np.ndarray
    full_throttle: np.ndarray
    losses: Losses = Losses()
    wing_gap_m2: float = .30   # corner minus straight-mode drag area: the nominal car's gap, not measured
    grip: float = 1.7          # on the car's tyre model, so the measured speed binds first; fits barely move for 1-2.5

    @property
    def gates_m(self):
        """250 kW sectors: Sprint and race only (Doc 31)."""
        return () if self.qualifying else ALT1_GATES_M

    @property
    def harvest_mj(self):
        """Most energy recharged in a lap (C5.2.10, Doc 31)."""
        return 7. if self.qualifying else 8.5

    def on_path(self, fia_m):
        """Path distance of places the FIA gives in metres from its control line."""
        return np.mod(np.asarray(fia_m, float)*self.length_m/BARCELONA_LENGTH_M - PATH_START_M, self.length_m)

    def wings(self):
        """Path spans with the flaps open: from WINGS_OPEN_S past each FIA line to the field's first lift after it."""
        lifts, lines = self.distance_m[~self.full_throttle], self.on_path(WING_LINES_M)
        half_open = lines + WINGS_OPEN_S*self.measured(lines)[0]
        return np.array([(start, next(iter(lifts[lifts > start]), lifts[0])) for start in half_open])

    def switches(self):
        """Every place the car or the line changes, for the mesh to land on."""
        return np.r_[self.wings(), self.on_path(STRAIGHTS_M)].ravel()

    def wings_open(self, x):
        return inside(x, self.wings())

    def straight(self, x):
        return inside(x, self.on_path(STRAIGHTS_M))

    def measured(self, x):
        """The profile's speed (m/s) and full-throttle flag at path distances x."""
        full = np.interp(x, self.distance_m, self.full_throttle, period=self.length_m) > .5
        return np.interp(x, self.distance_m, self.speed_kph, period=self.length_m)/3.6, full

    def cut_limited(self, x):
        """Where C5.12.7 lets power fall only at the C5.12.6 rate: at full throttle, above the speed threshold."""
        speed, full = self.measured(x)
        threshold = np.full(len(x), 210.)
        for start, end, kph in CUT_THRESHOLDS_KPH:
            threshold[inside(x, [self.on_path((start, end))])] = kph
        return full & (3.6*speed > threshold)
