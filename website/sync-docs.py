#!/usr/bin/env python3
"""Assemble the human-oriented Zola documentation tree in content/docs/.

Reads live canonical Markdown docs from ContextUnity (`CU_DOCS_REPO_ROOT` or
the parent repository) and curated guides from `pages/*.md.in`, organizing them
into 5 top-level sections:
  1. Getting Started (/docs/getting-started/)
  2. Core Services   (/docs/services/)
  3. Architecture    (/docs/architecture/)
  4. ADRs            (/docs/adr/)
  5. Roadmap         (/docs/roadmap/)
"""

from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SITE_DIR / "themes" / "contextunity"))
from site_markdown import (  # noqa: E402
    convert_github_alerts,
    escape_zola_shortcodes,
    infer_title,
    rewrite_links,
    strip_and_parse_frontmatter,
    yaml_quote,
)

DOCS_REPO_ROOT = Path(os.environ.get("CU_DOCS_REPO_ROOT", SITE_DIR.parent)).resolve()
PAGES_DIR = SITE_DIR / "pages"
OUT_DOCS = SITE_DIR / "content" / "docs"
GITHUB_BLOB = "https://github.com/ContextUnity/contextunity/blob/main"
GITHUB_RAW = "https://raw.githubusercontent.com/ContextUnity/contextunity/main"

ALLOWED_FRONTMATTER_KEYS = {
    "title",
    "description",
    "date",
    "updated",
    "weight",
    "draft",
    "slug",
    "path",
    "aliases",
    "authors",
    "template",
    "in_search_index",
    "sort_by",
    "page_template",
    "paginate_by",
    "render",
    "transparent",
    "insert_anchor_links",
}

# Exact repo-relative doc -> website route mapping
ROUTE_MAP = {
    "README.md": "/docs/getting-started/overview/",
    "docs/README.md": "/docs/",
    "docs/environment.md": "/docs/getting-started/environment/",
    "docs/architecture/cli-architecture.md": "/docs/getting-started/cli-architecture/",
    "docs/architecture/manifest-specification.md": "/docs/getting-started/manifest-specification/",
    "docs/architecture/router-architecture.md": "/docs/services/router/",
    "docs/architecture/brain-service.md": "/docs/services/brain/",
    "docs/architecture/worker-temporal.md": "/docs/services/worker/",
    "docs/architecture/shield-service.md": "/docs/services/shield/",
    "docs/architecture/forge-service.md": "/docs/services/forge/",
    "docs/architecture/platform-boundary.md": "/docs/architecture/platform-boundary/",
    "docs/architecture/contextunit-protocol.md": "/docs/architecture/contextunit-protocol/",
    "docs/architecture/type-boundaries.md": "/docs/architecture/type-boundaries/",
    "docs/architecture/security-model.md": "/docs/architecture/security-model/",
    "docs/architecture/final-verdict-outcome-observations.md": "/docs/architecture/final-verdict-outcome-observations/",
    "docs/architecture/delivery-readiness.md": "/docs/architecture/delivery-readiness/",
    "docs/architecture/local-prod-parity.md": "/docs/architecture/local-prod-parity/",
    "docs/adr/index.md": "/docs/adr/",
    "docs/roadmap.md": "/docs/roadmap/platform-roadmap/",
    "docs/development/release.md": "/docs/roadmap/release/",
    "TESTS.md": "/docs/roadmap/tests/",
    "docs/testing/independent-review.md": "/docs/roadmap/independent-review/",
}

ADR_FILE_RE = re.compile(r"^(\d{4})-[a-z0-9-]+\.md$")

# Apex hosts that are aliases of the published site.
LEGACY_SITE_URL_RE = re.compile(r"https?://(?:www\.)?contextunity\.(?:dev|ai)(?=[/\s)\"'>]|$)")
SITE_URL = "https://contextunity.com"


def discover_adr_docs() -> list[tuple[str, str, int]]:
    """Return (repo source, site destination, weight) for every numbered ADR in docs/adr/."""
    adr_dir = DOCS_REPO_ROOT / "docs" / "adr"
    if not adr_dir.is_dir():
        return []
    names = sorted(p.name for p in adr_dir.iterdir() if p.is_file() and ADR_FILE_RE.match(p.name))
    return [(f"docs/adr/{name}", f"adr/{name}", (i + 1) * 10) for i, name in enumerate(names)]


