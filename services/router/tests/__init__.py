"""Router test package."""

from pathlib import Path

# Root in-process support remains in the root test package even when pytest
# collects this service package from its own root directory.
__path__.append(str(Path(__file__).resolve().parents[3] / "tests"))
