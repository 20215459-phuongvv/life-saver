"""
Caveman — response-style compression + memory file compression.

Modules:
  rules     — CavemanRules, CavemanLevel, rule text blocks
  injector  — inject/update caveman block in CLAUDE.md
  config    — config file resolution (CAVEMAN_DEFAULT_MODE, ~/.config/caveman/config.json)
  tracker   — mode flag file, per-turn reinforcement, prompt command detection
  stats     — token savings stats (ctx store + caveman output estimate)
  compress  — memory file compression via Claude API (caveman-compress)
  detect    — file type detection for compress
  validate  — validation of compressed output
"""
from .rules    import CavemanRules, CavemanLevel, VALID_MODES
from .injector import inject_rules, remove_rules
from .config   import get_default_mode, write_config
from .tracker  import (
    read_active_mode, write_active_mode, clear_active_mode,
    detect_command, process_prompt, get_session_activation_context,
)
from .stats    import cmd_stats, format_stats, format_share
from .compress import compress_file, is_sensitive_path
from .detect   import should_compress, detect_file_type
from .validate import validate, validate_text

__all__ = [
    "CavemanRules", "CavemanLevel", "VALID_MODES",
    "inject_rules", "remove_rules",
    "get_default_mode", "write_config",
    "read_active_mode", "write_active_mode", "clear_active_mode",
    "detect_command", "process_prompt", "get_session_activation_context",
    "cmd_stats", "format_stats", "format_share",
    "compress_file", "is_sensitive_path",
    "should_compress", "detect_file_type",
    "validate", "validate_text",
]
