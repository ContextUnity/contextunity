"""Source-owned BrainCell identity contract."""

from hashlib import sha256

import pytest
from contextunity.core import braincell_identity
from contextunity.core.braincell_identity import (
    BrainCellIdentityInput,
    braincell_identity_input,
    canonical_braincell_content_hash,
    exact_content_fingerprint,
    normalize_braincell_content,
)


def test_legacy_hash_builder_is_not_a_public_policy_surface() -> None:
    assert not hasattr(braincell_identity, "source_owned_content_hash")


def _hash(
    *,
    source_type: str | None,
    content: str,
    fact_key: str | None = None,
) -> str:
    return canonical_braincell_content_hash(
        identity=BrainCellIdentityInput(source_type=source_type, fact_key=fact_key),
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content=content,
    )


def test_content_normalization_collapses_only_whitespace() -> None:
    assert normalize_braincell_content("  Prefers\n  Python  ") == "Prefers Python"
    assert _hash(source_type="auto_extract", content="Prefers\nPython") == _hash(
        source_type="auto_extract", content=" Prefers   Python "
    )
    assert _hash(source_type="auto_extract", content="Prefers Python") != _hash(
        source_type="auto_extract", content="prefers python"
    )


def test_documentation_uses_raw_content_sha256_only() -> None:
    content = "  Exact\nDocumentation  "

    assert _hash(source_type="documentation", content=content) == (
        "sha256:" + sha256(content.encode("utf-8")).hexdigest()
    )
    assert _hash(source_type="documentation", content=content) != _hash(
        source_type="manual",
        content=content,
    )


def test_synthesis_requires_and_uses_fact_key() -> None:
    content = "Prefers Python"

    with pytest.raises(ValueError, match="requires fact_key"):
        BrainCellIdentityInput(source_type="synthesis")
    assert _hash(source_type="synthesis", content=content, fact_key="preference") != _hash(
        source_type="synthesis",
        content=content,
        fact_key="environment",
    )


def test_generic_and_manual_identity_are_content_bound_and_source_owned() -> None:
    content = "Prefers Python"

    assert _hash(source_type=None, content=content) == _hash(
        source_type="manual",
        content=content,
    )
    assert _hash(source_type="auto_extract", content=content) != _hash(
        source_type="synthesis",
        content=content,
        fact_key="preference",
    )
    assert _hash(source_type="auto_extract", content=content) != _hash(
        source_type="other_source",
        content=content,
    )


def test_non_synthesis_metadata_fact_key_cannot_select_keyed_identity() -> None:
    asserted = braincell_identity_input(
        source_type="auto_extract",
        metadata={"fact_key": "forged"},
    )

    assert asserted == BrainCellIdentityInput(source_type="auto_extract")


def test_exact_fingerprint_is_shared_across_producers() -> None:
    first = exact_content_fingerprint(
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content="Prefers  Python",
    )
    second = exact_content_fingerprint(
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content="Prefers\nPython",
    )
    assert first == second
