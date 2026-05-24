"""Tests for compression pipeline and stages."""
import json
import pytest
from ctx.compress.pipeline import CompressionPipeline
from ctx.compress.types import CompressionMode, ContentType
from ctx.compress.detector import detect, is_high_risk
from ctx.compress.stages import (
    AnsiStrip, WhitespaceCompact, JsonCompact, Condense,
    LogCollapse, GitDiffFold, TestFilter,
)


# ── Detector ──────────────────────────────────────────────────────────────

class TestDetector:
    def test_json(self):
        assert detect('{"a": 1}') == ContentType.Json

    def test_json_array(self):
        assert detect('[1, 2, 3]') == ContentType.Json

    def test_diff(self):
        text = 'diff --git a/foo.py b/foo.py\n--- a/foo.py\n+++ b/foo.py\n'
        assert detect(text) == ContentType.Diff

    def test_log(self):
        lines = ['2024-01-01 12:00:00 INFO: msg'] * 5
        assert detect('\n'.join(lines)) == ContentType.Log

    def test_test_output(self):
        text = 'test_foo ... ok\ntest_bar ... FAILED\ntest result: FAILED\n'
        assert detect(text) == ContentType.TestOutput

    def test_plain(self):
        assert detect('hello world') == ContentType.PlainText

    def test_high_risk_stack_trace(self):
        text = 'at com.example.Foo.bar(Foo.java:42)'
        assert is_high_risk(text)

    def test_high_risk_api_key(self):
        assert is_high_risk('sk-' + 'a' * 25)

    def test_not_high_risk(self):
        assert not is_high_risk('hello world')


# ── Stages ────────────────────────────────────────────────────────────────

class TestAnsiStrip:
    def test_removes_colors(self):
        assert AnsiStrip().process('\x1b[32mhello\x1b[0m', {}) == 'hello'

    def test_passthrough_plain(self):
        assert AnsiStrip().process('plain', {}) == 'plain'


class TestWhitespaceCompact:
    def test_strips_trailing(self):
        result = WhitespaceCompact().process('hello   \nworld  ', {})
        for line in result.splitlines():
            assert line == line.rstrip()

    def test_collapses_blank_lines(self):
        result = WhitespaceCompact().process('a\n\n\n\nb', {})
        assert '\n\n\n' not in result


class TestJsonCompact:
    def test_strips_nulls(self):
        r = JsonCompact().process('{"a":1,"b":null}', {'strip_nulls': True})
        assert 'b' not in json.loads(r)

    def test_strips_empty(self):
        r = JsonCompact().process('{"a":1,"b":[]}', {'strip_empty': True})
        assert 'b' not in json.loads(r)

    def test_passthrough_non_json(self):
        assert JsonCompact().process('plain text', {}) == 'plain text'

    def test_invalid_json_passthrough(self):
        bad = '{"broken": }'
        assert JsonCompact().process(bad, {}) == bad

    def test_truncates_strings(self):
        r = JsonCompact().process('{"k":"' + 'x'*200 + '"}', {'max_str_len': 10})
        assert len(json.loads(r)['k']) <= 11


class TestCondense:
    def test_collapses_repeats(self):
        text = '\n'.join(['---'] * 10)
        r = Condense().process(text, {'max_repeated_lines': 3})
        assert r.count('---') <= 3

    def test_preserves_unique(self):
        text = 'a\nb\nc'
        assert Condense().process(text, {}) == text

    def test_omission_note(self):
        text = '\n'.join(['---'] * 10)
        r = Condense().process(text, {'max_repeated_lines': 3})
        assert 'omitted' in r

    def test_preserves_errors_between_repeats(self):
        text = '---\n---\n---\nERROR: fail\n---\n---'
        r = Condense().process(text, {'max_repeated_lines': 3})
        assert 'ERROR: fail' in r


