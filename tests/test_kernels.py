import os

import parc_ferme


def test_compiled_code_older_than_any_kernel_is_dropped(tmp_path):
    """An edit to one kernel must also drop the compiled copies of the kernels that call it from other files."""
    (tmp_path / "__pycache__").mkdir()
    ages = {"__pycache__/lap.run-1.py312.nbi": 10, "__pycache__/lap.run-1.py312.1.nbc": 10, "pedal.py": 20,
            "__pycache__/pedal.press-1.py312.nbi": 30, "report.py": 40}
    for name, when in ages.items():
        path = tmp_path / name
        path.write_text("from numba import njit\n" if name == "pedal.py" else "")
        os.utime(path, (when, when))
    parc_ferme.drop_stale_kernels(tmp_path)
    assert sorted(p.name for p in (tmp_path / "__pycache__").iterdir()) == ["pedal.press-1.py312.nbi"]
