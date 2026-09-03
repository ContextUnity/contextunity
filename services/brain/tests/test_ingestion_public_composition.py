"""Public CLI and filesystem composition for private ingestion."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.narrowing import as_str
from contextunity.core.parsing import json_loads
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.token_utils.serialization import TokenVerifier
from contextunity.core.tokens import ContextToken
from contextunity.core.types import JsonDict, is_json_dict
from typer.testing import CliRunner

from contextunity.brain.cli import app
from contextunity.brain.core import BrainConfig
from contextunity.brain.ingestion import IngestionConfig, preprocess_to_clean_text


def _persisted_rows(path: Path) -> list[JsonDict]:
    return [
        row
        for line in path.read_text(encoding="utf-8").splitlines()
        if is_json_dict(row := json_loads(line))
    ]


def _pdf_with_chapter_text(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 72 Td ({text}) Tj ET".encode()
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Length "
        + str(len(stream)).encode()
        + b" >>\nstream\n"
        + stream
        + b"\nendstream\nendobj\n",
    ]
    header = b"%PDF-1.4\n"
    offsets: list[int] = []
    body = header
    for obj in objects:
        offsets.append(len(body))
        body += obj
    xref = b"xref\n0 6\n0000000000 65535 f \n" + b"".join(
        f"{offset:010d} 00000 n \n".encode() for offset in offsets
    )
    return (
        body
        + xref
        + f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{len(body)}\n%%EOF\n".encode()
    )


def _missing_credential(_name: str) -> str | None:
    return None


def _invalid_token(_bearer: str, _backend: TokenVerifier) -> ContextToken | None:
    return None


def _bad_credential(_name: str) -> str | None:
    return "bad-bearer"


def _ingestion_config() -> BrainConfig:
    return BrainConfig(
        brain_url="127.0.0.1:1",
        local_mode=True,
        shield_url="",
        security=SharedSecurityConfig(platform_secret="test-secret"),
    )


def _service_token(
    *,
    permissions: tuple[str, ...] = (Permissions.BRAIN_WRITE,),
    tenants: tuple[str, ...] = ("tenant-a",),
    user_id: str | None = None,
) -> ContextToken:
    return ContextToken(
        token_id="ingestion-test-token",
        permissions=permissions,
        allowed_tenants=tenants,
        user_id=user_id,
    )


def _valid_credential(_name: str) -> str | None:
    return "valid-bearer"


def _verified_token(_bearer: str, _backend: TokenVerifier) -> ContextToken | None:
    return _service_token()


def test_publish_ingestion_rejects_missing_bearer_before_publication(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The public CLI fails closed before it can publish without a bearer."""
    from contextunity.core import config as core_config

    published = False

    async def capture_publication(**_kwargs: object) -> list[object]:
        nonlocal published
        published = True
        return []

    monkeypatch.setattr(core_config, "read_credential", _missing_credential)
    monkeypatch.setattr(
        "contextunity.brain.ingestion.publisher.publish_private_ingestion", capture_publication
    )

    result = CliRunner().invoke(
        app,
        [
            "publish-ingestion",
            "--assets-root",
            str(tmp_path),
            "--tenant-id",
            "tenant-a",
            "--project-id",
            "project-a",
        ],
    )

    assert result.exit_code == 1
    assert isinstance(result.exception, Exception)
    assert "Missing private-ingestion credential" in str(result.exception)
    assert not published


