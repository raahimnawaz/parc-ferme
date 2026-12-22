"""One car on one lap: the grip, drag, battery, fuel, tyres and air every lap model should read.

Values are single numbers for now. Only the Barcelona race replay reads the record; the stint and pit-exit
forecasts still set up their own cars.
"""

from dataclasses import dataclass

import numpy as np

from .car import Car


@dataclass(frozen=True)
class CarRecord:
    field_mu: float
    cla_corner: float
    rho: float
    fuel_kg: float                         # at the start of the lap
    burn_kg: float = 0.                    # burned over the lap; 0 holds the mass constant
    team_grip: float = 0.                  # log grip against the field car
    tyre_age: float = 0.
    tyre_grip: float = 0.                  # log grip against the reference tyre age
    limit_deploy: bool = False             # hold the battery to its deployment power limit
    straight_drag_m2: float | None = None  # drag area on powered straights; None leaves the car's nominal value

    def __post_init__(self):
        amounts = (self.fuel_kg, self.burn_kg, self.tyre_age)
        if not np.isfinite(amounts).all() or min(amounts) < 0:
            raise ValueError("fuel, burn and tyre age must be finite and nonnegative")

    @property
    def car(self) -> Car:
        return Car(fuel_kg=self.fuel_kg, rho=self.rho, mu=self.field_mu*np.exp(self.team_grip + self.tyre_grip),
                   cla_corner=self.cla_corner)
