"""Tests for CtxEngine."""
import json
import pytest
from ctx.engine import CtxEngine
from ctx.compress.types import CompressionMode


@pytest.fixture
def engine(tmp_path):
    return CtxEngine(db_path=tmp_path / 'test.db')


class TestCtxEngine:
    def test_compress_plain(self, engine):
        r = engine.compress('hello world')
        assert r.data == 'hello world'

    def test_compress_json_strips_nulls(self, engine):
        r = engine.compress('{"a":1,"b":null}')
        assert 'b' not in json.loads(r.data)

    def test_compress_or_passthrough_never_raises(self, engine):
        for text in ['', 'hello', '{"a":1}', '\x00\x01']:
            assert isinstance(engine.compress_or_passthrough(text), str)

    def test_cache_first_fresh(self, engine):
        out, result = engine.compress_with_cache('unique xyz 123')
        assert result is not None

    def test_cache_second_dedup(self, engine):
        # Shell mode: 2nd call returns cached compressed text (not a ref token)
        engine.compress_with_cache('repeated content')
        out, result = engine.compress_with_cache('repeated content')
        assert result is None        # hit — no re-compression
        assert out == 'repeated content'  # cached text returned directly

    def test_no_cache_flag(self, engine):
        engine.compress_with_cache('content')
        out, result = engine.compress_with_cache('content', no_cache=True)
        assert result is not None

    def test_log_records(self, engine):
        r = engine.compress('test text')
        engine.log(r, command='test', project_dir='/tmp')
        stats = engine.store.stats()
        assert stats['total'] >= 1

    def test_notify_compaction(self, engine):
        engine.compress_with_cache('content')
        engine.notify_compaction()
        out, result = engine.compress_with_cache('content')
        assert result is not None  # stale after compaction

    def test_expand_ref(self, engine, tmp_path):
        # expand_ref works via SHA-256 prefix — use MCP engine (use_refs=True)
        # sharing the same DB so the stored entry is visible
        db = tmp_path / "test.db"
        mcp_eng = CtxEngine(db_path=db, mcp_mode=True)
        mcp_eng.compress_with_cache('expandable content xyz')
        out, _ = mcp_eng.compress_with_cache('expandable content xyz')
        # out is §ref:HASH§ in MCP mode
        assert out.startswith('§ref:')
        prefix = out[5:-1][:8]
        expanded = mcp_eng.expand_ref(prefix)
        assert expanded is not None

    def test_safe_mode(self, engine):
        r = engine.compress('line\n' * 20, mode=CompressionMode.Safe)
        assert isinstance(r.data, str)

    def test_stats_accumulate(self, engine):
        for i in range(5):
            r = engine.compress(f'content {i}')
            engine.log(r, command='test')
        assert engine.store.stats()['total'] == 5
