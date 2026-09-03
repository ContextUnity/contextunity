"""Public filesystem-boundary contracts for ``FileConnector``."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.sdk.contextunit import ContextUnit

from contextunity.router.modules.connectors.file import FileConnector


async def _collect_units(connector: FileConnector) -> list[ContextUnit]:
    return [unit async for unit in connector.connect()]


@pytest.mark.asyncio
async def test_recursively_yields_files_and_filters_non_files(tmp_path: Path) -> None:
    (tmp_path / "first.txt").write_bytes(b"first")
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "second.txt").write_bytes(b"second")
    (tmp_path / "directory-only").mkdir()

    units = await _collect_units(FileConnector(root=tmp_path))

    assert [unit.payload["data"] for unit in units] == [b"first", b"second"]
    assert [unit.modality for unit in units] == ["binary", "binary"]


@pytest.mark.parametrize("root_case", ["absolute", "parent"])
def test_out_of_root_roots_are_rejected(
    tmp_path: Path, root_case: Literal["absolute", "parent"]
) -> None:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    outside = tmp_path / "outside"
    outside.write_bytes(b"must-not-change")
    root = outside.resolve() if root_case == "absolute" else sandbox / ".." / "outside"
    connector: FileConnector | None = None

    with pytest.raises(SecurityError):
        connector = FileConnector(root=root, allowed_root=sandbox)

    # A denied constructor grants no public iterator to the client.
    assert connector is None
    assert outside.read_bytes() == b"must-not-change"


@pytest.mark.asyncio
async def test_skips_symlinks_targeting_outside_boundary(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_bytes(b"secret")

    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    (sandbox / "safe.txt").write_bytes(b"safe")
    (sandbox / "escape.txt").symlink_to(secret)

    units = await _collect_units(FileConnector(root=sandbox))

    assert [unit.payload["data"] for unit in units] == [b"safe"]


@pytest.mark.asyncio
async def test_yields_symlinks_targeting_inside_boundary(tmp_path: Path) -> None:
    target = tmp_path / "data.txt"
    target.write_bytes(b"inside")
    (tmp_path / "alias.txt").symlink_to(target)

    units = await _collect_units(FileConnector(root=tmp_path))

    assert [unit.payload["data"] for unit in units] == [b"inside", b"inside"]


pytestmark = pytest.mark.ordinary
