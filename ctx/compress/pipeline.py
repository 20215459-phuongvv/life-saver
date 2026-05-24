"""
CompressionPipeline — content-aware stage orchestration.

Routing table:
  JSON       → json_compact → condense → whitespace_compact
  Diff       → git_diff_fold → condense → whitespace_compact
  Log        → log_collapse → condense → whitespace_compact
  TestOutput → test_filter → condense → whitespace_compact
  Markdown   → markdown_compress → whitespace_compact → condense
  Code/Plain → whitespace_compact → condense
All routes prepend ansi_strip.
"""
from __future__ import annotations
import sys
from .stages import ALL_STAGES, Stage
from .types import CompressedContent, ContentType, CompressionMode
from .detector import detect, is_high_risk
from .tokens import count

_ROUTES: dict[ContentType, list[str]] = {
    ContentType.Json:       ['ansi_strip', 'json_compact', 'condense', 'whitespace_compact'],
    ContentType.Diff:       ['ansi_strip', 'git_diff_fold', 'condense', 'whitespace_compact'],
    ContentType.Log:        ['ansi_strip', 'log_collapse', 'condense', 'whitespace_compact'],
    ContentType.TestOutput: ['ansi_strip', 'test_filter', 'condense', 'whitespace_compact'],
    ContentType.Markdown:   ['ansi_strip', 'markdown_compress', 'whitespace_compact', 'condense'],
    ContentType.Code:       ['ansi_strip', 'whitespace_compact', 'condense'],
    ContentType.PlainText:  ['ansi_strip', 'git_status_compact', 'tabular_collapse', 'whitespace_compact', 'condense'],
}
_SAFE_STAGES = ['ansi_strip', 'condense']
_AGGRESSIVE_EXTRA = ['markdown_compress']


class CompressionPipeline:
    def __init__(self, config: dict | None = None):
        self._cfg = config or {}
        self._stages: dict[str, Stage] = {s.name: s for s in ALL_STAGES}

    def compress(
        self,
        text: str,
        mode: CompressionMode = CompressionMode.Default,
        content_type: ContentType | None = None,
    ) -> CompressedContent:
        if not text:
            return CompressedContent('', 0, 0, [], 1.0)

        tokens_in = count(text)
        ct = content_type or detect(text)

        if mode == CompressionMode.Safe or (mode == CompressionMode.Default and is_high_risk(text)):
            stage_names = _SAFE_STAGES
        elif mode == CompressionMode.Aggressive:
            base = _ROUTES.get(ct, _ROUTES[ContentType.PlainText])
            stage_names = list(dict.fromkeys(base + _AGGRESSIVE_EXTRA))
        else:
            stage_names = _ROUTES.get(ct, _ROUTES[ContentType.PlainText])

        result = text
        applied: list[str] = []

        for name in stage_names:
            stage = self._stages.get(name)
            if stage is None:
                continue
            cfg = self._stage_cfg(name, ct)
            if not cfg.get('enabled', True):
                continue
            try:
                new = stage.process(result, cfg)
                if new != result:
                    applied.append(name)
                result = new
            except Exception as e:
                print(f'[ctx] stage {name} error: {e}', file=sys.stderr)

        tokens_out = count(result)
        ratio = tokens_out / tokens_in if tokens_in > 0 else 1.0
        return CompressedContent(result, tokens_in, tokens_out, applied, ratio, ct)

    def _stage_cfg(self, name: str, ct: ContentType) -> dict:
        c = self._cfg
        defaults: dict[str, dict] = {
            'ansi_strip':        {'enabled': True},
            'whitespace_compact':{'enabled': True},
            'json_compact':      {'enabled': True, 'strip_nulls': True, 'strip_empty': True,
                                  'max_str_len': c.get('max_str_len', 0)},
            'condense':          {'enabled': True, 'max_repeated_lines': c.get('max_repeated_lines', 3)},
            'log_collapse':      {'enabled': True, 'max_log_repeat': c.get('max_log_repeat', 2)},
            'git_diff_fold':     {'enabled': True, 'context_lines': c.get('context_lines', 2)},
            'test_filter':       {'enabled': True},
            'tabular_collapse':  {'enabled': True},
            'git_status_compact':{'enabled': True},
            'markdown_compress': {'enabled': True,
                                  'compress_markdown': c.get('compress_markdown', False)},
        }
        return defaults.get(name, {'enabled': True})
