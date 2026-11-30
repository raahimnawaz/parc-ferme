"""A rectangular wing with endplates, set upside down at a ride height, as closed surfaces ready to mesh."""

from dataclasses import dataclass

import numpy as np

from .section import Section
from .surface import Surface, box, join, loft


@dataclass(frozen=True)
class Endplate:
    """A flat rectangular plate. `x` is its front edge behind the wing's leading edge and `drop` how far its lower
    edge hangs below the lowest point of the wing [m]."""

    length: float
    height: float
    thickness: float
    x: float
    drop: float


@dataclass(frozen=True)
class Wing:
    """Incidence is the chord line's, positive with the trailing edge up. The ride height is the lowest point of the
    section above the ground, measured at `height_incidence_deg` before the wing is turned about its quarter chord to
    `incidence_deg` (some tunnel tests define it that way); by default the two are the same."""

    section: Section
    chord: float
    span: float
    incidence_deg: float
    ride_height: float
    endplate: Endplate | None = None
    height_incidence_deg: float | None = None
    spanwise: int = 40

    @property
    def area(self) -> float:
        return self.chord * self.span

    def _turned(self, incidence_deg: float) -> np.ndarray:
        """The section's outline [m] upside down, turned about its quarter chord at the origin."""
        s = self.section
        p = np.vstack([s.upper[::-1], s.lower[1:]]) * [1.0, -1.0] - [0.25, 0.0]
        a = np.radians(incidence_deg)
        return self.chord * p @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])

    def outline(self) -> np.ndarray:
        """(x, z) of the section in place: suction side first, from the trailing edge around the nose and back."""
        ref = self.incidence_deg if self.height_incidence_deg is None else self.height_incidence_deg
        pivot = self.ride_height - self._turned(ref)[:, 1].min()
        return self._turned(self.incidence_deg) + [0.25 * self.chord, pivot]

    def parts(self) -> dict[str, Surface]:
        half = self.span / 2
        outline = self.outline()
        reach = half + (self.endplate.thickness / 2 if self.endplate else 0.0)
        y = np.linspace(-reach, reach, self.spanwise + 1)
        out = {"wing": loft(outline, y)}
        if self.endplate:
            e, bottom = self.endplate, outline[:, 1].min() - self.endplate.drop
            if bottom <= 0:
                raise ValueError(f"the endplates would reach {-1e3 * bottom:.1f} mm into the ground")
            plate = box((e.x, half, bottom), (e.x + e.length, half + e.thickness, bottom + e.height))
            mirror = Surface(plate.vertices * [1, -1, 1], plate.faces[:, ::-1])
            out["endplates"] = join(plate, mirror)
        return out
