"""Behavioral checks for explicit Brain embedding provider selection."""

from __future__ import annotations

import asyncio
import json
import sys
import traceback
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import SecretStr, ValidationError

from contextunity.brain.core.config.main import BrainConfig
from contextunity.brain.core.config.providers import EmbeddingProviderConfig
from contextunity.brain.core.exceptions import EmbeddingError
from contextunity.brain.embedding_space import DEFAULT_EMBEDDING_DIMENSION
from contextunity.brain.search_cells import QueryEmbedder, VectorBackendCapability
from contextunity.brain.service.embeddings import (
    DeterministicEmbedder,
    EmbeddingCache,
    HttpEmbedder,
    OnnxEmbedder,
    get_embedder,
    validate_embedding_vector,
)
from contextunity.brain.service.embeddings.onnx import (
    ImportlibOnnxDependencies,
    prefetch_onnx_assets,
)
from contextunity.brain.storage.sqlite import SqliteBrainStore

pytestmark = pytest.mark.unit


def test_default_profile_selects_local_onnx_with_matching_storage_dimension(
    tmp_path: Path,
) -> None:
    """A default deployment has one explicit local 768-dimensional vector space."""
    config = BrainConfig()

    assert config.embeddings.provider == "onnx"
    sqlite_store = SqliteBrainStore(db_path=str(tmp_path / "default-dimension.sqlite3"))

    assert config.embeddings.dimension == DEFAULT_EMBEDDING_DIMENSION
    assert config.embeddings.space_id == "embeddinggemma-300m-onnx-768-v1"
    assert config.postgres.vector_dim == config.embeddings.dimension
    assert sqlite_store.vector_dim == config.embeddings.dimension
    assert isinstance(get_embedder(config), OnnxEmbedder)
    assert config.embeddings.onnx_intra_op_threads == 2
    assert config.embeddings.onnx_cpu_mem_arena is False
    assert config.embeddings.onnx_mem_pattern is False


class _ScriptedOnnxEncoding:
    ids = [1]
    attention_mask = [1]


class _ScriptedOnnxTokenizer:
    def __init__(self, encoded: list[str]) -> None:
        self._encoded = encoded

    def encode(self, text: str) -> _ScriptedOnnxEncoding:
        self._encoded.append(text)
        return _ScriptedOnnxEncoding()


class _ScriptedOnnxOutput:
    def __init__(self, name: str) -> None:
        self.name = name


class _ScriptedOnnxVector:
    def __init__(self, row: list[float]) -> None:
        self._row = row

    def tolist(self) -> list[list[float]]:
        return [list(self._row)]


class _ScriptedOnnxSession:
    def __init__(self, *, output_name: str, row: list[float]) -> None:
        self._output_name = output_name
        self._row = row

    def get_outputs(self) -> list[_ScriptedOnnxOutput]:
        return [_ScriptedOnnxOutput(self._output_name)]

    def run(self, _unused: object, _inputs: object) -> list[_ScriptedOnnxVector]:
        return [_ScriptedOnnxVector(self._row)]


class _ScriptedOnnxDependencies:
    """Public ONNX adapter double; does not patch importlib or private module state."""

    def __init__(
        self,
        *,
        encoded: list[str],
        row: list[float] | None = None,
        output_name: str = "sentence_embedding",
        prefetch_error: str | None = None,
    ) -> None:
        self.encoded = encoded
        self.row = row if row is not None else [1.0] + [0.0] * 767
        self.output_name = output_name
        self.prefetch_error = prefetch_error
        self.prefetch_configs: list[EmbeddingProviderConfig] = []
        self.session_configs: list[EmbeddingProviderConfig] = []

    def prefetch_assets(self, config: EmbeddingProviderConfig) -> tuple[str, str]:
        if self.prefetch_error is not None:
            raise EmbeddingError(self.prefetch_error)
        self.prefetch_configs.append(config)
        return ("/cache/model.onnx", "/cache/tokenizer.json")

    def execution_providers(self, device: str) -> list[str]:
        _ = device
        return ["CPUExecutionProvider"]

    def inference_session(
        self,
        model_path: str,
        *,
        config: EmbeddingProviderConfig,
        providers: Sequence[str],
    ) -> object:
        _ = model_path, providers
        self.session_configs.append(config)
        return _ScriptedOnnxSession(output_name=self.output_name, row=self.row)

    def tokenizer_from_file(self, tokenizer_path: str) -> object:
        _ = tokenizer_path
        return _ScriptedOnnxTokenizer(self.encoded)

    def int64_array(self, rows: list[list[int]]) -> object:
        return rows


