"""Template memory + stage defaults (v1alpha8)."""

import pytest

from contextunity.router.cortex.compiler.template_loader import (
    TemplateConfig,
    TemplateMemorySettings,
    TemplateStageToggles,
    load_template,
)


def test_template_memory_defaults() -> None:
    cfg = TemplateConfig(
        memory=TemplateMemorySettings(inject=True, depth="deep"),
        stages=TemplateStageToggles(visualization=True),
    )
    assert cfg.memory.inject is True
    assert cfg.memory.depth == "deep"
    assert cfg.stages.visualization is True


def test_template_config_stage_defaults() -> None:
    cfg = TemplateConfig(stages=TemplateStageToggles(verification=True))
    assert cfg.stages.verification is True
    assert cfg.memory.inject is False


def test_retrieval_augmented_template_memory_shape() -> None:
    tpl = load_template("retrieval_augmented")
    assert tpl.config.memory.inject is False
    assert tpl.config.memory.depth == "standard"
    assert tpl.config.stages.reflection is True
    assert tpl.config.stages.suggestions is True


pytestmark = pytest.mark.ordinary
