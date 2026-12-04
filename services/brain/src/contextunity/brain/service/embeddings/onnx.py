"""In-process ONNX Runtime adapter for the default local embedding profile."""

from __future__ import annotations

import asyncio
import importlib
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from contextunity.core.config import get_env
from contextunity.core.narrowing import object_attr
from contextunity.core.types import is_object_iterable, is_object_list

from contextunity.brain.core.config.providers import EmbeddingProviderConfig
from contextunity.brain.core.exceptions import EmbeddingError

from .cache import EmbeddingCache, get_embedding_cache
from .contracts import run_coroutine_sync, validate_embedding_vector

_MODEL = "onnx-community/embeddinggemma-300m-ONNX"
_MODEL_REVISION = "5090578d9565bb06545b4552f76e6bc2c93e4a66"
_MODEL_FILE = "model_quantized.onnx"
_MODEL_DATA_FILE = "model_quantized.onnx_data"
_TOKENIZER_FILE = "tokenizer.json"
# This is the durable v1 vector-space contract. Do not change it in place:
# prefix changes require storage isolation and a complete reindex first.
_TASK_PREFIX = "task: sentence similarity | query: "
_MAX_TOKENS = 2048
_ONNX_IMPORT_ERROR = "ONNX embeddings require the contextunity-brain ONNX dependencies"


class OnnxDependencies(Protocol):
    """Typed prefetch and runtime surface for optional ONNX third-party packages."""

    def prefetch_assets(self, config: EmbeddingProviderConfig) -> tuple[str, str]:
        """Resolve the pinned graph and tokenizer paths for ``config``."""
        ...

    def execution_providers(self, device: str) -> list[str]:
        """Resolve the ONNX execution-provider list for ``device``."""
        ...

    def inference_session(
        self,
        model_path: str,
        *,
        config: EmbeddingProviderConfig,
        providers: Sequence[str],
    ) -> object:
        """Load one inference session for ``model_path``."""
        ...

    def tokenizer_from_file(self, tokenizer_path: str) -> object:
        """Load and bound the pinned tokenizer used by durable v1 embeddings."""
        ...

    def int64_array(self, rows: list[list[int]]) -> object:
        """Build the int64 input tensor expected by the ONNX graph."""
        ...


def _call_attribute(target: object, name: str, *args: object, **kwargs: object) -> object:
    """Call a third-party attribute through one typed optional-SDK boundary."""
    function = object_attr(target, name)
    if not callable(function):
        raise EmbeddingError(f"ONNX dependency does not provide {name}()")
    return function(*args, **kwargs)


def _object_items(value: object, *, error: str) -> list[object]:
    if not is_object_iterable(value):
        raise EmbeddingError(error)
    return list(value)


def _integer_items(value: object, *, error: str) -> list[int]:
    values = _object_items(value, error=error)
    integers: list[int] = []
    for item in values:
        if not isinstance(item, int) or isinstance(item, bool):
            raise EmbeddingError(error)
        integers.append(item)
    return integers


def _vector_from_output(value: object) -> list[float]:
    matrix = _call_attribute(value, "tolist")
    if not is_object_list(matrix) or not matrix or not is_object_list(matrix[0]):
        raise EmbeddingError("ONNX embedding model returned a malformed vector")
    row = matrix[0]
    vector: list[float] = []
    for item in row:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise EmbeddingError("ONNX embedding model returned a malformed vector")
        vector.append(float(item))
    return vector


def _import_onnx_module(name: str) -> object:
    try:
        return importlib.import_module(name)
    except ImportError as exc:
        if name == "numpy":
            raise EmbeddingError("ONNX embeddings require numpy") from exc
        raise EmbeddingError(_ONNX_IMPORT_ERROR) from exc


def resolve_model_cache_dir(config: EmbeddingProviderConfig) -> Path:
    """Return the Hugging Face cache directory for the ONNX model assets.

    ``config.model_cache_dir`` wins when set. Otherwise the directory is
    ``$XDG_CACHE_HOME/contextunity/huggingface`` when ``XDG_CACHE_HOME`` is a
    non-empty absolute path, else ``~/.cache/contextunity/huggingface``.
    """
    if config.model_cache_dir:
        return Path(config.model_cache_dir).expanduser()
    xdg_cache_home = Path(get_env("XDG_CACHE_HOME") or "")
    cache_home = xdg_cache_home if xdg_cache_home.is_absolute() else Path.home() / ".cache"
    return cache_home / "contextunity" / "huggingface"


