"""Infer a soft lateral preference from completed laps without using the target speed."""
import numpy as np
from scipy.ndimage import gaussian_filter1d

from ..core.track import Registration
from .driver_line import coordinates


def reference_windows(model, grid, span=60.):
    """Return local physical length, signed heading change and reference-to-guide offset.

    Station labels are retained for scoring. Use the sum of actual projected chords
    for length because a sampled map can have nonuniform spacing or repeated points.
    """
    ref = model.reference
    stations = grid.ref_m.to_numpy()
    points = stations[:, None] + np.linspace(-span/2, span/2, 31)
    x, y = coordinates(ref, points, 0.)
    length = np.hypot(np.diff(x), np.diff(y)).sum(axis=1)
    def heading(s):
        a, b = coordinates(ref, s-6., 0.)
        c, d = coordinates(ref, s+6., 0.)
        return np.arctan2(d-b, c-a)
    angle = heading(points[:, -1]) - heading(points[:, 0])
    angle = np.arctan2(np.sin(angle), np.cos(angle))
    _, offset = Registration.identity().project(model.line, *coordinates(ref, stations, 0.))
    return length, angle, offset


def prior_lengths(arc, numbers, finishes, driver, start, *, personal=True):
    """Robust earlier field profile with shrinkage toward it for sparse driver histories."""
    earlier = np.asarray(finishes) < start
    if not earlier.any():
        raise ValueError("no earlier laps")
    values = np.asarray(arc)[earlier]
    counts = np.isfinite(values).sum(axis=0)
    valid = counts >= 5
    field = np.full(values.shape[1], np.nan)
    field[valid] = np.nanmedian(values[:, valid], axis=0)
    if not personal:
        return field
    own = values[np.asarray(numbers)[earlier] == driver]
    # Limit the influence of a single off-line lap or a missed timing fix.
    residuals = np.clip(own - field, -3., 3.)
    return field + np.nansum(residuals, axis=0) / (3. + np.isfinite(residuals).sum(axis=0))


def line_preference(grid, geometry, target, width_m):
    """Linearised parallel-curve length change is minus lateral offset times turn angle.

    Regularisation removes the singularity on straights. Smooth the estimate on
    an even distance grid, then clip to the driveable corridor. MPCC retains the
    steering, power, tyre and continuous-clearance constraints.
    """
    length, angle, offset = geometry
    if not all(np.shape(x) == (len(grid),) for x in (length, angle, offset, target)):
        raise ValueError("one length observation per grid node required")
    support = np.isfinite(target) & (abs(target - length) < 12.)
    shift = (length - target) * angle / (angle**2 + .65**2)
    weight = np.clip((np.abs(angle)-.12)/.45, 0., 1.)
    desired = np.where(support, weight * (offset + np.clip(shift, -2., 2.)), 0.)
    s = grid.distance.to_numpy()
    if s[0] != 0 or not np.all(np.diff(s) > 0):
        raise ValueError("ordered lap starting at zero required")
    uniform = np.linspace(0., s[-1], int(np.ceil(s[-1]/2)), endpoint=False)
    smooth = gaussian_filter1d(np.interp(uniform, s, desired), 10./uniform[1], mode="wrap")
    preference = np.interp(s, uniform, smooth, period=s[-1])
    half = width_m/2
    return np.clip(preference, half-grid.right.to_numpy(), grid.left.to_numpy()-half)
