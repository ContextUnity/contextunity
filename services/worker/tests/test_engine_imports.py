"""Import-time regression guards for worker task engines.

The engine modules annotate runtime signatures with ``RedisHuey`` / ``SqliteHuey``
and ``Temporal`` types that are imported only under ``TYPE_CHECKING``. Without
``from __future__ import annotations`` those annotations are evaluated at import
time and raise ``NameError: name 'RedisHuey' is not defined`` — crashing the
worker on startup. Importing each module (and instantiating the engine) proves
the annotations stay lazy.
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

_ENGINE_MODULES = [
    "contextunity.worker.engines.base",
    "contextunity.worker.engines.huey_engine",
    "contextunity.worker.engines.temporal_engine",
]


@pytest.mark.parametrize("module_name", _ENGINE_MODULES)
def test_engine_module_imports_without_nameerror(module_name):
    """Each engine module must import cleanly (no runtime annotation evaluation)."""
    module = importlib.import_module(module_name)
    assert module is not None


def test_huey_engine_instantiates_without_redis():
    """``HueyEngine()`` must construct even though its ``__init__`` annotation
    references the ``TYPE_CHECKING``-only ``RedisHuey``/``SqliteHuey`` names."""
    from contextunity.worker.engines.huey_engine import HueyEngine

    engine = HueyEngine()
    assert engine.huey is None


def test_embedding_consume_runtime_has_no_engine_dependency() -> None:
    """PATH L shared consume code must not import either execution engine."""
    from contextunity.worker.jobs import embedding_enrichment_runtime

    tree = ast.parse(Path(embedding_enrichment_runtime.__file__).read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".", 1)[0]
        for statement in ast.walk(tree)
        if isinstance(statement, (ast.Import, ast.ImportFrom))
        for alias in statement.names
    }
    assert "temporalio" not in imported
    assert "huey" not in imported


def test_temporal_adapter_owns_embedding_retry_waiting() -> None:
    """Provider activities must not hide non-deterministic retry sleeping."""
    from contextunity.worker.jobs import embedding_enrichment

    source = Path(embedding_enrichment.__file__).read_text(encoding="utf-8")
    assert "workflow.sleep(" in source
    assert "asyncio.sleep(" not in source


pytestmark = pytest.mark.unit
