"""Vertex AI Search — low-level async Discovery Engine client.

Pure storage I/O layer:
- gRPC client lifecycle (``_get_async_client``)
- Request construction (``_build_search_request``)
- Endpoint resolution (``_endpoint_for_location``)

Result parsing is delegated to ``modules/retrieval/rag/vertex_parser.py``.
"""

from __future__ import annotations

import time

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ProviderError

logger = get_contextunit_logger(__name__)

_async_clients: dict[str, object] = {}


def _endpoint_for_location(location: str) -> str:
    """Resolve Discovery Engine API endpoint for a given location.

    Discovery Engine requires regional endpoints for regional resources:
    - location="us"  -> "us-discoveryengine.googleapis.com"
    - location="eu"  -> "eu-discoveryengine.googleapis.com"
    - location="global" -> "discoveryengine.googleapis.com"
    """
    loc = (location or "").strip().lower()
    if not loc or loc == "global":
        return "discoveryengine.googleapis.com"
    return f"{loc}-discoveryengine.googleapis.com"


def _get_async_client(*, api_endpoint: str):
    """Get or create async Discovery Engine client."""
    global _async_clients
    ep = (api_endpoint or "").strip() or "discoveryengine.googleapis.com"
    if ep not in _async_clients:
        from google.cloud import discoveryengine_v1 as discoveryengine  # type: ignore

        _async_clients[ep] = discoveryengine.SearchServiceAsyncClient(
            client_options={"api_endpoint": ep}
        )
        logger.debug("Created async SearchServiceAsyncClient (endpoint=%s)", ep)
    return _async_clients[ep]


def _build_search_request(
    query: str,
    max_results: int,
    source_type_filter: str | None,
    serving_config: str,
):
    from google.cloud import discoveryengine_v1 as discoveryengine  # type: ignore

    filter_expr = f'source_type: ANY("{source_type_filter}")' if source_type_filter else ""
    return discoveryengine.SearchRequest(
        serving_config=serving_config,
        query=query,
        page_size=max_results,
        filter=filter_expr,
        content_search_spec=discoveryengine.SearchRequest.ContentSearchSpec(
            snippet_spec=discoveryengine.SearchRequest.ContentSearchSpec.SnippetSpec(
                return_snippet=True,
            ),
            extractive_content_spec=discoveryengine.SearchRequest.ContentSearchSpec.ExtractiveContentSpec(
                max_extractive_answer_count=1,
                max_extractive_segment_count=1,
            ),
        ),
    )


async def search_vertex_ai_async(
    *,
    query: str,
    max_results: int,
    source_type_filter: str | None = None,
    project_id: str,
    location: str = "global",
    data_store_id: str,
) -> list:
    """Execute a Discovery Engine search and return parsed results.

    Args:
        query: Search query text.
        max_results: Maximum number of results to return.
        source_type_filter: Optional source_type filter value.
        project_id: GCP project ID.
        location: Discovery Engine location (default: "global").
        data_store_id: Discovery Engine data store ID.

    Returns:
        List of ``RetrievedDoc`` objects (parsed by vertex_parser).
    """
    from contextunity.router.modules.retrieval.rag.vertex_parser import parse_search_result

    serving_config = (
        f"projects/{project_id}/locations/{location}"
        f"/collections/default_collection"
        f"/dataStores/{data_store_id}/servingConfigs/default_search"
    )
    api_endpoint = _endpoint_for_location(location)

    logger.info(
        "Vertex AI Search START: query=%r datastore=%s location=%s endpoint=%s max_results=%d source_type=%s",
        query[:80],
        data_store_id,
        location,
        api_endpoint,
        max_results,
        source_type_filter or "all",
    )

    try:
        t0 = time.perf_counter()
        client = _get_async_client(api_endpoint=api_endpoint)
        request = _build_search_request(query, max_results, source_type_filter, serving_config)

        response = await client.search(request)
        results = []
        async for result in response:
            if doc := parse_search_result(result):
                results.append(doc)
            if len(results) >= max_results:
                break

        elapsed_ms = (time.perf_counter() - t0) * 1000
        relevance_scores = [d.relevance for d in results if hasattr(d, "relevance")]
        avg_relevance = sum(relevance_scores) / len(relevance_scores) if relevance_scores else 0.0
        max_relevance = max(relevance_scores) if relevance_scores else 0.0
        non_zero_count = sum(1 for r in relevance_scores if r > 0.0)

        logger.debug(
            "Vertex AI Search COMPLETE: query=%r datastore=%s results=%d elapsed_ms=%.1f "
            "avg_relevance=%.3f max_relevance=%.3f non_zero_relevance=%d/%d",
            query[:80],
            data_store_id,
            len(results),
            elapsed_ms,
            avg_relevance,
            max_relevance,
            non_zero_count,
            len(relevance_scores),
        )
        return results
    except Exception as e:
        logger.exception("Vertex AI Search failed for query: %s", query[:50])
        raise ProviderError(
            "Vertex AI Search failed",
            code="VERTEX_SEARCH_ERROR",
        ) from e


__all__ = ["search_vertex_ai_async", "_endpoint_for_location"]
