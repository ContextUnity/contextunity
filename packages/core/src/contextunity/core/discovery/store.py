"""ProjectStore contract and local fallback implementation."""

from __future__ import annotations

import time
from threading import RLock
from typing import ClassVar, Protocol, cast

from ..logging import get_contextunit_logger
from .client import RedisNotAvailable
from .config import STREAM_SECRET_TTL, _get_redis_url
from .contracts import ProjectStore
from .types import ProjectKeyInfo, ProjectRecord

logger = get_contextunit_logger(__name__)


class _ProjectStoreFactory(Protocol):
    def __call__(self, redis_url: str) -> "ProjectStore": ...


class InMemoryProjectStore(ProjectStore):
    """Process-local project store used when Redis is unavailable."""

    _records: ClassVar[dict[str, ProjectRecord]] = {}
    _lock: ClassVar[RLock] = RLock()

    def __init__(self, *, stream_secret_ttl: float = STREAM_SECRET_TTL) -> None:
        self._stream_secret_ttl = stream_secret_ttl

    def register(
        self,
        project_id: str,
        owner_tenant: str,
        *,
        tools: list[str] | None = None,
        project_secret: str | None = None,
        public_key_b64: str | None = None,
        public_key_kid: str | None = None,
        api_keys: dict[str, str] | None = None,
    ) -> bool:
        with self._lock:
            record = self._records.get(project_id, {"project_id": project_id})
            existing_owner = record.get("owner_tenant", "")
            if existing_owner and existing_owner != owner_tenant:
                logger.warning(
                    "Project registry: ownership conflict for '%s' — registered owner='%s', attempted owner='%s'",
                    project_id,
                    existing_owner,
                    owner_tenant,
                )
                return False

            record["owner_tenant"] = owner_tenant
            record["tools"] = tools or []
            if project_secret is not None:
                record["project_secret"] = project_secret
            if public_key_b64 is not None:
                record["public_key_b64"] = public_key_b64
            if public_key_kid is not None:
                record["public_key_kid"] = public_key_kid
            if api_keys is not None:
                record["api_keys"] = api_keys

            self._records[project_id] = record
            return True

    def verify_owner(self, project_id: str, claimed_tenant: str) -> bool:
        with self._lock:
            record = self._records.get(project_id)
            if not record:
                return True
            owner = record.get("owner_tenant", "")
            return not owner or owner == claimed_tenant

    def list_projects(self) -> list[dict[str, object]]:
        # Keep public no-Redis dashboard behavior unchanged: no persisted registry.
        return []

    def update_public_key(self, project_id: str, public_key_b64: str, public_key_kid: str) -> bool:
        with self._lock:
            record = self._records.get(project_id, {"project_id": project_id})
            record["public_key_b64"] = public_key_b64
            record["public_key_kid"] = public_key_kid
            self._records[project_id] = record
            return True

    def update_stream_secret(self, project_id: str, stream_secret: str) -> bool:
        with self._lock:
            record = self._records.get(project_id, {"project_id": project_id})
            record["stream_secret"] = stream_secret
            record["stream_secret_expires_at"] = time.time() + self._stream_secret_ttl
            self._records[project_id] = record
            return True

    def get_stream_secret(self, project_id: str) -> str | None:
        with self._lock:
            record = self._records.get(project_id)
            if not record or "stream_secret" not in record:
                return None
            expires_at = float(record.get("stream_secret_expires_at") or 0)
            if expires_at and time.time() >= expires_at:
                return None
            stream_secret = record["stream_secret"]
            return str(stream_secret)

    def get_key_material(self, project_id: str) -> ProjectKeyInfo | None:
        with self._lock:
            record = self._records.get(project_id)
            if not record:
                return None

            result: ProjectKeyInfo = {}
            if "project_secret" in record:
                result["project_secret"] = str(record["project_secret"])
            if "public_key_b64" in record:
                result["public_key_b64"] = str(record["public_key_b64"])
            if "public_key_kid" in record:
                result["public_key_kid"] = str(record["public_key_kid"])
            api_keys_raw = record.get("api_keys")
            if isinstance(api_keys_raw, dict):
                result["api_keys"] = {str(key): str(value) for key, value in api_keys_raw.items()}
            return result or None

    @classmethod
    def clear(cls) -> None:
        with cls._lock:
            cls._records.clear()


