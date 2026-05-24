"""
Tests for install/tools.py — AI tool hook installation.
"""
from __future__ import annotations
import json
import pytest
from pathlib import Path
from ctx.install.tools import (
    install_kiro, install_claude, install_gemini,
    install_cursor, install_windsurf, install_cline, install_codex,
    install_mcp_config, install_caveman_rules, install_all_tools,
    uninstall_all_tools, ToolFilter,
)


# ── ToolFilter ────────────────────────────────────────────────────────────

class TestToolFilter:
    def test_empty_includes_all(self):
        f = ToolFilter()
        assert f.includes("kiro")
        assert f.includes("claude")
        assert f.includes("mcp")

    def test_only_restricts(self):
        f = ToolFilter(only={"kiro", "claude"})
        assert f.includes("kiro")
        assert f.includes("claude")
        assert not f.includes("gemini")

    def test_skip_excludes(self):
        f = ToolFilter(skip={"gemini"})
        assert f.includes("kiro")
        assert not f.includes("gemini")

    def test_from_args_only(self):
        f = ToolFilter.from_args("kiro,claude", None)
        assert f.includes("kiro")
        assert not f.includes("gemini")

    def test_from_args_skip(self):
        f = ToolFilter.from_args(None, "gemini,cursor")
        assert f.includes("kiro")
        assert not f.includes("gemini")
        assert not f.includes("cursor")

    def test_from_args_none(self):
        f = ToolFilter.from_args(None, None)
        assert f.includes("anything")

    def test_case_insensitive(self):
        f = ToolFilter(only={"kiro"})
        assert f.includes("KIRO")
        assert f.includes("Kiro")


# ── Individual installers ─────────────────────────────────────────────────

class TestInstallKiro:
    def test_creates_hook_file(self, tmp_path):
        ok, msg = install_kiro(tmp_path)
        assert ok
        hook_file = tmp_path / ".kiro" / "hooks" / "ctx-compress.json"
        assert hook_file.exists()
        data = json.loads(hook_file.read_text())
        assert data["name"] == "ctx compress"
        assert data["when"]["type"] == "preToolUse"

    def test_idempotent(self, tmp_path):
        install_kiro(tmp_path)
        ok, msg = install_kiro(tmp_path)
        assert ok
        assert "already" in msg

    def test_hook_has_shell_type(self, tmp_path):
        install_kiro(tmp_path)
        data = json.loads(
            (tmp_path / ".kiro" / "hooks" / "ctx-compress.json").read_text()
        )
        assert "shell" in data["when"]["toolTypes"]


class TestInstallClaude:
    def test_creates_settings_file(self, tmp_path):
        ok, msg = install_claude(tmp_path, "ctx")
        assert ok
        cfg = tmp_path / ".claude" / "settings.local.json"
        assert cfg.exists()
        data = json.loads(cfg.read_text())
        hooks = data["hooks"]["PreToolUse"]
        assert any("ctx" in h["hooks"][0]["command"] for h in hooks)

    def test_idempotent(self, tmp_path):
        install_claude(tmp_path, "ctx")
        ok, msg = install_claude(tmp_path, "ctx")
        assert ok
        assert "already" in msg

    def test_merges_with_existing(self, tmp_path):
        cfg = tmp_path / ".claude" / "settings.local.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({"theme": "dark"}))
        ok, _ = install_claude(tmp_path, "ctx")
        assert ok
        data = json.loads(cfg.read_text())
        assert data["theme"] == "dark"
        assert "hooks" in data


class TestInstallGemini:
    def test_creates_settings_file(self, tmp_path):
        ok, msg = install_gemini(tmp_path, "ctx")
        assert ok
        cfg = tmp_path / ".gemini" / "settings.json"
        assert cfg.exists()
        data = json.loads(cfg.read_text())
        assert any("ctx" in e["command"] for e in data["hooks"]["BeforeTool"])

    def test_idempotent(self, tmp_path):
        install_gemini(tmp_path, "ctx")
        ok, msg = install_gemini(tmp_path, "ctx")
        assert ok
        assert "already" in msg


class TestInstallCursor:
    def test_creates_rules_file(self, tmp_path):
        ok, msg = install_cursor(tmp_path)
        assert ok
        f = tmp_path / ".cursor" / "rules" / "ctx.mdc"
        assert f.exists()
        assert "ctx" in f.read_text()

    def test_idempotent(self, tmp_path):
        install_cursor(tmp_path)
        ok, msg = install_cursor(tmp_path)
        assert ok
        assert "already" in msg


class TestInstallWindsurf:
    def test_appends_to_windsurfrules(self, tmp_path):
        ok, msg = install_windsurf(tmp_path)
        assert ok
        f = tmp_path / ".windsurfrules"
        assert f.exists()
        assert "ctx" in f.read_text()

    def test_idempotent(self, tmp_path):
        install_windsurf(tmp_path)
        ok, msg = install_windsurf(tmp_path)
        assert ok
        assert "already" in msg

    def test_preserves_existing_content(self, tmp_path):
        f = tmp_path / ".windsurfrules"
        f.write_text("# Existing rules\nDo something.\n")
        install_windsurf(tmp_path)
        content = f.read_text()
        assert "# Existing rules" in content
        assert "ctx" in content


class TestInstallCline:
    def test_appends_to_clinerules(self, tmp_path):
        ok, msg = install_cline(tmp_path)
        assert ok
        f = tmp_path / ".clinerules"
        assert f.exists()
        assert "ctx" in f.read_text()

    def test_idempotent(self, tmp_path):
        install_cline(tmp_path)
        ok, msg = install_cline(tmp_path)
        assert ok
        assert "already" in msg


