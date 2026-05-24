"""
Caveman mode tracker — port of caveman-mode-tracker.js + caveman-activate.js.

Manages the active caveman mode flag file:
  ~/.ctx/.caveman-active

Provides:
  - read_active_mode()   → str | None
  - write_active_mode()  → None
  - clear_active_mode()  → None
  - detect_activation()  → str | None   (from user prompt text)
  - detect_deactivation()→ bool          (from user prompt text)
  - per_turn_context()   → str | None   (reminder injected each turn)
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from .rules import CavemanLevel, CavemanRules, VALID_MODES
from .config import get_default_mode

# Modes handled by their own sub-skills — not selectable via /caveman <arg>
_INDEPENDENT_MODES = {"commit", "review", "compress"}

# Max bytes for flag file (longest valid value is "wenyan-ultra" = 12 bytes)
_MAX_FLAG_BYTES = 64


def _flag_path() -> Path:
    """~/.ctx/.caveman-active"""
    return Path.home() / ".ctx" / ".caveman-active"


def read_active_mode() -> str | None:
    """
    Read the active caveman mode from the flag file.
    Returns None if not set, invalid, or file is suspicious.
    """
    fp = _flag_path()
    try:
        if not fp.exists() or fp.is_symlink():
            return None
        if fp.stat().st_size > _MAX_FLAG_BYTES:
            return None
        raw = fp.read_text(encoding="utf-8", errors="replace").strip().lower()
        if raw not in VALID_MODES:
            return None
        return raw
    except OSError:
        return None


def write_active_mode(mode: str) -> None:
    """Write mode to flag file atomically."""
    if mode not in VALID_MODES:
        return
    fp = _flag_path()
    try:
        fp.parent.mkdir(parents=True, exist_ok=True)
        # Atomic write via temp file
        tmp = fp.parent / f".caveman-active.{os.getpid()}.tmp"
        tmp.write_text(mode, encoding="utf-8")
        tmp.replace(fp)
    except OSError:
        pass


def clear_active_mode() -> None:
    """Remove the flag file (deactivate caveman)."""
    try:
        _flag_path().unlink(missing_ok=True)
    except OSError:
        pass


# ── Prompt parsing ────────────────────────────────────────────────────────

_ACTIVATE_RE = re.compile(
    r"(?:\b(?:activate|enable|turn on|start|talk like)\b.*\bcaveman\b"
    r"|\bcaveman\b.*\b(?:mode|activate|enable|turn on|start)\b)",
    re.IGNORECASE,
)
_DEACTIVATE_RE = re.compile(
    r"(?:\b(?:stop|disable|deactivate|turn off)\b.*\bcaveman\b"
    r"|\bcaveman\b.*\b(?:stop|disable|deactivate|turn off)\b"
    r"|\bnormal mode\b)",
    re.IGNORECASE,
)
_SLASH_CAVEMAN_RE = re.compile(
    r"^/caveman(?::caveman)?(?:\s+(\S+))?$", re.IGNORECASE
)
_SLASH_COMMIT_RE  = re.compile(r"^/caveman-commit\b",  re.IGNORECASE)
_SLASH_REVIEW_RE  = re.compile(r"^/caveman-review\b",  re.IGNORECASE)
_SLASH_COMPRESS_RE = re.compile(r"^/caveman-compress\b", re.IGNORECASE)
_SLASH_HELP_RE    = re.compile(r"^/caveman-help\b",    re.IGNORECASE)
_SLASH_STATS_RE   = re.compile(r"^/caveman-stats\b",   re.IGNORECASE)


def detect_command(prompt: str) -> tuple[str | None, str | None]:
    """
    Parse a user prompt for caveman commands.

    Returns (command, arg) where command is one of:
      'activate', 'deactivate', 'commit', 'review', 'compress', 'help', 'stats'
    or (None, None) if no caveman command detected.
    arg is the mode string for 'activate', None otherwise.
    """
    p = prompt.strip()
    pl = p.lower()

    # /caveman-stats
    if _SLASH_STATS_RE.match(p):
        return "stats", None

    # /caveman-help
    if _SLASH_HELP_RE.match(p):
        return "help", None

    # /caveman-commit
    if _SLASH_COMMIT_RE.match(p):
        return "commit", None

    # /caveman-review
    if _SLASH_REVIEW_RE.match(p):
        return "review", None

    # /caveman-compress
    if _SLASH_COMPRESS_RE.match(p):
        return "compress", None

    # /caveman [arg]
    m = _SLASH_CAVEMAN_RE.match(p)
    if m:
        arg = (m.group(1) or "").lower()
        if not arg:
            mode = get_default_mode()
            return "activate", mode
        if arg in ("off", "stop", "disable"):
            return "deactivate", None
        # wenyan-full alias
        if arg == "wenyan":
            return "activate", "wenyan-full"
        if arg in VALID_MODES and arg not in _INDEPENDENT_MODES:
            return "activate", arg
        return None, None

    # Natural language deactivation (check before activation)
    if _DEACTIVATE_RE.search(p):
        return "deactivate", None

    # Natural language activation
    if _ACTIVATE_RE.search(p) and not _DEACTIVATE_RE.search(p):
        mode = get_default_mode()
        if mode != "off":
            return "activate", mode

    return None, None


def process_prompt(prompt: str) -> dict:
    """
    Process a user prompt for caveman commands.
    Returns a dict with keys:
      - 'command': str | None
      - 'mode': str | None
      - 'reminder': str | None  (per-turn context to inject)
    """
    command, mode = detect_command(prompt)

    if command == "activate" and mode:
        write_active_mode(mode)
    elif command == "deactivate":
        clear_active_mode()

    # Per-turn reinforcement
    active = read_active_mode()
    reminder = None
    if active and active not in _INDEPENDENT_MODES:
        rules = CavemanRules.from_str(active)
        reminder = rules.per_turn_reminder()

    return {"command": command, "mode": mode, "reminder": reminder}


def get_session_activation_context(mode: str | None = None) -> str:
    """
    Full ruleset to inject at session start (port of caveman-activate.js).
    If mode is None, reads from config/env.
    """
    active_mode = mode or get_default_mode()
    if active_mode == "off":
        return ""

    if active_mode in _INDEPENDENT_MODES:
        return f"CAVEMAN MODE ACTIVE — level: {active_mode}. Behavior defined by /caveman-{active_mode} skill."

    # Normalize wenyan alias
    if active_mode == "wenyan":
        active_mode = "wenyan-full"

    rules = CavemanRules.from_str(active_mode)
    return f"CAVEMAN MODE ACTIVE — level: {active_mode}\n\n{rules.system_block()}"