@pytest.mark.asyncio
async def test_onnx_query_and_document_share_prefixed_runtime_input() -> None:
    """Query and document roles share the durable v1 prefix at the ONNX runtime boundary."""
    encoded: list[str] = []
    dependencies = _ScriptedOnnxDependencies(encoded=encoded)
    embedder = get_embedder(
        BrainConfig(),
        onnx_dependencies=dependencies,
        embedding_cache=EmbeddingCache(),
    )

    assert isinstance(embedder, OnnxEmbedder)
    await embedder.embed_query_async("reset password")
    await embedder.embed_document_async("password recovery instructions")

    assert encoded == [
        "task: sentence similarity | query: reset password",
        "task: sentence similarity | query: password recovery instructions",
    ]
    assert [item.onnx_intra_op_threads for item in dependencies.session_configs] == [2]
    assert [item.space_id for item in dependencies.prefetch_configs] == [
        "embeddinggemma-300m-onnx-768-v1",
    ]


@pytest.mark.asyncio
async def test_onnx_factory_caches_validated_vector_without_loading_warm_dependencies() -> None:
    """The public factory keeps identical ONNX inputs in the validated embedding cache."""
    text = "reset password"
    cache = EmbeddingCache()
    dependencies = _ScriptedOnnxDependencies(
        encoded=[],
        row=[3.0, 4.0] + [0.0] * 766,
    )
    embedder = get_embedder(
        BrainConfig(),
        onnx_dependencies=dependencies,
        embedding_cache=cache,
    )

    assert isinstance(embedder, OnnxEmbedder)
    first = await embedder.embed_async(text)
    second = await embedder.embed_async(text)

    assert first == [0.6, 0.8] + [0.0] * 766
    assert second == first
    assert cache.stats == {
        "hits": 1,
        "misses": 1,
        "hit_rate": "50%",
        "memory_size": 1,
        "redis_available": False,
    }
    assert dependencies.encoded == ["task: sentence similarity | query: reset password"]
    assert dependencies.prefetch_configs == [BrainConfig().embeddings]
    assert dependencies.session_configs == [BrainConfig().embeddings]

    warm_dependencies = _ScriptedOnnxDependencies(encoded=[])
    warm_embedder = get_embedder(
        BrainConfig(),
        onnx_dependencies=warm_dependencies,
        embedding_cache=cache,
    )

    assert isinstance(warm_embedder, OnnxEmbedder)
    assert await warm_embedder.embed_async(text) == first
    assert warm_dependencies.encoded == []
    assert warm_dependencies.prefetch_configs == []
    assert warm_dependencies.session_configs == []


@pytest.mark.asyncio
async def test_http_factory_uses_an_injected_warm_cache() -> None:
    """The public factory gives HTTP providers the caller's already-warm cache."""
    config = BrainConfig.model_validate(
        {
            "postgres": {"vector_dim": 3},
            "embeddings": {
                "provider": "openai",
                "space_id": "remote-3-v1",
                "model": "text-embedding-3-small",
                "dimension": 3,
                "endpoint": "http://127.0.0.1:1/unreachable",
            },
        }
    )
    cache = EmbeddingCache()
    text = "factory-warm-http"
    expected = [0.1, 0.2, 0.3]
    await cache.put(
        "remote-3-v1:openai:text-embedding-3-small:3",
        text,
        expected,
    )

    embedder = get_embedder(config, embedding_cache=cache)

    assert isinstance(embedder, HttpEmbedder)
    assert await embedder.embed_async(text) == expected


class _FailIfLoadedSentenceTransformers(ModuleType):
    class SentenceTransformer:
        def __init__(self, model_name: str) -> None:
            raise AssertionError(f"warm factory path must not load {model_name}")


@pytest.mark.asyncio
async def test_sentence_transformers_factory_uses_an_injected_warm_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public factory gives local SentenceTransformers the caller's warm cache."""
    config = BrainConfig.model_validate(
        {
            "postgres": {"vector_dim": 3},
            "embeddings": {
                "provider": "sentence_transformers",
                "space_id": "sentence-test-3-v1",
                "model": "sentence-test",
                "dimension": 3,
            },
        }
    )
    cache = EmbeddingCache()
    text = "factory-warm-sentence-transformers"
    expected = [0.1, 0.2, 0.3]
    await cache.put(
        "sentence-test-3-v1:sentence_transformers:sentence-test:3",
        text,
        expected,
    )
    monkeypatch.setitem(
        sys.modules,
        "sentence_transformers",
        _FailIfLoadedSentenceTransformers("sentence_transformers"),
    )

    embedder = get_embedder(config, embedding_cache=cache)

    assert await embedder.embed_async(text) == expected


