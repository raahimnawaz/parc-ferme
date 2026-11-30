"""Wing sections as closed outlines in chords: leading edge at (0, 0), trailing edge at (1, 0), suction side up."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.interpolate import splev, splprep


@dataclass(frozen=True)
class Section:
    """`upper` and `lower` run from the leading edge to the trailing edge and share their first point."""

    upper: np.ndarray
    lower: np.ndarray

    @property
    def te_gap(self) -> float:
        return float(self.upper[-1, 1] - self.lower[-1, 1])

    def thickness(self, n: int = 2001) -> tuple[float, float]:
        """Largest thickness and where along the chord it sits."""
        x = np.linspace(0.0, 1.0, n)
        t = np.interp(x, *self.upper.T) - np.interp(x, *self.lower.T)
        return float(t.max()), float(x[t.argmax()])

    def mean_line(self, x: np.ndarray) -> np.ndarray:
        return np.column_stack([x, (np.interp(x, *self.upper.T) + np.interp(x, *self.lower.T)) / 2])

    def open_te(self, gap: float) -> "Section":
        """Open a sharp trailing edge to `gap` chords with a linear wedge, the inverse of XFOIL's default TGAP."""
        wedge = np.array([0.0, (gap - self.te_gap) / 2])
        return Section(self.upper + self.upper[:, :1] * wedge, self.lower - self.lower[:, :1] * wedge)

    def resample(self, n: int, rounding: float = 0.0) -> "Section":
        """n points per side, dense at both edges, on a quintic spline through the outline in arc length. `rounding`
        is the half-width of the table's rounding: the spline may miss the points by that much and no more than it
        needs, so that jumps in the table's spacing don't become kinks in the surface."""
        side = (1 - np.cos(np.linspace(0.0, np.pi, n))) / 2
        outline = np.vstack([self.upper[::-1], self.lower[1:]])
        # Rounding to +-r is uniform, variance r^2/3 in each coordinate (the smoothing condition of Reinsch 1967).
        tck, u = splprep(outline.T, k=5, s=len(outline) * 2 * rounding**2 / 3)
        nose = u[len(self.upper) - 1]
        upper = np.column_stack(splev(nose * (1 - side), tck))
        lower = np.column_stack(splev(nose + (1 - nose) * side, tck))
        lower[0] = upper[0]
        return Section(upper, lower)


def naca4(code: str, n: int = 100, blunt: bool = True) -> Section:
    """NACA four-digit section, with its standard blunt trailing edge or a closed one."""
    m, p, t = int(code[0]) / 100, int(code[1]) / 10, int(code[2:]) / 100
    x = (1 - np.cos(np.linspace(0.0, np.pi, n))) / 2
    yt = 5 * t * (0.2969 * np.sqrt(x) - 0.1260 * x - 0.3516 * x**2 + 0.2843 * x**3
                  - (0.1015 if blunt else 0.1036) * x**4)
    fore = x < p
    yc, slope = np.zeros(n), np.zeros(n)
    if m:
        yc = np.where(fore, m / p**2 * (2 * p * x - x**2), m / (1 - p)**2 * (1 - 2 * p + 2 * p * x - x**2))
        slope = np.where(fore, 2 * m / p**2 * (p - x), 2 * m / (1 - p)**2 * (p - x))
    across = np.column_stack([-slope, np.ones(n)]) / np.hypot(slope, 1.0)[:, None] * yt[:, None]
    mean = np.column_stack([x, yc])
    return Section(mean + across, mean - across)


def from_table(path: str | Path) -> Section:
    """An inverted section at incidence, as wind-tunnel reports list one: columns x and y of the suction side (y < 0)
    then of the pressure side, leading edge first. Turned upright, to zero incidence and to unit chord."""
    rows = [line for line in Path(path).read_text().splitlines() if line.strip() and not line.startswith("#")]
    t = np.array([[float(v) for v in r.split(",")] for r in rows[1:]])
    suction, pressure = t[:, :2] - t[0, :2], t[:, 2:] - t[0, 2:]
    along = (suction[-1] + pressure[-1]) / 2
    e = along / np.hypot(*along)
    to_chord = np.array([[e[0], e[1]], [e[1], -e[0]]]) / np.hypot(*along)
    return Section(suction @ to_chord.T, pressure @ to_chord.T)
