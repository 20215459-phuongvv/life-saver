"""Tests for PreToolUse hook processing."""
import json
import pytest
from ctx.hooks.pretooluse import process_hook, HookPlatform


def _payload(tool: str, cmd: str) -> str:
    return json.dumps({'tool_name': tool, 'tool_input': {'command': cmd}})


class TestKiroHook:
    def test_rewrites_bash(self):
        r = json.loads(process_hook(_payload('execute_bash', 'git status'), HookPlatform.Kiro))
        assert 'ctx compress' in r['tool_input']['command']
        assert 'git status' in r['tool_input']['command']

    def test_passthrough_non_shell(self):
        p = json.dumps({'tool_name': 'read_file', 'tool_input': {'path': '/f'}})
        r = json.loads(process_hook(p, HookPlatform.Kiro))
        assert r == json.loads(p)

    def test_no_double_pipe(self):
        p = _payload('execute_bash', 'git status | ctx compress')
        r = json.loads(process_hook(p, HookPlatform.Kiro))
        assert r['tool_input']['command'].count('ctx compress') == 1

    def test_empty_command_passthrough(self):
        p = _payload('execute_bash', '')
        r = json.loads(process_hook(p, HookPlatform.Kiro))
        assert r == json.loads(p)

    def test_invalid_json_passthrough(self):
        r = process_hook('not json {{{', HookPlatform.Kiro)
        assert r == 'not json {{{'


class TestClaudeHook:
    def test_rewrites_bash(self):
        r = json.loads(process_hook(_payload('Bash', 'cargo test'), HookPlatform.Claude))
        assert 'hookSpecificOutput' in r
        cmd = r['hookSpecificOutput']['updatedInput']['command']
        assert 'ctx compress' in cmd

    def test_permission_allow(self):
        r = json.loads(process_hook(_payload('Bash', 'ls'), HookPlatform.Claude))
        assert r['hookSpecificOutput']['permissionDecision'] == 'allow'


class TestGeminiHook:
    def test_rewrites(self):
        r = json.loads(process_hook(_payload('run_shell_command', 'npm test'), HookPlatform.Gemini))
        assert r['decision'] == 'allow'
        assert 'ctx compress' in r['hookSpecificOutput']['tool_input']['command']


class TestCursorHook:
    def test_rewrites(self):
        r = json.loads(process_hook(_payload('Bash', 'pytest'), HookPlatform.Cursor))
        assert r['permission'] == 'allow'
        assert 'ctx compress' in r['updated_input']['command']

    def test_passthrough_empty_object(self):
        p = json.dumps({'tool_name': 'read_file', 'tool_input': {'path': '/f'}})
        assert process_hook(p, HookPlatform.Cursor) == '{}'