@pytest.mark.parametrize("provider", ["sentence_transformers", "deterministic", "openai"])
def test_non_onnx_provider_rejects_onnx_runtime_tuning(provider: str) -> None:
    data: dict[str, object] = {
        "provider": provider,
        "space_id": "other-space-v1",
        "model": "other-model",
        "onnx_intra_op_threads": 4,
    }
    if provider == "openai":
        data["endpoint"] = "https://example.invalid/v1/embeddings"

    with pytest.raises(ValidationError, match="onnx_.*require provider=onnx"):
        EmbeddingProviderConfig.model_validate(data)


def test_configuration_rejects_storage_dimension_mismatch() -> None:
    """DDL and provider configuration cannot silently describe different spaces."""
    with pytest.raises(ValidationError, match="postgres.vector_dim must equal"):
        BrainConfig.model_validate(
            {
                "postgres": {"vector_dim": 384},
                "embeddings": {"dimension": 768},
            }
        )


@pytest.mark.parametrize("provider", ["openai", "ollama", "vllm"])
def test_http_provider_requires_explicit_model_endpoint_and_space(provider: str) -> None:
    """Changing provider cannot inherit ONNX model or guessed endpoint defaults."""
    with pytest.raises(ValidationError):
        EmbeddingProviderConfig.model_validate({"provider": provider})


def test_explicit_http_provider_can_match_a_nondefault_storage_dimension() -> None:
    """An operator-selected remote vector space is valid only with matching DDL."""
    config = BrainConfig.model_validate(
        {
            "postgres": {"vector_dim": 1536},
            "embeddings": {
                "provider": "openai",
                "space_id": "text-embedding-3-small-1536-v1",
                "model": "text-embedding-3-small",
                "dimension": 1536,
                "endpoint": "https://api.openai.com/v1/embeddings",
            },
        }
    )

    assert config.embeddings.model_cache_dir is None


def test_test_provider_is_rejected_outside_debug() -> None:
    """Deterministic vectors cannot be enabled in a normal deployment."""
    with pytest.raises(ValidationError, match="permitted only when brain.debug=true"):
        BrainConfig.model_validate(
            {
                "embeddings": {
                    "provider": "deterministic",
                    "space_id": "test-768-v1",
                    "model": "test",
                }
            }
        )


def test_deterministic_provider_has_configured_native_dimension() -> None:
    """The service-boundary test provider cannot mask a vector-width regression."""
    config = EmbeddingProviderConfig(
        provider="deterministic",
        space_id="test-4-v1",
        model="test",
        dimension=4,
    )

    assert len(DeterministicEmbedder(config).embed("one")) == 4
    with pytest.raises(EmbeddingError, match="dimension mismatch"):
        validate_embedding_vector([0.1], config=config)


def test_onnx_provider_downloads_external_model_data() -> None:
    """The quantized graph is unusable unless its adjacent external weights exist."""
    downloads: list[tuple[str | None, str, str]] = []

    class FakeHub:
        @staticmethod
        def hf_hub_download(
            *,
            repo_id: str,
            filename: str,
            cache_dir: Path,
            revision: str,
            local_files_only: bool,
            subfolder: str | None = None,
        ) -> str:
            del repo_id, cache_dir
            assert local_files_only is False
            downloads.append((subfolder, filename, revision))
            return f"/cache/{subfolder + '/' if subfolder else ''}{filename}"

    config = EmbeddingProviderConfig(
        provider="onnx",
        space_id="embeddinggemma-768-v1",
        model="onnx-community/embeddinggemma-300m-ONNX",
        dimension=768,
    )
    model_path, tokenizer_path = ImportlibOnnxDependencies(hub=FakeHub()).prefetch_assets(config)

    assert model_path.endswith("onnx/model_quantized.onnx")
    assert tokenizer_path.endswith("tokenizer.json")
    assert downloads == [
        ("onnx", "model_quantized.onnx", "5090578d9565bb06545b4552f76e6bc2c93e4a66"),
        (
            "onnx",
            "model_quantized.onnx_data",
            "5090578d9565bb06545b4552f76e6bc2c93e4a66",
        ),
        (None, "tokenizer.json", "5090578d9565bb06545b4552f76e6bc2c93e4a66"),
    ]


