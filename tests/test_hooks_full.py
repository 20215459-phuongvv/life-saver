"""
Extended tests for PreToolUse hook — caveman reminder integration.
"""
from __future__ import annotations
import json
import pytest
from unittest.mock import patch
from ctx.hooks.pretooluse import process_hook, HookPlatform


def _shell(cmd: str, tool: str = "Bash") -> str:
    return json.dumps({"tool_name": tool, "tool_input": {"command": cmd}})


def _non_shell(tool: str = "read_file") -> str:
    return json.dumps({"tool_name": tool, "tool_input": {"path": "/f"}})


# ── Caveman reminder injection ────────────────────────────────────────────

class TestCavemanReminderInHook:
    def test_reminder_injected_on_shell_kiro(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("full")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        r = json.loads(process_hook(_shell("git status"), HookPlatform.Kiro))
        assert "additionalContext" in r
        assert "CAVEMAN MODE ACTIVE" in r["additionalContext"]

    def test_reminder_injected_on_shell_claude(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("full")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        r = json.loads(process_hook(_shell("git status"), HookPlatform.Claude))
        ctx_out = r["hookSpecificOutput"]
        assert "additionalContext" in ctx_out
        assert "CAVEMAN MODE ACTIVE" in ctx_out["additionalContext"]

    def test_reminder_injected_on_shell_gemini(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("full")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        r = json.loads(process_hook(_shell("npm test", "run_shell_command"), HookPlatform.Gemini))
        assert "additionalContext" in r["hookSpecificOutput"]

    def test_no_reminder_when_inactive(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        r = json.loads(process_hook(_shell("git status"), HookPlatform.Kiro))
        assert "additionalContext" not in r

    def test_reminder_on_non_shell_kiro(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("ultra")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        r = json.loads(process_hook(_non_shell(), HookPlatform.Kiro))
        assert "additionalContext" in r
        assert "ultra" in r["additionalContext"]

    def test_reminder_on_non_shell_claude(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("full")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        r = json.loads(process_hook(_non_shell(), HookPlatform.Claude))
        assert "additionalContext" in r["hookSpecificOutput"]

    def test_no_reminder_for_independent_modes(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("commit")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        r = json.loads(process_hook(_shell("git status"), HookPlatform.Kiro))
        assert "additionalContext" not in r

    def test_reminder_level_in_message(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("lite")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        r = json.loads(process_hook(_shell("ls"), HookPlatform.Kiro))
        assert "lite" in r.get("additionalContext", "")

    def test_cursor_no_reminder_passthrough(self, tmp_path, monkeypatch):
        """Cursor platform returns minimal JSON — no additionalContext."""
        fp = tmp_path / ".caveman-active"
        fp.write_text("full")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        r = json.loads(process_hook(_shell("ls"), HookPlatform.Cursor))
        # Cursor only returns permission + updated_input
        assert "permission" in r

    def test_shell_rewrite_still_works_with_reminder(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("full")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        r = json.loads(process_hook(_shell("cargo test"), HookPlatform.Kiro))
        # Command should still be rewritten
        assert "ctx compress" in r["tool_input"]["command"]
        # AND reminder should be present
        assert "CAVEMAN MODE ACTIVE" in r.get("additionalContext", "")


# ── Existing hook behavior unchanged ─────────────────────────────────────

class TestHookBehaviorUnchanged:
    """Verify original hook behavior still works after caveman integration."""

    def test_kiro_rewrites_bash(self, tmp_path, monkeypatch):
        monkeypatch.setattr("ctx.caveman.tracker._flag_path",
                            lambda: tmp_path / ".caveman-active")
        r = json.loads(process_hook(_shell("git log"), HookPlatform.Kiro))
        assert "ctx compress" in r["tool_input"]["command"]

    def test_claude_permission_allow(self, tmp_path, monkeypatch):
        monkeypatch.setattr("ctx.caveman.tracker._flag_path",
                            lambda: tmp_path / ".caveman-active")
        r = json.loads(process_hook(_shell("ls"), HookPlatform.Claude))
        assert r["hookSpecificOutput"]["permissionDecision"] == "allow"

    def test_no_double_pipe(self, tmp_path, monkeypatch):
        monkeypatch.setattr("ctx.caveman.tracker._flag_path",
                            lambda: tmp_path / ".caveman-active")
        p = _shell("git status | ctx compress")
        r = json.loads(process_hook(p, HookPlatform.Kiro))
        assert r["tool_input"]["command"].count("ctx compress") == 1

    def test_invalid_json_passthrough(self, tmp_path, monkeypatch):
        monkeypatch.setattr("ctx.caveman.tracker._flag_path",
                            lambda: tmp_path / ".caveman-active")
        r = process_hook("not json {{{", HookPlatform.Kiro)
        assert r == "not json {{{"

    def test_empty_command_passthrough(self, tmp_path, monkeypatch):
        monkeypatch.setattr("ctx.caveman.tracker._flag_path",
                            lambda: tmp_path / ".caveman-active")
        p = _shell("")
        r = json.loads(process_hook(p, HookPlatform.Kiro))
        assert r == json.loads(p)
