"""Durable storage for map documents.

* ``UpstashStore`` (Redis over REST) is used when ``KV_REST_API_URL`` and ``KV_REST_API_TOKEN``
  (or the ``UPSTASH_REDIS_REST_*`` pair) are set. This is what the Vercel deploy uses, because
  serverless instances share no memory.
* ``FileStore`` keeps one JSON file per map in ``PROCESS_MCP_DATA_DIR`` (default ``.data``).
* ``MemoryStore`` is for tests.

Every write is compare-and-set on the document's ``version``, so two requests that race
cannot silently overwrite each other.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Callable, Protocol, TypeVar

import httpx

T = TypeVar("T")


class ConflictError(RuntimeError):
    pass


class Store(Protocol):
    def get(self, map_id: str) -> dict[str, Any] | None: ...
    def put(self, doc: dict[str, Any], expected_version: int | None) -> None: ...
    def list_ids(self) -> list[str]: ...


class MemoryStore:
    def __init__(self) -> None:
        self._docs: dict[str, str] = {}
        self._lock = threading.Lock()

    def get(self, map_id: str) -> dict[str, Any] | None:
        raw = self._docs.get(map_id)
        return json.loads(raw) if raw else None

    def put(self, doc: dict[str, Any], expected_version: int | None) -> None:
        with self._lock:
            cur = self._docs.get(doc["map_id"])
            cur_v = json.loads(cur)["version"] if cur else None
            if cur_v != expected_version:
                raise ConflictError(doc["map_id"])
            doc["version"] = (expected_version or 0) + 1
            self._docs[doc["map_id"]] = json.dumps(doc)

    def list_ids(self) -> list[str]:
        return sorted(self._docs)


class FileStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, map_id: str) -> Path:
        if not map_id.replace("_", "").replace("-", "").isalnum():
            raise ValueError("Bad map id.")
        return self.root / f"{map_id}.json"

    def get(self, map_id: str) -> dict[str, Any] | None:
        p = self._path(map_id)
        return json.loads(p.read_text()) if p.exists() else None

    def put(self, doc: dict[str, Any], expected_version: int | None) -> None:
        with self._lock:
            cur = self.get(doc["map_id"])
            cur_v = cur["version"] if cur else None
            if cur_v != expected_version:
                raise ConflictError(doc["map_id"])
            doc["version"] = (expected_version or 0) + 1
            p = self._path(doc["map_id"])
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(doc))
            tmp.replace(p)

    def list_ids(self) -> list[str]:
        return sorted(p.stem for p in self.root.glob("*.json"))


_CAS = """
local cur = redis.call('GET', KEYS[2])
if (cur or '') ~= ARGV[1] then return 0 end
redis.call('SET', KEYS[1], ARGV[2])
redis.call('SET', KEYS[2], ARGV[3])
redis.call('SADD', KEYS[3], ARGV[4])
return 1
"""


class UpstashStore:
    def __init__(self, url: str, token: str, prefix: str = "pmcp") -> None:
        self.url = url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}"}
        self.prefix = prefix

    def _cmd(self, *args: Any) -> Any:
        r = httpx.post(self.url, headers=self.headers, json=[str(a) for a in args], timeout=10)
        r.raise_for_status()
        body = r.json()
        if "error" in body:
            raise RuntimeError(body["error"])
        return body["result"]

    def get(self, map_id: str) -> dict[str, Any] | None:
        raw = self._cmd("GET", f"{self.prefix}:map:{map_id}")
        return json.loads(raw) if raw else None

    def put(self, doc: dict[str, Any], expected_version: int | None) -> None:
        new_v = (expected_version or 0) + 1
        doc["version"] = new_v
        ok = self._cmd(
            "EVAL",
            _CAS,
            3,
            f"{self.prefix}:map:{doc['map_id']}",
            f"{self.prefix}:ver:{doc['map_id']}",
            f"{self.prefix}:maps",
            "" if expected_version is None else str(expected_version),
            json.dumps(doc),
            str(new_v),
            doc["map_id"],
        )
        if int(ok) != 1:
            raise ConflictError(doc["map_id"])

    def list_ids(self) -> list[str]:
        return sorted(self._cmd("SMEMBERS", f"{self.prefix}:maps") or [])


def default_store() -> Store:
    url = os.environ.get("KV_REST_API_URL") or os.environ.get("UPSTASH_REDIS_REST_URL")
    token = os.environ.get("KV_REST_API_TOKEN") or os.environ.get("UPSTASH_REDIS_REST_TOKEN")
    if url and token:
        return UpstashStore(url, token)
    root = os.environ.get("PROCESS_MCP_DATA_DIR")
    if not root:
        # Vercel's file system is read-only apart from /tmp, and /tmp does not last. Set up KV for a real deploy.
        root = "/tmp/process-mcp" if os.environ.get("VERCEL") else ".data"
    return FileStore(root)


def update(store: Store, map_id: str, fn: Callable[[dict[str, Any]], T], retries: int = 5) -> T:
    """Load, change and save a document, retrying when another writer got there first."""
    for _ in range(retries):
        doc = store.get(map_id)
        if doc is None:
            raise KeyError(map_id)
        version = doc["version"]
        result = fn(doc)
        try:
            store.put(doc, version)
            return result
        except ConflictError:
            continue
    raise ConflictError(f"{map_id}: too many concurrent writes. Try again.")


def create(store: Store, doc: dict[str, Any]) -> None:
    store.put(doc, None)
