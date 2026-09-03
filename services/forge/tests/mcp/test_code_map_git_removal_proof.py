from __future__ import annotations

from pathlib import Path

import pytest
from support.code_map_logical_relations import seed_canonical_git, write_test_file

from contextunity.forge.workspace import removal_proof
from contextunity.forge.workspace.contracts import RemovalProofRequest


def removal_request(
    *, baseline_revision: str, corpus_paths: list[str], forbidden: list[dict[str, str]]
) -> RemovalProofRequest:
    """Validate JSON-shaped removal-request fixtures at the public boundary."""
    return RemovalProofRequest.model_validate(
        {
            "baseline_revision": baseline_revision,
            "corpus_paths": corpus_paths,
            "forbidden": forbidden,
        }
    )


def test_git_removal_proof_rejects_same_suffix_decoy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    decoy = "extensions/commerce/archive/legacy/module.py"
    write_test_file(tmp_path, decoy, "")
    write_test_file(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    git = seed_canonical_git(tmp_path, monkeypatch)
    baseline = git.head
    (tmp_path / decoy).unlink()
    request = removal_request(
        baseline_revision=baseline,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    git_findings = [item for item in result.findings if item.dimension == "git"]
    assert len(git_findings) == 1
    assert git_findings[0].kind == "deletion_unproven"
    assert result.outcome == "unresolved"


def test_git_removal_dimension_supports_every_declaration_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_test_file(tmp_path, "src/pkg/legacy.py", "def removed() -> None: pass\n")
    write_test_file(tmp_path, "src/pkg/replacement.py", "def kept() -> None: pass\n")
    write_test_file(tmp_path, "src/consumer.py", "import pkg.legacy\n")
    write_test_file(
        tmp_path,
        "src/pyproject.toml",
        '[project]\nname = "demo"\n[project.scripts]\nlegacy-cli = "pkg.legacy:removed"\n'
        'new-cli = "pkg.replacement:kept"\n',
    )
    write_test_file(tmp_path, "src/settings.yaml", "legacy_key: true\nnew_key: true\n")
    git = seed_canonical_git(tmp_path, monkeypatch)
    baseline = git.head

    write_test_file(tmp_path, "src/pkg/legacy.py", "value = 1\n")
    write_test_file(tmp_path, "src/consumer.py", "import pkg.replacement\n")
    write_test_file(
        tmp_path,
        "src/pyproject.toml",
        '[project]\nname = "demo"\n[project.scripts]\nnew-cli = "pkg.replacement:kept"\n',
    )
    write_test_file(tmp_path, "src/settings.yaml", "new_key: true\n")

    cases = (
        ("symbol", "pkg.legacy.removed", "symbol:pkg.replacement.kept"),
        ("import", "pkg.legacy", "import:pkg.replacement"),
        ("entrypoint", "legacy-cli", "entrypoint:new-cli"),
        ("config", "legacy_key", "config:new_key"),
    )
    for kind, value, replacement in cases:
        request = removal_request(
            baseline_revision=baseline,
            corpus_paths=["src"],
            forbidden=[{"kind": kind, "value": value, "replacement_selector": replacement}],
        )
        result = removal_proof.prove_removal(tmp_path, request)
        assert result.outcome == "static_absence_proven", (kind, result.model_dump())
        assert all(item.status == "passed" for item in result.dimensions)


@pytest.mark.parametrize("malformed_generation", ["baseline", "current"])
@pytest.mark.parametrize("declaration_format", ["pyproject.toml", "setup.cfg"])
def test_entrypoint_removal_proof_fails_closed_on_malformed_declaration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    malformed_generation: str,
    declaration_format: str,
) -> None:
    write_test_file(
        tmp_path,
        "src/pyproject.toml",
        '[project.scripts]\nlegacy-cli = "pkg.legacy:main"\nnew-cli = "pkg.new:main"\n',
    )
    broken_relative = f"src/broken/{declaration_format}"
    malformed = (
        "[project.scripts\n"
        if declaration_format == "pyproject.toml"
        else "[options.entry_points\n"
    )
    if malformed_generation == "baseline":
        write_test_file(tmp_path, broken_relative, malformed)
    git = seed_canonical_git(tmp_path, monkeypatch)
    baseline = git.head
    write_test_file(
        tmp_path,
        "src/pyproject.toml",
        '[project.scripts]\nnew-cli = "pkg.new:main"\n',
    )
    broken = tmp_path / broken_relative
    if malformed_generation == "baseline":
        broken.unlink()
    else:
        write_test_file(tmp_path, broken_relative, malformed)

    result = removal_proof.prove_removal(
        tmp_path,
        removal_request(
            baseline_revision=baseline,
            corpus_paths=["src"],
            forbidden=[
                {
                    "kind": "entrypoint",
                    "value": "legacy-cli",
                    "replacement_selector": "entrypoint:new-cli",
                }
            ],
        ),
    )

    assert result.outcome == "incomplete_corpus"
    assert result.parse_failed_count > 0
