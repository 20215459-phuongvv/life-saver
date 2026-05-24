"""Tests for caveman rules and injector."""
import pytest
from pathlib import Path
from ctx.caveman.rules import CavemanRules, CavemanLevel
from ctx.caveman.injector import inject_rules, remove_rules


class TestCavemanRules:
    def test_full_level_has_content(self):
        r = CavemanRules(CavemanLevel.Full)
        block = r.system_block()
        assert 'caveman' in block.lower() or 'fragment' in block.lower()

    def test_off_level_empty(self):
        r = CavemanRules(CavemanLevel.Off)
        assert r.system_block() == ''
        assert r.claude_md_block() == ''

    def test_all_levels_produce_output(self):
        for level in CavemanLevel:
            if level == CavemanLevel.Off:
                continue
            r = CavemanRules(level)
            assert len(r.system_block()) > 10

    def test_from_str_full(self):
        r = CavemanRules.from_str('full')
        assert r.level == CavemanLevel.Full

    def test_from_str_invalid_defaults_full(self):
        r = CavemanRules.from_str('nonexistent')
        assert r.level == CavemanLevel.Full

    def test_claude_md_block_has_markers(self):
        r = CavemanRules(CavemanLevel.Full)
        block = r.claude_md_block()
        assert '<!-- ctx:caveman' in block
        assert '<!-- /ctx:caveman -->' in block

    def test_preserve_block_present(self):
        r = CavemanRules(CavemanLevel.Full)
        block = r.system_block()
        assert 'Code blocks' in block or 'Preserve' in block


class TestInjector:
    def test_creates_file_if_missing(self, tmp_path):
        target = tmp_path / 'CLAUDE.md'
        rules = CavemanRules(CavemanLevel.Full)
        ok, msg = inject_rules(target, rules, create_if_missing=True)
        assert ok
        assert target.exists()
        assert '<!-- ctx:caveman' in target.read_text()

    def test_appends_to_existing(self, tmp_path):
        target = tmp_path / 'CLAUDE.md'
        target.write_text('# My Project\nSome content.\n')
        rules = CavemanRules(CavemanLevel.Full)
        ok, _ = inject_rules(target, rules)
        assert ok
        content = target.read_text()
        assert '# My Project' in content
        assert '<!-- ctx:caveman' in content

    def test_updates_existing_block(self, tmp_path):
        target = tmp_path / 'CLAUDE.md'
        rules_full = CavemanRules(CavemanLevel.Full)
        inject_rules(target, rules_full)
        rules_ultra = CavemanRules(CavemanLevel.Ultra)
        ok, _ = inject_rules(target, rules_ultra)
        assert ok
        content = target.read_text()
        assert 'wenyan-ultra' not in content  # ultra, not wenyan
        assert content.count('<!-- ctx:caveman') == 1  # only one block

    def test_remove_rules(self, tmp_path):
        target = tmp_path / 'CLAUDE.md'
        target.write_text('# Project\n')
        inject_rules(target, CavemanRules(CavemanLevel.Full))
        ok, _ = remove_rules(target)
        assert ok
        assert '<!-- ctx:caveman' not in target.read_text()

    def test_off_level_removes_block(self, tmp_path):
        target = tmp_path / 'CLAUDE.md'
        inject_rules(target, CavemanRules(CavemanLevel.Full))
        inject_rules(target, CavemanRules(CavemanLevel.Off))
        assert '<!-- ctx:caveman' not in target.read_text()

    def test_no_create_if_missing(self, tmp_path):
        target = tmp_path / 'nonexistent.md'
        ok, _ = inject_rules(target, CavemanRules(CavemanLevel.Full), create_if_missing=False)
        assert not ok
        assert not target.exists()
