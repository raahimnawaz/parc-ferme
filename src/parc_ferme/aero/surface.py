"""Triangulated surfaces: read and write STL, weld and orient it, and check that it closes."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.sparse import coo_array
from scipy.sparse.csgraph import breadth_first_order, connected_components
from scipy.spatial import cKDTree

STL = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("attribute", "<u2")])


@dataclass(frozen=True)
class Surface:
    """Vertices [m] and faces, counter-clockwise seen from outside."""

    vertices: np.ndarray
    faces: np.ndarray

    @classmethod
    def weld(cls, triangles: np.ndarray, tol: float = 1e-6) -> "Surface":
        """Merge corners closer than `tol` of the surface's size and drop the triangles that collapse."""
        points, index = np.unique(np.asarray(triangles, float).reshape(-1, 3), axis=0, return_inverse=True)
        size = np.linalg.norm(np.ptp(points, axis=0))
        pairs = cKDTree(points).query_pairs(tol * size, output_type="ndarray")
        link = coo_array((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(points),) * 2)
        n, group = connected_components(link, directed=False)
        merged = np.column_stack([np.bincount(group, points[:, k], n) for k in range(3)])
        merged /= np.bincount(group, minlength=n)[:, None]
        faces = group[index.ravel()].reshape(-1, 3)
        faces = faces[(faces != np.roll(faces, 1, axis=1)).all(axis=1)]
        _, first = np.unique(np.sort(faces, axis=1), axis=0, return_index=True)
        return cls(merged, faces[np.sort(first)])

    @property
    def triangles(self) -> np.ndarray:
        return self.vertices[self.faces]

    @property
    def bounds(self) -> np.ndarray:
        used = self.vertices[np.unique(self.faces)]
        return np.array([used.min(axis=0), used.max(axis=0)])

    @property
    def volume(self) -> float:
        a, b, c = self.triangles.transpose(1, 0, 2)
        return float(np.einsum("ij,ij->", a, np.cross(b, c)) / 6)

    @property
    def area(self) -> float:
        a, b, c = self.triangles.transpose(1, 0, 2)
        return float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum() / 2)

    def moved(self, scale: float = 1.0, shift=(0.0, 0.0, 0.0)) -> "Surface":
        return Surface(self.vertices * scale + np.asarray(shift, float), self.faces)

    def _edges(self):
        """Each face's three directed edges, the undirected edge they belong to, and how often that edge is used."""
        directed = self.faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
        _, undirected, uses = np.unique(np.sort(directed, axis=1), axis=0, return_inverse=True, return_counts=True)
        return directed, undirected.ravel(), uses

    def _neighbours(self):
        """Pairs of faces across every edge used exactly twice, and whether the two disagree on orientation."""
        directed, undirected, uses = self._edges()
        order = np.argsort(undirected, kind="stable")
        order = order[uses[undirected[order]] == 2].reshape(-1, 2)
        clash = directed[order[:, 0], 0] == directed[order[:, 1], 0]
        return order // 3, clash

    def components(self) -> np.ndarray:
        """Which connected piece each face belongs to."""
        pairs, _ = self._neighbours()
        link = coo_array((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(self.faces),) * 2)
        return connected_components(link, directed=False)[1]

    def oriented(self) -> "Surface":
        """Wind every piece consistently, and outwards where it closes."""
        pairs, clash = self._neighbours()
        n = len(self.faces)
        both = np.vstack([pairs, pairs[:, ::-1]])
        link = coo_array((1 + np.r_[clash, clash].astype(float), (both[:, 0], both[:, 1])), shape=(n, n)).tocsr()
        piece = connected_components(link, directed=False)[1]
        flip = np.zeros(n, bool)
        for start in np.unique(piece, return_index=True)[1]:
            visit, parent = breadth_first_order(link, start, directed=False)
            for i in visit[1:]:
                flip[i] = flip[parent[i]] ^ (link[i, parent[i]] == 2)
        faces = np.where(flip[:, None], self.faces[:, ::-1], self.faces)
        for k in np.unique(piece):
            if Surface(self.vertices, faces[piece == k]).volume < 0:
                faces[piece == k] = faces[piece == k][:, ::-1]
        return Surface(self.vertices, faces)

    def check(self) -> dict:
        """What a mesher cares about: holes, edges shared by more than two faces, and inconsistent winding."""
        directed, undirected, uses = self._edges()
        _, clash = self._neighbours()
        hole = np.unique(directed[uses[undirected] == 1], axis=0)
        gaps = np.linalg.norm(np.diff(self.vertices[hole], axis=1)[:, 0], axis=1)
        return {"faces": len(self.faces), "pieces": int(self.components().max() + 1),
                "open_edges": len(hole), "open_length_m": float(gaps.sum()),
                "shared_edges": int((uses > 2).sum()), "flipped_edges": int(clash.sum()),
                "closed": not len(hole) and not (uses > 2).any() and not clash.any(),
                "volume_m3": self.volume, "area_m2": self.area, "bounds_m": self.bounds.tolist()}

    def write(self, path: str | Path) -> None:
        tri = self.triangles
        normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        out = np.zeros(len(tri), STL)
        out["normal"] = normal / np.maximum(np.linalg.norm(normal, axis=1), 1e-300)[:, None]
        out["corners"] = tri
        with open(path, "wb") as f:
            f.write(b"parc-ferme".ljust(80) + np.uint32(len(tri)).tobytes() + out.tobytes())


