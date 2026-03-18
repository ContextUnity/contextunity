"""ContextUnit Protocol Conformance — Static Analysis Test.

This test scans ALL production Python files across the monorepo and external
projects for violations of the ContextUnit Protocol:

    ❌ FORBIDDEN: context_unit_pb2.ContextUnit(...) in production code
    ✅ REQUIRED:  ContextUnit(...) from contextcore (Pydantic) + .to_protobuf()

Only two narrow exceptions are recognized:
  1. Protobuf layer tests that verify *proto compilation* (field existence)
  2. ContextUnit.to_protobuf(context_unit_pb2) — the only correct way to produce pb2

See: plans/unity/audit_contextunit_conformance.md

Run:
    uv run pytest tests/test_contextunit_conformance.py -v
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

# ── Paths ────────────────────────────────────────────────────────

MONOREPO_ROOT = Path(__file__).resolve().parent.parent
SERVICES_DIR = MONOREPO_ROOT / "services"

# External projects to scan (optional — configure via CU_EXTERNAL_SCAN_DIRS env var)
# Format: colon-separated absolute paths, e.g.:
#   CU_EXTERNAL_SCAN_DIRS=/home/user/Projects/cu-projects/myproject/src:/home/user/Projects/cu-projects/other/src
_ext_dirs_env = os.environ.get("CU_EXTERNAL_SCAN_DIRS", "")
EXTERNAL_PROJECTS = [Path(p) for p in _ext_dirs_env.split(":") if p.strip() and Path(p.strip()).exists()]

# Files that are ALLOWED to use raw pb2 constructors.
# These are proto layer tests that verify protobuf field structure,
# or the SDK bridge that implements to_protobuf/from_protobuf_bytes.
ALLOWED_RAW_PB2_FILES = {
    # Tests verifying proto compilation (field existence checks)
    "services/contextcore/tests/test_protobuf.py",
    "services/contextrouter/tests/unit/test_service_contracts.py",
    # SDK bridge: Pydantic ↔ protobuf (to_protobuf, from_protobuf_bytes)
    "services/contextcore/src/contextcore/sdk/context_unit.py",
}

# Directories to skip
SKIP_DIRS = {"__pycache__", ".venv", ".git", "node_modules", ".mypy_cache", ".ruff_cache"}

# Directories where provenance is not enforced (examples, tests, docstrings)
PROVENANCE_EXEMPT_DIRS = {"examples", "tests"}


# ── Patterns ─────────────────────────────────────────────────────

# Pattern: raw protobuf constructor (forbidden in production code)
RAW_PB2_CONSTRUCTOR = re.compile(
    r"""
    (?<!\.to_protobuf\()        # NOT after .to_protobuf(
    (?<!from\s)                 # NOT in import statements
    context_unit_pb2            # module reference
    \.ContextUnit\(             # constructor call
    """,
    re.VERBOSE,
)

# Pattern: .payload.update( — direct protobuf mutation
PAYLOAD_UPDATE = re.compile(r"\.payload\.update\(")

# Pattern: .security.read.append( or .security.write.append(
SECURITY_APPEND = re.compile(r"\.security\.(read|write)\.append\(")

# Pattern: MessageToDict(unit.payload) or MessageToDict(resp.payload) — raw pb2 parsing
RAW_MESSAGE_TO_DICT = re.compile(r"MessageToDict\(\w+\.(payload|security)\)")


# ── Helpers ──────────────────────────────────────────────────────


def _is_allowed(filepath: Path) -> bool:
    """Check if a file is in the allowed exceptions list."""
    try:
        rel = str(filepath.relative_to(MONOREPO_ROOT))
    except ValueError:
        # External project — not in allowed list
        return False
    return rel in ALLOWED_RAW_PB2_FILES


def _is_test_or_example(filepath: Path) -> bool:
    """Check if file is in a test or example directory, or is a test file."""
    parts = filepath.parts
    if any(d in parts for d in PROVENANCE_EXEMPT_DIRS):
        return True
    # Django convention: tests.py inside app dir, test_*.py anywhere
    name = filepath.name
    return name == "tests.py" or name.startswith("test_") or name == "conftest.py"


def _collect_python_files(*roots: Path) -> list[Path]:
    """Collect all .py files from given roots, excluding skip dirs."""
    files = []
    for root in roots:
        if not root.exists():
            continue
        for py_file in root.rglob("*.py"):
            # Skip unwanted directories
            parts = py_file.parts
            if any(skip in parts for skip in SKIP_DIRS):
                continue
            # Skip generated protobuf stubs
            if py_file.name.endswith("_pb2.py") or py_file.name.endswith("_pb2_grpc.py"):
                continue
            files.append(py_file)
    return sorted(files)


def _scan_file(filepath: Path, pattern: re.Pattern, label: str) -> list[str]:
    """Scan a file for pattern violations, return list of violation descriptions."""
    violations = []
    try:
        content = filepath.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return violations

    for i, line in enumerate(content.splitlines(), 1):
        # Skip comments and docstrings
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if pattern.search(line):
            violations.append(
                f"  {filepath}:{i}: {label}\n    → {stripped}\n    See: plans/unity/audit_contextunit_conformance.md"
            )
    return violations


# ── Tests ────────────────────────────────────────────────────────


class TestContextUnitProtocolConformance:
    """Enforce: ALL gRPC interactions MUST use Pydantic ContextUnit.

    This is the single, inviolable directive for the ContextUnity ecosystem.

    ❌ FORBIDDEN:
        - context_unit_pb2.ContextUnit(...) — raw protobuf constructor
        - unit.payload.update({...}) — raw protobuf mutation
        - unit.security.read.append(...) — raw protobuf mutation
        - MessageToDict(resp.payload) — raw protobuf parsing

    ✅ REQUIRED:
        - ContextUnit(payload={...}, provenance=[...]) — Pydantic constructor
        - unit.to_protobuf(context_unit_pb2) — serialize for gRPC
        - ContextUnit.from_protobuf(resp) — parse gRPC response

    Documentation: plans/unity/audit_contextunit_conformance.md
    """

    @pytest.fixture(autouse=True)
    def _collect_files(self):
        """Collect all production Python files."""
        self.monorepo_files = _collect_python_files(SERVICES_DIR)
        self.external_files = _collect_python_files(*EXTERNAL_PROJECTS)
        self.all_files = self.monorepo_files + self.external_files

    def test_no_raw_pb2_constructors_in_production(self):
        """No production file may use context_unit_pb2.ContextUnit() directly.

        The only allowed path is: ContextUnit(...).to_protobuf(context_unit_pb2)

        Exceptions:
        - Proto compilation tests that verify field existence
        """
        violations = []

        for filepath in self.all_files:
            if _is_allowed(filepath):
                continue
            violations.extend(_scan_file(filepath, RAW_PB2_CONSTRUCTOR, "RAW_PB2_CONSTRUCTOR"))

        if violations:
            msg = (
                f"\n\n{'=' * 72}\n"
                f"❌ ContextUnit Protocol Violation: {len(violations)} raw pb2 constructor(s) found\n"
                f"{'=' * 72}\n\n"
                f"RULE: ALL gRPC interactions MUST go through Pydantic ContextUnit.\n"
                f"NEVER construct context_unit_pb2.ContextUnit() directly.\n\n"
                f"CORRECT PATTERN:\n"
                f"  from contextcore import ContextUnit, context_unit_pb2\n"
                f'  unit = ContextUnit(payload={{...}}, provenance=["service:action"])\n'
                f"  pb = unit.to_protobuf(context_unit_pb2)\n\n"
                f"VIOLATIONS:\n" + "\n".join(violations) + "\n"
            )
            pytest.fail(msg)

    def test_no_raw_payload_update(self):
        """No production file may mutate payload via .payload.update().

        This pattern indicates raw protobuf mutation instead of
        constructing a Pydantic ContextUnit with payload= kwarg.
        """
        violations = []

        for filepath in self.all_files:
            if _is_allowed(filepath):
                continue
            violations.extend(_scan_file(filepath, PAYLOAD_UPDATE, "RAW_PAYLOAD_UPDATE"))

        if violations:
            msg = (
                f"\n\n{'=' * 72}\n"
                f"❌ ContextUnit Protocol Violation: {len(violations)} raw .payload.update() found\n"
                f"{'=' * 72}\n\n"
                f"RULE: Never mutate protobuf fields directly.\n"
                f"Use Pydantic ContextUnit(payload={{...}}) instead.\n\n"
                f"VIOLATIONS:\n" + "\n".join(violations) + "\n"
            )
            pytest.fail(msg)

    def test_no_raw_security_append(self):
        """No production file may mutate security via .security.read/write.append().

        Use SecurityScopes(read=[...], write=[...]) in ContextUnit constructor.
        """
        violations = []

        for filepath in self.all_files:
            violations.extend(_scan_file(filepath, SECURITY_APPEND, "RAW_SECURITY_APPEND"))

        if violations:
            msg = (
                f"\n\n{'=' * 72}\n"
                f"❌ ContextUnit Protocol Violation: {len(violations)} raw .security.append() found\n"
                f"{'=' * 72}\n\n"
                f"RULE: Never mutate security scopes directly on protobuf.\n"
                f"Use SecurityScopes(read=[...], write=[...]) in ContextUnit constructor.\n\n"
                f"VIOLATIONS:\n" + "\n".join(violations) + "\n"
            )
            pytest.fail(msg)

    def test_all_contextunit_constructors_have_provenance(self):
        """Every ContextUnit() constructor MUST include provenance=[...].

        Provenance is the data journey label. Without it, the unit is untraceable.
        """
        # Pattern: ContextUnit( that is NOT followed by provenance= within 10 lines
        violations = []

        for filepath in self.all_files:
            if _is_allowed(filepath):
                continue
            try:
                content = filepath.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue

            lines = content.splitlines()
            in_docstring = False
            i = 0
            while i < len(lines):
                line = lines[i]
                stripped = line.strip()

                # Track docstring state
                if '"""' in stripped or "'''" in stripped:
                    quote = '"""' if '"""' in stripped else "'''"
                    count = stripped.count(quote)
                    if count == 1:
                        in_docstring = not in_docstring
                    # If count >= 2, it's a single-line docstring (open+close)

                if in_docstring:
                    i += 1
                    continue

                if stripped.startswith("#"):
                    i += 1
                    continue

                # Check for ContextUnit( — but NOT context_unit_pb2.ContextUnit
                # and NOT ContextUnit.from_protobuf
                if "ContextUnit(" in line and "pb2.ContextUnit" not in line and ".from_protobuf" not in line:
                    # Skip test/example files for provenance checks
                    if _is_test_or_example(filepath):
                        break  # Skip entire file
                    # Look ahead up to 50 lines for provenance=
                    block = "\n".join(lines[i : i + 50])
                    has_provenance = "provenance=" in block or "provenance =" in block

                    # If ContextUnit(**kwargs), also look BACK up to 30 lines
                    # for provenance being set in the kwargs dict
                    if not has_provenance and "**" in line:
                        lookback = "\n".join(lines[max(0, i - 30) : i + 1])
                        has_provenance = "provenance" in lookback

                    if not has_provenance:
                        # Check if this is an import or type hint
                        if "import" in line or "isinstance" in line or "Type[" in line or "docstring" in line.lower():
                            i += 1
                            continue
                        # Check if it's a comment
                        if stripped.startswith("#") or stripped.startswith('"""') or stripped.startswith("'''"):
                            i += 1
                            continue
                        violations.append(
                            f"  {filepath}:{i + 1}: MISSING_PROVENANCE\n"
                            f"    → {stripped}\n"
                            f'    Every ContextUnit MUST have provenance=["service:action"]'
                        )
                i += 1

        if violations:
            msg = (
                f"\n\n{'=' * 72}\n"
                f"⚠️ ContextUnit Provenance Gap: {len(violations)} constructor(s) without provenance\n"
                f"{'=' * 72}\n\n"
                f'RULE: Every ContextUnit() MUST include provenance=["service:action"].\n'
                f"Provenance tracks the data journey through the system.\n\n"
                f"CORRECT PATTERN:\n"
                f"  unit = ContextUnit(\n"
                f"      payload={{...}},\n"
                f'      provenance=["service:action"],\n'
                f"  )\n\n"
                f"GAPS:\n" + "\n".join(violations) + "\n"
            )
            # This is a warning, not a hard failure (some edge cases exist)
            pytest.fail(msg)


class TestContextUnitProtocolDocumented:
    """Verify the protocol documentation and rules exist."""

    def test_audit_document_exists(self):
        """The conformance audit document must exist."""
        audit = MONOREPO_ROOT / "plans" / "unity" / "audit_contextunit_conformance.md"
        assert audit.exists(), (
            "Missing: plans/unity/audit_contextunit_conformance.md\n"
            "This document defines the ContextUnit Protocol conformance standard."
        )

    def test_contextunit_protocol_doc_exists(self):
        """The ContextUnit protocol standard must be documented."""
        audit = MONOREPO_ROOT / "plans" / "unity" / "audit_contextunit_conformance.md"
        content = audit.read_text()
        assert "Pydantic ContextUnit" in content, (
            "The audit document must mention 'Pydantic ContextUnit' as the standard."
        )
        assert "FORBIDDEN" in content or "Anti-Pattern" in content, (
            "The audit document must explicitly forbid raw pb2 construction."
        )

    def test_contextunit_skill_exists(self):
        """The ContextCore skill must exist."""
        skill = MONOREPO_ROOT / ".agent" / "skills" / "contextcore" / "SKILL.md"
        assert skill.exists(), (
            "Missing: .agent/skills/contextcore/SKILL.md\n"
            "This skill defines the ContextUnit protocol and service contracts."
        )


"""
test_no_raw_pb2_constructors_in_production,
test_no_raw_payload_update,
test_no_raw_security_append,
test_all_contextunit_constructors_have_provenance,
test_audit_document_exists,
test_contextcore_rules_document_exists,
test_contextunit_skill_exists,
"""
