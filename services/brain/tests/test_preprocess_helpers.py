"""Public video-preprocessing correction behavior."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.narrowing import as_str
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.types import is_json_dict

from contextunity.brain.core import BrainConfig
from contextunity.brain.ingestion import IngestionConfig, preprocess_to_clean_text


@pytest.mark.parametrize(
    ("text", "corrections", "expected_content"),
    [
        ("Welcome to Jhon's channel", {"Jhon": "John"}, "Welcome to John's channel"),
        (
            "Jhon said helo to everone",
            {"Jhon": "John", "helo": "hello", "everone": "everyone"},
            "John said hello to everyone",
        ),
        ("No corrections needed", {"xyz": "abc"}, "No corrections needed"),
        ("Original text", {}, "Original text"),
        ("", {"a": "b"}, ""),
        ("foo bar foo baz foo", {"foo": "qux"}, "qux bar qux baz qux"),
        ("Hello hello HELLO", {"hello": "world"}, "Hello world HELLO"),
        ("Some text", {"": "bad"}, "Some text"),
    ],
)
def test_video_preprocess_applies_configured_corrections_to_persisted_output(
    tmp_path: Path,
    text: str,
    corrections: dict[str, str],
    expected_content: str,
) -> None:
    """Configured replacements preserve the public persisted-video result."""
    source_dir = tmp_path / "source" / "video"
    source_dir.mkdir(parents=True)
    _ = (source_dir / "video-id.json").write_text(
        json_dumps(
            {
                "video_id": "video-id",
                "words": [{"word": text, "start": 0, "end": 1}],
            }
        ),
        encoding="utf-8",
    )
    config = IngestionConfig.model_validate(
        {
            "paths": {"assets_folder": tmp_path},
            "video": {"corrections": corrections},
        }
    )

    output_path = preprocess_to_clean_text(
        core_cfg=BrainConfig(),
        config=config,
        only_types=["video"],
        workers=1,
    )["video"]
    rows = [json_loads(line) for line in output_path.read_text(encoding="utf-8").splitlines()]
    contents = [as_str(row.get("content")) for row in rows if is_json_dict(row)]

    assert contents == [expected_content]