class ImportlibOnnxDependencies:
    """Production ONNX adapter: current importlib imports and Hub prefetch."""

    def __init__(self, *, hub: object | None = None) -> None:
        self._hub = hub

    def prefetch_assets(self, config: EmbeddingProviderConfig) -> tuple[str, str]:
        if config.model != _MODEL:
            raise EmbeddingError(
                f"Unsupported ONNX embedding model: {config.model}; supported={_MODEL}"
            )
        hub_module = self._hub if self._hub is not None else _import_onnx_module("huggingface_hub")
        cache_dir = resolve_model_cache_dir(config)
        local_files_only = (get_env("HF_HUB_OFFLINE") or "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        model_path = _call_attribute(
            hub_module,
            "hf_hub_download",
            repo_id=_MODEL,
            revision=_MODEL_REVISION,
            local_files_only=local_files_only,
            subfolder="onnx",
            filename=_MODEL_FILE,
            cache_dir=cache_dir,
        )
        model_data_path = _call_attribute(
            hub_module,
            "hf_hub_download",
            repo_id=_MODEL,
            revision=_MODEL_REVISION,
            local_files_only=local_files_only,
            subfolder="onnx",
            filename=_MODEL_DATA_FILE,
            cache_dir=cache_dir,
        )
        tokenizer_path = _call_attribute(
            hub_module,
            "hf_hub_download",
            repo_id=_MODEL,
            revision=_MODEL_REVISION,
            local_files_only=local_files_only,
            filename=_TOKENIZER_FILE,
            cache_dir=cache_dir,
        )
        if (
            not isinstance(model_path, str)
            or not isinstance(model_data_path, str)
            or not isinstance(tokenizer_path, str)
        ):
            raise EmbeddingError("ONNX model download returned an invalid asset path")
        return model_path, tokenizer_path

    def execution_providers(self, device: str) -> list[str]:
        runtime_module = _import_onnx_module("onnxruntime")
        available_values = _object_items(
            _call_attribute(runtime_module, "get_available_providers"),
            error="onnxruntime returned malformed execution providers",
        )
        available = {value for value in available_values if isinstance(value, str)}
        candidates = {
            "cuda": "CUDAExecutionProvider",
            "coreml": "CoreMLExecutionProvider",
            "dml": "DmlExecutionProvider",
        }
        if device == "cpu":
            return ["CPUExecutionProvider"]
        if device == "auto":
            for preferred in (
                "CUDAExecutionProvider",
                "CoreMLExecutionProvider",
                "DmlExecutionProvider",
            ):
                if preferred in available:
                    return [preferred, "CPUExecutionProvider"]
            return ["CPUExecutionProvider"]
        preferred = candidates[device]
        if preferred not in available:
            raise EmbeddingError(
                f"Configured ONNX device={device} is unavailable; install its runtime or use device=auto"
            )
        return [preferred, "CPUExecutionProvider"]

    def inference_session(
        self,
        model_path: str,
        *,
        config: EmbeddingProviderConfig,
        providers: Sequence[str],
    ) -> object:
        runtime_module = _import_onnx_module("onnxruntime")
        options = _call_attribute(runtime_module, "SessionOptions")
        setattr(options, "intra_op_num_threads", config.onnx_intra_op_threads)
        setattr(options, "inter_op_num_threads", 1)
        setattr(options, "enable_cpu_mem_arena", config.onnx_cpu_mem_arena)
        setattr(options, "enable_mem_pattern", config.onnx_mem_pattern)
        setattr(
            options,
            "execution_mode",
            object_attr(object_attr(runtime_module, "ExecutionMode"), "ORT_SEQUENTIAL"),
        )
        setattr(
            options,
            "graph_optimization_level",
            object_attr(
                object_attr(runtime_module, "GraphOptimizationLevel"),
                "ORT_ENABLE_ALL",
            ),
        )
        _ = _call_attribute(
            options, "add_session_config_entry", "session.intra_op.allow_spinning", "0"
        )
        _ = _call_attribute(
            options, "add_session_config_entry", "session.inter_op.allow_spinning", "0"
        )
        return _call_attribute(
            runtime_module,
            "InferenceSession",
            model_path,
            sess_options=options,
            providers=list(providers),
        )

    def tokenizer_from_file(self, tokenizer_path: str) -> object:
        tokenizer_module = _import_onnx_module("tokenizers")
        tokenizer_type = object_attr(tokenizer_module, "Tokenizer")
        tokenizer = _call_attribute(tokenizer_type, "from_file", tokenizer_path)
        _ = _call_attribute(tokenizer, "enable_padding")
        _ = _call_attribute(tokenizer, "enable_truncation", max_length=_MAX_TOKENS)
        return tokenizer

    def int64_array(self, rows: list[list[int]]) -> object:
        numpy_module = _import_onnx_module("numpy")
        int64 = object_attr(numpy_module, "int64")
        return _call_attribute(numpy_module, "asarray", rows, dtype=int64)