class _CacheDirRecordingHub:
    def __init__(self) -> None:
        self.cache_dirs: set[Path] = set()

    def hf_hub_download(self, *, cache_dir: Path, filename: str, **_: object) -> str:
        self.cache_dirs.add(cache_dir)
        return filename


@pytest.mark.parametrize(
    ("xdg_cache_home", "model_cache_dir", "expected"),
    [
        ("{tmp}/xdg", None, "{tmp}/xdg/contextunity/huggingface"),
        (None, None, "{tmp}/home/.cache/contextunity/huggingface"),
        ("", None, "{tmp}/home/.cache/contextunity/huggingface"),
        ("relative/cache", None, "{tmp}/home/.cache/contextunity/huggingface"),
        ("{tmp}/xdg", "{tmp}/models", "{tmp}/models"),
    ],
    ids=["xdg_cache_home", "home_default", "empty_xdg", "relative_xdg_ignored", "explicit_wins"],
)
def test_onnx_model_cache_dir_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    xdg_cache_home: str | None,
    model_cache_dir: str | None,
    expected: str,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    if xdg_cache_home is None:
        monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    else:
        monkeypatch.setenv("XDG_CACHE_HOME", xdg_cache_home.format(tmp=tmp_path))
    config = EmbeddingProviderConfig(
        provider="onnx",
        space_id="embeddinggemma-768-v1",
        model="onnx-community/embeddinggemma-300m-ONNX",
        dimension=768,
        model_cache_dir=None if model_cache_dir is None else model_cache_dir.format(tmp=tmp_path),
    )
    hub = _CacheDirRecordingHub()

    _ = ImportlibOnnxDependencies(hub=hub).prefetch_assets(config)

    assert hub.cache_dirs == {Path(expected.format(tmp=tmp_path))}


def test_onnx_prefetch_rejects_unsupported_model() -> None:
    config = EmbeddingProviderConfig(
        provider="onnx",
        space_id="other-onnx-768-v1",
        model="other/model",
        dimension=768,
    )

    with pytest.raises(EmbeddingError, match="Unsupported ONNX embedding model"):
        prefetch_onnx_assets(config)


@pytest.mark.asyncio
async def test_onnx_adapter_rejects_dimension_mismatch() -> None:
    dependencies = _ScriptedOnnxDependencies(encoded=[], row=[0.1, 0.2, 0.3])
    embedder = OnnxEmbedder(
        EmbeddingProviderConfig(),
        cache=EmbeddingCache(),
        dependencies=dependencies,
    )

    with pytest.raises(EmbeddingError, match="dimension mismatch"):
        await embedder.embed_async("hello")


@pytest.mark.asyncio
async def test_onnx_adapter_rejects_missing_sentence_embedding() -> None:
    dependencies = _ScriptedOnnxDependencies(
        encoded=[],
        output_name="pooler_output",
    )
    embedder = OnnxEmbedder(
        EmbeddingProviderConfig(),
        cache=EmbeddingCache(),
        dependencies=dependencies,
    )

    with pytest.raises(EmbeddingError, match="sentence_embedding"):
        await embedder.embed_async("hello")


@pytest.mark.asyncio
async def test_onnx_adapter_surfaces_prefetch_error() -> None:
    dependencies = _ScriptedOnnxDependencies(
        encoded=[],
        prefetch_error="ONNX embeddings require the contextunity-brain ONNX dependencies",
    )
    embedder = OnnxEmbedder(
        EmbeddingProviderConfig(),
        cache=EmbeddingCache(),
        dependencies=dependencies,
    )

    with pytest.raises(EmbeddingError, match="ONNX embeddings require"):
        await embedder.embed_async("hello")


@pytest.mark.asyncio
async def test_text_fallback_does_not_load_a_provider_without_vector_storage() -> None:
    """PATH L stays usable for text retrieval when sqlite-vec is not installed."""
    from contextunity.brain.search_cells import BrainSearchCellsEmbedder

    class NoVectorStorage(VectorBackendCapability):
        def vector_backend_available(self) -> bool:
            return False

    class NeverCalledEmbedder(QueryEmbedder):
        async def embed_query_async(self, text: str) -> list[float]:
            del text
            raise AssertionError("text fallback must not call the embedding provider")

    adapter = BrainSearchCellsEmbedder(
        storage=NoVectorStorage(),
        embedder=NeverCalledEmbedder(),
        dimension=3,
    )

    result = await adapter.embed("documentation")
    assert result.vector == (0.0, 0.0, 0.0)
    assert result.ranking_mode == "lexical"
    assert result.degraded_reason == "vector_backend_unavailable"


