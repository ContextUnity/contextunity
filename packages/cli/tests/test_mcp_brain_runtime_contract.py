"""Writer-contract and runtime-environment contracts for local MCP Brain."""

from __future__ import annotations

import hashlib
import json

import pytest


def test_runtime_fingerprint_is_the_exact_persisted_contract_digest() -> None:
    from contextunity.cli.local import mcp_brain_contract

    token = mcp_brain_contract.persisted_document_contract_token()
    expected = json.dumps(
        {"contract": "local-mcp-write/v1", "persisted_document_contract": token},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()

    assert mcp_brain_contract.runtime_fingerprint() == f"sha256:{hashlib.sha256(expected).hexdigest()}"


def test_worker_fingerprint_is_a_stable_sha256_contract() -> None:
    from contextunity.cli.local import mcp_brain_contract

    fingerprint = mcp_brain_contract.local_mcp_forge_worker_fingerprint()

    assert fingerprint.startswith("sha256:")
    assert len(fingerprint) == len("sha256:") + 64


def test_writer_inventory_has_exact_persisted_document_owners() -> None:
    from contextunity.cli.local import mcp_brain_contract
    from contextunity.core import cell_source
    from contextunity.forge.documentation import models, normalization

    token = mcp_brain_contract.persisted_document_contract_token()

    assert set(token) == {
        "cell_source_command_schema",
        "cell_source_delete_schema",
        "forge_document_record_schema",
        "normalization_profile_id",
        "normalization_profile_version",
    }
    assert token["cell_source_command_schema"] == cell_source.CELL_SOURCE_COMMAND_SCHEMA
    assert token["cell_source_delete_schema"] == cell_source.CELL_SOURCE_DELETE_SCHEMA
    assert token["forge_document_record_schema"] == models.FORGE_DOCUMENT_RECORD_SCHEMA
    assert token["normalization_profile_id"] == normalization.DOCUMENTATION_NORMALIZATION_PROFILE_ID
    assert token["normalization_profile_version"] == normalization.DOCUMENTATION_NORMALIZATION_PROFILE_VERSION
    assert mcp_brain_contract.runtime_fingerprint().startswith("sha256:")


def test_contract_component_perturbation_changes_runtime_fingerprint(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.cli.local import mcp_brain_contract

    monkeypatch.setattr(mcp_brain_contract, "persisted_document_contract_token", lambda: {"component": "one"})
    first = mcp_brain_contract.runtime_fingerprint()
    monkeypatch.setattr(mcp_brain_contract, "persisted_document_contract_token", lambda: {"component": "two"})
    second = mcp_brain_contract.runtime_fingerprint()

    assert first != second


def test_unavailable_contract_component_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.cli.local import mcp_brain_contract

    def unavailable() -> dict[str, str]:
        raise RuntimeError("writer contract unavailable")

    monkeypatch.setattr(mcp_brain_contract, "persisted_document_contract_token", unavailable)

    assert mcp_brain_contract.runtime_fingerprint() == mcp_brain_contract.WRITE_CONTRACT_UNAVAILABLE
