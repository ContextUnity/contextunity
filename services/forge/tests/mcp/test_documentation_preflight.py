from pathlib import Path

import pytest
from contextunity.core.exceptions import ConfigurationError

from contextunity.forge.config import ForgeConfig
from contextunity.forge.documentation import preflight


def _config(tmp_path: Path, roots: tuple[str, ...]) -> ForgeConfig:
    monorepo = tmp_path / "contextunity"
    monorepo.mkdir(exist_ok=True)
    return ForgeConfig(
        monorepo_root=str(monorepo),
        workspace_root=str(tmp_path),
        librarian_roots=roots,
        librarian_max_file_bytes=16_384,
    )


def test_cutover_preflight_rediscovers_and_normalizes_configured_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config(tmp_path, ("contextunity/docs",))
    docs = config.monorepo_path / "docs"
    docs.mkdir()
    (docs / "guide.md").write_text("## Guide\n\nCanonical content.\n", encoding="utf-8")
    monkeypatch.setattr(preflight, "get_config", lambda: config)

    assert preflight.run_document_cutover_preflight() == (1, 1)


@pytest.mark.parametrize(
    "roots",
    [(), ("contextunity/missing",), ("contextunity/empty",), ("../planner",)],
)
def test_cutover_preflight_rejects_unprovable_source_roots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    roots: tuple[str, ...],
) -> None:
    config = _config(tmp_path, roots)
    if roots == ("contextunity/empty",):
        (config.monorepo_path / "empty").mkdir()
    monkeypatch.setattr(preflight, "get_config", lambda: config)

    with pytest.raises(ConfigurationError):
        preflight.run_document_cutover_preflight()


def test_cutover_preflight_rejects_source_changed_while_normalizing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config(tmp_path, ("contextunity/docs",))
    docs = config.monorepo_path / "docs"
    docs.mkdir()
    source = docs / "guide.md"
    source.write_text("# First\n", encoding="utf-8")
    monkeypatch.setattr(preflight, "get_config", lambda: config)
    original_read = preflight.read_document_source_bytes
    reads = 0

    def changing_read(root: Path, source_path: str, *, max_file_bytes: int) -> bytes:
        nonlocal reads
        reads += 1
        if reads == 2:
            source.write_text("# Changed\n", encoding="utf-8")
        return original_read(root, source_path, max_file_bytes=max_file_bytes)

    monkeypatch.setattr(preflight, "read_document_source_bytes", changing_read)

    with pytest.raises(ConfigurationError, match="changed during preflight"):
        preflight.run_document_cutover_preflight()


def test_cutover_preflight_rejects_symlinked_source_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = _config(tmp_path, ("contextunity/docs",))
    target = tmp_path / "real-docs"
    target.mkdir()
    (config.monorepo_path / "docs").symlink_to(target, target_is_directory=True)
    monkeypatch.setattr(preflight, "get_config", lambda: config)

    with pytest.raises(ConfigurationError):
        preflight.run_document_cutover_preflight()
