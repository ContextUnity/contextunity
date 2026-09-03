"""Public NER transformer seam tests with typed external backends."""

from __future__ import annotations

import pytest
from contextunity.core import ContextUnit
from contextunity.core.narrowing import is_json_dict

from contextunity.router.core.config import RouterConfig, get_core_config, set_core_config
from contextunity.router.modules.transformers.ner import NERTransformer


def _transformer(mode: str, **params: object) -> NERTransformer:
    transformer = NERTransformer()
    transformer.configure({"mode": mode, **params})
    return transformer


@pytest.mark.asyncio
async def test_transform_spacy_enriches_provenance_grouping_and_struct_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from . import ner_transformer_test_support as support

    support.install_local_backend_modules(
        monkeypatch,
        spacy_entities=[
            support.FakeSpacyEntity("Ada", "PER", 0, 3),
            support.FakeSpacyEntity("Mystery", "custom_label", 10, 17),
        ],
        transformers_results=[],
    )
    unit = ContextUnit(
        payload={
            "content": "Ada and Mystery are test entities",
            "metadata": {"struct_data": {"existing_key": "value"}},
        }
    )

    result = await _transformer("spacy").transform(unit)

    metadata = result.payload["metadata"]
    assert is_json_dict(metadata)
    assert metadata["ner_mode"] == "spacy"
    assert metadata["ner_entity_count"] == 2
    entity_groups = metadata["ner_entities_by_type"]
    assert is_json_dict(entity_groups)
    assert entity_groups == {
        "PERSON": [
            {
                "text": "Ada",
                "entity_type": "PERSON",
                "start": 0,
                "end": 3,
                "confidence": 1.0,
                "source": "spacy",
            }
        ],
        "CUSTOM_LABEL": [
            {
                "text": "Mystery",
                "entity_type": "CUSTOM_LABEL",
                "start": 10,
                "end": 17,
                "confidence": 1.0,
                "source": "spacy",
            }
        ],
    }
    assert metadata["struct_data"] == {
        "existing_key": "value",
        "ner_entities": metadata["ner_entities"],
    }
    assert "ner" in result.provenance


@pytest.mark.asyncio
async def test_transform_transformers_filters_content_and_confidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from . import ner_transformer_test_support as support

    support.install_local_backend_modules(
        monkeypatch,
        spacy_entities=[],
        transformers_results=[
            {"word": "Kyiv", "entity_group": "LOC", "start": 0, "end": 4, "score": 0.9},
            {"word": "low", "entity_group": "ORG", "start": 5, "end": 8, "score": 0.1},
        ],
    )

    result = await _transformer("transformers", entity_types=["loc"], min_confidence=0.5).transform(
        ContextUnit(payload={"content": {"text": "Kyiv is in Ukraine"}})
    )

    metadata = result.payload["metadata"]
    assert is_json_dict(metadata)
    assert metadata["ner_entities"] == [
        {
            "text": "Kyiv",
            "entity_type": "LOC",
            "start": 0,
            "end": 4,
            "confidence": 0.9,
            "source": "transformers",
        }
    ]


@pytest.mark.asyncio
async def test_transform_llm_rejects_malformed_external_output() -> None:
    import contextunity.router.modules.transformers.ner as runtime

    from . import ner_transformer_test_support as support

    previous = get_core_config()
    set_core_config(RouterConfig())
    runtime.model_registry.register_llm("ner-malformed", "response")(support.RegisteredNERProvider)
    try:
        support.RegisteredNERProvider.configure_response("not json")
        malformed = await _transformer("llm", model="ner-malformed/response").transform(
            ContextUnit(payload={"content": "Kyiv based ContextUnity platform"})
        )
        support.RegisteredNERProvider.configure_response(
            '[{"text":"Kyiv","entity_type":"NOT_A_STANDARD_TYPE","start":0,"end":4}]'
        )
        unsupported = await _transformer("llm", model="ner-malformed/response").transform(
            ContextUnit(payload={"content": "Kyiv based ContextUnity platform"})
        )
    finally:
        set_core_config(previous)

    malformed_metadata = malformed.payload.get("metadata", {})
    unsupported_metadata = unsupported.payload.get("metadata", {})
    assert is_json_dict(malformed_metadata)
    assert is_json_dict(unsupported_metadata)
    assert "ner_entities" not in malformed_metadata
    assert "ner_entities" not in unsupported_metadata


@pytest.mark.asyncio
async def test_transform_llm_outage_fails_closed_without_entities() -> None:
    import contextunity.router.modules.transformers.ner as runtime

    from . import ner_transformer_test_support as support

    previous = get_core_config()
    set_core_config(RouterConfig())
    support.RegisteredNERProvider.configure_response(None)
    runtime.model_registry.register_llm("ner-outage", "response")(support.RegisteredNERProvider)
    try:
        result = await _transformer("llm", model="ner-outage/response").transform(
            ContextUnit(payload={"content": "Kyiv based ContextUnity platform"})
        )
    finally:
        set_core_config(previous)

    metadata = result.payload.get("metadata", {})
    assert is_json_dict(metadata)
    assert "ner_entities" not in metadata


@pytest.mark.asyncio
async def test_transform_short_empty_or_unsupported_content_skips_external_backends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import contextunity.router.modules.transformers.ner as runtime

    from . import ner_transformer_test_support as support

    counters = support.install_local_backend_modules(
        monkeypatch, spacy_entities=[], transformers_results=[]
    )
    support.RegisteredNERProvider.configure_response("must not be invoked")
    runtime.model_registry.register_llm("ner-skipped-content", "response")(
        support.RegisteredNERProvider
    )
    for mode in ("spacy", "transformers", "llm"):
        params = {"model": "ner-skipped-content/response"} if mode == "llm" else {}
        transformer = _transformer(mode, **params)
        for content in ("Hi", "", 42):
            result = await transformer.transform(ContextUnit(payload={"content": content}))
            metadata = result.payload.get("metadata", {})
            assert is_json_dict(metadata)
            assert "ner_entities" not in metadata

    assert counters.spacy.invocation_count == 0
    assert counters.transformers.invocation_count == 0
    assert support.RegisteredNERProvider.invocation_count == 0


pytestmark = pytest.mark.ordinary