class TestLogCollapse:
    def test_collapses_repeated_log(self):
        ts = '2024-01-01 12:00:00'
        lines = [f'{ts} INFO: heartbeat'] * 20
        r = LogCollapse().process('\n'.join(lines), {'max_log_repeat': 2})
        assert len(r.splitlines()) < 20

    def test_preserves_errors(self):
        ts = '2024-01-01 12:00:00'
        lines = [f'{ts} INFO: ok'] * 10 + [f'{ts} ERROR: crash']
        r = LogCollapse().process('\n'.join(lines), {})
        assert 'ERROR: crash' in r

    def test_passthrough_non_log(self):
        text = 'no timestamps here\njust text'
        assert LogCollapse().process(text, {}) == text


class TestGitDiffFold:
    def test_folds_unchanged(self):
        diff = (
            'diff --git a/f.py b/f.py\n--- a/f.py\n+++ b/f.py\n@@ -1,8 +1,8 @@\n'
            + ' unchanged\n' * 6
            + '-old\n+new\n'
        )
        r = GitDiffFold().process(diff, {'context_lines': 2})
        assert 'unchanged lines' in r
        assert '-old' in r

    def test_passthrough_non_diff(self):
        text = 'plain text'
        assert GitDiffFold().process(text, {}) == text


class TestTestFilter:
    def test_keeps_failures(self):
        text = 'test_foo ... ok\ntest_bar ... FAILED\n  assert 1 == 2\ntest result: FAILED\n'
        r = TestFilter().process(text, {})
        assert 'FAILED' in r
        assert 'assert 1 == 2' in r

    def test_drops_passing(self):
        text = 'test_foo ... ok\ntest_bar ... ok\ntest_baz ... FAILED\ntest result: FAILED\n'
        r = TestFilter().process(text, {})
        assert 'test_foo ... ok' not in r
        assert 'FAILED' in r


# ── Pipeline ──────────────────────────────────────────────────────────────

class TestPipeline:
    @pytest.fixture
    def pipe(self):
        return CompressionPipeline()

    def test_empty(self, pipe):
        r = pipe.compress('')
        assert r.data == '' and r.tokens_original == 0

    def test_plain_passthrough(self, pipe):
        r = pipe.compress('hello world')
        assert r.data == 'hello world'

    def test_json_strips_nulls(self, pipe):
        r = pipe.compress('{"a":1,"b":null}')
        assert 'b' not in json.loads(r.data)

    def test_json_detected(self, pipe):
        r = pipe.compress('{"k":"v"}')
        assert r.content_type == ContentType.Json

    def test_diff_detected(self, pipe):
        r = pipe.compress('diff --git a/f b/f\n--- a/f\n+++ b/f\n@@ -1 +1 @@\n-a\n+b\n')
        assert r.content_type == ContentType.Diff

    def test_token_counts(self, pipe):
        r = pipe.compress('a' * 100)
        assert r.tokens_original > 0 and r.tokens_compressed > 0

    def test_ratio_valid(self, pipe):
        r = pipe.compress('hello')
        assert 0.0 < r.compression_ratio <= 2.0

    def test_safe_mode(self, pipe):
        r = pipe.compress('line\n' * 20, mode=CompressionMode.Safe)
        assert isinstance(r.data, str)

    def test_stages_recorded(self, pipe):
        r = pipe.compress('\x1b[32mcolored\x1b[0m')
        assert 'ansi_strip' in r.stages_applied

    def test_never_raises(self, pipe):
        for text in ['', 'hello', '{"a":1}', '\x00\x01', '---\n' * 100]:
            r = pipe.compress(text)
            assert isinstance(r.data, str)

    def test_tokens_saved_property(self, pipe):
        r = pipe.compress('\n'.join(['---'] * 20))
        assert r.tokens_saved >= 0

    def test_reduction_pct_property(self, pipe):
        r = pipe.compress('\n'.join(['---'] * 20))
        assert isinstance(r.reduction_pct, float)
