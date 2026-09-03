"""Process-backed import regression guards for Worker runtime modules."""

from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

pytestmark = pytest.mark.integration


def test_embedding_consume_runtime_imports_without_execution_engines() -> None:
    """PATH L's public runner must load without either execution-engine adapter."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            textwrap.dedent(
                """\
                import importlib.abc
                import sys

                class BlockExecutionEngines(importlib.abc.MetaPathFinder):
                    def find_spec(self, fullname, path=None, target=None):
                        if fullname == "contextunity.worker.engines" or fullname.startswith(
                            "contextunity.worker.engines."
                        ):
                            raise ModuleNotFoundError("execution engines are intentionally unavailable")
                        return None

                sys.meta_path.insert(0, BlockExecutionEngines())
                from contextunity.worker.jobs.embedding_enrichment_runtime import run_embedding_enrichment

                assert callable(run_embedding_enrichment)
                """
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
