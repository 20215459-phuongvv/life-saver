"""
Validation for caveman-compressed files — port of caveman-compress/scripts/validate.py.

Checks that headings, code blocks, URLs, paths, bullets, and inline code
are preserved after compression.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

_URL_RE      = re.compile(r"https?://[^\s)]+")
_FENCE_RE    = re.compile(r"^(\s{0,3})(`{3,}|~{3,})(.*)$")
_HEADING_RE  = re.compile(r"^(#{1,6})\s+(.*)", re.MULTILINE)
_BULLET_RE   = re.compile(r"^\s*[-*+]\s+", re.MULTILINE)
_PATH_RE     = re.compile(
    r"(?:\./|\.\./|/|[A-Za-z]:\\)[\w\-/\\\.]+|[\w\-\.]+[/\\][\w\-/\\\.]+")


class ValidationResult:
    def __init__(self) -> None:
        self.is_valid = True
        self.errors:   list[str] = []
        self.warnings: list[str] = []

    def add_error(self, msg: str) -> None:
        self.is_valid = False
        self.errors.append(msg)

    def add_warning(self, msg: str) -> None:
        self.warnings.append(msg)


# ── Extractors ────────────────────────────────────────────────────────────

def _extract_headings(text: str) -> list[tuple[str, str]]:
    return [(level, title.strip()) for level, title in _HEADING_RE.findall(text)]


def _extract_code_blocks(text: str) -> list[str]:
    """Line-based fenced code block extractor (handles ``` and ~~~)."""
    blocks: list[str] = []
    lines = text.split("\n")
    i, n = 0, len(lines)
    while i < n:
        m = _FENCE_RE.match(lines[i])
        if not m:
            i += 1
            continue
        fence_char = m.group(2)[0]
        fence_len  = len(m.group(2))
        block_lines = [lines[i]]
        i += 1
        closed = False
        while i < n:
            cm = _FENCE_RE.match(lines[i])
            if (cm and cm.group(2)[0] == fence_char
                    and len(cm.group(2)) >= fence_len
                    and cm.group(3).strip() == ""):
                block_lines.append(lines[i])
                closed = True
                i += 1
                break
            block_lines.append(lines[i])
            i += 1
        if closed:
            blocks.append("\n".join(block_lines))
    return blocks


def _extract_urls(text: str) -> set[str]:
    return set(_URL_RE.findall(text))


def _extract_paths(text: str) -> set[str]:
    return set(_PATH_RE.findall(text))


def _count_bullets(text: str) -> int:
    return len(_BULLET_RE.findall(text))


def _extract_inline_codes(text: str) -> list[str]:
    # Strip fenced blocks first
    t = re.sub(r"^```[\s\S]*?^```", "", text, flags=re.MULTILINE)
    t = re.sub(r"^~~~[\s\S]*?^~~~", "", t, flags=re.MULTILINE)
    return re.findall(r"`([^`]+)`", t)


# ── Validators ────────────────────────────────────────────────────────────

def _check_headings(orig: str, comp: str, result: ValidationResult) -> None:
    h1 = _extract_headings(orig)
    h2 = _extract_headings(comp)
    if len(h1) != len(h2):
        result.add_error(f"Heading count mismatch: {len(h1)} vs {len(h2)}")
    elif h1 != h2:
        result.add_warning("Heading text/order changed")


def _check_code_blocks(orig: str, comp: str, result: ValidationResult) -> None:
    if _extract_code_blocks(orig) != _extract_code_blocks(comp):
        result.add_error("Code blocks not preserved exactly")


def _check_urls(orig: str, comp: str, result: ValidationResult) -> None:
    u1, u2 = _extract_urls(orig), _extract_urls(comp)
    if u1 != u2:
        result.add_error(f"URL mismatch: lost={u1 - u2}, added={u2 - u1}")


def _check_paths(orig: str, comp: str, result: ValidationResult) -> None:
    p1, p2 = _extract_paths(orig), _extract_paths(comp)
    if p1 != p2:
        result.add_warning(f"Path mismatch: lost={p1 - p2}, added={p2 - p1}")


def _check_bullets(orig: str, comp: str, result: ValidationResult) -> None:
    b1, b2 = _count_bullets(orig), _count_bullets(comp)
    if b1 == 0:
        return
    if abs(b1 - b2) / b1 > 0.15:
        result.add_warning(f"Bullet count changed too much: {b1} → {b2}")


def _check_inline_codes(orig: str, comp: str, result: ValidationResult) -> None:
    c1 = Counter(_extract_inline_codes(orig))
    c2 = Counter(_extract_inline_codes(comp))
    if c1 != c2:
        lost  = set(c1) - set(c2)
        added = set(c2) - set(c1)
        for code, count in c1.items():
            if code in c2 and c2[code] < count:
                lost.add(f"{code} (lost {count - c2[code]} of {count})")
        if lost:
            result.add_error(f"Inline code lost: {lost}")
        if added:
            result.add_warning(f"Inline code added: {added}")


# ── Public API ────────────────────────────────────────────────────────────

def validate(original_path: Path, compressed_path: Path) -> ValidationResult:
    """Validate that compressed_path preserves key elements from original_path."""
    result = ValidationResult()
    orig = original_path.read_text(errors="ignore")
    comp = compressed_path.read_text(errors="ignore")
    _check_headings(orig, comp, result)
    _check_code_blocks(orig, comp, result)
    _check_urls(orig, comp, result)
    _check_paths(orig, comp, result)
    _check_bullets(orig, comp, result)
    _check_inline_codes(orig, comp, result)
    return result


def validate_text(original: str, compressed: str) -> ValidationResult:
    """Validate from strings directly (no file I/O)."""
    result = ValidationResult()
    _check_headings(original, compressed, result)
    _check_code_blocks(original, compressed, result)
    _check_urls(original, compressed, result)
    _check_paths(original, compressed, result)
    _check_bullets(original, compressed, result)
    _check_inline_codes(original, compressed, result)
    return result
