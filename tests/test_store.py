"""Tests for SQLite store."""
import pytest
from ctx.store.db import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / 'test.db')


class TestStore:
    def test_cache_miss(self, store):
        assert store.cache_get('nonexistent') is None

    def test_cache_set_get(self, store):
        store.cache_set('abc123', 'compressed data')
        assert store.cache_get('abc123') == 'compressed data'

    def test_cache_set_with_original(self, store):
        store.cache_set('abc123', 'compressed', b'original bytes')
        result = store.cache_expand('abc123')
        assert result is not None
        full_hash, content = result
        assert full_hash == 'abc123'
        assert content == b'original bytes'

    def test_cache_expand_prefix(self, store):
        store.cache_set('abcdef1234567890', 'data', b'original')
        result = store.cache_expand('abcdef')
        assert result is not None
        assert result[0] == 'abcdef1234567890'

    def test_cache_expand_ambiguous(self, store):
        store.cache_set('abc111', 'data1')
        store.cache_set('abc222', 'data2')
        with pytest.raises(ValueError, match='Ambiguous'):
            store.cache_expand('abc')

    def test_cache_expand_not_found(self, store):
        assert store.cache_expand('zzz') is None

    def test_log_and_stats(self, store):
        store.log(100, 60, ['condense'], 'default', 'git', '/proj')
        store.log(200, 100, ['json_compact'], 'default', 'npm', '/proj')
        s = store.stats()
        assert s['total'] == 2
        assert s['tokens_in'] == 300
        assert s['tokens_out'] == 160
        assert s['tokens_saved'] == 140

    def test_stats_by_project(self, store):
        store.log(100, 60, [], 'default', 'git', '/proj-a')
        store.log(200, 100, [], 'default', 'npm', '/proj-b')
        s = store.stats('/proj-a')
        assert s['total'] == 1
        assert s['tokens_in'] == 100

    def test_daily_gains(self, store):
        store.log(100, 60, [], 'default')
        gains = store.daily_gains(7)
        assert len(gains) >= 1
        assert gains[-1]['saved'] == 40

    def test_command_breakdown(self, store):
        store.log(100, 60, [], 'default', 'git')
        store.log(200, 100, [], 'default', 'git')
        store.log(50, 30, [], 'default', 'npm')
        cmds = store.command_breakdown(10)
        assert cmds[0]['command'] == 'git'
        assert cmds[0]['calls'] == 2

    def test_metadata(self, store):
        assert store.meta_get('key') is None
        store.meta_set('key', 'value')
        assert store.meta_get('key') == 'value'

    def test_notify_compaction(self, store):
        store.notify_compaction()
        assert store.meta_get('last_compaction_at') is not None
