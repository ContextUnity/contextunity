"""Tests for ingestion batch processing utilities."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from contextunity.brain.core.config import BrainConfig
from contextunity.brain.ingestion import (
    BatchResult,
    batch_transform,
    batch_validate,
    chunked,
    filter_by_indices,
)
from contextunity.brain.ingestion.core import batch as batch_module


class ScriptedLlm:
    """Typed external LLM boundary with one scripted result per batch."""

    def __init__(self, responses: tuple[str | Exception, ...]) -> None:
        self._responses = iter(responses)

    def __call__(
        self,
        *,
        core_cfg: BrainConfig,
        prompt: str,
        model: str,
        max_tokens: int = 16384,
        temperature: float = 0.1,
        max_retries: int = 5,
        parse_json: bool = True,
    ) -> dict[str, object] | list[object] | str:
        del core_cfg, prompt, model, max_tokens, temperature, max_retries, parse_json
        response = next(self._responses)
        if isinstance(response, Exception):
            raise response
        return response


def install_scripted_llm(
    monkeypatch: pytest.MonkeyPatch, responses: tuple[str | Exception, ...]
) -> None:
    monkeypatch.setattr(batch_module, "llm_generate", ScriptedLlm(responses))


@pytest.fixture()
def core_cfg() -> BrainConfig:
    # Default BrainConfig; batch tests mock llm_generate and only need model selectors.
    return BrainConfig()


class TestBatchResult:
    """Tests for BatchResult dataclass."""

    def test_success_indices_returns_set(self) -> None:
        result = BatchResult(successes=[(0, "a"), (2, "b"), (5, "c")], failures=[1, 3])
        assert result.success_indices == {0, 2, 5}

    def test_success_indices_empty(self) -> None:
        result = BatchResult[str](successes=[], failures=[0, 1])
        assert result.success_indices == set()

    def test_get_returns_value_for_existing_index(self) -> None:
        result = BatchResult(successes=[(0, "first"), (2, "third")], failures=[1])
        assert result.get(0) == "first"
        assert result.get(2) == "third"

    def test_get_returns_default_for_missing_index(self) -> None:
        result = BatchResult(successes=[(0, "first")], failures=[1])
        assert result.get(1) is None
        assert result.get(1, "default") == "default"
        assert result.get(99, "not found") == "not found"


class TestBatchValidate:
    """Tests for batch_validate function."""

    def test_returns_empty_set_for_empty_input(self, core_cfg: BrainConfig) -> None:
        result = batch_validate(
            [],
            core_cfg=core_cfg,
            prompt_builder=lambda x: "unused",
            label="test",
        )
        assert result == set()

    def test_validates_items_in_batches(
        self, monkeypatch: pytest.MonkeyPatch, core_cfg: BrainConfig
    ) -> None:
        install_scripted_llm(
            monkeypatch,
            ("0<TAB>VALUABLE\n\n1\tNOT_VALUABLE\n   \nnot-an-index\tVALUABLE\n2\tVALUABLE",),
        )
        items = ["item0", "item1", "item2"]

        result = batch_validate(
            items,
            core_cfg=core_cfg,
            prompt_builder=lambda batch: f"Validate: {batch}",
            batch_size=10,
            label="test",
            parse_decision=lambda s: s.strip().upper() == "VALUABLE",
        )

        assert result == {0, 2}

    def test_splits_into_batches(
        self, monkeypatch: pytest.MonkeyPatch, core_cfg: BrainConfig
    ) -> None:
        # First batch: all valid, second batch: one valid
        install_scripted_llm(
            monkeypatch,
            ("0\tVALUABLE\n1\tVALUABLE", "2\tNOT_VALUABLE\n3\tVALUABLE"),
        )
        items = ["a", "b", "c", "d"]

        result = batch_validate(
            items,
            core_cfg=core_cfg,
            prompt_builder=lambda batch: str(batch),
            batch_size=2,
            label="test",
            parse_decision=lambda s: s.strip().upper() == "VALUABLE",
        )

        assert result == {0, 1, 3}

    def test_on_error_keep_preserves_all(
        self, monkeypatch: pytest.MonkeyPatch, core_cfg: BrainConfig
    ) -> None:
        install_scripted_llm(monkeypatch, (Exception("LLM error"),))
        items = ["item0", "item1"]

        result = batch_validate(
            items,
            core_cfg=core_cfg,
            prompt_builder=lambda batch: str(batch),
            on_error="keep",
            label="test",
        )

        assert result == {0, 1}

    def test_on_error_drop_removes_all(
        self, monkeypatch: pytest.MonkeyPatch, core_cfg: BrainConfig
    ) -> None:
        install_scripted_llm(monkeypatch, (Exception("LLM error"),))
        items = ["item0", "item1"]

        result = batch_validate(
            items,
            core_cfg=core_cfg,
            prompt_builder=lambda batch: str(batch),
            on_error="drop",
            label="test",
        )

        assert result == set()


class TestBatchTransform:
    """Tests for batch_transform function."""

    def test_returns_empty_dict_for_empty_input(self, core_cfg: BrainConfig) -> None:
        result = batch_transform(
            [],
            core_cfg=core_cfg,
            prompt_builder=lambda x: "unused",
            result_parser=lambda line, idx: line,
            label="test",
        )
        assert result == {}

    def test_transforms_items_and_parses_results(
        self, monkeypatch: pytest.MonkeyPatch, core_cfg: BrainConfig
    ) -> None:
        install_scripted_llm(monkeypatch, ("0\tsummary_0\n1\tsummary_1",))
        items = ["content0", "content1"]

        def parser(line: str, idx: int) -> str | None:
            parts = line.split("\t")
            return parts[1] if len(parts) > 1 else None

        result = batch_transform(
            items,
            core_cfg=core_cfg,
            prompt_builder=lambda batch: str(batch),
            result_parser=parser,
            label="test",
        )

        assert result == {0: "summary_0", 1: "summary_1"}

    def test_skips_items_when_parser_returns_none(
        self, monkeypatch: pytest.MonkeyPatch, core_cfg: BrainConfig
    ) -> None:
        install_scripted_llm(monkeypatch, ("0\tgood\n1\t\n2\tgood",))  # idx 1 is empty
        items = ["a", "b", "c"]

        def parser(line: str, idx: int) -> str | None:
            parts = line.split("\t")
            return parts[1] if len(parts) > 1 and parts[1].strip() else None

        result = batch_transform(
            items,
            core_cfg=core_cfg,
            prompt_builder=lambda batch: str(batch),
            result_parser=parser,
            label="test",
        )

        assert result == {0: "good", 2: "good"}


class TestChunked:
    """Tests for chunked utility."""

    def test_chunks_evenly_divisible(self) -> None:
        result = list(chunked([1, 2, 3, 4, 5, 6], size=2))
        assert result == [[1, 2], [3, 4], [5, 6]]

    def test_chunks_with_remainder(self) -> None:
        result = list(chunked([1, 2, 3, 4, 5], size=2))
        assert result == [[1, 2], [3, 4], [5]]

    def test_empty_iterable(self) -> None:
        items: list[int] = []
        result = list(chunked(items, size=10))
        assert result == []

    def test_single_item(self) -> None:
        result = list(chunked([1], size=10))
        assert result == [[1]]

    def test_chunk_size_larger_than_input(self) -> None:
        result = list(chunked([1, 2], size=10))
        assert result == [[1, 2]]

    def test_works_with_generator(self) -> None:
        gen: Iterator[int] = (x for x in range(5))
        result = list(chunked(gen, size=2))
        assert result == [[0, 1], [2, 3], [4]]


class TestFilterByIndices:
    """Tests for filter_by_indices utility."""

    def test_filters_by_valid_indices(self) -> None:
        items = ["a", "b", "c", "d", "e"]
        valid = {0, 2, 4}
        result = filter_by_indices(items, valid)
        assert result == ["a", "c", "e"]

    def test_empty_valid_indices(self) -> None:
        items = ["a", "b", "c"]
        result = filter_by_indices(items, set())
        assert result == []

    def test_all_valid_indices(self) -> None:
        items = ["a", "b", "c"]
        result = filter_by_indices(items, {0, 1, 2})
        assert result == ["a", "b", "c"]

    def test_indices_beyond_range_are_ignored(self) -> None:
        items = ["a", "b"]
        result = filter_by_indices(items, {0, 1, 99})
        assert result == ["a", "b"]

    def test_maintains_original_order(self) -> None:
        items = ["a", "b", "c", "d"]
        valid = {3, 1}  # Unordered set
        result = filter_by_indices(items, valid)
        assert result == ["b", "d"]  # Original order preserved
