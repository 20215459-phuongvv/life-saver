"""
CtxEngine — top-level facade.

Wires together:
  - CompressionPipeline  (8 content-aware stages)
  - DedupCache           (SHA-256, L1 in-memory + L2 SQLite)
  - Store                (SQLite at ~/.ctx/ctx.db)
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from .compress.pipeline import CompressionPipeline
from .compress.types import CompressedContent, CompressionMode
from .cache.dedup import DedupCache
from .store.db import Store, default_db_path


class CtxEngine:
    def __init__(
        self,
        config: dict | None = None,
        db_path: Path | None = None,
        ttl_minutes: int = 30,
        mcp_mode: bool = False,
    ):
        self._config = config or {}
        _db = db_path or default_db_path()
        self._store = Store(_db)
        # Shell/hook mode: cache hit returns cached compressed text (no ref tokens)
        # MCP mode: cache hit returns §ref:HASH§ (AI has ctx_expand_ref tool)
        self._cache = DedupCache(self._store, ttl_minutes, use_refs=mcp_mode)
        self._pipeline = CompressionPipeline(self._config)

    # ── Core API ──────────────────────────────────────────────────────────

    def compress(
        self,
        text: str,
        mode: CompressionMode = CompressionMode.Default,
    ) -> CompressedContent:
        """Compress text. Raises on error."""
        return self._pipeline.compress(text, mode=mode)

    def compress_with_cache(
        self,
        text: str,
        mode: CompressionMode = CompressionMode.Default,
        no_cache: bool = False,
    ) -> tuple[str, CompressedContent | None]:
        """
        Compress with dedup cache.

        Returns (output_text, result_or_none).
          - Dedup hit  → output_text = §ref:HASH§,  result = None
          - Cache miss → output_text = compressed,  result = CompressedContent
        """
        def _compress(t: str) -> CompressedContent:
            return self._pipeline.compress(t, mode=mode)

        return self._cache.get_or_compress(text, _compress, no_cache=no_cache)

    def compress_or_passthrough(
        self,
        text: str,
        mode: CompressionMode = CompressionMode.Default,
    ) -> str:
        """Compress text, returning original on any error. Never raises."""
        try:
            result = self.compress(text, mode=mode)
            return result.data
        except Exception as e:
            print(f'[ctx] compression error (passthrough): {e}', file=sys.stderr)
            return text

    def log(
        self,
        result: CompressedContent,
        command: str | None = None,
        project_dir: str | None = None,
        mode: str = 'default',
    ) -> None:
        """Record a compression event to the persistent log."""
        try:
            self._store.log(
                result.tokens_original,
                result.tokens_compressed,
                result.stages_applied,
                mode=mode,
                command=command,
                project=project_dir,
            )
        except Exception as e:
            print(f'[ctx] log error: {e}', file=sys.stderr)

    def expand_ref(self, prefix: str) -> Optional[tuple[str, bytes | str]]:
        """Expand a §ref:PREFIX§ token to original content."""
        return self._cache.expand(prefix)

    def notify_compaction(self) -> None:
        """Mark all cached refs stale (call on AI context compaction)."""
        self._cache.notify_compaction()

    @property
    def store(self) -> Store:
        return self._store

    @property
    def cache(self) -> DedupCache:
        return self._cache