class TestInstallCodex:
    def test_appends_to_agents_md(self, tmp_path):
        ok, msg = install_codex(tmp_path)
        assert ok
        f = tmp_path / "AGENTS.md"
        assert f.exists()
        assert "ctx" in f.read_text()

    def test_idempotent(self, tmp_path):
        install_codex(tmp_path)
        ok, msg = install_codex(tmp_path)
        assert ok
        assert "already" in msg


class TestInstallMcpConfig:
    def test_creates_mcp_json(self, tmp_path):
        ok, msg = install_mcp_config(tmp_path, "ctx", scope="project")
        assert ok
        cfg = tmp_path / ".kiro" / "settings" / "mcp.json"
        assert cfg.exists()
        data = json.loads(cfg.read_text())
        assert "ctx" in data["mcpServers"]

    def test_ctx_server_has_mcp_args(self, tmp_path):
        install_mcp_config(tmp_path, "ctx", scope="project")
        data = json.loads(
            (tmp_path / ".kiro" / "settings" / "mcp.json").read_text()
        )
        assert data["mcpServers"]["ctx"]["args"] == ["mcp"]

    def test_ctx_server_has_auto_approve(self, tmp_path):
        install_mcp_config(tmp_path, "ctx", scope="project")
        data = json.loads(
            (tmp_path / ".kiro" / "settings" / "mcp.json").read_text()
        )
        auto = data["mcpServers"]["ctx"]["autoApprove"]
        assert "ctx_read_file" in auto
        assert "ctx_compress" in auto

    def test_idempotent(self, tmp_path):
        install_mcp_config(tmp_path, "ctx", scope="project")
        ok, msg = install_mcp_config(tmp_path, "ctx", scope="project")
        assert ok
        assert "already" in msg

    def test_merges_with_existing_servers(self, tmp_path):
        cfg = tmp_path / ".kiro" / "settings" / "mcp.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "other"}}}))
        install_mcp_config(tmp_path, "ctx", scope="project")
        data = json.loads(cfg.read_text())
        assert "other" in data["mcpServers"]
        assert "ctx" in data["mcpServers"]


class TestInstallCavemanRules:
    def test_creates_claude_md(self, tmp_path):
        results = install_caveman_rules(tmp_path, level="full")
        assert all(ok for ok, _ in results)
        claude_md = tmp_path / "CLAUDE.md"
        assert claude_md.exists()
        assert "<!-- ctx:caveman" in claude_md.read_text()

    def test_level_in_block(self, tmp_path):
        install_caveman_rules(tmp_path, level="ultra")
        content = (tmp_path / "CLAUDE.md").read_text()
        assert "level=ultra" in content

    def test_multiple_memory_files(self, tmp_path):
        # Create AGENTS.md first (no create_if_missing for non-CLAUDE.md)
        (tmp_path / "AGENTS.md").write_text("# Agents\n")
        results = install_caveman_rules(tmp_path, level="full",
                                        memory_files=["CLAUDE.md", "AGENTS.md"])
        assert len(results) == 2
        assert all(ok for ok, _ in results)


# ── Batch install / uninstall ─────────────────────────────────────────────

class TestInstallAllTools:
    def test_installs_all_by_default(self, tmp_path):
        results = install_all_tools(tmp_path, ctx_exe="ctx")
        assert len(results) > 0
        assert all(ok for ok, _ in results)

    def test_filter_only_kiro(self, tmp_path):
        flt = ToolFilter.from_args("kiro", None)
        results = install_all_tools(tmp_path, ctx_exe="ctx", tool_filter=flt, mcp=False)
        # Only kiro + caveman (caveman always runs unless off)
        hook_file = tmp_path / ".kiro" / "hooks" / "ctx-compress.json"
        assert hook_file.exists()
        claude_cfg = tmp_path / ".claude" / "settings.local.json"
        assert not claude_cfg.exists()

    def test_caveman_off_skips_injection(self, tmp_path):
        flt = ToolFilter.from_args("kiro", None)
        results = install_all_tools(tmp_path, ctx_exe="ctx", tool_filter=flt,
                                    caveman_level="off", mcp=False)
        claude_md = tmp_path / "CLAUDE.md"
        assert not claude_md.exists()

    def test_idempotent(self, tmp_path):
        install_all_tools(tmp_path, ctx_exe="ctx")
        results2 = install_all_tools(tmp_path, ctx_exe="ctx")
        assert all(ok for ok, _ in results2)


class TestUninstallAllTools:
    def test_removes_installed_files(self, tmp_path):
        install_all_tools(tmp_path, ctx_exe="ctx")
        results = uninstall_all_tools(tmp_path)
        assert all(ok for ok, _ in results)
        assert not (tmp_path / ".kiro" / "hooks" / "ctx-compress.json").exists()
        assert not (tmp_path / ".claude" / "settings.local.json").exists()

    def test_removes_caveman_from_claude_md(self, tmp_path):
        install_all_tools(tmp_path, ctx_exe="ctx")
        uninstall_all_tools(tmp_path)
        claude_md = tmp_path / "CLAUDE.md"
        if claude_md.exists():
            assert "<!-- ctx:caveman" not in claude_md.read_text()

    def test_removes_ctx_block_from_windsurfrules(self, tmp_path):
        f = tmp_path / ".windsurfrules"
        f.write_text("# Existing\nKeep this.\n")
        install_windsurf(tmp_path)
        uninstall_all_tools(tmp_path)
        if f.exists():
            content = f.read_text()
            assert "ctx — context optimizer" not in content
            assert "Keep this" in content

    def test_noop_when_nothing_installed(self, tmp_path):
        results = uninstall_all_tools(tmp_path)
        # Should not raise, may return empty or partial results
        assert isinstance(results, list)
