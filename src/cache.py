"""Disk cache: seam between agents and external services (not optimization)."""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path


class DiskCache:
    """Namespaced disk cache with sha1 keys. Values are JSON or gzipped bytes."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def hash_key(s: str) -> str:
        return hashlib.sha1(s.encode("utf-8")).hexdigest()

    def _path(self, namespace: str, key: str, suffix: str) -> Path:
        ns_dir = self.root / namespace
        ns_dir.mkdir(parents=True, exist_ok=True)
        return ns_dir / f"{key}{suffix}"

    def get_json(self, namespace: str, key: str) -> dict | list | None:
        p = self._path(namespace, key, ".json")
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    def set_json(self, namespace: str, key: str, value: dict | list) -> None:
        p = self._path(namespace, key, ".json")
        p.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_bytes(self, namespace: str, key: str) -> bytes | None:
        p = self._path(namespace, key, ".gz")
        if not p.exists():
            return None
        with gzip.open(p, "rb") as f:
            return f.read()

    def set_bytes(self, namespace: str, key: str, data: bytes) -> None:
        p = self._path(namespace, key, ".gz")
        with gzip.open(p, "wb") as f:
            f.write(data)
