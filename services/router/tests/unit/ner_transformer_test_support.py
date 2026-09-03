"""Typed external NER backends used by the public transformer seam tests."""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from types import ModuleType
from typing import ClassVar, Protocol

import pytest

from contextunity.router.core.config import RouterConfig
from contextunity.router.modules.models import BaseLLM
from contextunity.router.modules.models.types import (
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ProviderInfo,
)


class SpacyEntityBackend(Protocol):
    """The spaCy entity fields consumed by the transformer."""

    @property
    def text(self) -> str: ...

    @property
    def label_(self) -> str: ...

    @property
    def start_char(self) -> int: ...

    @property
    def end_char(self) -> int: ...


class SpacyDocumentBackend(Protocol):
    """The spaCy document surface consumed by the transformer."""

    @property
    def ents(self) -> Sequence[SpacyEntityBackend]: ...


class SpacyLanguageBackend(Protocol):
    """The callable spaCy language surface consumed by the transformer."""

    def __call__(self, text: str) -> SpacyDocumentBackend: ...


class TransformersPipelineBackend(Protocol):
    """The transformers pipeline surface consumed by the transformer."""

    def __call__(self, text: str) -> object: ...


@dataclass(frozen=True)
class FakeSpacyEntity:
    text: str
    label_: str
    start_char: int
    end_char: int


@dataclass(frozen=True)
class FakeSpacyDocument:
    ents: Sequence[SpacyEntityBackend]


@dataclass
class FakeSpacyLanguage:
    entities: Sequence[SpacyEntityBackend]
    invocation_count: int = 0

    def __call__(self, text: str) -> SpacyDocumentBackend:
        del text
        self.invocation_count += 1
        return FakeSpacyDocument(self.entities)


@dataclass
class FakeTransformersPipeline:
    results: object
    invocation_count: int = 0

    def __call__(self, text: str) -> object:
        del text
        self.invocation_count += 1
        return self.results


@dataclass(frozen=True)
class LocalBackendCounters:
    """Public invocation counters for typed local NER boundaries."""

    spacy: FakeSpacyLanguage
    transformers: FakeTransformersPipeline


class FakeSpacyModule(ModuleType):
    def __init__(self, language: SpacyLanguageBackend) -> None:
        super().__init__("spacy")
        self.language = language

    def load(self, name: str) -> SpacyLanguageBackend:
        del name
        return self.language


class FakeTransformersModule(ModuleType):
    def __init__(self, pipeline_backend: TransformersPipelineBackend) -> None:
        super().__init__("transformers")
        self.pipeline_backend = pipeline_backend

    def pipeline(
        self, task: str, *, model: str, aggregation_strategy: str
    ) -> TransformersPipelineBackend:
        del task, model, aggregation_strategy
        return self.pipeline_backend


def install_local_backend_modules(
    monkeypatch: pytest.MonkeyPatch,
    *,
    spacy_entities: Sequence[SpacyEntityBackend],
    transformers_results: object,
) -> LocalBackendCounters:
    """Install typed unavailable SDK modules at their public import boundary."""
    spacy = FakeSpacyLanguage(spacy_entities)
    transformers = FakeTransformersPipeline(transformers_results)
    monkeypatch.setitem(sys.modules, "spacy", FakeSpacyModule(spacy))
    monkeypatch.setitem(
        sys.modules,
        "transformers",
        FakeTransformersModule(transformers),
    )
    return LocalBackendCounters(spacy=spacy, transformers=transformers)


class RegisteredNERProvider(BaseLLM):
    """Typed registry provider with a configured raw NER response or outage."""

    response_text: ClassVar[str | None] = None
    invocation_count: ClassVar[int] = 0

    @classmethod
    def configure_response(cls, response_text: str | None) -> None:
        cls.response_text = response_text
        cls.invocation_count = 0

    def __init__(self, config: RouterConfig, **kwargs: object) -> None:
        del config, kwargs
        super().__init__(provider="test", model_name="ner")

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        del request
        type(self).invocation_count += 1
        response_text = type(self).response_text
        if response_text is None:
            raise RuntimeError("LLM backend unavailable")
        return ModelResponse(
            text=response_text,
            raw_provider=ProviderInfo(provider="test", model_name="ner", model_key="test/ner"),
        )

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        del request
        if False:
            yield ModelStreamEvent()