class FallbackProjectStore(ProjectStore):
    """Try a primary store and use in-memory only after primary failures."""

    def __init__(self, primary: ProjectStore, fallback: InMemoryProjectStore | None = None) -> None:
        self._primary = primary
        self._fallback = fallback or InMemoryProjectStore()

    def register(self, project_id: str, owner_tenant: str, **kwargs) -> bool:
        try:
            return self._primary.register(project_id, owner_tenant, **kwargs)
        except Exception as exc:
            logger.warning("Project registry primary store failed for '%s': %s", project_id, exc)
            return self._fallback.register(project_id, owner_tenant, **kwargs)

    def verify_owner(self, project_id: str, claimed_tenant: str) -> bool:
        try:
            return self._primary.verify_owner(project_id, claimed_tenant)
        except Exception as exc:
            logger.warning("Project ownership primary store failed for '%s': %s", project_id, exc)
            return self._fallback.verify_owner(project_id, claimed_tenant)

    def list_projects(self) -> list[dict[str, object]]:
        try:
            return self._primary.list_projects()
        except Exception as exc:
            logger.warning("Project registry primary list failed: %s", exc)
            return []

    def update_public_key(self, project_id: str, public_key_b64: str, public_key_kid: str) -> bool:
        try:
            return self._primary.update_public_key(project_id, public_key_b64, public_key_kid)
        except Exception as exc:
            logger.warning("Project public key primary store failed for '%s': %s", project_id, exc)
            return self._fallback.update_public_key(project_id, public_key_b64, public_key_kid)

    def update_stream_secret(self, project_id: str, stream_secret: str) -> bool:
        try:
            return self._primary.update_stream_secret(project_id, stream_secret)
        except Exception as exc:
            logger.warning("Project stream secret primary store failed for '%s': %s", project_id, exc)
            return self._fallback.update_stream_secret(project_id, stream_secret)

    def get_stream_secret(self, project_id: str) -> str | None:
        try:
            return self._primary.get_stream_secret(project_id)
        except Exception as exc:
            logger.warning("Project stream secret primary lookup failed for '%s': %s", project_id, exc)
            return self._fallback.get_stream_secret(project_id)

    def get_key_material(self, project_id: str) -> ProjectKeyInfo | None:
        try:
            return self._primary.get_key_material(project_id)
        except Exception as exc:
            logger.warning("Project key primary lookup failed for '%s': %s", project_id, exc)
            return self._fallback.get_key_material(project_id)


RedisProjectStore: type[ProjectStore] | None = None
_project_store: ProjectStore | None = None


def _load_redis_store() -> type[ProjectStore]:
    global RedisProjectStore
    if RedisProjectStore is None:
        from .redis_store import RedisProjectStore as LoadedRedisProjectStore

        RedisProjectStore = LoadedRedisProjectStore
    return RedisProjectStore


def _build_project_store(redis_url: str | None = None) -> ProjectStore:
    url = _get_redis_url(redis_url)
    if not url:
        return InMemoryProjectStore()

    store_cls = _load_redis_store()
    store_factory = cast(_ProjectStoreFactory, cast(object, store_cls))
    try:
        redis_store = store_factory(url)
        return FallbackProjectStore(redis_store)
    except RedisNotAvailable:
        logger.warning("Project store: Redis unavailable, using in-memory fallback.")
        return InMemoryProjectStore()


def get_project_store(redis_url: str | None = None) -> ProjectStore:
    """Return the configured project store.

    Explicit ``redis_url`` calls receive a fresh store so legacy tests and
    call-sites keep URL-scoped behavior. Default calls use a process singleton.
    """

    global _project_store
    if redis_url is not None:
        return _build_project_store(redis_url)
    if _project_store is None:
        _project_store = _build_project_store()
    return _project_store


def set_project_store(store: ProjectStore) -> None:
    global _project_store
    _project_store = store


def reset_project_store() -> None:
    global _project_store
    _project_store = None
    InMemoryProjectStore.clear()
