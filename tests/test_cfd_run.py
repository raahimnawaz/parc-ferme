"""The run behind the CFD tab's airflow lines: reading OpenFOAM's files back and thinning its lines."""
import base64

import numpy as np
import pytest

from cfd_run import SPEED, averaged, read_lines, simplify


def vtk(name, values):
    """One array as OpenFOAM writes it: a 64-bit byte count, then the values, in base64."""
    data = values.tobytes()
    text = base64.b64encode(len(data).to_bytes(8, "little") + data).decode()
    kind = {"f": "Float32", "i": "Int32"}[values.dtype.kind]
    return f"<DataArray type='{kind}' Name='{name}' format='binary'>\n{text}\n        </DataArray>\n"


def test_lines_come_back_in_order_with_speed_against_the_cars():
    points = np.array([[0, 0, 1], [1, 0, 1], [5, 1, 0], [2, 0, 1], [6, 1, 0]], "<f4")
    wind = np.array([[1, 0, 0], [0, .5, 0], [0, 0, 2], [.3, .4, 0], [1, 0, 0]], "<f4") * np.float32(SPEED)
    first, second = read_lines(vtk("Points", points) + vtk("offsets", np.array([3, 5], "<i4"))
                               + vtk("connectivity", np.array([0, 1, 3, 2, 4], "<i4")) + vtk("UMean", wind))
    assert first == pytest.approx(np.array([[0, 0, 1, 1], [1, 0, 1, .5], [2, 0, 1, .5]]))
    assert second == pytest.approx(np.array([[5, 1, 0, 2], [6, 1, 0, 1]]))


def test_histories_average_only_their_last_steps():
    probes = "# Probe 0 (0 0 0)\n# Time\n1 (9 9 9) (9 9 9)\n2 (1 0 0) (0 2 0)\n3 (3 0 0) (0 4 0)\n"
    assert averaged(probes, 2) == pytest.approx(np.array([[2, 0, 0], [0, 3, 0]]))
    assert averaged("# Time Cd Cl\n1\t5\t5\n2\t1\t3\n3\t3\t5\n", 2) == pytest.approx([2, 4])


def test_simplify_keeps_the_ends_the_bends_and_the_speed_changes():
    x = np.linspace(0, 1, 101)
    line = np.column_stack([x, np.where(x < .5, 0, x - .5), np.zeros(101), np.where(x > .8, 1.4, 1.)])
    short = simplify(line)
    assert len(short) < 12
    assert short[0] == pytest.approx(line[0]) and short[-1] == pytest.approx(line[-1])
    assert np.abs(short[:, 0] - .5).min() < .011 and np.abs(short[:, 0] - .8).min() < .011


def test_simplify_ignores_uneven_steps_along_a_straight_line():
    x = np.cumsum(np.tile([.01, .0004], 50))  # OpenFOAM stops at every cell face as well as every centimetre
    assert len(simplify(np.column_stack([x, x, 0 * x, np.ones(100)]))) == 2
