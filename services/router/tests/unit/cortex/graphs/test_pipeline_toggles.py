"""Tests for Phase 6: Unified retrieval_augmented pipeline features.

- DataSourceDefinition extended schema
- PipelineToggles feature flags
- Template config merging with pipeline settings
"""

import pytest
from pydantic import ValidationError

from contextunity.router.cortex.graphs.compiler.template_loader import (
    DataSourceDefinition,
    PipelineToggles,
    TemplateConfig,
    load_template,
)


class TestDataSourceDefinition:
    """6.1: Extended data source schema."""

    def test_vector_source_valid(self):
        ds = DataSourceDefinition(type="vector", binding="brain_search")
        assert ds.type == "vector"
        assert ds.binding == "brain_search"

    def test_sql_source_valid(self):
        ds = DataSourceDefinition(type="sql", binding="federated_sql")
        assert ds.type == "sql"

    def test_federated_source_valid(self):
        ds = DataSourceDefinition(
            type="federated",
            binding="catalog_search",
            description="Search product catalog via consumer BiDi",
            config={"timeout": 30},
        )
        assert ds.type == "federated"
        assert ds.description == "Search product catalog via consumer BiDi"
        assert ds.config["timeout"] == 30

    def test_rejects_unknown_type(self):
        with pytest.raises(ValidationError):
            DataSourceDefinition(type="graphql", binding="x")

    def test_rejects_empty_binding(self):
        with pytest.raises(ValidationError):
            DataSourceDefinition(type="vector", binding="")

    def test_rejects_extra_fields(self):
        with pytest.raises(ValidationError):
            DataSourceDefinition(type="vector", binding="x", secret="leak")

    def test_frozen(self):
        ds = DataSourceDefinition(type="vector", binding="brain_search")
        with pytest.raises(ValidationError):
            ds.binding = "hacked"


class TestPipelineToggles:
    """6.5: Pipeline feature toggles."""

    def test_defaults(self):
        p = PipelineToggles()
        assert p.memory is False
        assert p.reflection is True
        assert p.verification is False
        assert p.visualization is False
        assert p.suggestions is True

    def test_enable_memory(self):
        p = PipelineToggles(memory=True)
        assert p.memory is True

    def test_disable_all(self):
        p = PipelineToggles(
            memory=False,
            reflection=False,
            verification=False,
            visualization=False,
            suggestions=False,
        )
        assert p.reflection is False
        assert p.suggestions is False

    def test_rejects_extra_fields(self):
        with pytest.raises(ValidationError):
            PipelineToggles(debug=True)

    def test_frozen(self):
        p = PipelineToggles()
        with pytest.raises(ValidationError):
            p.memory = True


class TestTemplateConfigWithPipeline:
    """TemplateConfig integrates pipeline toggles."""

    def test_default_pipeline_in_template_config(self):
        cfg = TemplateConfig()
        assert cfg.pipeline.memory is False
        assert cfg.pipeline.reflection is True

    def test_pipeline_override(self):
        cfg = TemplateConfig(pipeline=PipelineToggles(memory=True, visualization=True))
        assert cfg.pipeline.memory is True
        assert cfg.pipeline.visualization is True

    def test_data_sources_with_pipeline(self):
        cfg = TemplateConfig(
            data_sources=[
                DataSourceDefinition(type="vector", binding="brain_search"),
                DataSourceDefinition(type="sql", binding="analytics_db"),
            ],
            pipeline=PipelineToggles(verification=True),
        )
        assert len(cfg.data_sources) == 2
        assert cfg.pipeline.verification is True


class TestRetrievalAugmentedPipelineConfig:
    """Template loads with pipeline toggles from YAML."""

    def test_template_has_pipeline_config(self):
        tpl = load_template("retrieval_augmented")
        assert tpl.config.pipeline.reflection is True
        assert tpl.config.pipeline.suggestions is True
        assert tpl.config.pipeline.memory is False

    def test_template_pipeline_verification_enabled(self):
        tpl = load_template("retrieval_augmented")
        assert tpl.config.pipeline.verification is True

    def test_template_pipeline_visualization_enabled(self):
        tpl = load_template("retrieval_augmented")
        assert tpl.config.pipeline.visualization is True
