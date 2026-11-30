"""Inviscid reference for a wing with endplates above the ground: vortex rings on its mean surface at Lan's (1974)
quasi-vortex-lattice stations, with the ground as a mirror (Katz & Plotkin 2001, chapters 12 and 14).

It has no thickness, no boundary layer and no stall, so it isn't the answer. It says what finite span does to the
middle of the wing, which a 2D section can't, and gives the CFD something independent to be compared with.
"""

from dataclasses import dataclass, replace

import numpy as np
from numba import njit, prange

from .wing import Wing

WAKE_CHORDS = 60.0
MIRROR = np.array([1.0, 1.0, -1.0])


@njit(parallel=True, cache=True)
def ring_velocity(points, rings):
    """Velocity at each point from each ring of unit circulation (Biot-Savart over its four straight sides)."""
    n, m = len(points), len(rings)
    out = np.zeros((n, m, 3))
    for i in prange(n):
        for j in range(m):
            for k in range(4):
                a, b = rings[j, k], rings[j, (k + 1) % 4]
                r1, r2, r0 = points[i] - a, points[i] - b, b - a
                c = np.cross(r1, r2)
                c2 = np.sum(c * c)
                if c2 > 1e-16 * np.sum(r0 * r0) ** 2:
                    s = np.sum(r0 * r1) / np.sqrt(np.sum(r1 * r1)) - np.sum(r0 * r2) / np.sqrt(np.sum(r2 * r2))
                    out[i, j] += s / (4 * np.pi * c2) * c
    return out


@dataclass(frozen=True)
class Loads:
    """Force coefficients on the wing's planform area, downforce positive, and the section coefficient along y."""

    cl: float
    cdi: float
    y: np.ndarray
    section_cl: np.ndarray

    @property
    def mid_cl(self) -> float:
        return float(np.interp(0.0, self.y, self.section_cl))


def stations(chordwise: int, spanwise: int) -> tuple[np.ndarray, np.ndarray]:
    """Fractions of the chord and of the span at which a sheet is sampled. Along the chord, odd ones carry vortices and
    even ones control points, the last of them at the trailing edge; across it, odd ones are control points."""
    k, j = np.arange(2 * chordwise + 1), np.arange(1, 2 * spanwise + 2)
    return (1 - np.cos(k * np.pi / (2 * chordwise))) / 2, (1 - np.cos(j * np.pi / (2 * spanwise + 2))) / 2


def sheets(wing: Wing, chordwise: int = 10, spanwise: int = 30, plate_rows: int = 8) -> list[np.ndarray]:
    """The wing's mean surface and its endplates at their stations (chordwise, spanwise, xyz)."""
    x, y = stations(chordwise, spanwise)
    mean = wing.place(wing.section.mean_line(x))
    surface = np.empty((len(x), len(y), 3))
    surface[..., 0], surface[..., 1], surface[..., 2] = mean[:, :1], wing.span * (y - 0.5), mean[:, 1:]
    out = [surface]
    if wing.endplate:
        e, (x, z) = wing.endplate, stations(chordwise, plate_rows)
        for side in (-0.5, 0.5):
            plate = np.empty((len(x), len(z), 3))
            plate[..., 0] = (e.x + e.length * x)[:, None]
            plate[..., 1] = side * wing.span
            plate[..., 2] = wing.outline()[:, 1].min() - e.drop + e.height * z
            out.append(plate)
    return out


def solve(surfaces: list[np.ndarray], area: float, ground: bool = True) -> Loads:
    """Circulations that make the flow follow every sheet, and the Kutta-Joukowski force on every vortex segment.
    Section coefficients are those of the first sheet."""
    frames, rings, wake, control, normal, shape = [], [], [], [], [], []
    for p in surfaces:
        q = np.concatenate([p[1::2], p[-1:]])[:, ::2]
        frames.append(q)
        rings.append(np.stack([q[:-1, :-1], q[:-1, 1:], q[1:, 1:], q[1:, :-1]], axis=2).reshape(-1, 4, 3))
        far = q[-1] + [WAKE_CHORDS * np.ptp(surfaces[0][..., 0]), 0.0, 0.0]
        wake.append(np.stack([q[-1, :-1], q[-1, 1:], far[1:], far[:-1]], axis=1))
        control.append(p[2::2, 1::2].reshape(-1, 3))
        along = np.concatenate([p[3::2], p[-1:]])[:, 1::2] - p[1::2, 1::2]
        out = np.cross(along, p[2::2, 2::2] - p[2::2, :-2:2]).reshape(-1, 3)
        normal.append(out / np.linalg.norm(out, axis=1, keepdims=True))
        shape.append(along.shape[:2])
    first = np.cumsum([0, *(nc * ns for nc, ns in shape)])
    shed = np.concatenate([f + (nc - 1) * ns + np.arange(ns) for f, (nc, ns) in zip(first, shape, strict=False)])
    rings, wake, control, normal = (np.vstack(v) for v in (rings, wake, control, normal))

    def influence(points):
        points = np.ascontiguousarray(points)
        v = ring_velocity(points, rings)
        v[:, shed] += ring_velocity(points, wake)
        return v

    def velocity(points):
        return influence(points) + influence(points * MIRROR) * MIRROR if ground else influence(points)

    stream = np.array([1.0, 0.0, 0.0])
    gamma = np.linalg.solve(np.einsum("ijk,ik->ij", velocity(control), normal), -normal @ stream)

    force, section = np.zeros(3), 0.0
    for n, (p, q, f, (nc, ns)) in enumerate(zip(surfaces, frames, first, shape, strict=False)):
        g = gamma[f:f + nc * ns].reshape(nc, ns)
        bound = (q[:-1, :-1], q[:-1, 1:], np.diff(g, axis=0, prepend=0.0), p[1::2, 1::2])
        trailing = (q[:-1], q[1:], np.diff(np.pad(g, ((0, 0), (1, 1))), axis=1), (q[:-1] + q[1:]) / 2)
        for a, b, strength, at in (bound, trailing):
            local = stream + np.einsum("ijk,j->ik", velocity(at.reshape(-1, 3)), gamma)
            part = 2 * np.cross(local, (b - a).reshape(-1, 3)) * strength.reshape(-1, 1)
            force += part.sum(axis=0)
            if n == 0 and strength is bound[2]:
                width = np.linalg.norm((b - a)[0], axis=1)
                chord = np.linalg.norm(p[-1, 0] - p[0, 0])
                section = -part.reshape(nc, ns, 3)[..., 2].sum(axis=0) / (width * chord)
    return Loads(float(-force[2] / area), float(force[0] / area), surfaces[0][0, 1::2, 1], section)


def loads(wing: Wing, ground: bool = True, **resolution) -> Loads:
    return solve(sheets(wing, **resolution), wing.area, ground)


def span_effect(wing: Wing, ground: bool = True) -> float:
    """Section lift in the middle of this wing over the same section's at (practically) infinite span."""
    endless = replace(wing, span=300 * wing.chord, endplate=None)
    return loads(wing, ground).mid_cl / loads(endless, ground).mid_cl
