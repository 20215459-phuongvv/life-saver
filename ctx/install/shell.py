"""
Shell hook installation.
Supports: Bash, Zsh, Fish, Nushell, PowerShell, CMD.

CMD strategy:
  CMD has no RC file or function mechanism. Instead we:
  1. Create .bat wrapper scripts in ~/.ctx/bin/
       ctx_run.bat  — run any command and pipe output through ctx compress
       ctx_sudo.bat — alias for ctx_run (no sudo on Windows)
  2. Add ~/.ctx/bin to the user PATH via registry (HKCU) so the scripts
     are available in every new CMD session without requiring admin rights.
  is_installed() checks for the bat files + PATH entry.
  uninstall_shell_hook() removes the bat files and the PATH entry.
"""
from __future__ import annotations

import os
import platform
import re
import subprocess
from enum import Enum
from pathlib import Path

_SENTINEL = '# ctx — context optimizer (auto-installed)'

# ── Bat script content ────────────────────────────────────────────────────

# ctx_run.bat: run %* and pipe stdout+stderr through ctx compress
# %* passes all arguments verbatim to the command.
# CTX_CMD is set to the first token (command name) for stats labelling.
_CMD_CTX_RUN_BAT = """\
@echo off
:: ctx — context optimizer (auto-installed)
:: Usage: ctx_run <command> [args...]
:: Runs the command and pipes output through ctx compress.
setlocal
set CTX_CMD=%~1
%* 2>&1 | ctx compress --cmd %CTX_CMD%
endlocal
"""

# ctx_sudo.bat: no sudo on Windows, just delegate to ctx_run
_CMD_CTX_SUDO_BAT = """\
@echo off
:: ctx — context optimizer (auto-installed)
:: Usage: ctx_sudo <command> [args...]  (no-op sudo wrapper for Windows)
setlocal
set CTX_CMD=%~1
%* 2>&1 | ctx compress --cmd %CTX_CMD%
endlocal
"""

_HOOKS = {
    'bash': """
# ctx — context optimizer (auto-installed)
ctx_run() { "$@" 2>&1 | CTX_CMD="$*" ctx compress; }
ctx_sudo() { sudo "$@" 2>&1 | CTX_CMD="sudo $*" ctx compress; }
# ctx — end
""",
    'zsh': """
# ctx — context optimizer (auto-installed)
ctx_run() { "$@" 2>&1 | CTX_CMD="$*" ctx compress; }
ctx_sudo() { sudo "$@" 2>&1 | CTX_CMD="sudo $*" ctx compress; }
# ctx — end
""",
    'fish': """
# ctx — context optimizer (auto-installed)
function ctx_run
    set -lx CTX_CMD (string join " " $argv)
    $argv 2>&1 | ctx compress
end
# ctx — end
""",
    'nushell': """
# ctx — context optimizer (auto-installed)
def ctx_run [...args: string] {
    $env.CTX_CMD = ($args | str join " ")
    run-external $args.0 ...$args[1..] | ctx compress
}
# ctx — end
""",
    'powershell': """
# ctx — context optimizer (auto-installed)
function Invoke-CtxRun {
    param([string[]]$Command)
    $env:CTX_CMD = ($Command -join " ")
    & @Command 2>&1 | ctx compress
}
Set-Alias ctx_run Invoke-CtxRun
# ctx — end
""",
}

_END_SENTINEL = '# ctx — end'

# Directory where CMD bat wrappers are installed
def _cmd_bin_dir() -> Path:
    return Path.home() / '.ctx' / 'bin'


class ShellType(Enum):
    Bash       = 'bash'
    Zsh        = 'zsh'
    Fish       = 'fish'
    Nushell    = 'nushell'
    PowerShell = 'powershell'
    Cmd        = 'cmd'
    Unknown    = 'unknown'


def detect_shell() -> ShellType:
    shell_env = os.environ.get('SHELL', '')
    for name, st in [('fish', ShellType.Fish), ('zsh', ShellType.Zsh),
                     ('bash', ShellType.Bash), ('nu', ShellType.Nushell)]:
        if name in shell_env:
            return st

    if platform.system() == 'Windows':
        if os.environ.get('PSModulePath'):
            return ShellType.PowerShell
        return ShellType.Cmd

    # Try parent process
    try:
        ppid = os.getppid()
        r = subprocess.run(['ps', '-p', str(ppid), '-o', 'comm='],
                           capture_output=True, text=True, timeout=2)
        p = r.stdout.strip().lower()
        for name, st in [('fish', ShellType.Fish), ('zsh', ShellType.Zsh),
                         ('bash', ShellType.Bash), ('nu', ShellType.Nushell),
                         ('pwsh', ShellType.PowerShell), ('powershell', ShellType.PowerShell)]:
            if name in p:
                return st
    except Exception:
        pass

    return ShellType.Bash


def rc_path(shell: ShellType) -> Path:
    """
    Return the RC / profile file path for the given shell.
    For CMD, returns the ctx_run.bat path (primary marker file).
    """
    home = Path.home()
    return {
        ShellType.Bash:       home / '.bashrc',
        ShellType.Zsh:        home / '.zshrc',
        ShellType.Fish:       home / '.config' / 'fish' / 'config.fish',
        ShellType.Nushell:    home / '.config' / 'nushell' / 'config.nu',
        ShellType.PowerShell: _ps_profile(),
        ShellType.Cmd:        _cmd_bin_dir() / 'ctx_run.bat',
        ShellType.Unknown:    home / '.bashrc',
    }.get(shell, home / '.bashrc')


def _ps_profile() -> Path:
    p = os.environ.get('PROFILE')
    if p:
        return Path(p)
    return Path.home() / 'Documents' / 'PowerShell' / 'Microsoft.PowerShell_profile.ps1'


