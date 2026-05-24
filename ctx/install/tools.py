"""
AI tool hook configs — generates and installs hook files for:
  Kiro, Claude Code, Gemini CLI, Cursor, Windsurf, Cline, Codex

Also injects caveman rules into CLAUDE.md / memory files.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ..caveman.rules import CavemanRules, CavemanLevel
from ..caveman.injector import inject_rules


# ── Kiro hook ─────────────────────────────────────────────────────────────

_KIRO_HOOK = {
    "name": "ctx compress",
    "version": "1.0.0",
    "description": "Compress shell command output through ctx to reduce AI context tokens",
    "when": {"type": "preToolUse", "toolTypes": ["shell"]},
    "then": {"type": "runCommand", "command": "ctx hook kiro"},
}

# ── Rules-file templates (for tools without command-rewriting hooks) ───────

_CURSOR_RULES = """\
# ctx — context optimizer
When running shell commands, pipe output through ctx for token compression:
  git status | ctx compress --cmd git
  cargo test 2>&1 | ctx compress --cmd cargo
  npm test 2>&1 | ctx compress --cmd npm
This reduces context token usage by 40-90% depending on output type.
"""

_WINDSURF_RULES = """\
# ctx — context optimizer
Pipe shell command output through ctx compress to reduce token usage:
  <command> 2>&1 | ctx compress --cmd <name>
"""

_CLINE_RULES = """\
# ctx — context optimizer
Use ctx compress to reduce token usage when running shell commands:
  <command> 2>&1 | ctx compress --cmd <name>
