"""
Full test suite for caveman modules:
  rules, config, tracker, stats, detect, validate, compress (mocked)
"""
from __future__ import annotations
import json
import os
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock


# ═══════════════════════════════════════════════════════════════════════════
# rules.py — extended coverage
# ═══════════════════════════════════════════════════════════════════════════

from ctx.caveman.rules import CavemanRules, CavemanLevel, VALID_MODES


class TestCavemanRulesExtended:
    def test_valid_modes_list(self):
        assert "off" in VALID_MODES
        assert "full" in VALID_MODES
        assert "ultra" in VALID_MODES
        assert "wenyan-full" in VALID_MODES

    def test_per_turn_reminder_off_empty(self):
        assert CavemanRules(CavemanLevel.Off).per_turn_reminder() == ""

    def test_per_turn_reminder_full(self):
        r = CavemanRules(CavemanLevel.Full).per_turn_reminder()
        assert "CAVEMAN MODE ACTIVE" in r
        assert "full" in r

    def test_per_turn_reminder_ultra(self):
        r = CavemanRules(CavemanLevel.Ultra).per_turn_reminder()
        assert "ultra" in r

    def test_system_block_has_persistence(self):
        block = CavemanRules(CavemanLevel.Full).system_block()
        assert "ACTIVE EVERY RESPONSE" in block or "Persistence" in block

    def test_system_block_has_auto_clarity(self):
        block = CavemanRules(CavemanLevel.Full).system_block()
        assert "Auto-Clarity" in block or "security" in block.lower()

    def test_system_block_has_preserve(self):
        block = CavemanRules(CavemanLevel.Full).system_block()
        assert "Preserve" in block or "Code blocks" in block

    def test_commit_rules_has_conventional_commits(self):
        rules = CavemanRules.commit_rules()
        assert "feat" in rules
        assert "fix" in rules
        assert "50" in rules  # ≤50 chars

    def test_review_rules_has_format(self):
        rules = CavemanRules.review_rules()
        assert "L<line>" in rules or "L42" in rules
        assert "bug" in rules.lower()

    def test_help_card_has_all_modes(self):
        card = CavemanRules.help_card()
        for mode in ["lite", "full", "ultra", "wenyan"]:
            assert mode in card

    def test_help_card_has_sub_skills(self):
        card = CavemanRules.help_card()
        assert "caveman-commit" in card
        assert "caveman-review" in card
        assert "caveman-compress" in card

    def test_wenyan_full_has_chinese(self):
        block = CavemanRules(CavemanLevel.WenyanFull).system_block()
        assert "文言文" in block

    def test_wenyan_ultra_has_chinese(self):
        block = CavemanRules(CavemanLevel.WenyanUltra).system_block()
        assert "文言文" in block or "極" in block

    def test_claude_md_block_level_attribute(self):
        for level in [CavemanLevel.Lite, CavemanLevel.Full, CavemanLevel.Ultra]:
            block = CavemanRules(level).claude_md_block()
            assert f"level={level.value}" in block

    def test_from_str_all_valid_levels(self):
        for mode in VALID_MODES:
            if mode == "off":
                continue
            r = CavemanRules.from_str(mode)
            assert r.level.value == mode


# ═══════════════════════════════════════════════════════════════════════════
# config.py
# ═══════════════════════════════════════════════════════════════════════════

from ctx.caveman.config import get_default_mode, write_config, get_config_path


