"""Tests for dedup cache."""
import pytest
from ctx.cache.dedup import DedupCache, make_ref, is_ref
from ctx.store.db import Store
from ctx.compress.types import CompressedContent, ContentType


def _fake_compress(text: str) -> CompressedContent:
    return CompressedContent(
        data=text, tokens_original=max(1, len(text)//4),
        tokens_compressed=max(1, len(text)//4),
        stages_applied=[], compression_ratio=1.0,
    )


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / 'test.db')


@pytest.fixture
def cache(store):
    return DedupCache(store=store, ttl_minutes=30)


class TestDedupCache:
    def test_first_call_fresh(self, cache):
        out, result = cache.get_or_compress('hello', _fake_compress)
        assert result is not None
        assert out == 'hello'

    def test_second_call_dedup(self, cache):
        # Shell mode (default): hit returns cached compressed text, not a ref token
        cache.get_or_compress('hello world', _fake_compress)
        out, result = cache.get_or_compress('hello world', _fake_compress)
        assert result is None       # hit — no re-compression
        assert out == 'hello world' # returns cached text directly

    def test_ref_format(self, cache):
        # Ref tokens only appear in MCP mode (use_refs=True)
        mcp_cache = DedupCache(store=cache._store, ttl_minutes=30, use_refs=True)
        mcp_cache.get_or_compress('test content', _fake_compress)
        out, _ = mcp_cache.get_or_compress('test content', _fake_compress)
        assert out.startswith('§ref:') and out.endswith('§')
        inner = out[5:-1]
        assert len(inner) == 16
        assert all(c in '0123456789abcdef' for c in inner)

    def test_no_cache_always_fresh(self, cache):
        cache.get_or_compress('hello', _fake_compress)
        out, result = cache.get_or_compress('hello', _fake_compress, no_cache=True)
        assert result is not None

    def test_empty_text_fresh(self, cache):
        out, result = cache.get_or_compress('', _fake_compress)
        assert result is not None

    def test_different_texts_different(self, cache):
        cache.get_or_compress('text one', _fake_compress)
        out, result = cache.get_or_compress('text two', _fake_compress)
        assert result is not None  # text two never seen

    def test_compaction_invalidates(self, cache):
        cache.get_or_compress('hello', _fake_compress)
        cache.notify_compaction()
        out, result = cache.get_or_compress('hello', _fake_compress)
        assert result is not None  # stale after compaction

    def test_expand_prefix(self, cache):
        # expand works regardless of mode — use MCP cache to get a ref for lookup
        from ctx.cache.dedup import DedupCache as DC
        mcp = DC(store=cache._store, ttl_minutes=30, use_refs=True)
        mcp.get_or_compress('expandable content', _fake_compress)
        out, _ = mcp.get_or_compress('expandable content', _fake_compress)
        # out is §ref:HASH§ in MCP mode
        prefix = out[5:-1][:8]
        expanded = cache.expand(prefix)
        assert expanded is not None
        full_hash, content = expanded
        assert len(full_hash) == 64


class TestRefHelpers:
    def test_make_ref(self):
        ref = make_ref('a' * 64)
        assert ref == '§ref:' + 'a' * 16 + '§'

    def test_is_ref_true(self):
        assert is_ref('§ref:a1b2c3d4e5f6g7h8§')

    def test_is_ref_false(self):
        assert not is_ref('plain text')
        assert not is_ref('§ref:incomplete')
