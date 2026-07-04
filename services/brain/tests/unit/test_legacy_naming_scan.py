"""Code-scan guard: pre-CP-1 physical table names must not reappear outside
the recorded preflight-rename / migration / quarantine locations.

Milestone 07 (BrainCell canonical namespace proof, `planner/roadmap/phase-01/
phase-01.md` §1.8): "public docs, SDK additions, storage code, migrations, and
new tests use BrainCell / cells directly. Legacy names may appear only inside
the one canonical migration and its reverse-local recovery note."

This scans ``services/*/src`` and ``packages/*/src`` for the five *unambiguous*
legacy table names — ones with no legitimate unrelated meaning, unlike
``agent_traces`` (collides with the still-current "Trace" RPC family, e.g.
``AdminSearchTraces``) or ``taxonomy_path`` (collides with an unrelated
Router/RAG filesystem-path parameter for loading ``taxonomy.json``). Those two
were manually triaged during milestone 07 (2026-07-04): every existing hit was
a false positive unrelated to the renamed DB column/table, so they are
intentionally excluded from the automated regex here rather than producing
permanent noise.
"""

from __future__ import annotations

from pathlib import Path

import pytest

# Table names with no legitimate unrelated meaning in this codebase — any
# occurrence outside ALLOWED_FILES is either new legacy-naming debt or an
# accidental regression of the preflight rename.
LEGACY_TABLE_NAMES = (
    "knowledge_nodes",
    "knowledge_edges",
    "knowledge_aliases",
    "blackboard_records",
    "agent_experiences",
)

# Relative-to-repo-root paths where legacy names are expected and allowed:
# the preflight rename functions themselves (which must literally spell out
# the old names to rename them), the frozen historical Alembic migration, and
# generated gRPC stubs are excluded from the source naming scan.
ALLOWED_RELATIVE_PATHS = (
    "services/brain/src/contextunity/brain/storage/postgres/schema.py",
    "services/brain/src/contextunity/brain/storage/sqlite/schema.py",
)
ALLOWED_PATH_PREFIXES = ("services/brain/migrations/versions/",)

# Documentation files/dirs whose entire purpose is recording the legacy <->
# canonical mapping (naming history, not live examples) — the documented
# exception, not debt. Everything else under docs/ and website/src/content/
# docs/ is expected to be 100% clean: this is exactly the gap a prior review
# found (website/src/content/docs/{view/analytics,view/mcp,core/security-scope}.md
# and docs/runbooks/{brain-diagnostics,view-operations}.md still had legacy
# names — the original version of this test only scanned services/*/src and
# packages/*/src, never docs/ or website/, 2026-07-04).
ALLOWED_DOC_RELATIVE_PATHS = (
    "docs/architecture/source_authority.md",
    "docs/architecture/legacy_to_canonical_bridge.md",
    "docs/naming/rejected_terms.md",
    "docs/phase1_storage_reset_handoff.md",
)
# Derived/frozen doc bundles: compiled from other docs (contextunity-llm-context)
# or a static manual export snapshot (chatgpt-project-upload) — not a source of
# truth to lint directly. If the *source* docs are clean, regenerating these
# bundles (scripts/collect-llm-context.sh) makes them clean too.
ALLOWED_DOC_PATH_PREFIXES = (
    "docs/contextunity-llm-context/",
    "docs/chatgpt-project-upload/",
)


def _repo_root() -> Path:
    # services/brain/tests/unit/test_legacy_naming_scan.py -> repo root
    return Path(__file__).resolve().parents[4]


def _is_allowed(rel_path: str) -> bool:
    if rel_path in ALLOWED_RELATIVE_PATHS:
        return True
    return any(rel_path.startswith(prefix) for prefix in ALLOWED_PATH_PREFIXES)


def _is_doc_allowed(rel_path: str) -> bool:
    if rel_path in ALLOWED_DOC_RELATIVE_PATHS:
        return True
    return any(rel_path.startswith(prefix) for prefix in ALLOWED_DOC_PATH_PREFIXES)


def _find_violations(files: list[Path], root: Path, allowed: object) -> list[str]:
    violations: list[str] = []
    for file_path in files:
        rel_path = str(file_path.relative_to(root))
        if allowed(rel_path):
            continue
        text = file_path.read_text(encoding="utf-8")
        for legacy in LEGACY_TABLE_NAMES:
            if legacy in text:
                for lineno, line in enumerate(text.splitlines(), start=1):
                    if legacy in line:
                        violations.append(f"{rel_path}:{lineno}: {legacy!r} — {line.strip()}")
    return violations


def _scan_source_tree() -> list[str]:
    root = _repo_root()
    files = [
        py_file
        for base in ("services", "packages")
        for py_file in (root / base).glob("*/src/**/*.py")
    ]
    return _find_violations(files, root, _is_allowed)


def _scan_docs_tree() -> list[str]:
    root = _repo_root()
    files = list((root / "docs").glob("**/*.md"))
    files += list((root / "website" / "src" / "content" / "docs").glob("**/*.md"))
    files += list((root / "website" / "src" / "content" / "docs").glob("**/*.mdx"))
    return _find_violations(files, root, _is_doc_allowed)


class TestLegacyNamingScan:
    def test_no_legacy_table_names_outside_preflight_and_migrations(self):
        violations = _scan_source_tree()
        assert not violations, (
            "Found legacy physical table name(s) outside the preflight rename "
            "functions and the frozen migration (planner/roadmap/phase-01/"
            "phase-01.md §1.8 — legacy names may appear only there):\n" + "\n".join(violations)
        )

    def test_no_legacy_table_names_in_docs_or_website(self):
        violations = _scan_docs_tree()
        assert not violations, (
            "Found legacy physical table name(s) in docs/ or website/src/content/"
            "docs/ outside the recorded naming-history documents (phase-01 §1.8 — "
            "public docs must use canonical names):\n" + "\n".join(violations)
        )

    def test_scan_actually_covers_files(self):
        """Guard the guard: if the glob pattern ever stops matching anything
        (e.g. a src-layout change), the main test above would pass vacuously
        and silently stop protecting anything."""
        root = _repo_root()
        count = sum(
            1 for base in ("services", "packages") for _ in (root / base).glob("*/src/**/*.py")
        )
        assert count > 100, (
            f"Expected to scan >100 source files, found {count} — check the glob pattern"
        )

    def test_docs_scan_actually_covers_files(self):
        root = _repo_root()
        count = len(list((root / "docs").glob("**/*.md")))
        count += len(list((root / "website" / "src" / "content" / "docs").glob("**/*.md")))
        assert count > 50, f"Expected to scan >50 doc files, found {count} — check the glob pattern"

    def test_allowed_paths_actually_exist(self):
        """Guard against the allowlist silently going stale (e.g. after a
        future file move) and hiding a real regression."""
        root = _repo_root()
        for rel_path in ALLOWED_RELATIVE_PATHS + ALLOWED_DOC_RELATIVE_PATHS:
            assert (root / rel_path).is_file(), f"Allowlisted path no longer exists: {rel_path}"


if __name__ == "__main__":
    import sys

    sys.exit(pytest.main([__file__, "-v"]))
