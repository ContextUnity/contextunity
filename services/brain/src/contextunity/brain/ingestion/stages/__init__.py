"""Composable source-normalisation stages.

Retained stages preprocess source material and produce private intermediate
artifacts. Publishing into Brain is owned by the canonical ingestion APIs.
"""

from .enrich import enrich_clean_text

__all__ = ["enrich_clean_text"]
