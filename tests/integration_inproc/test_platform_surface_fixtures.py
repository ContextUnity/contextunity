from __future__ import annotations

from tests.fixtures.phase3 import load_phase3_fixtures


def test_platform_surface_uses_shared_phase_three_fixtures() -> None:
    fixtures = load_phase3_fixtures()

    assert fixtures["documentation_sources"]
    assert fixtures["braincells"]
    assert fixtures["manifest"]["seed"] == 43