ADR_DOCS = discover_adr_docs()
ROUTE_MAP.update({src: f"/docs/{dst.removesuffix('.md')}/" for src, dst, _ in ADR_DOCS})


def curated_placeholders() -> dict[str, str]:
    """Values substituted into `@@NAME@@` tokens in pages/*.md.in."""
    numbers = [Path(src).name[:4] for src, _, _ in ADR_DOCS]
    if numbers:
        adr_range = f"`ADR-{numbers[0]}` through `ADR-{numbers[-1]}`"
    else:
        adr_range = "none synced"
    return {"ADR_COUNT": str(len(numbers)), "ADR_RANGE": adr_range}


def apply_placeholders(text: str, values: dict[str, str]) -> str:
    def repl(m: re.Match[str]) -> str:
        key = m.group(1)
        if key not in values:
            raise SystemExit(f"Unknown curated placeholder @@{key}@@")
        return values[key]

    return re.sub(r"@@([A-Z_]+)@@", repl, text)


def build_frontmatter(
    *,
    title: str,
    weight: int,
    is_section: bool,
    extra: dict[str, str],
) -> str:
    lines = ["---", f"title: {yaml_quote(title)}", f"weight: {weight}"]
    if is_section:
        lines.append('sort_by: "weight"')
        lines.append('template: "docs_section.html"')
        lines.append('page_template: "docs_page.html"')
        lines.append('insert_anchor_links: "right"')
    else:
        lines.append('template: "docs_page.html"')
        lines.append('insert_anchor_links: "right"')
    if extra:
        lines.append("extra:")
        for k, v in sorted(extra.items()):
            lines.append(f"  {k}: {yaml_quote(v)}")
    lines.append("---\n")
    return "\n".join(lines)


def process_markdown_body(raw_text: str, rel_repo_path: Path | None) -> tuple[dict[str, str], str]:
    meta, body = strip_and_parse_frontmatter(raw_text)
    if rel_repo_path is not None:
        body = LEGACY_SITE_URL_RE.sub(SITE_URL, body)
        body = rewrite_links(
            body,
            rel_repo_path,
            repo_root=DOCS_REPO_ROOT,
            routes=ROUTE_MAP,
            github_blob=GITHUB_BLOB,
            github_raw=GITHUB_RAW,
        )
    body = convert_github_alerts(body)
    body = escape_zola_shortcodes(body)
    return meta, body.lstrip("\n")


def write_doc(
    dst_rel: str,
    *,
    title: str,
    weight: int,
    is_section: bool,
    body: str,
    extra: dict[str, str] | None = None,
) -> None:
    dst_path = OUT_DOCS / dst_rel
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    fm = build_frontmatter(title=title, weight=weight, is_section=is_section, extra=extra or {})
    dst_path.write_text(fm + "\n" + body.lstrip("\n"), encoding="utf-8")


def emit_from_repo(
    src_rel: str,
    dst_rel: str,
    *,
    weight: int,
    title: str | None = None,
    is_section: bool = False,
) -> None:
    rel = Path(src_rel)
    raw = (DOCS_REPO_ROOT / rel).read_text(encoding="utf-8")
    meta, body = process_markdown_body(raw, rel)
    resolved_title = title or meta.get("title") or infer_title(body, rel.stem)
    extra = {k: v for k, v in meta.items() if k not in ALLOWED_FRONTMATTER_KEYS}
    write_doc(dst_rel, title=resolved_title, weight=weight, is_section=is_section, body=body, extra=extra)


def emit_from_curated(
    curated_name: str,
    dst_rel: str,
    *,
    weight: int,
    title: str,
    is_section: bool = False,
) -> None:
    raw = apply_placeholders((PAGES_DIR / curated_name).read_text(encoding="utf-8"), curated_placeholders())
    meta, body = process_markdown_body(raw, None)
    write_doc(dst_rel, title=title, weight=weight, is_section=is_section, body=body, extra=meta)


