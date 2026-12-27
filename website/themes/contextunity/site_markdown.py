"""Markdown conversion shared by the documentation sync scripts of the ContextUnity sites."""

from __future__ import annotations

import re
from pathlib import Path

ALERT_TITLES = {
    "NOTE": "Note",
    "TIP": "Tip",
    "IMPORTANT": "Important",
    "WARNING": "Warning",
    "CAUTION": "Caution",
}

# `[![alt](image)](target)`: a badge or image wrapped in a link.
LINKED_IMAGE_RE = re.compile(r"\[(!\[[^\]]*\]\([^)\s]+\))\]\(([^)\s]+)\)")


def strip_and_parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    raw_fm = text[4:end]
    body = text[end + 5 :]
    meta: dict[str, str] = {}
    for line in raw_fm.splitlines():
        if ":" in line and not line.startswith(" ") and not line.startswith("-"):
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, body


def infer_title(body: str, fallback: str) -> str:
    for line in body.splitlines():
        m = re.match(r"^#\s+(.+?)\s*$", line)
        if m:
            return m.group(1).strip()
    return fallback.replace("-", " ").replace("_", " ").title()


def yaml_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def convert_github_alerts(body: str) -> str:
    lines = body.splitlines()
    out: list[str] = []
    i = 0
    in_fence = False

    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            out.append(line)
            i += 1
            continue

        if not in_fence:
            m = re.match(r"^>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\](.*)$", line.strip())
            if m:
                kind = m.group(1)
                inline_rest = m.group(2).strip()
                title = inline_rest if inline_rest else ALERT_TITLES[kind]
                alert_lines: list[str] = []
                i += 1
                while i < len(lines) and lines[i].lstrip().startswith(">"):
                    stripped = re.sub(r"^>\s?", "", lines[i].lstrip())
                    alert_lines.append(stripped)
                    i += 1
                inner = "\n".join(alert_lines).strip()
                out.append(f'<div class="callout callout-{kind.lower()}">')
                out.append(f'<div class="callout-title">{title}</div>')
                if inner:
                    out.append("")
                    out.append(inner)
                    out.append("")
                out.append("</div>")
                continue

        out.append(line)
        i += 1

    return "\n".join(out) + "\n"


def rewrite_links(
    body: str,
    rel_repo_path: Path,
    *,
    repo_root: Path,
    routes: dict[str, str],
    github_blob: str,
    github_raw: str,
) -> str:
    """Point repository-relative links at site routes, and every other file at GitHub."""
    link_re = re.compile(r"(!?\[[^\[\]]*\])\(([^)\s]+)\)")

    def resolve_target(raw_target: str, *, is_image: bool = False) -> str:
        if raw_target.startswith(("http://", "https://")):
            return raw_target
        if raw_target.startswith(("mailto:", "#", "/", "data:")):
            return raw_target

        if "#" in raw_target:
            path_part, frag = raw_target.split("#", 1)
            frag_suffix = f"#{frag}"
        else:
            path_part, frag_suffix = raw_target, ""

        if not path_part:
            return raw_target

        resolved = (repo_root / rel_repo_path.parent / path_part).resolve()
        try:
            repo_rel = resolved.relative_to(repo_root)
        except ValueError:
            return raw_target

        repo_rel_str = repo_rel.as_posix()
        if repo_rel_str in routes:
            base = routes[repo_rel_str]
            if "#" in base and frag_suffix:
                return base.split("#", 1)[0] + frag_suffix
            return f"{base}{frag_suffix}"

        base_url = github_raw if is_image else github_blob
        return f"{base_url}/{repo_rel_str}{frag_suffix}"

    out_lines: list[str] = []
    in_fence = False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            out_lines.append(line)
            continue
        if in_fence:
            out_lines.append(line)
            continue
        # Rewrite the outer target of linked images first; the plain link pattern
        # cannot match an outer label that itself contains `](`.
        line = LINKED_IMAGE_RE.sub(lambda m: f"[{m.group(1)}]({resolve_target(m.group(2))})", line)
        line = link_re.sub(
            lambda m: (
                f"{m.group(1)}({resolve_target(m.group(2), is_image=m.group(1).startswith('!'))})"
            ),
            line,
        )
        out_lines.append(line)
    return "\n".join(out_lines) + "\n"


def escape_zola_shortcodes(body: str) -> str:
    if "{{" not in body and "{%" not in body:
        return body
    return body.replace("{%", "{% raw %}{%{% endraw %}").replace("{{", "{% raw %}{{{% endraw %}")
