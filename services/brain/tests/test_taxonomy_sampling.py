import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from contextunity.brain.ingestion.settings import IngestionConfig, TaxonomySection


def _write_jsonl(path: Path, rows: Sequence[object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def test_taxonomy_sampling_doc_coverage_is_deterministic(tmp_path: Path) -> None:
    # Import module directly to avoid side-effect imports from
    # contextunity.brain.ingestion.processors.__init__ (keeps test hermetic).
    import contextunity.brain.ingestion.processors.taxonomy.sampling as sampling

    clean_text_dir = tmp_path / "clean_text"
    book_path = clean_text_dir / "book.jsonl"

    # One doc with 3 records to force start/middle/end.
    rows: list[object] = [
        {
            "content": "START_MARKER alpha beta",
            "source_type": "book",
            "metadata": {"book_title": "Doc A"},
        },
        {
            "content": "MIDDLE_MARKER gamma delta",
            "source_type": "book",
            "metadata": {"book_title": "Doc A"},
        },
        {
            "content": "END_MARKER epsilon zeta",
            "source_type": "book",
            "metadata": {"book_title": "Doc A"},
        },
    ]
    _write_jsonl(book_path, rows)

    cfg = IngestionConfig(taxonomy=TaxonomySection(include_types=["book"]))

    s1 = sampling.collect_clean_text_samples_from_dir(
        clean_text_dir=clean_text_dir, config=cfg, max_samples=50
    )
    s2 = sampling.collect_clean_text_samples_from_dir(
        clean_text_dir=clean_text_dir, config=cfg, max_samples=50
    )

    assert [x.text for x in s1] == [x.text for x in s2]
    assert [x.doc_key for x in s1] == [x.doc_key for x in s2]

    all_text = "\n".join([x.text for x in s1])
    assert "START_MARKER" in all_text
    assert "MIDDLE_MARKER" in all_text
    assert "END_MARKER" in all_text


def test_taxonomy_build_loads_sampled_terms_and_filters_invalid_llm_terms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import contextunity.brain.ingestion.processors.taxonomy_builder as taxonomy_builder
    from contextunity.brain.core.config import BrainConfig

    clean_text_dir = tmp_path / "clean_text"
    _write_jsonl(
        clean_text_dir / "book.jsonl",
        [
            {
                "content": "A sampled document about learning.",
                "source_type": "book",
                "metadata": {"book_title": "Doc A"},
            }
        ],
    )

    def scripted_tsv(
        *,
        core_cfg: BrainConfig,
        prompt: str,
        model: str,
        max_tokens: int = 2048,
        temperature: float = 0.1,
        retries: int = 3,
    ) -> str:
        del core_cfg, prompt, model, max_tokens, temperature, retries
        return """concepts[0]term:Self-belief\tmindset\t\tBelief in oneself
buyiton_amazon\tpromo\t\tBuy it
FREE\tpromo\t\tFree stuff
Mindset principles\tmindset\t\tGood term"""

    monkeypatch.setattr(taxonomy_builder, "llm_generate_tsv", scripted_tsv)
    output_path = tmp_path / "taxonomy.json"

    taxonomy = taxonomy_builder.build_taxonomy(
        source_root=clean_text_dir,
        output_path=output_path,
        config=IngestionConfig(taxonomy=TaxonomySection(include_types=["book"])),
        core_cfg=BrainConfig(),
        workers=1,
    )

    keywords = taxonomy["all_keywords"]
    assert isinstance(keywords, list)
    assert set(keyword for keyword in keywords if isinstance(keyword, str)) == {
        "Mindset principles",
        "Self-belief",
    }
    assert output_path.exists()
