"""Disk cache roundtrip."""
from pathlib import Path

from src.cache import DiskCache


def test_json_roundtrip(tmp_path: Path):
    cache = DiskCache(tmp_path)
    cache.set_json("ns", "key1", {"a": 1, "b": [1, 2]})
    assert cache.get_json("ns", "key1") == {"a": 1, "b": [1, 2]}


def test_missing_key_returns_none(tmp_path: Path):
    cache = DiskCache(tmp_path)
    assert cache.get_json("ns", "nope") is None


def test_bytes_roundtrip(tmp_path: Path):
    cache = DiskCache(tmp_path)
    cache.set_bytes("pages", "url1", b"<html>test</html>")
    assert cache.get_bytes("pages", "url1") == b"<html>test</html>"


def test_hash_key_stable(tmp_path: Path):
    cache = DiskCache(tmp_path)
    k1 = cache.hash_key("https://example.ru/path")
    k2 = cache.hash_key("https://example.ru/path")
    assert k1 == k2
    assert len(k1) == 40  # sha1 hex length
