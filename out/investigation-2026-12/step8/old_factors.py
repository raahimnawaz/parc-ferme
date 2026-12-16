"""Step 8 check: the revised path with the recovery limit on each base backtest's own corner factors, unrefitted.
Run on this branch's code, where the revised path carries the limit, so `braking_split`'s revised variant is it.

    PYTHONPATH=src python out/investigation-2026-12/step8/old_factors.py BASE_BACKTEST [BASE_BACKTEST ...]
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from parc_ferme.bench import braking_split as bs

bs.VARIANTS = {"revised": {}}


def one(folder):
    laps, sections, parts = bs.run(folder)
    _, table, _ = bs.score(folder, laps, sections, parts)
    t = table[table.split.eq("driver") & table.variant.eq("revised")].set_index("section").error_s.drop("Whole lap")
    return Path(folder).name, float(t[list(bs.HEAVY_BRAKING)].sum()), float(t.abs().sum())


if __name__ == "__main__":
    with ProcessPoolExecutor(max_workers=8) as pool:
        for name, heavy, total in pool.map(one, sys.argv[1:]):
            print(f"{name}: unseen drivers, heavy-braking sum {heavy:+.3f} s, sum of |section error| {total:.3f} s")
