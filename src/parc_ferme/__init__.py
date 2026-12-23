"""Post-session engineering debriefs for 2026 Formula 1."""

from contextlib import suppress
from pathlib import Path

__version__ = "0.1.0"


def drop_stale_kernels(package: Path) -> None:
    """Delete compiled code older than any file it could have been built from. Numba rechecks only the file a function
    is in, not the files of the functions it calls, so a lap could otherwise run on physics that has since changed."""
    edited = max(p.stat().st_mtime for p in package.rglob("*.py") if b"njit" in p.read_bytes())
    for compiled in package.rglob("*.nb[ic]"):
        with suppress(OSError):  # another process may have deleted it first
            if compiled.stat().st_mtime < edited:
                compiled.unlink()


drop_stale_kernels(Path(__file__).parent)
