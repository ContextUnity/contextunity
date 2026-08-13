"""Fixed-argv producer for a provenance-bound static-removal artifact."""

import argparse
import hashlib
import json
import os
import secrets
import stat
import sys
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError

from contextunity.forge.workspace.contracts import RemovalProofRequest
from contextunity.forge.workspace.exceptions import LocalEvidenceError
from contextunity.forge.workspace.removal_proof import prove_removal

_SAFE_OS = os

STATIC_PRODUCER_ARGV = [
    "uv",
    "run",
    "python",
    "-m",
    "contextunity.forge.workspace.removal_proof_cli",
    "--workspace-root",
    ".",
    "--output",
    ".acdd/artifacts/cu488.static-removal.json",
]
_REQUIRED_DECLARATION = {
    "schema": "contextunity.removal-proof-declaration/v1",
    "baseline_revision": "b822abc632818a43412a29aedb4d0e1682d51b2a",
    "corpus_paths": ["extensions/commerce"],
    "forbidden": [
        {
            "kind": "module_path",
            "value": "contextunity.commerce.catalogue.admin.py",
            "replacement_selector": "module:contextunity.commerce.catalogue.admin",
        },
        {
            "kind": "module_path",
            "value": "contextunity.commerce.harvester.utils.py",
            "replacement_selector": "module:contextunity.commerce.harvester.utils",
        },
        {
            "kind": "module_path",
            "value": "contextunity.commerce.mcp.tools.matching.py",
            "replacement_selector": "module:contextunity.commerce.mcp.tools.matching",
        },
        {
            "kind": "module_path",
            "value": "contextunity.commerce.mcp.tools.products.py",
            "replacement_selector": "module:contextunity.commerce.mcp.tools.products",
        },
        {
            "kind": "module_path",
            "value": "contextunity.commerce.mcp.tools.suppliers.py",
            "replacement_selector": "module:contextunity.commerce.mcp.tools.suppliers",
        },
    ],
}


class StaticRemovalProducerError(RuntimeError):
    """The pinned manifest, proof, or publication is invalid."""


class _Declaration(RemovalProofRequest):
    schema_name: Literal["contextunity.removal-proof-declaration/v1"] = Field(alias="schema")


