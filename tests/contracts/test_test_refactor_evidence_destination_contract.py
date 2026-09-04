"""Static guard for retired repository-local test-refactor evidence writes."""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

_REPO_ROOT = Path(__file__).resolve().parents[2]
_WRITER_GATE_PATH = _REPO_ROOT / ".kilo/agent/run-test-writer-gates.py"
_ACTIVE_GUIDANCE_PATHS = (
    ".agents/skills/test-suite-refactor/ADDON.md",
    ".kilo/plans/1786542031711-owner-seam-test-refactor.md",
    ".kilo/agent/test-writer.md",
)
_EXTERNAL_ROOT_REQUIREMENT = re.compile(
    r"must\s+be\s+existing,\s+absolute,\s+resolved,\s+and\s+non-overlapping\s+with\s+this\s+repository"
)
_FENCE_OPEN = re.compile(r"^\s*(?P<marker>`{3,}|~{3,})(?P<info>.*)$")
_EXECUTABLE_FENCE_LANGUAGES = frozenset({"bash", "code", "console", "fish", "sh", "shell", "zsh"})
_DENY_PROSE_PREFIXES = frozenset({"avoid", "do", "don't", "never"})
_COMMAND_SEPARATORS = frozenset({";", "|", "||", "&", "&&"})
_OUTPUT_COMMANDS = frozenset({"echo", "printf"})


def _writer_gate_with_evidence_root(evidence_root: str) -> subprocess.CompletedProcess[str]:
    """Run the external-root validation before ledger parsing."""
    environment = {**os.environ, "ACDD_TEST_REFACTOR_EVIDENCE_ROOT": evidence_root}
    return subprocess.run(
        [sys.executable, str(_WRITER_GATE_PATH), "--ledger", "/tmp/unused-ledger.json"],
        cwd=_REPO_ROOT,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )


def _is_executable_fence(info: str) -> bool:
    """Recognize executable Markdown fence languages with optional attributes."""
    stripped = info.strip().lower()
    if stripped.startswith("{"):
        language = re.search(r"\.([\w+-]+)", stripped)
        return language is not None and language.group(1) in _EXECUTABLE_FENCE_LANGUAGES
    language = re.match(r"[\w+-]+", stripped)
    return language is not None and language.group() in _EXECUTABLE_FENCE_LANGUAGES


def _is_closing_fence(line: str, marker: str) -> bool:
    """Return whether line closes a fence opened by marker."""
    return re.fullmatch(rf"\s*{re.escape(marker[0])}{{{len(marker)},}}\s*", line) is not None


def _strip_inline_shell_comment(line: str) -> str:
    """Remove an unquoted shell comment while preserving quoted destinations."""
    quote: str | None = None
    escaped = False
    for index, character in enumerate(line):
        if escaped:
            escaped = False
        elif character == "\\" and quote != "'":
            escaped = True
        elif character in {"'", '"'}:
            if quote is None:
                quote = character
            elif quote == character:
                quote = None
        elif character == "#" and quote is None:
            return line[:index]
    return line


def _has_unquoted_continuation(line: str) -> bool:
    """Return whether a shell line ends in an unquoted continuation backslash."""
    trimmed = line.rstrip()
    trailing_backslashes = len(trimmed) - len(trimmed.rstrip("\\"))
    if trailing_backslashes == 0 or trailing_backslashes % 2 == 0:
        return False
    before_backslashes = trimmed[:-trailing_backslashes]
    quote: str | None = None
    escaped = False
    for character in before_backslashes:
        if escaped:
            escaped = False
        elif character == "\\" and quote != "'":
            escaped = True
        elif character in {"'", '"'}:
            if quote is None:
                quote = character
            elif quote == character:
                quote = None
    return quote is None


