"""Public BrainCell identity construction and hashing contract."""

from hashlib import sha256

import pytest
from contextunity.core.braincell_identity import (
    braincell_identity_input,
    canonical_braincell_content_hash,
    exact_content_fingerprint,
    normalize_braincell_content,
)


def test_content_normalization_collapses_only_whitespace() -> None:
    assert normalize_braincell_content("  Prefers\n  Python  ") == "Prefers Python"
    identity = braincell_identity_input(source_type="auto_extract")
    assert canonical_braincell_content_hash(
        identity=identity,
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content="Prefers\nPython",
    ) == canonical_braincell_content_hash(
        identity=identity,
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content=" Prefers   Python ",
    )
    assert canonical_braincell_content_hash(
        identity=identity,
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content="Prefers Python",
    ) != canonical_braincell_content_hash(
        identity=identity,
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content="prefers python",
    )


def test_documentation_uses_raw_content_sha256_only() -> None:
    content = "  Exact\nDocumentation  "

    assert (
        canonical_braincell_content_hash(
            identity=braincell_identity_input(source_type="documentation"),
            tenant_id="tenant-a",
            user_id="user-a",
            cell_kind="fact",
            content=content,
        )
        == "sha256:" + sha256(content.encode("utf-8")).hexdigest()
    )


def test_synthesis_requires_and_uses_fact_key() -> None:
    content = "Prefers Python"

    with pytest.raises(ValueError, match="requires fact_key"):
        braincell_identity_input(source_type="synthesis")
    assert canonical_braincell_content_hash(
        identity=braincell_identity_input(
            source_type="synthesis",
            metadata={"fact_key": "preference"},
        ),
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content=content,
    ) != canonical_braincell_content_hash(
        identity=braincell_identity_input(
            source_type="synthesis",
            metadata={"fact_key": "environment"},
        ),
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content=content,
    )


def test_generic_and_manual_identity_are_content_bound_and_source_owned() -> None:
    content = "Prefers Python"

    assert canonical_braincell_content_hash(
        identity=braincell_identity_input(source_type=None),
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content=content,
    ) == canonical_braincell_content_hash(
        identity=braincell_identity_input(source_type="manual"),
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content=content,
    )
    assert canonical_braincell_content_hash(
        identity=braincell_identity_input(source_type="auto_extract"),
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content=content,
    ) != canonical_braincell_content_hash(
        identity=braincell_identity_input(source_type="other_source"),
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content=content,
    )


def test_non_synthesis_metadata_fact_key_cannot_select_keyed_identity() -> None:
    asserted = braincell_identity_input(
        source_type="auto_extract",
        metadata={"fact_key": "forged"},
    )

    assert asserted == braincell_identity_input(source_type="auto_extract")


def test_exact_fingerprint_is_shared_across_producers() -> None:
    shared = exact_content_fingerprint(
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content="Prefers  Python",
    )
    whitespace = exact_content_fingerprint(
        tenant_id="tenant-a",
        user_id="user-a",
        cell_kind="fact",
        content="Prefers\nPython",
    )
    other_tenant = exact_content_fingerprint(
        tenant_id="tenant-b",
        user_id="user-a",
        cell_kind="fact",
        content="Prefers  Python",
    )

    assert shared == whitespace
    assert shared != other_tenant