@pytest.mark.asyncio
async def test_text_fallback_does_not_load_unavailable_provider_with_vector_storage() -> None:
    """Text retrieval stays usable when optional provider packages are unavailable."""
    from contextunity.brain.search_cells import BrainSearchCellsEmbedder

    class VectorStorage(VectorBackendCapability):
        def vector_backend_available(self) -> bool:
            return True

    class NeverCalledEmbedder(QueryEmbedder):
        async def embed_query_async(self, text: str) -> list[float]:
            _ = text
            raise AssertionError("degraded runtime must not call the embedding provider")

    adapter = BrainSearchCellsEmbedder(
        storage=VectorStorage(),
        embedder=NeverCalledEmbedder(),
        dimension=3,
        runtime_available=False,
    )

    result = await adapter.embed("documentation")
    assert result.vector == (0.0, 0.0, 0.0)
    assert result.ranking_mode == "lexical"
    assert result.degraded_reason == "embedding_runtime_unavailable"


@pytest.mark.asyncio
async def test_query_embedding_provider_failure_degrades_to_lexical_result() -> None:
    """A provider failure after startup preserves canonical text retrieval."""
    from contextunity.brain.core.exceptions import EmbeddingError
    from contextunity.brain.search_cells import BrainSearchCellsEmbedder

    class VectorStorage(VectorBackendCapability):
        def vector_backend_available(self) -> bool:
            return True

    class FailingEmbedder(QueryEmbedder):
        async def embed_query_async(self, text: str) -> list[float]:
            _ = text
            raise EmbeddingError("provider unavailable")

    result = await BrainSearchCellsEmbedder(
        storage=VectorStorage(),
        embedder=FailingEmbedder(),
        dimension=3,
    ).embed("documentation")

    assert result.vector == (0.0, 0.0, 0.0)
    assert result.ranking_mode == "lexical"
    assert result.degraded_reason == "embedding_provider_unavailable"


@dataclass(frozen=True)
class _HttpRequest:
    path: str
    body: bytes


@dataclass(frozen=True)
class _HttpResponse:
    status_code: int
    body: bytes
    content_type: str = "application/json"


def _json_response(status_code: int, payload: dict[str, object]) -> _HttpResponse:
    return _HttpResponse(status_code=status_code, body=json.dumps(payload).encode())


@asynccontextmanager
async def _http_embedding_server(
    handler: Callable[[_HttpRequest], _HttpResponse | None],
) -> AsyncGenerator[str, None]:
    """Expose a real loopback HTTP boundary without patching ``httpx`` globally."""

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request_line = (await reader.readline()).decode().rstrip("\r\n")
            _method, path, _version = request_line.split(" ", maxsplit=2)
            content_length = 0
            while header := (await reader.readline()).decode().rstrip("\r\n"):
                name, _separator, value = header.partition(":")
                if name.lower() == "content-length":
                    content_length = int(value.strip())
            response = handler(
                _HttpRequest(path=path, body=await reader.readexactly(content_length))
            )
            if response is None:
                return
            writer.write(
                (
                    f"HTTP/1.1 {response.status_code} response\r\n"
                    f"Content-Type: {response.content_type}\r\n"
                    f"Content-Length: {len(response.body)}\r\n"
                    "Connection: close\r\n\r\n"
                ).encode()
                + response.body
            )
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(serve, host="127.0.0.1", port=0)
    try:
        sockets = server.sockets
        assert sockets is not None and sockets
        port = sockets[0].getsockname()[1]
        assert isinstance(port, int)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.close()
        await server.wait_closed()


