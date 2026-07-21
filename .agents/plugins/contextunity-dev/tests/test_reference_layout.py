"""G1 path/layout checks for progressive-disclosure references."""

from __future__ import annotations

from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
REFS = PLUGIN / "skills" / "contextunity-development" / "references"
WORKSPACE = PLUGIN.parents[3]  # .../ContextUnity
SIBLING_AGENTS = WORKSPACE / ".agents"
PLANNER_AGENTS = WORKSPACE / "planner" / ".agents"
MEMPALACE = PLANNER_AGENTS / "plugins" / "mempalace"


REQUIRED_REFS = {
    "acdd.md",
    "architecture-review.md",
    "commit-workflow.md",
    "concurrency-and-queues.md",
    "contract-boundaries.md",
    "diagnosis.md",
    "documentation.md",
    "evidence-routing.md",
    "evidence-freshness.md",
    "handoff.md",
    "operations-docker.md",
    "operations-forge.md",
    "review.md",
    "security.md",
    "skill-routing.md",
    "testing.md",
}

REQUIRED_WORKFLOWS = {
    "brain-sdk.md",
    "commerce-gardener.md",
    "commerce-image-pipeline.md",
    "connect-project-to-router.md",
    "integrate-supplier.md",
    "llm-context.md",
    "contextunity-rescan-rule.md",
}


def test_governed_consumer_is_local_skill_and_extension() -> None:
    governed = PLUGIN / "skills" / "contextunity-governed-development"
    assert (governed / "SKILL.md").is_file()
    assert (governed / "workflow.yaml").is_file()
    package = (PLUGIN / "package.json").read_text(encoding="utf-8")
    assert '"./src/index.ts"' in package
    assert '"@contextunity/pi-governed-workflow"' in package


def test_required_references_exist() -> None:
    missing = sorted(name for name in REQUIRED_REFS if not (REFS / name).is_file())
    assert missing == [], f"missing references: {missing}"


def test_mempalace_refs_not_duplicated_in_cu_plugin() -> None:
    assert not (REFS / "planner-sync.md").exists()
    assert not (REFS / "working-memory.md").exists()


def test_domain_workflows_live_under_plugin_references() -> None:
    missing = sorted(name for name in REQUIRED_WORKFLOWS if not (REFS / "workflows" / name).is_file())
    assert missing == [], f"missing workflow refs: {missing}"


def test_main_skill_uses_lifecycle_bound_reference_loading() -> None:
    text = (REFS.parent / "SKILL.md").read_text(encoding="utf-8")
    assert "Read [skill-routing.md]" not in text
    assert "Do not preload a later-state reference" in text
    assert "Do not load `testing.md` until" in text
    assert "Do not load `review.md` until" in text
    assert "Do not load `handoff.md` until" in text
    assert text.index("Activate / collect G0 evidence") < text.index("Component/compositional/release gates")
    assert text.index("Component/compositional/release gates") < text.index("Closure/checkpoint")


def test_testing_reference_is_a_lazy_branch_index() -> None:
    text = (REFS / "testing.md").read_text(encoding="utf-8")
    assert "Do not load all three branches in advance" in text
    for name in ("focused.md", "compositional.md", "release.md"):
        assert (REFS / "testing" / name).is_file()
        assert f"testing/{name}" in text


def test_skill_routing_points_at_references_and_mempalace() -> None:
    text = (REFS / "skill-routing.md").read_text(encoding="utf-8")
    assert "not a mandatory agent read" in text
    assert "contextunity/.agents/skills/acdd" not in text
    assert "[acdd.md]" in text or "acdd.md" in text
    assert "mempalace" in text
    assert "workflows/commerce-gardener.md" in text or "commerce-gardener" in text


def test_cu_mcp_does_not_embed_absolute_mempalace() -> None:
    mcp = (PLUGIN / ".mcp.json").read_text(encoding="utf-8")
    assert "/home/oleksii" not in mcp
    assert "mempalace" not in mcp


def test_sibling_root_agents_layout_when_present() -> None:
    if not SIBLING_AGENTS.is_dir():
        return
    assert (SIBLING_AGENTS / "skills" / "tdd" / "SKILL.md").is_file()
    assert (SIBLING_AGENTS / "skills" / "diagnose" / "SKILL.md").is_file()
    assert (MEMPALACE / "skills" / "mempalace" / "SKILL.md").is_file()
    assert (MEMPALACE / "skills" / "mempalace" / "references" / "planner-sync.md").is_file()
    assert (MEMPALACE / ".mcp.json").is_file()
    assert (PLANNER_AGENTS / "skills" / "linear" / "SKILL.md").is_file()
    assert (PLANNER_AGENTS / "workflows" / "plan-to-issues.md").is_file()
    assert not (SIBLING_AGENTS / "workflows" / "plan-to-issues.md").exists()
    assert not (SIBLING_AGENTS / "plugins" / "mempalace").exists()
    router = SIBLING_AGENTS / "workflows" / "acdd-feature-development.md"
    assert router.is_file()
    body = router.read_text(encoding="utf-8")
    assert "fail closed" in body.lower()
    assert "references/acdd.md" in body


def test_architecture_scripts_relocated() -> None:
    script = PLUGIN / "scripts" / "verify_split_parity.py"
    assert script.is_file()