def prefetch_onnx_assets(config: EmbeddingProviderConfig) -> tuple[str, str]:
    """Resolve the pinned graph, external weights, and tokenizer into one cache."""
    return ImportlibOnnxDependencies().prefetch_assets(config)


class OnnxEmbedder:
    """Lazy EmbeddingGemma ONNX provider with a fixed native 768-dimensional space."""

    def __init__(
        self,
        config: EmbeddingProviderConfig,
        *,
        cache: EmbeddingCache | None = None,
        dependencies: OnnxDependencies | None = None,
    ) -> None:
        self._config = config
        self._cache = cache or get_embedding_cache()
        self._dependencies = (
            dependencies if dependencies is not None else ImportlibOnnxDependencies()
        )
        self._session: object | None = None
        self._tokenizer: object | None = None
        self._output_index: int | None = None
        self._load_lock = asyncio.Lock()
        self._identity = f"{config.space_id}:{config.provider}:{config.model}:{config.dimension}"

    def embed(self, text: str) -> list[float]:
        """Synchronously generate one vector in the durable v1 space."""
        return run_coroutine_sync(lambda: self.embed_async(text))

    async def embed_async(self, text: str) -> list[float]:
        """Generate one normalized embedding without changing the durable space."""
        cached = await self._cache.get(self._identity, text)
        if cached is not None:
            return validate_embedding_vector(cached, config=self._config)
        await self._ensure_loaded()
        vector = await asyncio.to_thread(self._embed_blocking, _TASK_PREFIX + text)
        vector = validate_embedding_vector(vector, config=self._config)
        await self._cache.put(self._identity, text, vector)
        return vector

    async def embed_query_async(self, text: str) -> list[float]:
        """Keep query vectors compatible with existing durable v1 vectors."""
        return await self.embed_async(text)

    async def embed_document_async(self, text: str) -> list[float]:
        """Keep document vectors compatible with existing durable v1 vectors."""
        return await self.embed_async(text)

    async def _ensure_loaded(self) -> None:
        if self._session is not None:
            return
        async with self._load_lock:
            if self._session is None:
                await asyncio.to_thread(self._load_blocking)

    def _load_blocking(self) -> None:
        model_path, tokenizer_path = self._dependencies.prefetch_assets(self._config)
        session = self._dependencies.inference_session(
            model_path,
            config=self._config,
            providers=self._dependencies.execution_providers(self._config.device),
        )
        outputs = _object_items(
            _call_attribute(session, "get_outputs"),
            error="ONNX embedding model returned malformed output metadata",
        )
        output_names = [
            name for output in outputs if isinstance(name := object_attr(output, "name"), str)
        ]
        if "sentence_embedding" not in output_names:
            raise EmbeddingError("ONNX embedding model has no sentence_embedding output")
        self._session = session
        self._tokenizer = self._dependencies.tokenizer_from_file(tokenizer_path)
        self._output_index = output_names.index("sentence_embedding")

    def _embed_blocking(self, text: str) -> list[float]:
        session = self._session
        tokenizer = self._tokenizer
        output_index = self._output_index
        if session is None or tokenizer is None or output_index is None:
            raise EmbeddingError("ONNX embedding model is not loaded")
        encoding = _call_attribute(tokenizer, "encode", text)
        input_ids = _integer_items(
            object_attr(encoding, "ids"), error="ONNX tokenizer returned invalid input ids"
        )
        attention_mask = _integer_items(
            object_attr(encoding, "attention_mask"),
            error="ONNX tokenizer returned invalid attention mask",
        )
        model_inputs: dict[str, object] = {
            "input_ids": self._dependencies.int64_array([input_ids]),
            "attention_mask": self._dependencies.int64_array([attention_mask]),
        }
        outputs = _object_items(
            _call_attribute(session, "run", None, model_inputs),
            error="ONNX embedding model returned malformed outputs",
        )
        if output_index >= len(outputs):
            raise EmbeddingError("ONNX embedding model omitted the sentence_embedding output")
        vector = _vector_from_output(outputs[output_index])
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            raise EmbeddingError("ONNX embedding model returned a zero vector")
        return [value / norm for value in vector]


__all__ = [
    "ImportlibOnnxDependencies",
    "OnnxDependencies",
    "OnnxEmbedder",
    "prefetch_onnx_assets",
]
