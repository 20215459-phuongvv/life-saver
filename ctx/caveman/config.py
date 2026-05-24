"""
Caveman configuration resolver — port of caveman-config.js.

Resolution order for default mode:
  1. CAVEMAN_DEFAULT_MODE environment variable
  2. Config file defaultMode:
     - $XDG_CONFIG_HOME/caveman/config.json  (any platform, if set)
     - ~/.config/caveman/config.json          (macOS / Linux)
     - %APPDATA%/caveman/config.json          (Windows)
  3. 'full'
"""
from __future__ import annotations

import json
import os
import platform
from pathlib import Path

from .rules import VALID_MODES


def get_config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "caveman"
    if platform.system() == "Windows":
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(appdata) / "caveman"
    return Path.home() / ".config" / "caveman"


def get_config_path() -> Path:
    return get_config_dir() / "config.json"


def get_default_mode() -> str:
    """Return the configured default caveman mode."""
    # 1. Environment variable
    env = os.environ.get("CAVEMAN_DEFAULT_MODE", "").strip().lower()
    if env and env in VALID_MODES:
        return env

    # 2. Config file
    try:
        cfg = json.loads(get_config_path().read_text(encoding="utf-8"))
        mode = str(cfg.get("defaultMode", "")).strip().lower()
        if mode and mode in VALID_MODES:
            return mode
    except (OSError, json.JSONDecodeError, ValueError):
        pass

    # 3. Default
    return "full"


def write_config(mode: str) -> tuple[bool, str]:
    """Persist defaultMode to config file."""
    if mode not in VALID_MODES:
        return False, f"Invalid mode: {mode!r}"
    cfg_path = get_config_path()
    try:
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        existing: dict = {}
        if cfg_path.exists():
            try:
                existing = json.loads(cfg_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        existing["defaultMode"] = mode
        cfg_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
        return True, f"default mode set to {mode!r} in {cfg_path}"
    except OSError as e:
        return False, str(e)
