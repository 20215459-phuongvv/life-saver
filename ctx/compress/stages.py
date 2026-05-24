"""
8 compression stages — content-aware transformers.
Each stage: process(text, config) -> str.
Sorted by priority (lower = runs first).
"""
from __future__ import annotations
import json
import re
from abc import ABC, abstractmethod
from typing import Any


class Stage(ABC):
    @property
    @abstractmethod
    def name(self) -> str: ...
    @property
    @abstractmethod
    def priority(self) -> int: ...
    @abstractmethod
    def process(self, text: str, cfg: dict) -> str: ...


# ── 1. ANSI strip (5) ────────────────────────────────────────────────────

class AnsiStrip(Stage):
    _RE = re.compile(r'\x1b\[[0-9;]*[mGKHF]|\x1b\][^\x07]*\x07|\x1b[()][AB012]')
    name, priority = "ansi_strip", 5
    def process(self, t, cfg): return self._RE.sub('', t)


# ── 2. Whitespace compact (15) ───────────────────────────────────────────

class WhitespaceCompact(Stage):
    name, priority = "whitespace_compact", 15
    def process(self, t, cfg):
        lines, out, blanks = t.splitlines(), [], 0
        for l in lines:
            l = l.rstrip()
            if l == '':
                blanks += 1
                if blanks <= 1: out.append(l)
            else:
                blanks = 0; out.append(l)
        return '\n'.join(out)


# ── 3. JSON compact (20) ─────────────────────────────────────────────────

class JsonCompact(Stage):
    name, priority = "json_compact", 20
    def process(self, t, cfg):
        s = t.strip()
        if not (s.startswith('{') or s.startswith('[')):
            return t
        try:
            obj = json.loads(s)
        except (json.JSONDecodeError, ValueError):
            return t
        obj = self._clean(obj, cfg)
        return json.dumps(obj, separators=(',', ':'), ensure_ascii=False)

    def _clean(self, obj: Any, cfg: dict) -> Any:
        strip_null  = cfg.get('strip_nulls', True)
        strip_empty = cfg.get('strip_empty', True)
        max_str     = cfg.get('max_str_len', 0)
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                v = self._clean(v, cfg)
                if strip_null  and v is None:                  continue
                if strip_empty and isinstance(v, (dict,list)) and not v: continue
                out[k] = v
            return out
        if isinstance(obj, list):
            r = [self._clean(x, cfg) for x in obj]
            return [x for x in r if not (strip_null and x is None)]
        if isinstance(obj, str) and max_str > 0 and len(obj) > max_str:
            return obj[:max_str] + '…'
        return obj


# ── 4. Condense (30) ─────────────────────────────────────────────────────

class Condense(Stage):
    name, priority = "condense", 30
    def process(self, t, cfg):
        max_r = cfg.get('max_repeated_lines', 3)
        lines, out, prev, run = t.splitlines(keepends=True), [], None, 0
        for line in lines:
            key = line.rstrip('\n')
            if key == prev:
                run += 1
                if run <= max_r:
                    out.append(line)
                elif run == max_r + 1:
                    out.append(f'  [… {run - max_r}+ identical lines omitted]\n')
            else:
                prev, run = key, 1; out.append(line)
        return ''.join(out)


# ── 5. Log collapse (35) ─────────────────────────────────────────────────

class LogCollapse(Stage):
    name, priority = "log_collapse", 35
    _TS  = re.compile(r'^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}|^\[\d{2}:\d{2}:\d{2}\]')
    _ERR = re.compile(r'\b(error|err|fatal|exception|traceback|panic|critical|fail)\b', re.I)

    def process(self, t, cfg):
        lines = t.splitlines(keepends=True)
        if sum(1 for l in lines[:20] if self._TS.match(l)) < 3:
            return t
        max_r = cfg.get('max_log_repeat', 2)
        out, seen = [], {}
        for line in lines:
            if self._ERR.search(line):
                out.append(line); continue
            key = self._TS.sub('', line).strip()
            n = seen.get(key, 0); seen[key] = n + 1
            if n < max_r:
                out.append(line)
            elif n == max_r:
                out.append(f'  [… repeated log line ×{n+1}+]\n')
        return ''.join(out)