def test_publish_ingestion_rejects_invalid_bearer_before_publication(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The public CLI does not publish when bearer verification rejects the credential."""
    from contextunity.core import config as core_config
    from contextunity.core import token_utils

    published = False

    async def capture_publication(**_kwargs: object) -> list[object]:
        nonlocal published
        published = True
        return []

    monkeypatch.setattr(core_config, "read_credential", _bad_credential)
    monkeypatch.setattr(token_utils, "verify_token_string", _invalid_token)
    monkeypatch.setenv("CU_PLATFORM_SECRET", "test-secret")
    monkeypatch.setattr(
        "contextunity.brain.ingestion.publisher.publish_private_ingestion", capture_publication
    )

    result = CliRunner().invoke(
        app,
        [
            "publish-ingestion",
            "--assets-root",
            str(tmp_path),
            "--tenant-id",
            "tenant-a",
            "--project-id",
            "project-a",
        ],
    )

    assert result.exit_code == 1
    assert isinstance(result.exception, Exception)
    assert "invalid or expired" in str(result.exception)
    assert not published


def test_publish_ingestion_binds_valid_tenant_scoped_client_at_publication_boundary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The public CLI forwards only its exact tenant-scoped write client to publication."""
    from contextunity.core import config as core_config
    from contextunity.core import token_utils

    from contextunity.brain.core import config as brain_config
    from contextunity.brain.ingestion import publisher

    observed: list[tuple[str, str | None, tuple[str, ...], tuple[str, ...], str | None]] = []

    async def capture_publication(
        *,
        assets_root: Path,
        brain: BrainClient,
        tenant_id: str,
        user_id: str | None = None,
        scope_path: str | None = None,
    ) -> tuple[object, ...]:
        assert assets_root == tmp_path
        observed.append(
            (
                tenant_id,
                scope_path,
                brain.token.allowed_tenants if brain.token is not None else (),
                brain.token.permissions if brain.token is not None else (),
                user_id,
            )
        )
        return ()

    monkeypatch.setattr(brain_config, "load_config", _ingestion_config)
    monkeypatch.setattr(core_config, "read_credential", _valid_credential)
    monkeypatch.setattr(token_utils, "verify_token_string", _verified_token)
    monkeypatch.setattr(publisher, "publish_private_ingestion", capture_publication)

    result = CliRunner().invoke(
        app,
        [
            "publish-ingestion",
            "--assets-root",
            str(tmp_path),
            "--tenant-id",
            "tenant-a",
            "--project-id",
            "project-a",
            "--scope-path",
            "ingestion.public",
        ],
    )

    assert result.exit_code == 0
    assert observed == [
        (
            "tenant-a",
            "ingestion.public",
            ("tenant-a",),
            (Permissions.BRAIN_WRITE,),
            None,
        )
    ]


@pytest.mark.parametrize(
    "token",
    [
        _service_token(user_id="user-a"),
        _service_token(tenants=("tenant-b",)),
        _service_token(tenants=("tenant-a", "tenant-b")),
        _service_token(permissions=(Permissions.BRAIN_READ,)),
    ],
    ids=["user", "wrong-tenant", "excess-tenant", "wrong-permission"],
)
def test_publish_ingestion_rejects_wrong_authority_without_publication(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, token: ContextToken
) -> None:
    """The public CLI rejects any authority broader or different than BRAIN_WRITE tenant scope."""
    from contextunity.core import config as core_config
    from contextunity.core import token_utils

    from contextunity.brain.core import config as brain_config
    from contextunity.brain.ingestion import publisher

    published = False

    async def capture_publication(**_kwargs: object) -> tuple[object, ...]:
        nonlocal published
        published = True
        return ()

    def verified_wrong_token(_bearer: str, _backend: TokenVerifier) -> ContextToken | None:
        return token

    monkeypatch.setattr(brain_config, "load_config", _ingestion_config)
    monkeypatch.setattr(core_config, "read_credential", _valid_credential)
    monkeypatch.setattr(token_utils, "verify_token_string", verified_wrong_token)
    monkeypatch.setattr(publisher, "publish_private_ingestion", capture_publication)

    result = CliRunner().invoke(
        app,
        [
            "publish-ingestion",
            "--assets-root",
            str(tmp_path),
            "--tenant-id",
            "tenant-a",
            "--project-id",
            "project-a",
        ],
    )

    assert result.exit_code == 1
    assert isinstance(result.exception, Exception)
    assert "exceeds or misses its authority" in str(result.exception)
    assert not published


def test_book_preprocess_uses_book_plugin_and_persists_real_pdf_chapter(tmp_path: Path) -> None:
    """Configured book preprocessing composes the production PDF parser and writer."""
    pytest.importorskip("fitz", reason="book parser extra is required for real PDF composition")
    source_dir = tmp_path / "source" / "book"
    source_dir.mkdir(parents=True)
    pdf_path = source_dir / "reader_notes.pdf"
    pdf_path.write_bytes(_pdf_with_chapter_text("A real parsed chapter"))
    config = IngestionConfig.model_validate({"paths": {"assets_folder": tmp_path}})

    output_path = preprocess_to_clean_text(
        core_cfg=BrainConfig(), config=config, only_types=["book"], workers=1
    )["book"]
    rows = _persisted_rows(output_path)

    assert [(as_str(row.get("content")), row.get("source_type")) for row in rows] == [
        ("A real parsed chapter", "book")
    ]
    assert rows[0]["metadata"] == {"book_title": "Reader Notes", "page_number": 1}


def test_qa_preprocess_with_speaker_detection_disabled_preserves_parsed_transcript(
    tmp_path: Path,
) -> None:
    """Configured QA preprocessing uses the real parser without invoking an LLM transform."""
    source_dir = tmp_path / "source" / "qa"
    source_dir.mkdir(parents=True)
    transcript = "Host: What changed?\nGuest: The public seam now has coverage."
    _ = (source_dir / "session_transcript.txt").write_text(transcript, encoding="utf-8")
    config = IngestionConfig.model_validate(
        {
            "paths": {"assets_folder": tmp_path},
            "qa": {"llm_speaker_detect_enabled": False},
        }
    )

    output_path = preprocess_to_clean_text(
        core_cfg=BrainConfig(), config=config, only_types=["qa"], workers=1
    )["qa"]
    rows = _persisted_rows(output_path)

    assert [(as_str(row.get("content")), row.get("source_type")) for row in rows] == [
        (transcript, "qa")
    ]
    assert rows[0]["metadata"] == {
        "session_title": "session",
        "source_title": "session",
    }
