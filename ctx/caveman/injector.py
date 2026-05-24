"""
Inject / update caveman rules in CLAUDE.md and other memory files.
"""
from __future__ import annotations
import re
from pathlib import Path
from .rules import CavemanRules, CavemanLevel

_BLOCK_RE = re.compile(
    r'<!-- ctx:caveman.*?-->.*?<!-- /ctx:caveman -->',
    re.DOTALL,
)


def inject_rules(
    target: Path,
    rules: CavemanRules,
    create_if_missing: bool = True,
) -> tuple[bool, str]:
    """
    Inject or update caveman rules block in target file.

    Returns (success, message).
    """
    block = rules.claude_md_block()

    if not target.exists():
        if not create_if_missing:
            return False, f"{target} not found"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(block, encoding='utf-8')
            return True, f"created {target} with caveman rules"
        except OSError as e:
            return False, str(e)

    try:
        content = target.read_text(encoding='utf-8', errors='replace')
    except OSError as e:
        return False, str(e)

    if rules.level == CavemanLevel.Off:
        # Remove existing block
        new = _BLOCK_RE.sub('', content).strip()
        target.write_text(new + '\n', encoding='utf-8')
        return True, f"removed caveman rules from {target}"

    if _BLOCK_RE.search(content):
        # Update existing block
        new = _BLOCK_RE.sub(block.strip(), content)
    else:
        # Append block
        new = content.rstrip() + '\n\n' + block

    try:
        target.write_text(new, encoding='utf-8')
        return True, f"updated caveman rules in {target} (level={rules.level.value})"
    except OSError as e:
        return False, str(e)


def remove_rules(target: Path) -> tuple[bool, str]:
    return inject_rules(target, CavemanRules(CavemanLevel.Off), create_if_missing=False)
