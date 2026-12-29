import numpy as np
import pandas as pd
import pytest

from parc_ferme.bench.slices import MIN_SAMPLES, PHASES, SLICE_M, SLICES, by_phase, cut, from_apex, pooled
from parc_ferme.core import track as T


def test_slices_cover_the_corner_once_and_nothing_else():
    d = np.arange(-160, 160, 0.5)
    k = cut(d)
    assert set(k) == {-1, *range(SLICES)}
    assert (np.abs(d[k == -1]) >= 150).all() and (k[(d >= 0) & (d < SLICE_M)] == SLICES // 2).all()


def test_a_sample_with_no_position_is_in_no_slice():
    assert cut([np.nan, 0.0]).tolist() == [-1, SLICES // 2]


def test_distance_from_an_apex_wraps_at_the_timing_line():
    np.testing.assert_allclose(from_apex([0.99, 0.02], 0.005, 4000), [-60, 60])


def test_a_speed_the_feed_held_is_in_no_slice():
    """Two cars in three show a speed from before the corner, because the feed had lost them."""
    turn = np.linspace(0, 2 * np.pi, 500, endpoint=False)
    ring = T.build("ring", 300 * np.cos(turn), 300 * np.sin(turn), ds=1.0)
    lap = pd.DataFrame({"f": np.arange(1000) / 1000, "v": 30.0, "throttle": 40, "lost": False})
    seen, held = [lap] * MIN_SAMPLES, [lap.assign(v=80.0, lost=True)] * (2 * MIN_SAMPLES)
    table = pooled(pd.concat(seen + held), {4: 0.5}, ring, {"model": np.full(len(ring.s), 108.0)})
    np.testing.assert_allclose(table.real_kph, 108)
    assert table.n.sum() == pytest.approx(300 / ring.length * 1000 * MIN_SAMPLES, rel=0.02)


def test_phases_add_up_to_the_whole_corner():
    m = (np.arange(SLICES) - SLICES // 2 + 0.5) * SLICE_M
    t = pd.DataFrame({"corner": 1, "from_apex_m": m, "a_ms": np.arange(SLICES, dtype=float)})
    out = by_phase(t, ["a"])
    assert out.shape == (1, len(PHASES)) and out.to_numpy().sum() == t.a_ms.sum()
