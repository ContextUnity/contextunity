"""Expected-path policy coverage for session checkpoint admission."""

from __future__ import annotations

import pytest

from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError


def test_local_evidence_allows_source_namespaces_but_not_secret_artifacts() -> None:
    """Source files under secret namespaces remain admissible, not secret artifacts."""
    from contextunity.forge.workspace.checkpoint_admission import validate_expected_paths
    from contextunity.forge.workspace.identity import normalize_relative_path

    sources = {
        "services/shield/src/contextunity/shield/secrets/backend.py",
        "services/demo/secrets/credentials.py",
    }
    assert {
        normalize_relative_path(path, allow_secret_source_namespace=True) for path in sources
    } == sources
    assert validate_expected_paths(sorted(sources)) == sources
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="allowlist"):
        normalize_relative_path("services/demo/secrets/credentials.py")
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="allowlist"):
        validate_expected_paths(["services/demo/secrets/credentials.json"])