# ── 6. Git diff fold (40) ────────────────────────────────────────────────

class GitDiffFold(Stage):
    name, priority = "git_diff_fold", 40
    def process(self, t, cfg):
        if 'diff --git' not in t and '--- a/' not in t:
            return t
        ctx_n = cfg.get('context_lines', 2)
        lines = t.splitlines(keepends=True)
        changed: set[int] = set()
        for i, l in enumerate(lines):
            if l.startswith(('+', '-')) and not l.startswith(('+++', '---')):
                for j in range(max(0, i - ctx_n), min(len(lines), i + ctx_n + 1)):
                    changed.add(j)
        out, i = [], 0
        while i < len(lines):
            l = lines[i]
            if l.startswith(('diff ', 'index ', '--- ', '+++ ', '@@', 'new file', 'deleted')):
                out.append(l); i += 1; continue
            if i in changed:
                out.append(l); i += 1
            else:
                j = i
                while j < len(lines) and j not in changed and not lines[j].startswith(
                    ('diff ', 'index ', '--- ', '+++ ', '@@')
                ): j += 1
                if j > i: out.append(f'  [… {j-i} unchanged lines]\n')
                i = j
        return ''.join(out)


# ── 7. Test output filter (45) ───────────────────────────────────────────

class TestFilter(Stage):
    name, priority = "test_filter", 45
    # Passing test line patterns — pytest -v, cargo test, go test, jest, rspec
    _PASS = re.compile(
        r'\S+ \.\.\. ok\s*$'                    # cargo: "test_name ... ok"
        r'|^\s*(ok|PASS|passed|✓|✔)\s'          # go test / generic
        r'|^tests/\S+::.*\s+PASSED\s*\[.*%\]'   # pytest -v: "tests/foo.py::bar PASSED [ 42%]"
        r'|^\s+\S+.*\s+PASSED\s*$'              # pytest -v compact
        r'|^running \d+ test',
        re.I,
    )
    _FAIL = re.compile(
        r'FAIL|ERROR|FAILED|panic|assertion.*failed|expected.*got'
        r'|^\s*---\s*(FAIL|PASS)',
        re.I,
    )
    _SUM  = re.compile(
        r'test result:|Tests:\s+\d+|Ran \d+ test'
        r'|\d+ (passed|failed|skipped)'
        r'|=+ \d+ passed'                        # pytest summary: "=== 320 passed ==="
        r'|passed in \d',
        re.I,
    )
    # Pytest session header lines to keep
    _HEADER = re.compile(
        r'^=+\s*(test session|ERRORS|FAILURES|warnings summary)'
        r'|^platform |^rootdir:|^configfile:|^plugins:|^collecting',
        re.I,
    )

    def process(self, t, cfg):
        lines = t.splitlines(keepends=True)
        # Detect pytest -v output: look for "PASSED [xx%]" or "passed in"
        has_pytest = any(re.search(r'PASSED\s*\[.*%\]|passed in \d', l) for l in lines[:50])
        # Detect cargo/go test output
        has_markers = any(re.search(r'\.\.\. (ok|FAILED)|test result:', l) for l in lines[:30])
        if not has_pytest and not has_markers:
            return t
        out, in_fail, fail_indent = [], False, 0
        for line in lines:
            s = line.rstrip()
            if self._SUM.search(s) or self._HEADER.search(s):
                out.append(line); in_fail = False; continue
            if self._FAIL.search(s):
                out.append(line); in_fail = True
                fail_indent = len(s) - len(s.lstrip()); continue
            if in_fail:
                cur = len(s) - len(s.lstrip()) if s else 0
                if not s or cur > fail_indent:
                    out.append(line); continue
                in_fail = False
            if self._PASS.search(s):
                continue
            out.append(line)
        return ''.join(out)


# ── 8. Tabular collapse (48) ─────────────────────────────────────────────

