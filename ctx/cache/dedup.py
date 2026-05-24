"""
SHA-256 dedup cache.

Two dedup strategies depending on context:

  SHELL MODE (default):
    Cache hit → return cached *compressed* output directly.
    No ref tokens. AI sees the same compressed text every time.
    Benefit: skip re-compression CPU cost, same token count as first call.

  MCP MODE (opt-in via use_refs=True):
    Cache hit → return §ref:<16-hex>§ (~13 tokens).
    Only useful when the AI has access to ctx_expand_ref MCP tool,
    so it can resolve the ref when needed. Without that tool the ref
    is meaningless to the model.

L1: in-memory fast hash set (per-process, avoids SQLite round-trip)
L2: SQLite persistent store (~/.ctx/ctx.db)
TTL: 30 min default, invalidated on context compaction.
"""
from __future__ import annotations
import hashlib
from datetime import datetime, timezone, timedelta
from typing import Callable, Optional

from ..store.db import Store, default_db_path
from ..compress.types import CompressedContent

_REF_LEN = 16  # hex chars


def _sha256(s: str) -> str:
    return hashlib.sha256(s.encode('utf-8', errors='replace')).hexdigest()


def _fast(s: str) -> int:
    h = 0
    for c in s: h = (h * 31 + ord(c)) & 0xFFFFFFFFFFFFFFFF
    return h


def make_ref(sha: str) -> str:
    """Build a §ref:HASH§ token. Only useful in MCP mode."""
    return f'§ref:{sha[:_REF_LEN]}§'


def is_ref(s: str) -> bool:
    return s.startswith('§ref:') and s.endswith('§')


class DedupCache:
    """
    SHA-256 content deduplication cache.

    Shell/hook mode (use_refs=False, default):
      - Cache hit  → return cached compressed text (same tokens as first call,
                     zero re-compression cost)
      - Cache miss → compress, store, return compressed text

    MCP mode (use_refs=True):
      - Cache hit  → return §ref:HASH§ (13 tokens instead of full content)
                     AI must have ctx_expand_ref tool to resolve it
      - Cache miss → compress, store, return compressed text
    """

    def __init__(
        self,
        store: Store | None = None,
        ttl_minutes: int = 30,
        use_refs: bool = False,
    ):
        self._store = store or Store(default_db_path())
        self._ttl = timedelta(minutes=ttl_minutes)
        self._use_refs = use_refs
        self._l1: set[int] = set()

    def get_or_compress(
        self,
        text: str,
        compress_fn: Callable[[str], CompressedContent],
        no_cache: bool = False,
    ) -> tuple[str, CompressedContent | None]:
        """
        Returns (output_text, result_or_none).

        Shell mode (use_refs=False):
          - Hit:  (cached_compressed_text, None)
          - Miss: (compressed_text, CompressedContent)

        MCP mode (use_refs=True):
          - Hit:  ('§ref:HASH§', None)   ← 13 tokens, AI needs expand tool
          - Miss: (compressed_text, CompressedContent)
        """
        if not text or no_cache:
            r = compress_fn(text)
            return r.data, r

        fast = _fast(text)
        sha = _sha256(text)

        # L1 fast check — if we've seen this hash in this process
        if fast in self._l1 and self._is_fresh(sha):
            cached = self._store.cache_get(sha)
            if cached is not None:
                if self._use_refs:
                    # MCP mode: return opaque ref token (13 tokens)
                    return make_ref(sha), None
                else:
                    # Shell mode: return cached compressed text directly
                    # AI sees the same output as the first call, no confusion
                    return cached, None

        # Cache miss — compress and store
        result = compress_fn(text)
        self._store.cache_set(sha, result.data, text.encode('utf-8', errors='replace'))
        self._l1.add(fast)
        return result.data, result

    def _is_fresh(self, sha: str) -> bool:
        accessed = self._store.cache_accessed_at(sha)
        if not accessed:
            return False
        try:
            dt = datetime.fromisoformat(accessed)
            if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return False
        now = datetime.now(timezone.utc)
        if now - dt > self._ttl:
            return False
        comp = self._store.meta_get('last_compaction_at')
        if comp:
            try:
                cdt = datetime.fromisoformat(comp)
                if cdt.tzinfo is None: cdt = cdt.replace(tzinfo=timezone.utc)
                if cdt > dt: return False
            except ValueError:
                pass
        return True

    def expand(self, prefix: str) -> Optional[tuple[str, bytes | str]]:
        return self._store.cache_expand(prefix)

    def notify_compaction(self) -> None:
        self._store.notify_compaction()
        self._l1.clear()
