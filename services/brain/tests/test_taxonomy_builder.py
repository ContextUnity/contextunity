"""Public taxonomy-build behavior tests."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from contextunity.core.types import JsonDict

from contextunity.brain.core import BrainConfig
from contextunity.brain.ingestion.processors import taxonomy_builder
from contextunity.brain.ingestion.settings import IngestionConfig, TaxonomySection


def _write_book_samples(tmp_path: Path) -> Path:
    clean_text_dir = tmp_path / "clean_text"
    clean_text_dir.mkdir()
    (clean_text_dir / "book.jsonl").write_text(
        json.dumps(
            {
                "content": "A detailed source document about domain modeling and neural networks.",
                "source_type": "book",
                "metadata": {"book_title": "Taxonomy source"},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    return clean_text_dir


def _config(
    *, categories: dict[str, str] | None = None, focus: str = "Domain concepts"
) -> IngestionConfig:
    return IngestionConfig(
        taxonomy=TaxonomySection(
            philosophy_focus=focus,
            include_types=["book"],
            categories=categories or {},
        )
    )


def _set_llm_responses(
    monkeypatch: pytest.MonkeyPatch,
    responses: Sequence[str],
) -> None:
    response_iter = iter(responses)

    def scripted_tsv(
        *,
        core_cfg: BrainConfig,
        prompt: str,
        model: str,
        max_tokens: int,
        temperature: float,
        retries: int,
    ) -> str:
        del core_cfg, prompt, model, max_tokens, temperature, retries
        return next(response_iter)

    monkeypatch.setattr(taxonomy_builder, "llm_generate_tsv", scripted_tsv)


class TestBuildTaxonomy:
    def test_persists_tsv_terms_in_input_order(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _set_llm_responses(
            monkeypatch,
            [
                "term\tsynonyms\tdescription\n"
                "concepts[0]term: Domain Modeling\tDDD;data modeling\tDesign approach\n"
                "Neural Networks\tANN;NN\tLearning model"
            ],
        )
        output_path = tmp_path / "taxonomy.json"

        taxonomy = taxonomy_builder.build_taxonomy(
            source_root=_write_book_samples(tmp_path),
            output_path=output_path,
            config=_config(),
            core_cfg=BrainConfig(),
            workers=1,
        )

        assert taxonomy["philosophy_focus"] == "Domain concepts"
        assert taxonomy["all_keywords"] == ["Domain Modeling", "Neural Networks"]
        assert taxonomy["canonical_map"] == {
            "domain modeling": "Domain Modeling",
            "ddd": "Domain Modeling",
            "data modeling": "Domain Modeling",
            "neural networks": "Neural Networks",
            "ann": "Neural Networks",
            "nn": "Neural Networks",
        }
        assert json.loads(output_path.read_text(encoding="utf-8")) == taxonomy

    def test_discards_malformed_and_promotional_tsv_terms(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _set_llm_responses(
            monkeypatch,
            [
                "ab\t\ttoo short\n"
                f"{'x' * 81}\t\ttoo long\n"
                "ISBN\t\tidentifier\n"
                "subscribe now\t\tpromotion\n"
                "some term\tpromo\tpromotion\n"
                "table of contents\t\tmetadata\n"
                "valid term\tvalid term;VT\tUseful concept"
            ],
        )

        taxonomy = taxonomy_builder.build_taxonomy(
            source_root=_write_book_samples(tmp_path),
            output_path=tmp_path / "taxonomy.json",
            config=_config(),
            core_cfg=BrainConfig(),
            workers=1,
        )

        assert taxonomy["all_keywords"] == ["valid term"]
        assert taxonomy["canonical_map"] == {"valid term": "valid term", "vt": "valid term"}

    def test_rejects_tsv_rows_without_required_fields(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _set_llm_responses(
            monkeypatch,
            ["malformed row without tabs\nvalid term\tVT\tUseful concept"],
        )

        taxonomy = taxonomy_builder.build_taxonomy(
            source_root=_write_book_samples(tmp_path),
            output_path=tmp_path / "taxonomy.json",
            config=_config(),
            core_cfg=BrainConfig(),
            workers=1,
        )

        assert taxonomy["all_keywords"] == ["valid term"]
        assert taxonomy["canonical_map"] == {"valid term": "valid term", "vt": "valid term"}

    def test_applies_normalized_predefined_categories(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _set_llm_responses(
            monkeypatch,
            [
                "domain modeling\tDDD\tDesign approach\nneural networks\tANN\tLearning model",
                "domain modeling\tmachine_learning\nneural networks\tdata_engineering",
            ],
        )

        taxonomy = taxonomy_builder.build_taxonomy(
            source_root=_write_book_samples(tmp_path),
            output_path=tmp_path / "taxonomy.json",
            config=_config(
                categories={
                    "__Machine-Learning!!__": " ML and AI ",
                    "Data   Engineering": "Pipelines and ETL",
                    "": "ignored",
                    "ignored": "",
                }
            ),
            core_cfg=BrainConfig(),
            workers=1,
        )

        assert taxonomy["categories"] == {
            "machine_learning": {
                "description": "ML and AI",
                "keywords": ["domain modeling"],
                "synonyms": {"domain modeling": ["DDD"]},
            },
            "data_engineering": {
                "description": "Pipelines and ETL",
                "keywords": ["neural networks"],
                "synonyms": {"neural networks": ["ANN"]},
            },
        }

    def test_merges_existing_terms_before_persisting(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        output_path = tmp_path / "taxonomy.json"
        existing: JsonDict = {
            "philosophy_focus": "Previous focus",
            "categories": {
                "concepts": {
                    "description": "Existing concepts",
                    "keywords": ["Existing Term", "Shared Term"],
                    "synonyms": {"Existing Term": ["ET"]},
                }
            },
        }
        output_path.write_text(json.dumps(existing), encoding="utf-8")
        _set_llm_responses(
            monkeypatch,
            ["Shared Term\tST\tShared concept\nNew Term\tNT\tNew concept"],
        )

        taxonomy = taxonomy_builder.build_taxonomy(
            source_root=_write_book_samples(tmp_path),
            output_path=output_path,
            config=_config(focus="Current focus"),
            core_cfg=BrainConfig(),
            workers=1,
        )

        assert taxonomy["philosophy_focus"] == "Current focus"
        assert taxonomy["all_keywords"] == ["Shared Term", "New Term", "Existing Term"]
        assert taxonomy["canonical_map"] == {
            "existing term": "Existing Term",
            "et": "Existing Term",
            "shared term": "Shared Term",
            "st": "Shared Term",
            "new term": "New Term",
            "nt": "New Term",
        }
        assert json.loads(output_path.read_text(encoding="utf-8")) == taxonomy

    def test_returns_existing_taxonomy_when_input_has_no_samples(self, tmp_path: Path) -> None:
        output_path = tmp_path / "taxonomy.json"
        existing: JsonDict = {
            "philosophy_focus": "Previous focus",
            "categories": {"concepts": {"keywords": ["Existing Term"], "synonyms": {}}},
        }
        output_path.write_text(json.dumps(existing), encoding="utf-8")

        taxonomy = taxonomy_builder.build_taxonomy(
            source_root=tmp_path / "empty_clean_text",
            output_path=output_path,
            config=_config(),
            core_cfg=BrainConfig(),
            workers=1,
        )

        assert taxonomy == existing
        assert json.loads(output_path.read_text(encoding="utf-8")) == existing

    def test_returns_empty_taxonomy_when_llm_returns_no_terms(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        output_path = tmp_path / "taxonomy.json"
        _set_llm_responses(monkeypatch, [""])

        taxonomy = taxonomy_builder.build_taxonomy(
            source_root=_write_book_samples(tmp_path),
            output_path=output_path,
            config=_config(),
            core_cfg=BrainConfig(),
            workers=1,
        )

        assert taxonomy == {
            "philosophy_focus": "Domain concepts",
            "categories": {},
            "all_keywords": [],
            "canonical_map": {},
            "total_count": 0,
        }
        assert not output_path.exists()