class TestCavemanConfig:
    def test_default_mode_is_full_without_env(self, tmp_path, monkeypatch):
        monkeypatch.delenv("CAVEMAN_DEFAULT_MODE", raising=False)
        monkeypatch.setattr("ctx.caveman.config.get_config_path",
                            lambda: tmp_path / "nonexistent.json")
        assert get_default_mode() == "full"

    def test_env_var_overrides(self, monkeypatch):
        monkeypatch.setenv("CAVEMAN_DEFAULT_MODE", "ultra")
        assert get_default_mode() == "ultra"

    def test_env_var_invalid_falls_through(self, tmp_path, monkeypatch):
        monkeypatch.setenv("CAVEMAN_DEFAULT_MODE", "invalid_mode")
        monkeypatch.setattr("ctx.caveman.config.get_config_path",
                            lambda: tmp_path / "nonexistent.json")
        assert get_default_mode() == "full"

    def test_config_file_read(self, tmp_path, monkeypatch):
        monkeypatch.delenv("CAVEMAN_DEFAULT_MODE", raising=False)
        cfg = tmp_path / "config.json"
        cfg.write_text(json.dumps({"defaultMode": "lite"}))
        monkeypatch.setattr("ctx.caveman.config.get_config_path", lambda: cfg)
        assert get_default_mode() == "lite"

    def test_config_file_invalid_json_falls_through(self, tmp_path, monkeypatch):
        monkeypatch.delenv("CAVEMAN_DEFAULT_MODE", raising=False)
        cfg = tmp_path / "config.json"
        cfg.write_text("not json {{{")
        monkeypatch.setattr("ctx.caveman.config.get_config_path", lambda: cfg)
        assert get_default_mode() == "full"

    def test_write_config(self, tmp_path, monkeypatch):
        cfg = tmp_path / "config.json"
        monkeypatch.setattr("ctx.caveman.config.get_config_path", lambda: cfg)
        monkeypatch.setattr("ctx.caveman.config.get_config_dir", lambda: tmp_path)
        ok, msg = write_config("ultra")
        assert ok
        assert json.loads(cfg.read_text())["defaultMode"] == "ultra"

    def test_write_config_invalid_mode(self, tmp_path, monkeypatch):
        ok, msg = write_config("invalid_mode")
        assert not ok
        assert "Invalid" in msg

    def test_env_var_case_insensitive(self, monkeypatch):
        monkeypatch.setenv("CAVEMAN_DEFAULT_MODE", "ULTRA")
        assert get_default_mode() == "ultra"


# ═══════════════════════════════════════════════════════════════════════════
# tracker.py
# ═══════════════════════════════════════════════════════════════════════════

from ctx.caveman.tracker import (
    read_active_mode, write_active_mode, clear_active_mode,
    detect_command, process_prompt, get_session_activation_context,
)