def read_stl(path: str | Path) -> Surface:
    """A binary or ASCII STL, welded and oriented, in the file's own units."""
    raw = Path(path).read_bytes()
    n = int(np.frombuffer(raw[80:84], "<u4")[0]) if len(raw) >= 84 else -1
    if len(raw) == 84 + n * STL.itemsize:
        tri = np.frombuffer(raw, STL, offset=84)["corners"]
    else:
        corners = [line.split()[1:4] for line in raw.decode("ascii", "replace").splitlines()
                   if line.lstrip().startswith("vertex")]
        if not corners or len(corners) % 3:
            raise ValueError(f"{path} is not an STL file")
        tri = np.array(corners, float).reshape(-1, 3, 3)
    if not np.isfinite(tri).all():
        raise ValueError(f"{path} has coordinates that aren't numbers")
    return Surface.weld(tri).oriented()


def join(*parts: Surface) -> Surface:
    """One surface from several, without merging the points they share."""
    offset = np.cumsum([0, *(len(p.vertices) for p in parts[:-1])])
    return Surface(np.vstack([p.vertices for p in parts]),
                   np.vstack([p.faces + k for p, k in zip(parts, offset, strict=True)]))


def box(low, high) -> Surface:
    """An axis-aligned block between two corners."""
    low, high = np.asarray(low, float), np.asarray(high, float)
    corners = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    faces = np.array([tri for a, b, c, d in quads for tri in ((a, b, c), (a, c, d))])
    return Surface(low + corners * (high - low), faces)


def loft(outline: np.ndarray, y: np.ndarray) -> Surface:
    """Sweep a closed (x, z) outline along y and cap both ends. The outline starts and ends at the two sides of the
    trailing edge, so that its points pair up across the section."""
    n, m = len(outline), len(y)
    vertices = np.column_stack([np.tile(outline[:, 0], m), np.repeat(y, n), np.tile(outline[:, 1], m)])
    i, j = np.meshgrid(np.arange(n), np.arange(m - 1))
    a, b = (j * n + i).ravel(), (j * n + (i + 1) % n).ravel()
    skin = np.vstack([np.column_stack([a, a + n, b]), np.column_stack([b, a + n, b + n])])
    k = np.arange(n // 2)
    k = k[k + 1 <= n - 2 - k]
    cap = np.vstack([np.column_stack([k, k + 1, n - 1 - k]), np.column_stack([k + 1, n - 2 - k, n - 1 - k])])
    cap = cap[(cap != np.roll(cap, 1, axis=1)).all(axis=1)]
    return Surface(vertices, np.vstack([skin, cap, cap[:, ::-1] + (m - 1) * n])).oriented()