def argv_sha256(argv: list[str]) -> str:
    encoded = json.dumps(argv, ensure_ascii=False, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def file_sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _fsync_file(descriptor: int) -> None:
    os.fsync(descriptor)


def _fsync_directory(descriptor: int) -> None:
    os.fsync(descriptor)


def declaration_sha256() -> str:
    encoded = json.dumps(
        _REQUIRED_DECLARATION,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def pinned_manifest() -> RemovalProofRequest:
    try:
        declaration = _Declaration.model_validate(_REQUIRED_DECLARATION)
    except ValidationError as error:
        raise StaticRemovalProducerError("pinned removal declaration is invalid") from error
    return RemovalProofRequest(
        baseline_revision=declaration.baseline_revision,
        corpus_paths=declaration.corpus_paths,
        forbidden=declaration.forbidden,
    )


def checkout_output_path(root: Path, output: Path) -> tuple[Path, tuple[str, ...]]:
    """Return a checkout-local output path without trusting parent symlinks."""
    root = root.resolve(strict=True)
    candidate = output if output.is_absolute() else root / output
    try:
        relative = candidate.relative_to(root)
        if not relative.parts or any(part == ".." for part in relative.parts):
            raise ValueError
        candidate.resolve(strict=False).relative_to(root)
    except (OSError, ValueError) as error:
        raise StaticRemovalProducerError("acceptance artifact escapes the checkout") from error
    return candidate, relative.parts


def _open_output_directory(root: Path, parents: tuple[str, ...]) -> int:
    descriptor = os.open(
        root,
        os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0),
    )
    try:
        for component in parents:
            try:
                child = os.open(
                    component,
                    os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0),
                    dir_fd=descriptor,
                )
            except FileNotFoundError:
                os.mkdir(component, mode=0o700, dir_fd=descriptor)
                child = os.open(
                    component,
                    os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0),
                    dir_fd=descriptor,
                )
            os.close(descriptor)
            descriptor = child
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def atomic_json(root: Path, path: Path, payload: dict[str, object]) -> None:
    _, parts = checkout_output_path(root, path)
    parent = _open_output_directory(root.resolve(strict=True), parts[:-1])
    temporary: str | None = None
    backup: str | None = None
    descriptor: int | None = None
    temporary_identity: tuple[int, int] | None = None
    published = False
    try:
        for _ in range(128):
            temporary = f".{parts[-1]}.{secrets.token_hex(16)}"
            try:
                descriptor = _SAFE_OS.open(
                    temporary,
                    _SAFE_OS.O_WRONLY | _SAFE_OS.O_CREAT | _SAFE_OS.O_EXCL,
                    0o600,
                    dir_fd=parent,
                )
                break
            except FileExistsError:
                continue
        if descriptor is None or temporary is None:
            raise StaticRemovalProducerError("could not reserve acceptance artifact")
        with _SAFE_OS.fdopen(descriptor, "w", encoding="utf-8") as handle:
            descriptor = None
            json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
            handle.write("\n")
            handle.flush()
            _fsync_file(handle.fileno())
            file_stat = _SAFE_OS.fstat(handle.fileno())
            temporary_identity = (file_stat.st_dev, file_stat.st_ino)
        try:
            existing = _SAFE_OS.open(
                parts[-1],
                _SAFE_OS.O_RDONLY | getattr(_SAFE_OS, "O_NOFOLLOW", 0),
                dir_fd=parent,
            )
        except FileNotFoundError:
            pass
        else:
            try:
                if not stat.S_ISREG(_SAFE_OS.fstat(existing).st_mode):
                    raise StaticRemovalProducerError("acceptance artifact is not a regular file")
                for _ in range(128):
                    backup = f".{parts[-1]}.{secrets.token_hex(16)}.previous"
                    try:
                        _SAFE_OS.link(
                            parts[-1],
                            backup,
                            src_dir_fd=parent,
                            dst_dir_fd=parent,
                            follow_symlinks=False,
                        )
                        break
                    except FileExistsError:
                        continue
                if backup is None:
                    raise StaticRemovalProducerError("could not preserve acceptance artifact")
            finally:
                _SAFE_OS.close(existing)
        _SAFE_OS.replace(temporary, parts[-1], src_dir_fd=parent, dst_dir_fd=parent)
        published = True
        published_descriptor = _SAFE_OS.open(
            parts[-1],
            _SAFE_OS.O_RDONLY | getattr(_SAFE_OS, "O_NOFOLLOW", 0),
            dir_fd=parent,
        )
        try:
            published_stat = _SAFE_OS.fstat(published_descriptor)
            if temporary_identity != (published_stat.st_dev, published_stat.st_ino):
                raise StaticRemovalProducerError("acceptance artifact changed during publication")
        finally:
            _SAFE_OS.close(published_descriptor)
        _fsync_directory(parent)
    except BaseException:
        if published:
            try:
                if backup is None:
                    _SAFE_OS.unlink(parts[-1], dir_fd=parent)
                else:
                    _SAFE_OS.replace(backup, parts[-1], src_dir_fd=parent, dst_dir_fd=parent)
                    backup = None
                _fsync_directory(parent)
            except OSError as restore_error:
                raise StaticRemovalProducerError(
                    "could not restore acceptance artifact"
                ) from restore_error
        raise
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if temporary is not None:
            try:
                _SAFE_OS.unlink(temporary, dir_fd=parent)
            except FileNotFoundError:
                pass
            else:
                _fsync_directory(parent)
        if backup is not None:
            try:
                _SAFE_OS.unlink(backup, dir_fd=parent)
            except FileNotFoundError:
                pass
        os.close(parent)


def main(cli_argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CU-488 static-removal producer")
    parser.add_argument("--workspace-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    raw = list(cli_argv) if cli_argv is not None else None
    args = parser.parse_args(raw)
    invoked = [*STATIC_PRODUCER_ARGV[:5], *(raw if raw is not None else sys.argv[1:])]
    try:
        workspace_root = args.workspace_root.resolve(strict=True)
        checkout_output_path(workspace_root, args.output)
        if invoked != STATIC_PRODUCER_ARGV:
            raise StaticRemovalProducerError("invoked argv differs from pinned argv")
        manifest_sha256 = declaration_sha256()
        request = pinned_manifest()
        result = prove_removal(workspace_root, request)
        result_payload: dict[str, object] = result.model_dump(mode="json")
        result_payload["schema"] = "contextunity.removal-proof/v1"
        if result_payload.get("outcome") != "static_absence_proven":
            raise StaticRemovalProducerError("static removal proof is not clean")
        artifact: dict[str, object] = {
            "schema": "contextunity.removal-proof-artifact/v1",
            "producer_check_id": "build/v1.cu488-static-removal",
            "producer_argv_sha256": argv_sha256(STATIC_PRODUCER_ARGV),
            "manifest_sha256": manifest_sha256,
            "result": result_payload,
        }
        atomic_json(workspace_root, args.output, artifact)
        return 0
    except (OSError, LocalEvidenceError, StaticRemovalProducerError) as error:
        print(f"removal_proof_cli: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