class TestCavemanTracker:
    def test_write_and_read(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        write_active_mode("full")
        assert read_active_mode() == "full"

    def test_clear_removes_flag(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        write_active_mode("full")
        clear_active_mode()
        assert read_active_mode() is None

    def test_read_missing_returns_none(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        assert read_active_mode() is None

    def test_read_invalid_mode_returns_none(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("invalid_mode_xyz")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        assert read_active_mode() is None

    def test_read_oversized_returns_none(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("x" * 200)
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        assert read_active_mode() is None

    def test_write_invalid_mode_noop(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        write_active_mode("invalid_xyz")
        assert not fp.exists()

    def test_all_valid_modes_roundtrip(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        for mode in VALID_MODES:
            if mode == "off":
                continue
            write_active_mode(mode)
            assert read_active_mode() == mode


class TestDetectCommand:
    def test_slash_caveman_bare(self, monkeypatch):
        monkeypatch.setattr("ctx.caveman.tracker.get_default_mode", lambda: "full")
        cmd, mode = detect_command("/caveman")
        assert cmd == "activate"
        assert mode == "full"

    def test_slash_caveman_with_level(self):
        cmd, mode = detect_command("/caveman ultra")
        assert cmd == "activate"
        assert mode == "ultra"

    def test_slash_caveman_off(self):
        cmd, mode = detect_command("/caveman off")
        assert cmd == "deactivate"

    def test_slash_caveman_stop(self):
        cmd, mode = detect_command("/caveman stop")
        assert cmd == "deactivate"

    def test_slash_caveman_wenyan_alias(self):
        cmd, mode = detect_command("/caveman wenyan")
        assert cmd == "activate"
        assert mode == "wenyan-full"

    def test_slash_caveman_commit(self):
        cmd, _ = detect_command("/caveman-commit")
        assert cmd == "commit"

    def test_slash_caveman_review(self):
        cmd, _ = detect_command("/caveman-review")
        assert cmd == "review"

    def test_slash_caveman_compress(self):
        cmd, _ = detect_command("/caveman-compress CLAUDE.md")
        assert cmd == "compress"

    def test_slash_caveman_help(self):
        cmd, _ = detect_command("/caveman-help")
        assert cmd == "help"

    def test_slash_caveman_stats(self):
        cmd, _ = detect_command("/caveman-stats")
        assert cmd == "stats"

    def test_natural_language_activate(self, monkeypatch):
        monkeypatch.setattr("ctx.caveman.tracker.get_default_mode", lambda: "full")
        cmd, mode = detect_command("talk like caveman")
        assert cmd == "activate"
        assert mode == "full"

    def test_natural_language_deactivate(self):
        cmd, _ = detect_command("stop caveman")
        assert cmd == "deactivate"

    def test_normal_mode_deactivate(self):
        cmd, _ = detect_command("normal mode")
        assert cmd == "deactivate"

    def test_no_command(self):
        cmd, mode = detect_command("fix the bug in auth.py")
        assert cmd is None
        assert mode is None

    def test_unknown_slash_caveman_arg(self):
        cmd, mode = detect_command("/caveman unknownlevel")
        assert cmd is None

    def test_case_insensitive(self):
        cmd, _ = detect_command("/CAVEMAN-STATS")
        assert cmd == "stats"


class TestProcessPrompt:
    def test_activate_writes_flag(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        monkeypatch.setattr("ctx.caveman.tracker.get_default_mode", lambda: "full")
        result = process_prompt("/caveman")
        assert result["command"] == "activate"
        assert fp.exists()

    def test_deactivate_clears_flag(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("full")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        result = process_prompt("stop caveman")
        assert result["command"] == "deactivate"
        assert not fp.exists()

    def test_reminder_injected_when_active(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("full")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        result = process_prompt("fix the bug")
        assert result["reminder"] is not None
        assert "CAVEMAN MODE ACTIVE" in result["reminder"]

    def test_no_reminder_when_inactive(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        result = process_prompt("fix the bug")
        assert result["reminder"] is None

    def test_no_reminder_for_independent_modes(self, tmp_path, monkeypatch):
        fp = tmp_path / ".caveman-active"
        fp.write_text("commit")
        monkeypatch.setattr("ctx.caveman.tracker._flag_path", lambda: fp)
        result = process_prompt("write a commit message")
        assert result["reminder"] is None


class TestSessionActivationContext:
    def test_off_mode_empty(self, monkeypatch):
        monkeypatch.setattr("ctx.caveman.tracker.get_default_mode", lambda: "off")
        assert get_session_activation_context() == ""

    def test_full_mode_has_rules(self, monkeypatch):
        monkeypatch.setattr("ctx.caveman.tracker.get_default_mode", lambda: "full")
        ctx = get_session_activation_context()
        assert "CAVEMAN MODE ACTIVE" in ctx
        assert "full" in ctx

    def test_independent_mode_short_message(self, monkeypatch):
        ctx = get_session_activation_context("commit")
        assert "commit" in ctx
        assert "CAVEMAN MODE ACTIVE" in ctx

    def test_wenyan_alias_normalized(self, monkeypatch):
        ctx = get_session_activation_context("wenyan")
        assert "wenyan-full" in ctx


# ═══════════════════════════════════════════════════════════════════════════
# detect.py
# ═══════════════════════════════════════════════════════════════════════════

from ctx.caveman.detect import detect_file_type, should_compress


class TestCavemanDetect:
    def test_md_is_natural_language(self, tmp_path):
        f = tmp_path / "CLAUDE.md"
        f.write_text("# Project\nSome notes.")
        assert detect_file_type(f) == "natural_language"
        assert should_compress(f)

    def test_txt_is_natural_language(self, tmp_path):
        f = tmp_path / "notes.txt"
        f.write_text("Some notes here.")
        assert detect_file_type(f) == "natural_language"

    def test_py_is_code(self, tmp_path):
        f = tmp_path / "main.py"
        f.write_text("def main(): pass")
        assert detect_file_type(f) == "code"
        assert not should_compress(f)

    def test_json_is_config(self, tmp_path):
        f = tmp_path / "config.json"
        f.write_text('{"key": "value"}')
        assert detect_file_type(f) == "config"
        assert not should_compress(f)

    def test_js_is_code(self, tmp_path):
        f = tmp_path / "app.js"
        f.write_text("const x = 1;")
        assert detect_file_type(f) == "code"

    def test_original_md_skipped(self, tmp_path):
        f = tmp_path / "CLAUDE.original.md"
        f.write_text("# Original")
        assert not should_compress(f)

    def test_extensionless_natural_language(self, tmp_path):
        f = tmp_path / "TODO"
        f.write_text("Remember to fix the auth bug.\nAlso update docs.")
        assert detect_file_type(f) == "natural_language"

    def test_extensionless_json_is_config(self, tmp_path):
        f = tmp_path / "config"
        f.write_text('{"key": "value", "nested": {"a": 1}}')
        assert detect_file_type(f) == "config"

    def test_nonexistent_file_not_compressible(self, tmp_path):
        f = tmp_path / "nonexistent.md"
        assert not should_compress(f)

    def test_unknown_extension(self, tmp_path):
        f = tmp_path / "file.xyz"
        f.write_text("some content")
        assert detect_file_type(f) == "unknown"


# ═══════════════════════════════════════════════════════════════════════════
# validate.py
# ═══════════════════════════════════════════════════════════════════════════

from ctx.caveman.validate import validate, validate_text


class TestCavemanValidate:
    def test_identical_is_valid(self, tmp_path):
        text = "# Heading\n\nSome text.\n\n```python\ncode here\n```\n"
        orig = tmp_path / "orig.md"
        comp = tmp_path / "comp.md"
        orig.write_text(text)
        comp.write_text(text)
        result = validate(orig, comp)
        assert result.is_valid

    def test_missing_heading_is_error(self, tmp_path):
        orig = tmp_path / "orig.md"
        comp = tmp_path / "comp.md"
        orig.write_text("# Heading One\n\n# Heading Two\n\nText.")
        comp.write_text("# Heading One\n\nText.")  # missing heading two
        result = validate(orig, comp)
        assert not result.is_valid
        assert any("Heading" in e for e in result.errors)

    def test_missing_code_block_is_error(self, tmp_path):
        orig = tmp_path / "orig.md"
        comp = tmp_path / "comp.md"
        orig.write_text("Text.\n\n```python\nprint('hello')\n```\n")
        comp.write_text("Text.\n")  # code block removed
        result = validate(orig, comp)
        assert not result.is_valid
        assert any("Code block" in e for e in result.errors)

    def test_missing_url_is_error(self, tmp_path):
        orig = tmp_path / "orig.md"
        comp = tmp_path / "comp.md"
        orig.write_text("See https://example.com for details.")
        comp.write_text("See docs for details.")
        result = validate(orig, comp)
        assert not result.is_valid
        assert any("URL" in e for e in result.errors)

    def test_missing_inline_code_is_error(self, tmp_path):
        orig = tmp_path / "orig.md"
        comp = tmp_path / "comp.md"
        orig.write_text("Use `useMemo` to fix this.")
        comp.write_text("Use memo to fix this.")
        result = validate(orig, comp)
        assert not result.is_valid
        assert any("Inline code" in e for e in result.errors)

    def test_validate_text_valid(self):
        text = "# H\n\nSome prose.\n"
        result = validate_text(text, text)
        assert result.is_valid

    def test_validate_text_compressed_prose_valid(self):
        orig = "# Setup\n\nYou should make sure to run the tests before pushing.\n"
        comp = "# Setup\n\nRun tests before push.\n"
        result = validate_text(orig, comp)
        assert result.is_valid  # headings match, no code/URLs to check

    def test_validate_text_code_block_preserved(self):
        orig = "# H\n\n```bash\nnpm install\n```\n"
        comp = "# H\n\n```bash\nnpm install\n```\n"
        result = validate_text(orig, comp)
        assert result.is_valid

    def test_validate_text_code_block_modified_is_error(self):
        orig = "# H\n\n```bash\nnpm install\n```\n"
        comp = "# H\n\n```bash\nnpm i\n```\n"  # shortened command
        result = validate_text(orig, comp)
        assert not result.is_valid


# ═══════════════════════════════════════════════════════════════════════════
# stats.py
# ═══════════════════════════════════════════════════════════════════════════

from ctx.caveman.stats import (
    format_stats, format_share, humanize_tokens,
    find_compressed_pairs, summarize_compressed, price_for_model, format_usd,
)


class TestCavemanStats:
    def _stats(self, **kw):
        defaults = {"total": 10, "tokens_in": 5000, "tokens_out": 2000,
                    "tokens_saved": 3000, "avg_reduction_pct": 60.0}
        defaults.update(kw)
        return defaults

    def test_format_stats_full_mode(self):
        out = format_stats(self._stats(), mode="full")
        assert "Caveman" in out
        assert "full" in out
        assert "65%" in out or "65" in out  # benchmark ratio

    def test_format_stats_no_mode(self):
        out = format_stats(self._stats(), mode=None)
        assert "Caveman not active" in out

    def test_format_stats_unknown_mode(self):
        out = format_stats(self._stats(), mode="lite")
        assert "no benchmark data" in out or "lite" in out

    def test_format_share(self):
        out = format_share(self._stats(), mode="full")
        assert "🪨" in out
        assert "tokens" in out

    def test_format_share_no_compressions(self):
        out = format_share(self._stats(total=0), mode="full")
        assert "no compressions" in out.lower() or "armed" in out.lower()

    def test_humanize_tokens_thousands(self):
        assert "k" in humanize_tokens(5000)

    def test_humanize_tokens_millions(self):
        assert "M" in humanize_tokens(1_500_000)

    def test_humanize_tokens_small(self):
        assert humanize_tokens(42) == "42"

    def test_humanize_tokens_zero(self):
        assert humanize_tokens(0) == "0"

    def test_price_for_model_sonnet(self):
        p = price_for_model("claude-sonnet-4-20250514")
        assert p == 15.0

    def test_price_for_model_unknown(self):
        assert price_for_model("gpt-4") is None

    def test_price_for_model_none(self):
        assert price_for_model(None) is None

    def test_format_usd_large(self):
        assert "$" in format_usd(1.5)
        assert "1.50" in format_usd(1.5)

    def test_format_usd_small(self):
        assert "$" in format_usd(0.001)

    def test_find_compressed_pairs(self, tmp_path):
        orig = tmp_path / "CLAUDE.original.md"
        comp = tmp_path / "CLAUDE.md"
        orig.write_text("Long original content " * 50)
        comp.write_text("Short compressed.")
        pairs = find_compressed_pairs([tmp_path])
        assert len(pairs) == 1
        assert pairs[0]["name"] == "CLAUDE"

    def test_find_compressed_pairs_no_pairs(self, tmp_path):
        pairs = find_compressed_pairs([tmp_path])
        assert pairs == []

    def test_summarize_compressed(self, tmp_path):
        orig = tmp_path / "CLAUDE.original.md"
        comp = tmp_path / "CLAUDE.md"
        orig.write_text("x" * 1000)
        comp.write_text("x" * 400)
        pairs = find_compressed_pairs([tmp_path])
        summary = summarize_compressed(pairs)
        assert summary is not None
        assert summary["count"] == 1
        assert summary["bytes_saved"] == 600
        assert summary["tokens_saved"] > 0

    def test_summarize_compressed_empty(self):
        assert summarize_compressed([]) is None

    def test_format_stats_with_compressed_pairs(self):
        compressed = {"count": 2, "bytes_saved": 2000, "tokens_saved": 500}
        out = format_stats(self._stats(), mode="full", compressed_pairs=compressed)
        assert "Memory compressed" in out
        assert "2 files" in out


# ═══════════════════════════════════════════════════════════════════════════
# compress.py — mocked (no real Claude API calls)
# ═══════════════════════════════════════════════════════════════════════════

from ctx.caveman.compress import is_sensitive_path, compress_file


class TestSensitivePath:
    def test_env_file_is_sensitive(self, tmp_path):
        assert is_sensitive_path(tmp_path / ".env")

    def test_env_with_suffix_is_sensitive(self, tmp_path):
        assert is_sensitive_path(tmp_path / ".env.production")

    def test_private_key_is_sensitive(self, tmp_path):
        assert is_sensitive_path(tmp_path / "id_rsa")

    def test_pem_is_sensitive(self, tmp_path):
        assert is_sensitive_path(tmp_path / "cert.pem")

    def test_ssh_dir_is_sensitive(self, tmp_path):
        ssh_dir = tmp_path / ".ssh"
        ssh_dir.mkdir()
        assert is_sensitive_path(ssh_dir / "config")

    def test_normal_md_not_sensitive(self, tmp_path):
        assert not is_sensitive_path(tmp_path / "CLAUDE.md")

    def test_credentials_file_is_sensitive(self, tmp_path):
        assert is_sensitive_path(tmp_path / "credentials.json")

    def test_secrets_file_is_sensitive(self, tmp_path):
        assert is_sensitive_path(tmp_path / "secrets.yaml")


class TestCompressFile:
    def test_file_not_found_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            compress_file(tmp_path / "nonexistent.md")

    def test_sensitive_path_raises(self, tmp_path):
        f = tmp_path / ".env"
        f.write_text("SECRET=abc")
        with pytest.raises(ValueError, match="sensitive"):
            compress_file(f)

    def test_too_large_raises(self, tmp_path):
        f = tmp_path / "big.md"
        f.write_text("x" * 600_000)
        with pytest.raises(ValueError, match="too large"):
            compress_file(f)

    def test_non_natural_language_skips(self, tmp_path):
        f = tmp_path / "script.py"
        f.write_text("def main(): pass\n")
        result = compress_file(f, verbose=False)
        assert result is False

    def test_empty_file_skips(self, tmp_path):
        f = tmp_path / "empty.md"
        f.write_text("   \n  ")
        result = compress_file(f, verbose=False)
        assert result is False

    def test_backup_exists_aborts(self, tmp_path):
        f = tmp_path / "CLAUDE.md"
        backup = tmp_path / "CLAUDE.original.md"
        f.write_text("# Project\n\nSome content here.")
        backup.write_text("existing backup")
        result = compress_file(f, verbose=False)
        assert result is False

    def test_successful_compression(self, tmp_path):
        f = tmp_path / "CLAUDE.md"
        f.write_text("# Project\n\nYou should always make sure to run tests before pushing.")
        compressed_output = "# Project\n\nRun tests before push."

        with patch("ctx.caveman.compress._call_claude", return_value=compressed_output):
            result = compress_file(f, verbose=False)

        assert result is True
        assert f.read_text() == compressed_output
        backup = tmp_path / "CLAUDE.original.md"
        assert backup.exists()

    def test_identical_output_aborts(self, tmp_path):
        original = "# Project\n\nSome content."
        f = tmp_path / "CLAUDE.md"
        f.write_text(original)

        with patch("ctx.caveman.compress._call_claude", return_value=original):
            result = compress_file(f, verbose=False)

        assert result is False
        assert not (tmp_path / "CLAUDE.original.md").exists()

    def test_validation_failure_restores_original(self, tmp_path):
        original = "# Heading\n\nSome text.\n\nhttps://example.com\n"
        f = tmp_path / "CLAUDE.md"
        f.write_text(original)
        # Compressed output drops the URL — validation will fail
        bad_compressed = "# Heading\n\nSome text.\n"

        with patch("ctx.caveman.compress._call_claude", return_value=bad_compressed):
            result = compress_file(f, verbose=False)

        assert result is False
        # Original should be restored
        assert f.read_text() == original
        assert not (tmp_path / "CLAUDE.original.md").exists()