def main() -> None:
    if not DOCS_REPO_ROOT.exists():
        raise SystemExit(f"ContextUnity docs repo not found at {DOCS_REPO_ROOT}")

    if OUT_DOCS.exists():
        shutil.rmtree(OUT_DOCS)
    OUT_DOCS.mkdir(parents=True, exist_ok=True)

    # Documentation Hub root
    emit_from_curated("docs_root.md.in", "_index.md", weight=1, title="Documentation", is_section=True)

    # 1. Getting Started
    emit_from_curated(
        "getting_started_index.md.in", "getting-started/_index.md", weight=5, title="Getting Started", is_section=True
    )
    emit_from_curated("quickstart.md.in", "getting-started/quickstart.md", weight=10, title="5-Minute Quickstart")
    emit_from_curated("manifesto.md.in", "getting-started/manifesto.md", weight=12, title="ContextUnity Manifesto")
    emit_from_repo("README.md", "getting-started/overview.md", weight=15, title="Platform Overview")
    emit_from_repo(
        "docs/architecture/cli-architecture.md",
        "getting-started/cli-architecture.md",
        weight=20,
        title="CLI Architecture",
    )
    emit_from_repo(
        "docs/architecture/manifest-specification.md",
        "getting-started/manifest-specification.md",
        weight=30,
        title="Project Manifest Specification",
    )
    emit_from_repo("docs/environment.md", "getting-started/environment.md", weight=40, title="Environment & Ports")

    # 2. Core Services
    emit_from_curated("services_index.md.in", "services/_index.md", weight=10, title="Core Services", is_section=True)
    emit_from_repo("docs/architecture/router-architecture.md", "services/router.md", weight=10, title="ContextRouter")
    emit_from_repo("docs/architecture/brain-service.md", "services/brain.md", weight=20, title="ContextBrain")
    emit_from_repo("docs/architecture/worker-temporal.md", "services/worker.md", weight=30, title="ContextWorker")
    emit_from_repo("docs/architecture/shield-service.md", "services/shield.md", weight=40, title="ContextShield")
    emit_from_repo("docs/architecture/forge-service.md", "services/forge.md", weight=50, title="ContextForge")

    # 3. Architecture & Contracts
    emit_from_curated(
        "architecture_index.md.in",
        "architecture/_index.md",
        weight=20,
        title="Architecture & Contracts",
        is_section=True,
    )
    emit_from_repo(
        "docs/architecture/platform-boundary.md",
        "architecture/platform-boundary.md",
        weight=10,
        title="Platform Boundary",
    )
    emit_from_repo(
        "docs/architecture/contextunit-protocol.md",
        "architecture/contextunit-protocol.md",
        weight=20,
        title="ContextUnit Protocol",
    )
    emit_from_repo(
        "docs/architecture/type-boundaries.md",
        "architecture/type-boundaries.md",
        weight=30,
        title="Type Boundaries (L0–L4)",
    )
    emit_from_repo(
        "docs/architecture/security-model.md", "architecture/security-model.md", weight=40, title="Security Model"
    )
    emit_from_repo(
        "docs/architecture/final-verdict-outcome-observations.md",
        "architecture/final-verdict-outcome-observations.md",
        weight=50,
        title="FinalVerdict & OutcomeObservations",
    )
    emit_from_repo(
        "docs/architecture/delivery-readiness.md",
        "architecture/delivery-readiness.md",
        weight=60,
        title="Delivery Readiness",
    )
    emit_from_repo(
        "docs/architecture/local-prod-parity.md",
        "architecture/local-prod-parity.md",
        weight=70,
        title="Local / Prod Parity",
    )

    # 4. Architecture Decision Records
    emit_from_repo(
        "docs/adr/index.md", "adr/_index.md", weight=30, title="Architecture Decision Records", is_section=True
    )
    for src_rel, dst_rel, weight in ADR_DOCS:
        emit_from_repo(src_rel, dst_rel, weight=weight)

    # 5. Roadmap & Testing
    emit_from_curated("roadmap_index.md.in", "roadmap/_index.md", weight=40, title="Roadmap & Testing", is_section=True)
    emit_from_repo("docs/roadmap.md", "roadmap/platform-roadmap.md", weight=10, title="Platform Roadmap (0.6 → 0.14)")
    emit_from_repo("docs/development/release.md", "roadmap/release.md", weight=20, title="Release & Packaging")
    emit_from_repo("TESTS.md", "roadmap/tests.md", weight=30, title="Testing Standards")
    emit_from_repo(
        "docs/testing/independent-review.md", "roadmap/independent-review.md", weight=40, title="Independent Review"
    )

    count = sum(1 for _ in OUT_DOCS.rglob("*.md"))
    print(f"Synced {count} documentation files from {DOCS_REPO_ROOT} into {OUT_DOCS.relative_to(SITE_DIR)}")


if __name__ == "__main__":
    main()
