"""S1 track model: centreline geometry, the feed-to-track registration, and positions along the lap.

Geometry and the minimum-curvature line are ported from engine-map-pinn, extended with per-point track width,
signed curvature and elevation.
"""

from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd
from numba import njit
from scipy import sparse
from scipy.signal import savgol_filter
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

FEED_UNITS_PER_M = 10.0
N_BINS, POSITIONS_PER_BIN = 2400, 25  # along a `driven_line`
END_M, PATH_SHARE = 60.0, 0.05        # how far off a lap may be and still be whole (`whole_laps`)


def periodic_smooth(a: np.ndarray, w: int) -> np.ndarray:
    k = np.ones(w) / w
    return np.convolve(np.r_[a[-w:], a, a[:w]], k, "same")[w:-w]


def periodic_savgol(a: np.ndarray, w: int, order: int = 3) -> np.ndarray:
    """Savitzky-Golay smoothing on a closed loop. Unlike a moving average it does not shrink tight corners."""
    return savgol_filter(a, w, order, mode="wrap")


def curvature(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Signed curvature of a closed polyline, from periodic central differences (any regular parameterisation)."""
    dx = 0.5 * (np.roll(x, -1) - np.roll(x, 1))
    dy = 0.5 * (np.roll(y, -1) - np.roll(y, 1))
    ddx = np.roll(x, -1) - 2 * x + np.roll(x, 1)
    ddy = np.roll(y, -1) - 2 * y + np.roll(y, 1)
    return (dx * ddy - dy * ddx) / np.power(dx * dx + dy * dy, 1.5)


def _window(ds: float, smooth_m: float) -> int:
    return max(5, int(round(smooth_m / ds)) | 1)


@dataclass(frozen=True)
class Track:
    name: str
    s: np.ndarray
    x: np.ndarray
    y: np.ndarray
    kappa: np.ndarray
    width_left: np.ndarray
    width_right: np.ndarray
    ds: float
    z: np.ndarray = field(default=None)
    start_s: float = 0.0
    bank: np.ndarray = field(default=None)  # cross-slope, rising to the right (it helps a left turn); None is flat
    dips: bool = False  # laps on this track feel its crests and dips

    @property
    def length(self) -> float:
        return float(self.s[-1] + self.ds)

    def normals(self) -> tuple[np.ndarray, np.ndarray]:
        dx, dy = np.gradient(self.x), np.gradient(self.y)
        t = np.hypot(dx, dy)
        return -dy / t, dx / t

    def grade(self) -> np.ndarray:
        """Slope dz/ds along the lap; zero where elevation is unknown."""
        if self.z is None:
            return np.zeros_like(self.s)
        return np.gradient(np.r_[self.z, self.z[0]], self.ds)[:-1]

    def rise(self, smooth_m: float = 60.0) -> np.ndarray:
        """Vertical curvature d2z/ds2 [1/m] along the lap: positive in a dip, negative over a crest, zero where
        elevation is unknown."""
        if self.z is None:
            return np.zeros_like(self.s)
        z = periodic_smooth(self.z, _window(self.ds, smooth_m)) if smooth_m > 0 else self.z
        return (np.roll(z, -1) - 2 * z + np.roll(z, 1)) / self.ds ** 2

    def lap_distance(self, s: np.ndarray) -> np.ndarray:
        """Distance from the start/finish line for positions given as centreline s."""
        return np.mod(np.asarray(s) - self.start_s, self.length)


def closed_length(x, y) -> float:
    return float(np.hypot(np.diff(np.r_[x, x[0]]), np.diff(np.r_[y, y[0]])).sum())


def resample_closed(x, y, n: int, *extra) -> tuple:
    """n points evenly spaced by arc length around a closed polyline, the step, and any `extra` per-point arrays
    interpolated to the same points."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    s_raw = np.r_[0.0, np.cumsum(np.hypot(np.diff(np.r_[x, x[0]]), np.diff(np.r_[y, y[0]])))]
    step = s_raw[-1] / n
    su = np.arange(n) * step
    out = [np.interp(su, s_raw, np.r_[a, a[0]]) for a in (x, y, *(np.asarray(e, float) for e in extra))]
    return step, *out


@njit(cache=True)
def _periodic_spline(u: np.ndarray, v: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Values at sorted t in [u[0], u[-1]) of the periodic cubic spline through knots u and rows v (v[-1] = v[0]).
    The knots' second derivatives solve a cyclic tridiagonal system, here by Sherman-Morrison on the Thomas
    algorithm; it is diagonally dominant, so no pivoting is needed."""
    m, k = len(u) - 1, v.shape[1]
    h = np.empty(m)
    for i in range(m):
        h[i] = u[i + 1] - u[i]
    sub, diag, sup = np.empty(m), np.empty(m), np.empty(m)
    rhs = np.zeros((m, k + 1))  # the last column solves for Sherman-Morrison's correction
    for i in range(m):
        p = m - 1 if i == 0 else i - 1
        sub[i], sup[i], diag[i] = h[p], h[i], 2.0 * (h[p] + h[i])
        for j in range(k):
            rhs[i, j] = 6.0 * ((v[i + 1, j] - v[i, j]) / h[i] - (v[i, j] - v[p, j]) / h[p])
    corner_lo, corner_hi = sup[m - 1], sub[0]
    gamma = -diag[0]
    diag[0] -= gamma
    diag[m - 1] -= corner_lo * corner_hi / gamma
    rhs[0, k], rhs[m - 1, k] = gamma, corner_lo
    cp = np.empty(m)
    cp[0] = sup[0] / diag[0]
    for j in range(k + 1):
        rhs[0, j] /= diag[0]
    for i in range(1, m):
        den = diag[i] - sub[i] * cp[i - 1]
        cp[i] = sup[i] / den
        for j in range(k + 1):
            rhs[i, j] = (rhs[i, j] - sub[i] * rhs[i - 1, j]) / den
    for i in range(m - 2, -1, -1):
        for j in range(k + 1):
            rhs[i, j] -= cp[i] * rhs[i + 1, j]
    denom = 1.0 + rhs[0, k] + corner_hi * rhs[m - 1, k] / gamma
    second = np.empty((m + 1, k))
    for j in range(k):
        f = (rhs[0, j] + corner_hi * rhs[m - 1, j] / gamma) / denom
        for i in range(m):
            second[i, j] = rhs[i, j] - f * rhs[i, k]
        second[m, j] = second[0, j]
    out = np.empty((len(t), k))
    i = 0
    for q in range(len(t)):
        while i < m - 1 and t[q] > u[i + 1]:
            i += 1
        a = (u[i + 1] - t[q]) / h[i]
        b = 1.0 - a
        for j in range(k):
            out[q, j] = (a * v[i, j] + b * v[i + 1, j]
                         + ((a ** 3 - a) * second[i, j] + (b ** 3 - b) * second[i + 1, j]) * h[i] ** 2 / 6.0)
    return out


def resample_smooth(x, y, n: int, *extra) -> tuple:
    """n points evenly spaced along the smooth closed curve through (x, y), the step, and any `extra` per-point arrays
    interpolated to the same points. The curve is a periodic cubic spline in the points' cumulative chord length, so
    the new points lie on it rather than on the chords between the old ones, and are spaced evenly by its arc length."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    u = np.r_[0.0, np.cumsum(np.hypot(np.diff(np.r_[x, x[0]]), np.diff(np.r_[y, y[0]])))]
    step = u[-1] / n
    su = np.arange(n) * step
    p = _periodic_spline(u, np.c_[np.r_[x, x[0]], np.r_[y, y[0]]], su)
    return step, p[:, 0], p[:, 1], *(np.interp(su, u, np.r_[e, e[0]]) for e in extra)


def smooth_closed(x, y, ds: float, smooth_m: float, *extra, counts: tuple[int, int] | None = None) -> tuple:
    """A closed (x, y) polyline in metres, smoothed over smooth_m and placed evenly along its own smoothed arc length
    about ds apart, with signed curvature. The polyline is resampled evenly first, since the smoothing window is set
    in points; smoothing takes out the outline's noise and so shortens the path, so its points are placed again, evenly
    along the smoothed path. Returns the two point counts, the step, x, y, curvature and each `extra` per-point array
    carried to the same points. `counts` holds the two point counts fixed, so the result moves smoothly with (x, y)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    n_raw = int(round(closed_length(x, y) / ds)) if counts is None else counts[0]
    step, xr, yr, *er = resample_closed(x, y, n_raw, *extra)
    w = _window(step, smooth_m)
    xs, ys = periodic_savgol(xr, w), periodic_savgol(yr, w)
    n = int(round(closed_length(xs, ys) / ds)) if counts is None else counts[1]
    step, xs, ys, *er = resample_smooth(xs, ys, n, *er)
    return (n_raw, n), step, xs, ys, periodic_savgol(curvature(xs, ys), _window(step, smooth_m), 2), *er


def build(name: str, x, y, width_left=None, width_right=None, ds: float = 2.0, smooth_m: float = 24.0, *,
          z=None, bank=None) -> Track:
    """A closed (x, y) polyline in metres as a track: smoothed, with s its smoothed arc length at a uniform step, and
    signed curvature (`smooth_closed`). Widths, height and cross-slope are given at the polyline's points."""
    given = (width_left, width_right, z, bank)
    _, step, xs, ys, kappa, *carried = smooth_closed(x, y, ds, smooth_m, *(q for q in given if q is not None))
    wl, wr, z, bank = (None if q is None else carried.pop(0) for q in given)
    n = len(xs)
    wl = np.full(n, 6.0) if wl is None else wl
    wr = np.full(n, 6.0) if wr is None else wr
    return Track(name, np.arange(n) * step, xs, ys, kappa, wl, wr, step, z=z, bank=bank)


def from_centreline(name: str, centreline, ds: float = 2.0) -> Track:
    c = centreline
    return build(name, c.x_m, c.y_m, c.w_tr_left_m, c.w_tr_right_m, ds=ds)


def offset_bounds(track: Track, car_width: float, margin: float = 0.3) -> tuple[np.ndarray, np.ndarray]:
    """Lateral offsets (left positive) that keep the car's half-width plus a margin inside each edge, even where the
    track itself runs outside them. A road too narrow for that is driven down its middle."""
    half = car_width / 2 + margin
    lo, hi = half - track.width_right, track.width_left - half
    middle = (lo + hi) / 2
    return np.minimum(lo, middle), np.maximum(hi, middle)


def min_curvature_offsets(track: Track, car_width: float, margin: float = 0.3, start: np.ndarray | None = None,
                          free: np.ndarray | None = None) -> np.ndarray:
    """Offsets of the minimum-curvature path: the least squared curvature summed round the lap, ignoring the car. That
    isn't the largest radius through each corner, which can turn tighter in the middle and wider at its ends. Given
    `start` and a `free` mask, only the free points move and the others keep their starting offsets. The path's
    second differences are linear in the offsets, so this is a bounded linear least-squares problem, solved exactly."""
    n = len(track.x)
    nx, ny = track.normals()
    lo, hi = offset_bounds(track, car_width, margin)
    a0 = np.zeros(n) if start is None else np.asarray(start, float)
    free = np.ones(n, bool) if free is None else np.asarray(free, bool)
    d2 = sparse.diags([np.ones(n - 1), -2 * np.ones(n), np.ones(n - 1), [1.0], [1.0]], [-1, 0, 1, n - 1, 1 - n],
                      format="csr")
    m = sparse.vstack([d2 @ sparse.diags(nx), d2 @ sparse.diags(ny)]).tocsc()
    b = np.r_[d2 @ track.x, d2 @ track.y] + m[:, ~free] @ a0[~free]
    a = a0.copy()
    a[free] = bounded_least_squares(m[:, free], b, lo[free], hi[free], a0[free])
    return a


def bends(track: Track, a: np.ndarray, power: float = 2) -> tuple:
    """Curvature times the `power`-th root of the length it holds over, at each point of the path at offsets `a`, and
    its derivatives by those offsets. The `power`-th powers sum to that power of the curvature round the path."""
    nx, ny = track.normals()
    x, y = track.x + a * nx, track.y + a * ny
    dx, dy = np.roll(x, -1) - x, np.roll(y, -1) - y  # one step per point, to the next
    size, nx1, ny1 = np.hypot(dx, dy), np.roll(nx, -1), np.roll(ny, -1)
    turn = np.angle((dx + 1j * dy) * np.conj(np.roll(dx + 1j * dy, 1)))
    ds = (size + np.roll(size, 1)) / 2
    n = len(x)
    to_next = sparse.diags([np.ones(n - 1), [1.0]], [1, 1 - n], format="csr")
    heading = sparse.diags((dy * nx - dx * ny) / size ** 2) + sparse.diags((dx * ny1 - dy * nx1) / size ** 2) @ to_next
    length = sparse.diags((dx * nx1 + dy * ny1) / size) @ to_next - sparse.diags((dx * nx + dy * ny) / size)
    q = 1 - 1 / power
    slope = (sparse.diags(ds ** -q) @ (heading - to_next.T @ heading)
             - sparse.diags(turn * q * ds ** (-q - 1) / 2) @ (length + to_next.T @ length))
    return turn * ds ** -q, slope.tocsc()


def smoothest_offsets(track: Track, car_width: float, margin: float = 0.3, tol_m: float = 0.01,
                      rounds: int = 100) -> np.ndarray:
    """Offsets of the path with the least squared curvature round the lap, measured along the path itself.
    `min_curvature_offsets` measures it at the track's own points. They close up on the inside of a hairpin, so a path
    that hugs the inside looks smoother than it is, by more the tighter the track itself turns. This starts from that
    answer and solves again from each new one until no point moves by `tol_m`, so it finds the same path whichever line
    of the road `track` is."""
    return _settled(track, min_curvature_offsets(track, car_width, margin), offset_bounds(track, car_width, margin),
                    lambda bend: bend @ bend, lambda bend, slope, a: (slope, bend - slope @ a), 2, tol_m, rounds)


EVEN_POWER = 8  # of the curvature: the tightest point of a corner counts for nearly all of it
STRAIGHTEN = 1e-8  # how much the least square counts beside it


def evenest_offsets(track: Track, car_width: float, margin: float = 0.3, tol_m: float = 0.01,
                    rounds: int = 100) -> np.ndarray:
    """Offsets of the path with the most even curvature: the least EVEN_POWER-th power of it round the lap, where
    `smoothest_offsets` has the least square. A long corner is then taken on one wide radius, where the smoothest path
    turns tighter in the middle. The least square still counts a little, which is what settles the straights."""
    start = smoothest_offsets(track, car_width, margin)
    top = np.abs(bends(track, start, EVEN_POWER)[0]).max()

    def total(bend):
        x = bend / top
        return np.sum(x ** EVEN_POWER / (EVEN_POWER * (EVEN_POWER - 1)) + STRAIGHTEN * x ** 2 / 2)

    def newton(bend, slope, a):
        steep = np.abs(bend / top) ** (EVEN_POWER - 2)
        second, first = steep + STRAIGHTEN, steep / (EVEN_POWER - 1) + STRAIGHTEN  # derivatives of `total`
        root = sparse.diags(np.sqrt(second))
        return (root @ slope).tocsc(), root @ (bend * first / second - slope @ a)

    return _settled(track, start, offset_bounds(track, car_width, margin), total, newton, EVEN_POWER, tol_m, rounds)


def _settled(track, a, bounds, total, newton, power, tol_m, rounds) -> np.ndarray:
    """The offsets with the least `total` of their `bends`, from steps that start at `a`, until no point moves by
    `tol_m`. `newton` gives the bounded least squares of each step, which is halved until the total falls."""
    bend, slope = bends(track, a, power)
    for _ in range(rounds):
        step = bounded_least_squares(*newton(bend, slope, a), *bounds, a) - a
        while total((new := bends(track, a + step, power))[0]) > total(bend) and np.abs(step).max() > tol_m:
            step /= 2
        a, (bend, slope) = np.clip(a + step, *bounds), new
        if np.abs(step).max() <= tol_m:
            return a
    raise RuntimeError("the line did not settle")


def bounded_least_squares(m, b, lo: np.ndarray, hi: np.ndarray, x0: np.ndarray) -> np.ndarray:
    """argmin |m x + b|^2 subject to lo <= x <= hi, by a primal active-set method with sparse solves of the normal
    equations. The problem is badly conditioned along the track, where L-BFGS-B stops short of the optimum."""
    h = (m.T @ m).tocsc()
    g = m.T @ b
    x = np.clip(x0, lo, hi)
    at_lo, at_hi = x <= lo, x >= hi
    tol = 1e-12 * max(1.0, float(np.abs(g).max()))
    for _ in range(10 * len(x) + 100):
        free = ~(at_lo | at_hi)
        p = np.zeros_like(x)
        if free.any():
            p[free] = spsolve(h[free][:, free], -(h @ x + g)[free])
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = np.where(p < 0, (lo - x) / p, np.where(p > 0, (hi - x) / p, np.inf))
        ratio[~free] = np.inf
        alpha = min(1.0, float(ratio.min()))
        x = np.clip(x + alpha * p, lo, hi)
        if alpha < 1.0:
            hit = free & (ratio <= alpha)
            at_lo |= hit & (p < 0)
            at_hi |= hit & (p > 0)
            continue
        grad = h @ x + g
        mult = np.where(at_lo, grad, np.where(at_hi, -grad, np.inf))
        i = int(np.argmin(mult))
        if mult[i] >= -tol:
            return x
        at_lo[i] = at_hi[i] = False
    raise RuntimeError("bounded least squares did not converge")


LINE_SMOOTH_M = 16.0


def line_from_offsets(track: Track, a: np.ndarray, name: str, smooth_m: float = LINE_SMOOTH_M) -> Track:
    """The path at lateral offsets `a` from `track`, resampled, with widths, elevation and timing line carried over."""
    nx, ny = track.normals()
    line = build(name, track.x + a * nx, track.y + a * ny, track.width_left - a, track.width_right + a,
                 ds=track.ds, smooth_m=smooth_m, z=track.z, bank=track.bank)
    i0 = _index(track, track.start_s)
    start = Registration.identity().project(line, track.x[[i0]], track.y[[i0]])[0][0]
    return replace(line, start_s=float(start), dips=track.dips)


def racing_line(track: Track, car_width: float, margin: float = 0.3) -> Track:
    """Minimum-curvature path inside the track edges."""
    return line_from_offsets(track, min_curvature_offsets(track, car_width, margin), f"{track.name} min-curvature")


def _index(track: Track, s: float) -> int:
    return int(round(s / track.ds)) % len(track.s)


def nearest(path, lap, k: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """Distances from each point of `lap` to the `k` nearest of `path`, and which they are, leaving out road that heads
    more than 90 degrees away: Suzuka crosses itself. Both are closed and run the same way. Headings span 5 points
    either side, because Spielberg's line runs back over itself for 2 m."""
    gap, i = cKDTree(path).query(lap, k=np.arange(1, k + 1))
    way, going = (np.roll(p, -5, axis=0) - np.roll(p, 5, axis=0) for p in (path, lap))
    for n in np.flatnonzero((np.einsum("nd,nkd->nk", going, way[i]) < 0).any(axis=1)):
        same = np.flatnonzero(way @ going[n] > 0)
        d = np.hypot(*(path[same] - lap[n]).T)
        first = np.argsort(d)[:k]
        gap[n], i[n] = d[first], same[first]
    return gap, i


@dataclass(frozen=True)
class Registration:
    """Rigid map from timing-feed coordinates (decimetres) to track metres: p_track = R @ (p_feed / 10) + t."""

    rotation: np.ndarray
    translation: np.ndarray
    rms_m: float = 0.0

    @classmethod
    def identity(cls) -> "Registration":
        return cls(np.eye(2), np.zeros(2))

    def to_track(self, x_feed, y_feed) -> tuple[np.ndarray, np.ndarray]:
        p = np.c_[x_feed, y_feed] / FEED_UNITS_PER_M @ self.rotation.T + self.translation
        return p[:, 0], p[:, 1]

    def to_feed(self, x, y) -> tuple[np.ndarray, np.ndarray]:
        p = (np.c_[x, y] - self.translation) @ self.rotation * FEED_UNITS_PER_M
        return p[:, 0], p[:, 1]

    def project(self, track: Track, x_feed, y_feed, feed: bool = False, lap: bool = False):
        """Centreline s and signed lateral offset (left positive) of each point. With `lap` the points are a whole lap
        in order, and each is placed on road going its way (`nearest`)."""
        x, y = self.to_track(x_feed, y_feed) if feed else (np.asarray(x_feed, float), np.asarray(y_feed, float))
        path, points = np.c_[track.x, track.y], np.c_[x, y]
        i = nearest(path, points)[1][:, 0] if lap else cKDTree(path).query(points)[1]
        nx, ny = track.normals()
        tx, ty = ny[i], -nx[i]
        along = (x - track.x[i]) * tx + (y - track.y[i]) * ty
        lateral = (x - track.x[i]) * nx[i] + (y - track.y[i]) * ny[i]
        return np.mod(track.s[i] + along, track.length), lateral


def _kabsch(src: np.ndarray, dst: np.ndarray, allow_reflection: bool) -> tuple[np.ndarray, np.ndarray]:
    ms, md = src.mean(0), dst.mean(0)
    u, _, vt = np.linalg.svd((src - ms).T @ (dst - md))
    d = np.eye(2)
    if not allow_reflection and np.linalg.det(vt.T @ u.T) < 0:
        d[1, 1] = -1
    r = vt.T @ d @ u.T
    return r, md - r @ ms


def register(track: Track, x_feed, y_feed, iterations: int = 60) -> Registration:
    """Fit the feed-to-track rigid transform by ICP from a coarse search over rotation and handedness."""
    src = np.c_[x_feed, y_feed] / FEED_UNITS_PER_M
    dst = np.c_[track.x, track.y]
    tree = cKDTree(dst)
    best = None
    for mirror in (False, True):
        m = np.diag([1.0, -1.0]) if mirror else np.eye(2)
        for theta in np.radians(np.arange(0, 360, 15)):
            c, s = np.cos(theta), np.sin(theta)
            r = np.array([[c, -s], [s, c]]) @ m
            t = dst.mean(0) - r @ src.mean(0)
            for _ in range(iterations):
                d, i = tree.query(src @ r.T + t)
                r, t = _kabsch(src, dst[i], allow_reflection=mirror)
            rms = float(np.sqrt(np.mean(tree.query(src @ r.T + t)[0] ** 2)))
            if best is None or rms < best.rms_m:
                best = Registration(r, t, rms)
    return best


def _lap_paths(location, windows):
    """For every lap in `windows`, the x, y and z [feed units] of its positions from its start to its end; None if
    there are too few."""
    by_driver = {d: g.sort_values("date") for d, g in location.groupby("driver_number")}
    for w in windows.itertuples():
        g = by_driver.get(w.driver_number)
        if g is None:
            yield None
            continue
        t = (g.date - w.date_start).dt.total_seconds().to_numpy()
        inside = (t > 0) & (t < w.lap_time)
        if inside.sum() < 100:
            yield None
            continue
        tt = np.r_[0.0, t[inside], w.lap_time]
        yield tuple(np.interp(tt, t, v.to_numpy(float)) for v in (g.x, g.y, g.z))


def whole_laps(location, windows) -> pd.Series:
    """Which laps in `windows` the position feed follows from the timing line to the timing line: they start and end
    within END_M of where most do, and are as long as most to within PATH_SHARE. Laps with a stuck feed, or a start
    that is off by a second, aren't."""
    if windows.empty:
        return pd.Series(False, windows.index)
    paths = [np.full((2, 2), np.nan) if p is None else np.array(p[:2]) / FEED_UNITS_PER_M
             for p in _lap_paths(location, windows)]
    ends = np.array([p[:, [0, -1]].T for p in paths])
    length = np.array([np.hypot(*np.diff(p, axis=1)).sum() for p in paths])
    off = np.hypot(*(ends - np.nanmedian(ends, axis=(0, 1))).T).max(axis=0)
    return pd.Series((off < END_M) & (np.abs(length / np.nanmedian(length) - 1) < PATH_SHARE), windows.index)


def driven_line(name: str, location, windows, ds: float = 2.0, smooth_m: float = 40.0,
                min_laps: int = 50) -> tuple[Track, dict]:
    """The line cars actually drove, from timing-feed positions: every lap in `windows` is cut at the timing
    line, parameterised by its own fraction of path length, and the median position and height taken per bin.
    There are N_BINS of those, or as many as leaves POSITIONS_PER_BIN in each: with fewer, the median jumps back
    and forth along the road.

    `location` has driver_number, date, x, y, z in feed units; `windows` has driver_number, date_start,
    lap_time. Returns the track (start at the timing line, elevation attached) and fit statistics.
    """
    xs, ys, zs, fs = [], [], [], []
    for path in _lap_paths(location, windows):
        if path is None:
            continue
        px, py, pz = path
        d = np.r_[0.0, np.cumsum(np.hypot(np.diff(px), np.diff(py)))]
        if not d[-1]:  # a stuck feed
            continue
        fs.append(d / d[-1])
        xs.append(px)
        ys.append(py)
        zs.append(pz)
    used = len(fs)
    if used < min_laps:
        raise ValueError(f"only {used} usable laps for the driven line")
    f, x, y, z = (np.concatenate(a) for a in (fs, xs, ys, zs))
    n_bins = min(N_BINS, len(f) // POSITIONS_PER_BIN)
    b = np.minimum((f * n_bins).astype(int), n_bins - 1)
    order = np.argsort(b, kind="stable")
    groups = np.split(order, np.flatnonzero(np.diff(b[order])) + 1)
    mx = np.array([np.median(x[g]) for g in groups]) / FEED_UNITS_PER_M
    my = np.array([np.median(y[g]) for g in groups]) / FEED_UNITS_PER_M
    mz = np.array([np.median(z[g]) for g in groups]) / FEED_UNITS_PER_M
    spread = np.array([np.median(np.hypot(x[g] / FEED_UNITS_PER_M - mx[k], y[g] / FEED_UNITS_PER_M - my[k]))
                       for k, g in enumerate(groups)])
    line = build(name, mx, my, ds=ds, smooth_m=smooth_m)
    zz = np.interp(line.s, np.linspace(0, line.length, len(mz), endpoint=False), mz, period=line.length)
    zz = periodic_smooth(zz, _window(line.ds, 60.0))
    stats = {"laps": used, "length_m": line.length, "median_spread_m": float(np.median(spread)),
             "p95_spread_m": float(np.percentile(spread, 95)), "elevation_range_m": float(np.ptp(zz))}
    return replace(line, z=zz - zz.mean()), stats


def unfolded(track: Track) -> Track:
    """`track` without the points where it runs back over itself, as Spielberg's driven line does for 2 m on the pit
    straight; the same track where it never does."""
    p = track.x + 1j * track.y
    ahead = np.roll(p, -5) - np.roll(p, 5)
    back = np.flatnonzero(((np.roll(p, -1) - p) * np.conj(ahead)).real < 0)
    if not len(back):
        return track
    keep, n = np.ones(len(p), bool), len(p)
    for i in back:
        j = i + 1
        while ((p[j % n] - p[i]) * np.conj(ahead[i])).real <= 0:
            keep[j % n] = False
            j += 1
    line = build(track.name, track.x[keep], track.y[keep], track.width_left[keep], track.width_right[keep],
                 ds=track.ds, smooth_m=LINE_SMOOTH_M)
    return replace(line, z=None if track.z is None else np.interp(
        line.s / line.length, track.s[keep] / track.length, track.z[keep], period=1.0))


def transfer_widths(target: Track, source: Track, max_gap_m: float = 3.0,
                    smooth_m: float = 60.0) -> tuple[Track, float]:
    """Copy track widths from `source` (e.g. a centreline database) onto `target` where the two layouts coincide.

    `target` is registered onto `source` first. Points with no source point within `max_gap_m` (sections
    rebuilt since the source was surveyed) get the source's median widths. Returns the track and the share
    of points that matched.
    """
    reg = register(source, target.x * FEED_UNITS_PER_M, target.y * FEED_UNITS_PER_M)
    x, y = reg.to_track(target.x * FEED_UNITS_PER_M, target.y * FEED_UNITS_PER_M)
    gap, i = cKDTree(np.c_[source.x, source.y]).query(np.c_[x, y])
    ok = gap <= max_gap_m
    wl = np.where(ok, source.width_left[i], np.median(source.width_left))
    wr = np.where(ok, source.width_right[i], np.median(source.width_right))
    if np.linalg.det(reg.rotation) < 0:
        wl, wr = wr, wl
    w = _window(target.ds, smooth_m)
    return replace(target, width_left=periodic_smooth(wl, w), width_right=periodic_smooth(wr, w)), float(ok.mean())