class TabularCollapse(Stage):
    """
    Collapse wide tabular output (docker ps, kubectl get, ls -la, etc.)
    by stripping redundant fixed-width padding and keeping only data columns.
    Also collapses runs of lines with the same prefix pattern.
    """
    name, priority = "tabular_collapse", 48

    # Detect table-like output: lines with 3+ whitespace-separated columns
    _TABLE_RE = re.compile(r'^(\S+\s{2,}){2,}\S+')
    # Detect lines that are mostly whitespace padding
    _PADDED_RE = re.compile(r'\s{3,}')

    def process(self, t, cfg):
        lines = t.splitlines(keepends=True)
        if not self._looks_tabular(lines):
            return t

        out = []
        for line in lines:
            stripped = line.rstrip()
            if not stripped:
                out.append(line)
                continue
            # Collapse multiple spaces to single tab-like separator
            compressed = self._PADDED_RE.sub('  ', stripped)
            out.append(compressed + '\n')
        return ''.join(out)

    def _looks_tabular(self, lines: list) -> bool:
        """Return True if most non-empty lines look like table rows."""
        sample = [l.rstrip() for l in lines[:20] if l.strip()]
        if len(sample) < 3:
            return False
        tabular = sum(1 for l in sample if self._TABLE_RE.match(l))
        return tabular >= len(sample) * 0.5


# ── 9. Git status compact (49) ───────────────────────────────────────────

class GitStatusCompact(Stage):
    """
    Compact `git status` output:
    - Drop verbose hints (use git add..., use git restore...)
    - Collapse file lists to short form
    - Keep branch info and summary
    """
    name, priority = "git_status_compact", 49

    _HINT = re.compile(
        r'^\s*\(use "git (add|restore|commit|push|pull|checkout|branch|merge|rebase|stash)'
        r'.*\)\s*$',
        re.I,
    )
    _EMPTY_HINT = re.compile(
        r'^(nothing added to commit|nothing to commit|no changes added)',
        re.I,
    )

    def process(self, t, cfg):
        if 'On branch' not in t and 'HEAD detached' not in t:
            return t
        lines = t.splitlines(keepends=True)
        out = []
        for line in lines:
            # Drop verbose git hints
            if self._HINT.match(line):
                continue
            # Keep everything else
            out.append(line)
        result = ''.join(out)
        # Collapse multiple blank lines left by removed hints
        result = re.sub(r'\n{3,}', '\n\n', result)
        return result


# ── 10. Markdown compress (50) ───────────────────────────────────────────

class MarkdownCompress(Stage):
    """
    Compress markdown prose sections (caveman-style):
    - Drop articles, filler, hedging
    - Preserve headings, code blocks, URLs, lists structure
    """
    name, priority = "markdown_compress", 50

    _FILLER = re.compile(
        r'\b(just|really|basically|actually|simply|essentially|generally|'
        r'certainly|of course|happy to|sure|please note that|it is worth noting|'
        r'in order to|make sure to|you should|you can|you may|you might|'
        r'it would be|it is|there is|there are|this is|that is)\b',
        re.I,
    )
    _ARTICLES = re.compile(r'\b(a|an|the)\b ', re.I)

    def process(self, t, cfg):
        if not cfg.get('compress_markdown', False):
            return t
        lines = t.splitlines(keepends=True)
        out, in_code = [], False
        for line in lines:
            if line.strip().startswith('```'):
                in_code = not in_code
                out.append(line); continue
            if in_code or line.strip().startswith('#') or line.strip().startswith('|'):
                out.append(line); continue
            # Compress prose
            compressed = self._FILLER.sub('', line)
            compressed = self._ARTICLES.sub('', compressed)
            # Collapse multiple spaces
            compressed = re.sub(r'  +', ' ', compressed)
            out.append(compressed)
        return ''.join(out)


# ── Registry ──────────────────────────────────────────────────────────────

ALL_STAGES: list[Stage] = sorted(
    [
        AnsiStrip(), WhitespaceCompact(), JsonCompact(), Condense(),
        LogCollapse(), GitDiffFold(), TestFilter(), TabularCollapse(),
        GitStatusCompact(), MarkdownCompress(),
    ],
    key=lambda s: s.priority,
)