def is_installed(shell: ShellType) -> bool:
    if shell == ShellType.Cmd:
        return _cmd_bin_dir().joinpath('ctx_run.bat').exists()
    rc = rc_path(shell)
    if not rc.exists():
        return False
    try:
        return _SENTINEL in rc.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return False


def install_shell_hook(shell: ShellType) -> tuple[bool, str]:
    if shell == ShellType.Cmd:
        return _install_cmd_hook()

    if is_installed(shell):
        return True, f'hook already present in {rc_path(shell)}'
    script = _HOOKS.get(shell.value, _HOOKS['bash'])
    rc = rc_path(shell)
    try:
        rc.parent.mkdir(parents=True, exist_ok=True)
        with rc.open('a', encoding='utf-8') as f:
            f.write('\n' + script + '\n')
        return True, f'hook installed to {rc}'
    except OSError as e:
        return False, f'could not write to {rc}: {e}'


def _install_cmd_hook() -> tuple[bool, str]:
    """
    Install CMD hook:
      1. Write ctx_run.bat and ctx_sudo.bat to ~/.ctx/bin/
      2. Add ~/.ctx/bin to user PATH via registry (HKCU, no admin needed).
    """
    bin_dir = _cmd_bin_dir()
    try:
        bin_dir.mkdir(parents=True, exist_ok=True)
        (bin_dir / 'ctx_run.bat').write_text(_CMD_CTX_RUN_BAT, encoding='utf-8')
        (bin_dir / 'ctx_sudo.bat').write_text(_CMD_CTX_SUDO_BAT, encoding='utf-8')
    except OSError as e:
        return False, f'could not write bat files to {bin_dir}: {e}'

    # Add bin_dir to user PATH in registry
    path_added, path_msg = _add_to_user_path(str(bin_dir))
    if path_added:
        return True, (
            f'CMD hook installed: {bin_dir}\\ctx_run.bat\n'
            f'         {path_msg}\n'
            f'         Open a new CMD window to use ctx_run.'
        )
    else:
        return True, (
            f'CMD hook installed: {bin_dir}\\ctx_run.bat\n'
            f'         PATH update skipped ({path_msg})\n'
            f'         Add {bin_dir} to PATH manually, then open a new CMD window.'
        )


def _add_to_user_path(new_dir: str) -> tuple[bool, str]:
    """
    Add new_dir to the user-level PATH in the Windows registry (HKCU).
    No admin rights required. Returns (success, message).
    """
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r'Environment',
            0,
            winreg.KEY_READ | winreg.KEY_WRITE,
        )
        try:
            current, _ = winreg.QueryValueEx(key, 'PATH')
        except FileNotFoundError:
            current = ''

        parts = [p for p in current.split(';') if p.strip()]
        if new_dir in parts:
            winreg.CloseKey(key)
            return False, f'{new_dir} already in user PATH'

        parts.append(new_dir)
        new_path = ';'.join(parts)
        winreg.SetValueEx(key, 'PATH', 0, winreg.REG_EXPAND_SZ, new_path)
        winreg.CloseKey(key)

        # Broadcast WM_SETTINGCHANGE so Explorer/new CMD sessions pick up the change
        try:
            import ctypes
            HWND_BROADCAST = 0xFFFF
            WM_SETTINGCHANGE = 0x001A
            ctypes.windll.user32.SendMessageTimeoutW(
                HWND_BROADCAST, WM_SETTINGCHANGE, 0, 'Environment', 2, 5000, None
            )
        except Exception:
            pass  # Non-fatal — new CMD windows will still pick it up on next login

        return True, f'added {new_dir} to user PATH (registry HKCU\\Environment)'
    except ImportError:
        return False, 'winreg not available (not Windows?)'
    except OSError as e:
        return False, str(e)


def uninstall_shell_hook(shell: ShellType) -> tuple[bool, str]:
    if shell == ShellType.Cmd:
        return _uninstall_cmd_hook()

    rc = rc_path(shell)
    if not rc.exists():
        return True, 'RC file not found'
    try:
        content = rc.read_text(encoding='utf-8', errors='replace')
    except OSError as e:
        return False, str(e)
    if _SENTINEL not in content:
        return True, 'hook not found in RC file'
    pattern = re.compile(
        r'\n?# ctx — context optimizer \(auto-installed\).*?# ctx — end\n?',
        re.DOTALL,
    )
    new = pattern.sub('', content)
    try:
        rc.write_text(new, encoding='utf-8')
        return True, f'hook removed from {rc}'
    except OSError as e:
        return False, str(e)


def _uninstall_cmd_hook() -> tuple[bool, str]:
    """Remove bat files and strip ~/.ctx/bin from user PATH registry entry."""
    bin_dir = _cmd_bin_dir()
    removed: list[str] = []

    for bat in ('ctx_run.bat', 'ctx_sudo.bat'):
        f = bin_dir / bat
        if f.exists():
            try:
                f.unlink()
                removed.append(bat)
            except OSError as e:
                return False, f'could not remove {f}: {e}'

    # Remove from user PATH registry
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r'Environment',
            0,
            winreg.KEY_READ | winreg.KEY_WRITE,
        )
        try:
            current, _ = winreg.QueryValueEx(key, 'PATH')
        except FileNotFoundError:
            current = ''
        bin_str = str(bin_dir)
        parts = [p for p in current.split(';') if p.strip() and p != bin_str]
        winreg.SetValueEx(key, 'PATH', 0, winreg.REG_EXPAND_SZ, ';'.join(parts))
        winreg.CloseKey(key)
        removed.append('PATH entry')
    except ImportError:
        pass
    except OSError:
        pass

    if removed:
        return True, f'CMD hook removed: {", ".join(removed)}'
    return True, 'CMD hook not found'
