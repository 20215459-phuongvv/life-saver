"""
PreToolUse hook — reads JSON from stdin, rewrites shell commands
to pipe through `ctx compress`, writes modified JSON to stdout.

Also injects per-turn caveman mode reinforcement when caveman is active
(port of caveman-mode-tracker.js per-turn reinforcement).

Supported platforms: Kiro, Claude Code, Gemini CLI, Cursor, Generic.
"""
from __future__ import annotations
import json
import re
import sys
from enum import Enum
from typing import Any


class HookPlatform(Enum):
    Kiro      = "kiro"
    Claude    = "claude"
    Gemini    = "gemini"
    Cursor    = "cursor"
    Generic   = "generic"


_SHELL_TOOLS = frozenset({
    'Bash', 'bash', 'Shell', 'shell', 'terminal',
    'run_terminal_command', 'run_shell_command', 'execute_bash', 'computer',
})
_SHELL_EVENTS = frozenset({
    'beforeShellExecution', 'pre_run_command', 'preToolUse',
})
_SKIP = re.compile(
    r'\|\s*ctx\b|'                          # already piped through ctx
    r'\b(vim|vi|nano|emacs|less|more|man|ssh|python|python3|ipython|node|irb)\b|'
    r'[<>|&;].*[<>|&;]',                    # complex shell operators
)


def _should_intercept(cmd: str) -> bool:
    return bool(cmd.strip()) and not _SKIP.search(cmd)


def _base_cmd(cmd: str) -> str:
    first = cmd.strip().split()[0] if cmd.strip() else 'cmd'
    return re.sub(r'[/\\]', '', first.split('/')[-1].split('\\')[-1])


def _rewrite(cmd: str) -> str:
    label = _base_cmd(cmd)
    return f'{cmd} 2>&1 | ctx compress --cmd {label}'


def _get_caveman_reminder() -> str | None:
    """
    Return per-turn caveman reinforcement if caveman is active.
    Port of caveman-mode-tracker.js per-turn reinforcement logic.
    """
    try:
        from ..caveman.tracker import read_active_mode
        from ..caveman.rules import CavemanRules
        _INDEPENDENT = {"commit", "review", "compress"}
        mode = read_active_mode()
        if mode and mode not in _INDEPENDENT:
            return CavemanRules.from_str(mode).per_turn_reminder()
    except Exception:
        pass
    return None


def process_hook(stdin_json: str, platform: HookPlatform = HookPlatform.Kiro) -> str:
    try:
        payload: dict[str, Any] = json.loads(stdin_json)
    except (json.JSONDecodeError, ValueError) as e:
        print(f'[ctx] hook: invalid JSON: {e}', file=sys.stderr)
        return _passthrough(stdin_json, platform)

    tool_name  = payload.get('tool_name') or payload.get('toolName') or ''
    hook_event = payload.get('hook_event_name') or payload.get('agent_action_name') or ''

    is_shell = tool_name in _SHELL_TOOLS or hook_event in _SHELL_EVENTS

    # Per-turn caveman reinforcement (inject on every hook call, not just shell)
    caveman_reminder = _get_caveman_reminder()

    if not is_shell:
        if caveman_reminder:
            return _build_caveman_only_response(caveman_reminder, platform)
        return _passthrough(stdin_json, platform)

    command = (
        (payload.get('tool_input') or {}).get('command')
        or payload.get('command')
        or ((payload.get('tool_info') or {}).get('command_line'))
        or ((payload.get('toolCall') or {}).get('command'))
        or ''
    )

    if not command or not _should_intercept(command):
        if caveman_reminder:
            return _build_caveman_only_response(caveman_reminder, platform)
        return _passthrough(stdin_json, platform)

    rewritten = _rewrite(command)
    return _build_response(payload, rewritten, platform, caveman_reminder)


def _build_caveman_only_response(reminder: str, platform: HookPlatform) -> str:
    """Inject caveman reminder without modifying the tool call."""
    if platform == HookPlatform.Claude:
        return json.dumps({
            'hookSpecificOutput': {
                'hookEventName': 'PreToolUse',
                'additionalContext': reminder,
            }
        })
    if platform == HookPlatform.Kiro:
        return json.dumps({'additionalContext': reminder})
    return '{}'


def _build_response(
    original: dict,
    cmd: str,
    platform: HookPlatform,
    caveman_reminder: str | None = None,
) -> str:
    if platform == HookPlatform.Kiro:
        ti = dict(original.get('tool_input') or {})
        ti['command'] = cmd
        resp: dict = {'tool_input': ti}
        if caveman_reminder:
            resp['additionalContext'] = caveman_reminder
        return json.dumps(resp)

    if platform == HookPlatform.Claude:
        out: dict = {
            'hookSpecificOutput': {
                'hookEventName': 'PreToolUse',
                'permissionDecision': 'allow',
                'updatedInput': {'command': cmd},
            }
        }
        if caveman_reminder:
            out['hookSpecificOutput']['additionalContext'] = caveman_reminder
        return json.dumps(out)

    if platform == HookPlatform.Gemini:
        out = {
            'decision': 'allow',
            'hookSpecificOutput': {'tool_input': {'command': cmd}},
        }
        if caveman_reminder:
            out['hookSpecificOutput']['additionalContext'] = caveman_reminder
        return json.dumps(out)

    if platform == HookPlatform.Cursor:
        return json.dumps({'permission': 'allow', 'updated_input': {'command': cmd}})

    # Generic: Claude Code format
    out = {
        'hookSpecificOutput': {
            'hookEventName': 'PreToolUse',
            'permissionDecision': 'allow',
            'updatedInput': {'command': cmd},
        }
    }
    if caveman_reminder:
        out['hookSpecificOutput']['additionalContext'] = caveman_reminder
    return json.dumps(out)


def _passthrough(original: str, platform: HookPlatform) -> str:
    return '{}' if platform == HookPlatform.Cursor else original