def _shell_tokens(command: str) -> list[str]:
    """Split one logical shell command without treating quoted output as syntax."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars="><;|&")
        lexer.whitespace_split = True
        lexer.commenters = ""
        return list(lexer)
    except ValueError:
        return []


def _is_repository_acdd_destination(value: str) -> bool:
    """Limit the guard to direct relative destinations under repository `.acdd`."""
    return re.match(r"^(?:\./)?\.acdd(?:/|$)", value) is not None


def _command_segments(tokens: list[str]) -> list[list[str]]:
    """Split shell tokens at command separators so output strings stay inert."""
    segments: list[list[str]] = [[]]
    for token in tokens:
        if token in _COMMAND_SEPARATORS:
            segments.append([])
        else:
            segments[-1].append(token)
    return [segment for segment in segments if segment]


def _segment_writes_repository_evidence(segment: list[str]) -> bool:
    """Recognize direct mkdir, redirect, and ledger writes to repository `.acdd`."""
    for index, token in enumerate(segment[:-1]):
        if token in {">", ">>"} and _is_repository_acdd_destination(segment[index + 1]):
            return True

    command = segment[0].rsplit("/", maxsplit=1)[-1]
    if command in _OUTPUT_COMMANDS:
        return False
    if command == "mkdir" and any(
        _is_repository_acdd_destination(argument) for argument in segment[1:] if not argument.startswith("-")
    ):
        return True
    for index, token in enumerate(segment):
        if token == "--ledger" and index + 1 < len(segment):
            if _is_repository_acdd_destination(segment[index + 1]):
                return True
        elif token.startswith("--ledger=") and _is_repository_acdd_destination(token.removeprefix("--ledger=")):
            return True
    return False


def _repository_evidence_writes(text: str) -> list[str]:
    """Return executable logical commands that directly write repository evidence."""
    writes: list[str] = []
    active_fence: str | None = None
    inspect_commands = False
    pending_command = ""
    for line in text.splitlines():
        if active_fence is None:
            fence = _FENCE_OPEN.match(line)
            if fence is not None:
                active_fence = fence.group("marker")
                inspect_commands = _is_executable_fence(fence.group("info"))
            continue
        if _is_closing_fence(line, active_fence):
            active_fence = None
            inspect_commands = False
            pending_command = ""
            continue
        if not inspect_commands:
            continue
        command_line = _strip_inline_shell_comment(line).strip()
        if not command_line:
            continue
        if _has_unquoted_continuation(command_line):
            pending_command = f"{pending_command} {command_line[:-1].rstrip()}".strip()
            continue
        command = f"{pending_command} {command_line}".strip()
        pending_command = ""
        tokens = _shell_tokens(command)
        if not tokens or tokens[0].lower() in _DENY_PROSE_PREFIXES:
            continue
        if any(_segment_writes_repository_evidence(segment) for segment in _command_segments(tokens)):
            writes.append(command)
    return writes


@pytest.mark.parametrize(
    ("text", "is_repository_write"),
    (
        ("```bash\nmkdir -p .acdd/artifacts/test-refactor\n```", True),
        ("```bash {.numberLines}\nmkdir -p \\\n.acdd/artifacts/test-refactor\n```", True),
        ("```shell linenums=1\npytest --collect-only > \\\n.acdd/artifacts/test-refactor/core.before.txt\n```", True),
        ("```code {.run}\nwriter-gates --ledger \\\n.acdd/artifacts/test-refactor/core.json\n```", True),
        ("```bash data-owner=core\nwriter-gates --ledger=.acdd/artifacts/test-refactor/core.json\n```", True),
        ("```bash\npytest --collect-only > '.acdd/artifacts/test-refactor/core.before.txt'\n```", True),
        (
            '```bash {.numberLines}\npytest --collect-only > "$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/core.before.txt"\n```',
            False,
        ),
        ("Do not write .acdd/artifacts/test-refactor evidence in this repository.", False),
        ("Do not mkdir -p .acdd/artifacts/test-refactor.", False),
        ("```bash\n# mkdir -p .acdd/artifacts/test-refactor\n```", False),
        ("```bash\nNever mkdir -p .acdd/artifacts/test-refactor.\n```", False),
        ("```bash\nprintf '%s\\n' 'writer-gates --ledger .acdd/artifacts/test-refactor/core.json'\n```", False),
        ("```bash\npytest --collect-only > /tmp/evidence # .acdd/artifacts/test-refactor\n```", False),
        ("```python\nmkdir -p .acdd/artifacts/test-refactor\n```", False),
        ("```python {.bash}\nmkdir -p .acdd/artifacts/test-refactor\n```", False),
    ),
)
def test_repository_evidence_write_detector_distinguishes_commands_from_policy_text(
    text: str, is_repository_write: bool
) -> None:
    """Reject executable retired destinations without rejecting external-root policy text."""
    assert bool(_repository_evidence_writes(text)) is is_repository_write


def test_active_test_refactor_guidance_has_no_repository_evidence_write_destination() -> None:
    """Active plan and writer guidance must route evidence through the admitted external root."""
    violations = {
        path: _repository_evidence_writes((_REPO_ROOT / path).read_text(encoding="utf-8"))
        for path in _ACTIVE_GUIDANCE_PATHS
    }
    assert not {path: lines for path, lines in violations.items() if lines}


def test_active_test_refactor_guidance_requires_resolved_external_evidence_root() -> None:
    """Guidance must match the gate's fail-closed external-root contract."""
    missing = [
        path
        for path in _ACTIVE_GUIDANCE_PATHS
        if _EXTERNAL_ROOT_REQUIREMENT.search((_REPO_ROOT / path).read_text(encoding="utf-8")) is None
    ]
    assert not missing


@pytest.mark.parametrize(
    ("evidence_root", "expected_message"),
    (
        (".acdd", "must be an absolute path outside the repository"),
        (str(_REPO_ROOT), "must name a directory external to the repository"),
    ),
)
def test_writer_gate_rejects_relative_and_overlapping_evidence_roots(evidence_root: str, expected_message: str) -> None:
    """The gate rejects relative repository paths and any repository overlap."""
    result = _writer_gate_with_evidence_root(evidence_root)
    assert result.returncode == 1
    assert expected_message in result.stderr