class TestHttpProviderFailsClosed:
    """HTTP providers expose transport and output defects as typed failures."""

    def test_embed_raises_when_called_from_running_loop(self) -> None:
        config = EmbeddingProviderConfig(
            provider="openai",
            space_id="remote-3-v1",
            model="text-embedding-3-small",
            dimension=1536,
            endpoint="https://example.invalid/v1/embeddings",
        )
        embedder = HttpEmbedder(config, cache=EmbeddingCache())

        async def call_sync_embed() -> None:
            with pytest.raises(RuntimeError, match="embed_async"):
                embedder.embed("hello")

        asyncio.run(call_sync_embed())

    @pytest.mark.asyncio
    async def test_embed_async_caches_a_validated_http_response(self) -> None:
        config = EmbeddingProviderConfig(
            provider="openai",
            space_id="remote-3-v1",
            model="text-embedding-3-small",
            dimension=3,
            endpoint="http://127.0.0.1:1/placeholder",
        )
        requests: list[_HttpRequest] = []

        def handler(request: _HttpRequest) -> _HttpResponse:
            requests.append(request)
            return _json_response(200, {"data": [{"embedding": [0.1, 0.2, 0.3]}]})

        async with _http_embedding_server(handler) as host:
            embedder = HttpEmbedder(
                config.model_copy(update={"endpoint": f"{host}/v1/embeddings"}),
                cache=EmbeddingCache(),
            )

            assert await embedder.embed_async("cacheable input") == [0.1, 0.2, 0.3]
            assert await embedder.embed_async("cacheable input") == [0.1, 0.2, 0.3]
        assert [request.path for request in requests] == ["/v1/embeddings"]
        assert b"cacheable input" in requests[0].body

    @pytest.mark.asyncio
    async def test_embed_async_preserves_typed_malformed_vector_error(self) -> None:
        config = EmbeddingProviderConfig(
            provider="openai",
            space_id="remote-3-v1",
            model="text-embedding-3-small",
            dimension=3,
            endpoint="http://127.0.0.1:1/placeholder",
        )

        def handler(_request: _HttpRequest) -> _HttpResponse:
            return _json_response(200, {"data": [{"embedding": []}]})

        async with _http_embedding_server(handler) as host:
            with pytest.raises(EmbeddingError, match="dimension mismatch") as error:
                await HttpEmbedder(
                    config.model_copy(update={"endpoint": f"{host}/v1/embeddings"}),
                    cache=EmbeddingCache(),
                ).embed_async("hello")

        assert error.value.code == "BRAIN_EMBEDDING_FAILED"
        assert error.value.__cause__ is None
        assert error.value.__context__ is None

    @pytest.mark.asyncio
    async def test_embed_async_redacts_transport_failure(self) -> None:
        api_key = "super-secret-key"
        input_text = "customer-private-input"
        upstream = "upstream-secret-body"
        config = EmbeddingProviderConfig(
            provider="openai",
            space_id="remote-3-v1",
            model="text-embedding-3-small",
            dimension=1536,
            endpoint="http://127.0.0.1:1/placeholder",
            api_key=SecretStr(api_key),
        )

        def handler(_request: _HttpRequest) -> None:
            return None

        async with _http_embedding_server(handler) as host:
            endpoint = f"{host}/tenant-42/{upstream}"
            with pytest.raises(EmbeddingError) as error:
                await HttpEmbedder(
                    config.model_copy(update={"endpoint": endpoint}), cache=EmbeddingCache()
                ).embed_async(input_text)

        _assert_redacted_embedding_error(
            error.value,
            expected="HTTP embedding request failed: RemoteProtocolError",
            secrets=(api_key, endpoint, input_text, upstream),
        )

    @pytest.mark.asyncio
    async def test_embed_async_redacts_http_status_failure(self) -> None:
        api_key = "super-secret-key"
        input_text = "customer-private-input"
        upstream = "upstream-secret-body"
        config = EmbeddingProviderConfig(
            provider="openai",
            space_id="remote-3-v1",
            model="text-embedding-3-small",
            dimension=1536,
            endpoint="http://127.0.0.1:1/placeholder",
            api_key=SecretStr(api_key),
        )

        def handler(_request: _HttpRequest) -> _HttpResponse:
            return _HttpResponse(401, upstream.encode(), content_type="text/plain")

        async with _http_embedding_server(handler) as host:
            endpoint = f"{host}/tenant-42/embeddings"
            with pytest.raises(EmbeddingError) as error:
                await HttpEmbedder(
                    config.model_copy(update={"endpoint": endpoint}), cache=EmbeddingCache()
                ).embed_async(input_text)

        _assert_redacted_embedding_error(
            error.value,
            expected="HTTP embedding request failed: HTTPStatusError",
            secrets=(api_key, endpoint, input_text, upstream),
        )


def _assert_redacted_embedding_error(
    error: EmbeddingError, *, expected: str, secrets: tuple[str, ...]
) -> None:
    rendered = "".join(traceback.format_exception(error))
    assert str(error) == expected
    assert error.code == "BRAIN_EMBEDDING_FAILED"
    assert error.__cause__ is None
    assert error.__context__ is None
    assert error.details == {}
    surfaces = f"{error!s}{error!r}{rendered}{error.details}"
    for secret in secrets:
        assert secret not in surfaces