"""

_CODEX_AGENTS_MD = """\
## ctx — context optimizer
Pipe shell command output through `ctx compress` to reduce token usage:
```
<command> 2>&1 | ctx compress --cmd <name>
```
"""


# ── ToolFilter ────────────────────────────────────────────────────────────

@dataclass
class ToolFilter:
    only: set[str] = field(default_factory=set)   # empty = all
    skip: set[str] = field(default_factory=set)

    def includes(self, tool: str) -> bool:
        t = tool.lower()
        if self.only:
            return t in self.only
        return t not in self.skip

    @staticmethod
    def from_args(only: str | None, skip: str | None) -> 'ToolFilter':
        def _parse(s: str | None) -> set[str]:
            if not s:
                return set()
            return {x.strip().lower() for x in s.split(',') if x.strip()}
        return ToolFilter(only=_parse(only), skip=_parse(skip))


# ── Install helpers ───────────────────────────────────────────────────────

def _ctx_exe() -> str:
    found = shutil.which('ctx')
    if found:
        return found
    return f'{sys.executable} -m ctx'


def install_kiro(project_dir: Path) -> tuple[bool, str]:
    f = project_dir / '.kiro' / 'hooks' / 'ctx-compress.json'
    if f.exists():
        return True, f'Kiro hook already exists at {f}'
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(_KIRO_HOOK, indent=2), encoding='utf-8')
        return True, f'Kiro hook → {f}'
    except OSError as e:
        return False, str(e)


def install_claude(project_dir: Path, ctx_exe: str, global_scope: bool = False) -> tuple[bool, str]:
    if global_scope:
        cfg = Path.home() / '.claude' / 'settings.json'
    else:
        cfg = project_dir / '.claude' / 'settings.local.json'
    try:
        cfg.parent.mkdir(parents=True, exist_ok=True)
        existing: dict = {}
        if cfg.exists():
            try:
                existing = json.loads(cfg.read_text(encoding='utf-8'))
            except (json.JSONDecodeError, OSError):
                pass
        hooks = existing.setdefault('hooks', {})
        pre = hooks.setdefault('PreToolUse', [])
        for entry in pre:
            for h in entry.get('hooks', []):
                if 'ctx' in h.get('command', ''):
                    return True, f'Claude Code hook already in {cfg}'
        pre.append({
            'matcher': 'Bash',
            'hooks': [{'type': 'command', 'command': f'{ctx_exe} hook claude'}],
        })
        cfg.write_text(json.dumps(existing, indent=2), encoding='utf-8')
        return True, f'Claude Code hook → {cfg}'
    except OSError as e:
        return False, str(e)


def install_gemini(project_dir: Path, ctx_exe: str) -> tuple[bool, str]:
    cfg = project_dir / '.gemini' / 'settings.json'
    try:
        cfg.parent.mkdir(parents=True, exist_ok=True)
        existing: dict = {}
        if cfg.exists():
            try:
                existing = json.loads(cfg.read_text(encoding='utf-8'))
            except (json.JSONDecodeError, OSError):
                pass
        hooks = existing.setdefault('hooks', {})
        before = hooks.setdefault('BeforeTool', [])
        for e in before:
            if 'ctx' in e.get('command', ''):
                return True, f'Gemini hook already in {cfg}'
        before.append({'matcher': 'run_shell_command', 'command': f'{ctx_exe} hook gemini'})
        cfg.write_text(json.dumps(existing, indent=2), encoding='utf-8')
        return True, f'Gemini CLI hook → {cfg}'
    except OSError as e:
        return False, str(e)


def install_cursor(project_dir: Path) -> tuple[bool, str]:
    f = project_dir / '.cursor' / 'rules' / 'ctx.mdc'
    if f.exists():
        return True, f'Cursor rules already at {f}'
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(_CURSOR_RULES, encoding='utf-8')
        return True, f'Cursor rules → {f}'
    except OSError as e:
        return False, str(e)


def install_windsurf(project_dir: Path) -> tuple[bool, str]:
    f = project_dir / '.windsurfrules'
    try:
        existing = f.read_text(encoding='utf-8') if f.exists() else ''
        if 'ctx — context optimizer' in existing:
            return True, f'Windsurf rules already in {f}'
        with f.open('a', encoding='utf-8') as fh:
            fh.write('\n' + _WINDSURF_RULES)
        return True, f'Windsurf rules → {f}'
    except OSError as e:
        return False, str(e)


def install_cline(project_dir: Path) -> tuple[bool, str]:
    f = project_dir / '.clinerules'
    try:
        existing = f.read_text(encoding='utf-8') if f.exists() else ''
        if 'ctx — context optimizer' in existing:
            return True, f'Cline rules already in {f}'
        with f.open('a', encoding='utf-8') as fh:
            fh.write('\n' + _CLINE_RULES)
        return True, f'Cline rules → {f}'
    except OSError as e:
        return False, str(e)


def install_codex(project_dir: Path) -> tuple[bool, str]:
    f = project_dir / 'AGENTS.md'
    try:
        existing = f.read_text(encoding='utf-8') if f.exists() else ''
        if 'ctx — context optimizer' in existing:
            return True, f'Codex AGENTS.md already has ctx block'
        with f.open('a', encoding='utf-8') as fh:
            fh.write('\n' + _CODEX_AGENTS_MD)
        return True, f'Codex AGENTS.md → {f}'
    except OSError as e:
        return False, str(e)


def install_mcp_config(project_dir: Path, ctx_exe: str, scope: str = 'project') -> tuple[bool, str]:
    """
    Register ctx as an MCP server.
    - project scope: .kiro/settings/mcp.json
    - user scope:    ~/.kiro/settings/mcp.json  (or ~/.ctx/mcp.json as fallback)
    """
    if scope == 'user':
        cfg = Path.home() / '.kiro' / 'settings' / 'mcp.json'
    else:
        cfg = project_dir / '.kiro' / 'settings' / 'mcp.json'

    try:
        cfg.parent.mkdir(parents=True, exist_ok=True)
        existing: dict = {}
        if cfg.exists():
            try:
                existing = json.loads(cfg.read_text(encoding='utf-8'))
            except (json.JSONDecodeError, OSError):
                pass
        servers = existing.setdefault('mcpServers', {})
        if 'ctx' in servers:
            return True, f'MCP server already registered in {cfg}'
        servers['ctx'] = {
            'command': ctx_exe,
            'args': ['mcp'],
            'disabled': False,
            'autoApprove': ['ctx_read_file', 'ctx_run_command', 'ctx_compress',
                            'ctx_expand_ref', 'ctx_stats'],
        }
        cfg.write_text(json.dumps(existing, indent=2), encoding='utf-8')
        return True, f'MCP server registered → {cfg}'
    except OSError as e:
        return False, str(e)


def install_caveman_rules(
    project_dir: Path,
    level: str = 'full',
    memory_files: list[str] | None = None,
) -> list[tuple[bool, str]]:
    """
    Inject caveman rules into CLAUDE.md and other memory files.
    Returns list of (success, message) per file.
    """
    rules = CavemanRules.from_str(level)
    targets = memory_files or ['CLAUDE.md']
    results = []
    for name in targets:
        target = project_dir / name
        ok, msg = inject_rules(target, rules, create_if_missing=(name == 'CLAUDE.md'))
        results.append((ok, msg))
    return results


# ── Batch install / uninstall ─────────────────────────────────────────────

def install_all_tools(
    project_dir: Path,
    ctx_exe: str | None = None,
    global_scope: bool = False,
    tool_filter: ToolFilter | None = None,
    caveman_level: str = 'full',
    mcp: bool = True,
) -> list[tuple[bool, str]]:
    """Install all AI tool hooks. Returns list of (success, message)."""
    exe = ctx_exe or _ctx_exe()
    flt = tool_filter or ToolFilter()
    results: list[tuple[bool, str]] = []

    _tools = [
        ('kiro',     lambda: install_kiro(project_dir)),
        ('claude',   lambda: install_claude(project_dir, exe, global_scope)),
        ('gemini',   lambda: install_gemini(project_dir, exe)),
        ('cursor',   lambda: install_cursor(project_dir)),
        ('windsurf', lambda: install_windsurf(project_dir)),
        ('cline',    lambda: install_cline(project_dir)),
        ('codex',    lambda: install_codex(project_dir)),
    ]

    for name, fn in _tools:
        if flt.includes(name):
            results.append(fn())

    if mcp and flt.includes('mcp'):
        scope = 'user' if global_scope else 'project'
        results.append(install_mcp_config(project_dir, exe, scope))

    # Caveman rules injection
    if caveman_level != 'off':
        for ok, msg in install_caveman_rules(project_dir, caveman_level):
            results.append((ok, msg))

    return results


def uninstall_all_tools(project_dir: Path) -> list[tuple[bool, str]]:
    """Remove all ctx-installed tool configs."""
    results: list[tuple[bool, str]] = []

    files_to_remove = [
        project_dir / '.kiro' / 'hooks' / 'ctx-compress.json',
        project_dir / '.claude' / 'settings.local.json',
        project_dir / '.gemini' / 'settings.json',
        project_dir / '.cursor' / 'rules' / 'ctx.mdc',
    ]
    for f in files_to_remove:
        if f.exists():
            try:
                f.unlink()
                results.append((True, f'removed {f}'))
            except OSError as e:
                results.append((False, f'could not remove {f}: {e}'))

    # Surgical removal from append-only files
    for f, marker in [
        (project_dir / '.windsurfrules', 'ctx — context optimizer'),
        (project_dir / '.clinerules',    'ctx — context optimizer'),
        (project_dir / 'AGENTS.md',      'ctx — context optimizer'),
    ]:
        if f.exists():
            try:
                content = f.read_text(encoding='utf-8')
                if marker in content:
                    # Remove the ctx block
                    new = re.sub(
                        r'\n?## ctx — context optimizer.*?(?=\n##|\Z)',
                        '', content, flags=re.DOTALL,
                    ).rstrip() + '\n'
                    f.write_text(new, encoding='utf-8')
                    results.append((True, f'removed ctx block from {f}'))
            except OSError as e:
                results.append((False, str(e)))

    # Remove caveman rules from CLAUDE.md
    from ..caveman.injector import remove_rules
    claude_md = project_dir / 'CLAUDE.md'
    if claude_md.exists():
        ok, msg = remove_rules(claude_md)
        results.append((ok, msg))

    return results
