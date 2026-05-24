"""
ctx CLI — unified context optimizer.

Commands:
  ctx init      — install everything (shell hooks + AI tools + MCP + caveman)
  ctx compress  — compress stdin/text
  ctx hook      — PreToolUse hook processor
  ctx expand    — expand §ref:HASH§ token
  ctx caveman   — manage caveman rules in CLAUDE.md
  ctx stats     — compression statistics
  ctx gain      — token savings over time
  ctx status    — quick summary
  ctx compact   — mark cached refs stale
  ctx mcp       — run MCP server (stdio)
  ctx uninstall — remove all ctx configs
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

_BANNER = r"""
   ██████╗████████╗██╗  ██╗
  ██╔════╝╚══██╔══╝╚██╗██╔╝
  ██║        ██║    ╚███╔╝
  ██║        ██║    ██╔██╗
  ╚██████╗   ██║   ██╔╝ ██╗
   ╚═════╝   ╚═╝   ╚═╝  ╚═╝
  context optimizer — compress · caveman · mcp
"""


# ── Helpers ───────────────────────────────────────────────────────────────

def _engine():
    from .engine import CtxEngine
    try:
        return CtxEngine()
    except Exception as e:
        print(f'[ctx] engine init failed: {e}', file=sys.stderr)
        sys.exit(1)


def _project() -> str | None:
    try:
        return str(Path.cwd())
    except OSError:
        return None


def _ctx_exe() -> str:
    import shutil
    found = shutil.which('ctx')
    return found or f'{sys.executable} -m ctx'


# ── ctx init ──────────────────────────────────────────────────────────────

def cmd_init(args) -> None:
    from .install.shell import detect_shell, install_shell_hook, is_installed, rc_path
    from .install.tools import install_all_tools, ToolFilter
    from .store.db import default_db_path

    print(_BANNER)

    shell      = detect_shell()
    project    = Path.cwd()
    ctx_exe    = _ctx_exe()
    flt        = ToolFilter.from_args(getattr(args, 'only', None), getattr(args, 'skip', None))
    caveman_lv = getattr(args, 'caveman', 'full')
    global_sc  = getattr(args, 'global_scope', False)
    no_mcp     = getattr(args, 'no_mcp', False)

    # ── Build plan ────────────────────────────────────────────────────────
    plan: list[tuple[str, str, bool]] = []

    rc = rc_path(shell)
    if not is_installed(shell):
        plan.append((str(rc),
                     'append shell hook' if rc.exists() else 'create with shell hook',
                     not rc.exists()))

    preset_path = Path.home() / '.ctx' / 'config.toml'
    if not preset_path.exists():
        plan.append((str(preset_path), 'create default config', True))

    # AI tool hooks
    _tool_files = [
        ('kiro',     project / '.kiro' / 'hooks' / 'ctx-compress.json'),
        ('claude',   (Path.home() / '.claude' / 'settings.json') if global_sc
                     else (project / '.claude' / 'settings.local.json')),
        ('gemini',   project / '.gemini' / 'settings.json'),
        ('cursor',   project / '.cursor' / 'rules' / 'ctx.mdc'),
        ('windsurf', project / '.windsurfrules'),
        ('cline',    project / '.clinerules'),
        ('codex',    project / 'AGENTS.md'),
    ]
    for tool_name, tool_path in _tool_files:
        if flt.includes(tool_name) and not tool_path.exists():
            plan.append((str(tool_path), f'{tool_name} hook/rules', True))

    if not no_mcp and flt.includes('mcp'):
        mcp_cfg = (Path.home() / '.kiro' / 'settings' / 'mcp.json') if global_sc \
                  else (project / '.kiro' / 'settings' / 'mcp.json')
        if not mcp_cfg.exists():
            plan.append((str(mcp_cfg), 'MCP server registration', True))

    if caveman_lv != 'off':
        claude_md = project / 'CLAUDE.md'
        action = f'inject caveman rules (level={caveman_lv})'
        plan.append((str(claude_md),
                     action + (' — update' if claude_md.exists() else ' — create'),
                     not claude_md.exists()))

    if not plan:
        print('[ctx] everything already set up. Nothing to do.')
        return

    print(f'[ctx] detected shell: {shell.value}')
    print()
    print('The following files will be modified:')
    print()
    for path, action, is_new in plan:
        tag = 'create' if is_new else 'modify'
        print(f'  [{tag}] {path}')
        print(f'         {action}')
    print()

    # ── Confirm ───────────────────────────────────────────────────────────
    if not getattr(args, 'yes', False):
        try:
            ans = input('Do you want to continue? [Y/n] ').strip().lower()
        except (EOFError, KeyboardInterrupt):
            print('\n[ctx] aborted.')
            return
        if ans and ans not in ('y', 'yes'):
            print('[ctx] aborted.')
            return

    # ── Execute ───────────────────────────────────────────────────────────

    # Shell hook
    if not is_installed(shell):
        ok, msg = install_shell_hook(shell)
        print(f'[ctx] {"✓" if ok else "✗"} {msg}')

    # Default config
    try:
        preset_path.parent.mkdir(parents=True, exist_ok=True)
        if not preset_path.exists():
            preset_path.write_text(_DEFAULT_CONFIG, encoding='utf-8')
            print(f'[ctx] ✓ config written to {preset_path}')
    except OSError as e:
        print(f'[ctx] ✗ config: {e}', file=sys.stderr)

    # AI tools + MCP + caveman
    results = install_all_tools(
        project, ctx_exe=ctx_exe, global_scope=global_sc,
        tool_filter=flt, caveman_level=caveman_lv, mcp=not no_mcp,
    )
    for ok, msg in results:
        print(f'[ctx] {"✓" if ok else "✗"} {msg}')

    print()
    print('[ctx] init complete.')
    print()
    print('  What was installed:')
    print('  • Shell hook  — pipe any command: cmd 2>&1 | ctx compress')
    print('  • AI hooks    — auto-compress tool output in Kiro/Claude/Gemini')
    print('  • MCP server  — ctx_read_file / ctx_run_command tools')
    print(f'  • Caveman     — CLAUDE.md updated (level={caveman_lv})')
    print()
    print('  Restart your shell or run: source ~/.bashrc')
    if not global_sc:
        print()
        print('  Tip: run `ctx init --global` to apply Claude Code hook to all projects.')


# ── ctx compress ──────────────────────────────────────────────────────────

def cmd_compress(args) -> None:
    from .compress.types import CompressionMode
    from .cache.dedup import is_ref

    text = args.text if args.text else sys.stdin.read()
    if not text:
        return

    mode_map = {
        'safe': CompressionMode.Safe,
        'default': CompressionMode.Default,
        'aggressive': CompressionMode.Aggressive,
        'auto': CompressionMode.Default,
    }
    mode = mode_map.get(args.mode, CompressionMode.Default)
    no_cache = args.no_cache or os.environ.get('CTX_NO_DEDUP', '0') not in ('', '0')
    cmd_label = args.cmd or os.environ.get('CTX_CMD') or os.environ.get('SQZ_CMD')

    eng = _engine()
    out, result = eng.compress_with_cache(text, mode=mode, no_cache=no_cache)
    sys.stdout.write(out)

    if result:
        eng.log(result, command=cmd_label, project_dir=_project(), mode=args.mode)
        reduction = result.reduction_pct
        print(
            f'[ctx] {result.tokens_compressed}/{result.tokens_original} tokens '
            f'({reduction:.0f}% reduction) [{result.content_type.value}]',
            file=sys.stderr,
        )
    else:
        print(f'[ctx] dedup hit — §ref§ (13 tokens)', file=sys.stderr)


# ── ctx hook ──────────────────────────────────────────────────────────────

def cmd_hook(args) -> None:
    from .hooks.pretooluse import process_hook, HookPlatform

    platform_map = {
        'kiro':       HookPlatform.Kiro,
        'claude':     HookPlatform.Claude,
        'claude-code':HookPlatform.Claude,
        'gemini':     HookPlatform.Gemini,
        'gemini-cli': HookPlatform.Gemini,
        'cursor':     HookPlatform.Cursor,
    }

    if args.platform == 'precompact':
        _engine().notify_compaction()
        print('[ctx] precompact: cached refs marked stale', file=sys.stderr)
        print('{}')
        return

    platform = platform_map.get(args.platform.lower(), HookPlatform.Kiro)
    try:
        stdin_json = sys.stdin.read()
    except Exception as e:
        print(f'[ctx] hook stdin error: {e}', file=sys.stderr)
        print('{}')
        return

    result = process_hook(stdin_json, platform)
    sys.stdout.write(result)


# ── ctx expand ────────────────────────────────────────────────────────────

def cmd_expand(args) -> None:
    prefix = args.prefix.strip().lstrip('§')
    if prefix.startswith('ref:'):
        prefix = prefix[4:]
    prefix = prefix.rstrip('§').strip()

    eng = _engine()
    try:
        expanded = eng.expand_ref(prefix)
    except ValueError as e:
        print(f'[ctx] expand: {e}', file=sys.stderr)
        sys.exit(2)

    if expanded is None:
        print(f"[ctx] expand: no entry for prefix '{prefix}'", file=sys.stderr)
        sys.exit(1)

    full_hash, content = expanded
    if isinstance(content, bytes):
        sys.stdout.buffer.write(content)
        print(f'[ctx] expanded {prefix!r} → {len(content)} bytes (hash {full_hash})', file=sys.stderr)
    else:
        sys.stdout.write(content)
        print(f'[ctx] expanded {prefix!r} (compressed form, hash {full_hash})', file=sys.stderr)


# ── ctx caveman ───────────────────────────────────────────────────────────

def cmd_caveman(args) -> None:
    from .caveman.rules import CavemanRules, CavemanLevel
    from .caveman.injector import inject_rules
    from .caveman.tracker import write_active_mode, clear_active_mode
    from .caveman.config import write_config

    level = getattr(args, 'level', 'full')
    target_name = getattr(args, 'file', 'CLAUDE.md')
    project = Path.cwd()
    target = project / target_name

    rules = CavemanRules.from_str(level)
    ok, msg = inject_rules(target, rules, create_if_missing=True)
    print(f'[ctx] {"✓" if ok else "✗"} {msg}')

    # Update runtime flag file
    if level == 'off':
        clear_active_mode()
        print('[ctx] caveman deactivated')
    else:
        write_active_mode(level)

    # Persist as default if --set-default
    if getattr(args, 'set_default', False):
        ok2, msg2 = write_config(level)
        print(f'[ctx] {"✓" if ok2 else "✗"} {msg2}')

    if ok and level != 'off':
        print()
        print(f'  Caveman level: {level}')
        print(f'  Expected output token reduction: ', end='')
        reductions = {
            'lite': '~30%', 'full': '~65%', 'ultra': '~75%',
            'wenyan-lite': '~50%', 'wenyan-full': '~80%', 'wenyan-ultra': '~85%',
        }
        print(reductions.get(level, '~65%'))
        print()
        print('  The AI will now respond in compressed style.')
        print('  To revert: ctx caveman off')


# ── ctx caveman-compress ──────────────────────────────────────────────────

def cmd_caveman_compress(args) -> None:
    from .caveman.compress import compress_file
    from .caveman.detect import should_compress, detect_file_type

    filepath = Path(args.filepath).resolve()

    if not filepath.exists():
        print(f'[ctx] ❌ File not found: {filepath}', file=sys.stderr)
        sys.exit(1)

    file_type = detect_file_type(filepath)
    print(f'[ctx] Detected: {file_type}')

    if not should_compress(filepath):
        print('[ctx] Skipping: file is not natural language (code/config)')
        sys.exit(0)

    print('[ctx] Starting caveman compression...\n')
    try:
        success = compress_file(filepath, verbose=True)
        if success:
            backup = filepath.with_name(filepath.stem + '.original.md')
            print(f'\n[ctx] ✓ Compressed: {filepath}')
            print(f'[ctx] ✓ Original:   {backup}')
        else:
            print('\n[ctx] ❌ Compression failed after retries', file=sys.stderr)
            sys.exit(2)
    except (ValueError, FileNotFoundError) as e:
        print(f'[ctx] ❌ {e}', file=sys.stderr)
        sys.exit(1)
    except RuntimeError as e:
        print(f'[ctx] ❌ {e}', file=sys.stderr)
        sys.exit(1)


# ── ctx caveman-stats ─────────────────────────────────────────────────────

def cmd_caveman_stats(args) -> None:
    from .caveman.stats import cmd_stats

    output = cmd_stats(
        project=getattr(args, 'project', None),
        mode=getattr(args, 'mode', None),
        share=getattr(args, 'share', False),
    )
    print(output, end='')


# ── ctx caveman-help ──────────────────────────────────────────────────────

def cmd_caveman_help(_args) -> None:
    from .caveman.rules import CavemanRules
    print(CavemanRules.help_card())


# ── ctx stats ─────────────────────────────────────────────────────────────

def cmd_stats(args) -> None:
    eng = _engine()
    project = getattr(args, 'project', None)
    stats = eng.store.stats(project)

    if getattr(args, 'json_out', False):
        print(json.dumps(stats))
        return

    print()
    print('  📊 ctx compression stats')
    print('  ' + '─' * 50)
    print()
    saved = stats['tokens_saved']
    pct   = stats['avg_reduction_pct']
    color_saved = f'\033[92m{saved}\033[0m' if saved > 0 else str(saved)
    print(f'  {color_saved:>10}  tokens saved')
    print(f'  {pct:>9.1f}%  average reduction')
    print()
    print(f"  {'Compressions':<22} {stats['total']}")
    print(f"  {'Tokens in':<22} {stats['tokens_in']}")
    print(f"  {'Tokens out':<22} {stats['tokens_out']}")
    print(f"  {'Tokens saved':<22} {stats['tokens_saved']}")
    print(f"  {'Avg reduction':<22} {stats['avg_reduction_pct']:.1f}%")

    if getattr(args, 'breakdown', False):
        cmds = eng.store.command_breakdown(15)
        if cmds:
            print()
            print('  🔍 Top Token Consumers')
            print('  ' + '─' * 65)
            print(f"  {'command':<20} {'calls':>6} {'in':>10} {'out':>10} {'saved%':>8}")
            print('  ' + '─' * 65)
            for c in cmds:
                print(f"  {c['command']:<20} {c['calls']:>6} {c['tokens_in']:>10} "
                      f"{c['tokens_out']:>10} {c['pct']:>7.0f}%")
    print()


# ── ctx gain ──────────────────────────────────────────────────────────────

def cmd_gain(args) -> None:
    eng = _engine()
    days    = getattr(args, 'days', 7)
    project = getattr(args, 'project', None)
    gains   = eng.store.daily_gains(days, project)
    stats   = eng.store.stats(project)

    if not gains:
        print('[ctx] No data yet. Run `ctx compress` to start tracking.')
        return

    max_s = max((g['saved'] for g in gains), default=1) or 1
    W = 30
    print()
    print(f'  📈 Token Savings (last {days} days)')
    print('  ' + '─' * 55)
    for g in gains:
        bar_len = int(g['saved'] * W / max_s)
        bar = '█' * bar_len + ' ' * (W - bar_len)
        date = g['date'][5:] if g['date'] else '?'
        print(f"  {date} │{bar}│ {g['saved']:>6} saved")
    print('  ' + '─' * 55)
    print(f"  Total: {stats['total']} compressions, "
          f"{stats['tokens_saved']} tokens saved "
          f"({stats['avg_reduction_pct']:.1f}% avg)")
    print()


# ── ctx status ────────────────────────────────────────────────────────────

def cmd_status(args) -> None:
    eng = _engine()
    s = eng.store.stats()
    if getattr(args, 'json_out', False):
        print(json.dumps(s))
        return
    print(f"compressions:  {s['total']}")
    print(f"tokens in:     {s['tokens_in']}")
    print(f"tokens out:    {s['tokens_out']}")
    print(f"tokens saved:  {s['tokens_saved']}")
    print(f"avg reduction: {s['avg_reduction_pct']:.1f}%")


# ── ctx compact ───────────────────────────────────────────────────────────

def cmd_compact(_args) -> None:
    _engine().notify_compaction()
    print('[ctx] compact: all cached refs marked stale.')


# ── ctx mcp ───────────────────────────────────────────────────────────────

def cmd_mcp(args) -> None:
    from .mcp.server import run_mcp_server
    from .mcp.proxy import ProxyMode

    # ── Parse proxy backends from --backend flags ─────────────────────────
    # Each --backend flag: "name:command [args...]" or "name:https://url"
    # Example: --backend alpha:"python alpha.py" --backend remote:"https://mcp.example.com"
    proxy_backends: list[dict] | None = None
    raw_backends = getattr(args, 'backend', None) or []

    if raw_backends:
        proxy_backends = []
        for spec in raw_backends:
            # Format: "name:command_or_url [args...]"
            if ':' not in spec:
                print(f'[ctx] invalid --backend spec (expected name:command): {spec!r}', file=sys.stderr)
                sys.exit(1)
            name, rest = spec.split(':', 1)
            rest = rest.strip()
            if rest.startswith(('http://', 'https://')):
                proxy_backends.append({'name': name.strip(), 'url': rest})
            else:
                import shlex
                parts = shlex.split(rest)
                proxy_backends.append({
                    'name': name.strip(),
                    'command': parts[0] if parts else rest,
                    'args': parts[1:] if len(parts) > 1 else [],
                })

    # ── Parse --mcp-config (JSON MCP config file) ─────────────────────────
    mcp_config_file = getattr(args, 'mcp_config', None)
    if mcp_config_file and not proxy_backends:
        try:
            cfg = json.loads(Path(mcp_config_file).read_text(encoding='utf-8'))
            servers = cfg.get('mcpServers', cfg)
            proxy_backends = []
            for sname, scfg in servers.items():
                entry = {'name': sname}
                entry.update(scfg)
                proxy_backends.append(entry)
        except Exception as e:
            print(f'[ctx] failed to read --mcp-config {mcp_config_file!r}: {e}', file=sys.stderr)
            sys.exit(1)

    mode_map = {
        'compressed': ProxyMode.CompressedTools,
        'cli':        ProxyMode.Cli,
        'just_bash':  ProxyMode.JustBash,
        'bash':       ProxyMode.JustBash,
    }
    mode = mode_map.get(getattr(args, 'proxy_mode', 'compressed') or 'compressed',
                        ProxyMode.CompressedTools)

    run_mcp_server(
        proxy_backends=proxy_backends,
        compression_level=getattr(args, 'level', 'max') or 'max',
        mode=mode,
        server_name=getattr(args, 'server_name', None),
        include_tools=_split_csv(getattr(args, 'include_tools', None)),
        exclude_tools=_split_csv(getattr(args, 'exclude_tools', None)),
    )


def _split_csv(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [v.strip() for v in value.split(',') if v.strip()]


# ── ctx uninstall ─────────────────────────────────────────────────────────

def cmd_uninstall(args) -> None:
    from .install.shell import detect_shell, uninstall_shell_hook, is_installed
    from .install.tools import uninstall_all_tools

    shell   = detect_shell()
    project = Path.cwd()

    to_remove: list[str] = []
    if is_installed(shell):
        to_remove.append(f'shell hook in RC file')

    tool_files = [
        project / '.kiro' / 'hooks' / 'ctx-compress.json',
        project / '.claude' / 'settings.local.json',
        project / '.gemini' / 'settings.json',
        project / '.cursor' / 'rules' / 'ctx.mdc',
    ]
    for f in tool_files:
        if f.exists():
            to_remove.append(str(f))

    for f in [project / '.windsurfrules', project / '.clinerules',
              project / 'AGENTS.md', project / 'CLAUDE.md']:
        if f.exists():
            to_remove.append(f'{f} (ctx block only)')

    if not to_remove:
        print('[ctx] nothing to uninstall.')
        return

    print('\nThe following will be removed:\n')
    for item in to_remove:
        print(f'  [remove] {item}')
    print()

    if not getattr(args, 'yes', False):
        try:
            ans = input('Continue? [Y/n] ').strip().lower()
        except (EOFError, KeyboardInterrupt):
            print('\n[ctx] aborted.')
            return
        if ans and ans not in ('y', 'yes'):
            print('[ctx] aborted.')
            return

    ok, msg = uninstall_shell_hook(shell)
    print(f'[ctx] {"✓" if ok else "✗"} {msg}')

    for ok, msg in uninstall_all_tools(project):
        print(f'[ctx] {"✓" if ok else "✗"} {msg}')

    print('\n[ctx] uninstall complete.')


# ── Proxy mode (no subcommand — shell hook pipe) ──────────────────────────

def _run_proxy() -> None:
    from .compress.types import CompressionMode
    from .cache.dedup import is_ref

    text = sys.stdin.read()
    if not text:
        return

    cmd_label = (os.environ.get('CTX_CMD')
                 or os.environ.get('SQZ_CMD')
                 or 'stdin')
    no_cache = os.environ.get('CTX_NO_DEDUP', '0') not in ('', '0')

    try:
        eng = _engine()
        out, result = eng.compress_with_cache(
            text, mode=CompressionMode.Default, no_cache=no_cache
        )
        sys.stdout.write(out)
        if result:
            eng.log(result, command=cmd_label, project_dir=_project())
            print(
                f'[ctx] {result.tokens_compressed}/{result.tokens_original} tokens '
                f'({result.reduction_pct:.0f}% reduction)',
                file=sys.stderr,
            )
        else:
            print('[ctx] dedup hit — §ref§ (13 tokens)', file=sys.stderr)
    except Exception as e:
        print(f'[ctx] proxy error: {e}', file=sys.stderr)
        sys.stdout.write(text)


# ── Default config ────────────────────────────────────────────────────────

_DEFAULT_CONFIG = """\
# ctx — context optimizer config
# Location: ~/.ctx/config.toml

[compression]
max_repeated_lines = 3
max_log_repeat     = 2
context_lines      = 2   # git diff context lines
max_str_len        = 0   # 0 = no truncation
compress_markdown  = false

[cache]
ttl_minutes = 30         # dedup ref freshness window

[caveman]
level = "full"           # off | lite | full | ultra | wenyan-lite | wenyan-full | wenyan-ultra
"""


# ── Argument parser ───────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog='ctx',
        description='ctx — unified context optimizer (compress + caveman + mcp)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument('--version', action='version', version='ctx 1.0.0')
    sub = p.add_subparsers(dest='command')

    # init
    pi = sub.add_parser('init', help='Install everything (hooks + MCP + caveman)')
    pi.add_argument('-y', '--yes', action='store_true')
    pi.add_argument('-g', '--global', dest='global_scope', action='store_true',
                    help='Install at user scope')
    pi.add_argument('--only', metavar='TOOLS',
                    help='Comma-separated: kiro,claude,gemini,cursor,windsurf,cline,codex,mcp')
    pi.add_argument('--skip', metavar='TOOLS')
    pi.add_argument('--caveman', default='full', metavar='LEVEL',
                    help='Caveman level: off|lite|full|ultra|wenyan-full (default: full)')
    pi.add_argument('--no-mcp', action='store_true', help='Skip MCP server registration')

    # compress
    pc = sub.add_parser('compress', help='Compress text from stdin or argument')
    pc.add_argument('text', nargs='?')
    pc.add_argument('--mode', default='auto',
                    choices=['safe', 'default', 'aggressive', 'auto'])
    pc.add_argument('--no-cache', action='store_true')
    pc.add_argument('--cmd', metavar='NAME', help='Label for stats')
    pc.add_argument('--verify', action='store_true')

    # hook
    ph = sub.add_parser('hook', help='Process PreToolUse hook from stdin')
    ph.add_argument('platform',
                    help='kiro | claude | gemini | cursor | precompact')

    # expand
    pe = sub.add_parser('expand', help='Expand §ref:PREFIX§ token')
    pe.add_argument('prefix')

    # caveman
    pca = sub.add_parser('caveman', help='Manage caveman rules in CLAUDE.md')
    pca.add_argument('level', nargs='?', default='full',
                     help='off|lite|full|ultra|wenyan-lite|wenyan-full|wenyan-ultra')
    pca.add_argument('--file', default='CLAUDE.md', metavar='FILE')
    pca.add_argument('--set-default', action='store_true',
                     help='Persist level as default in ~/.config/caveman/config.json')

    # caveman-compress
    pcc = sub.add_parser('caveman-compress', help='Compress a memory file (CLAUDE.md, etc.) into caveman format')
    pcc.add_argument('filepath', help='Path to the file to compress')

    # caveman-stats
    pcs = sub.add_parser('caveman-stats', help='Show token savings stats')
    pcs.add_argument('--project', metavar='DIR')
    pcs.add_argument('--mode', metavar='MODE', help='Override active caveman mode for estimate')
    pcs.add_argument('--share', action='store_true', help='One-line tweetable summary')

    # caveman-help
    sub.add_parser('caveman-help', help='Show caveman quick reference card')

    # stats
    ps = sub.add_parser('stats', help='Compression statistics')
    ps.add_argument('--project', metavar='DIR')
    ps.add_argument('--breakdown', action='store_true')
    ps.add_argument('--json', dest='json_out', action='store_true')

    # gain
    pg = sub.add_parser('gain', help='Token savings over time')
    pg.add_argument('--days', type=int, default=7)
    pg.add_argument('--project', metavar='DIR')

    # status
    pst = sub.add_parser('status', help='Quick stats summary')
    pst.add_argument('--json', dest='json_out', action='store_true')

    # compact
    sub.add_parser('compact', help='Mark cached refs stale')

    # mcp
    pm = sub.add_parser('mcp', help='Run MCP server (stdio transport)')
    pm.add_argument(
        '--backend', metavar='NAME:CMD', action='append', dest='backend',
        help='Proxy backend: "name:command [args]" or "name:https://url". Repeatable.',
    )
    pm.add_argument(
        '--mcp-config', metavar='FILE', dest='mcp_config',
        help='JSON MCP config file (mcpServers dict) to load backends from.',
    )
    pm.add_argument(
        '--level', default='max', choices=['low', 'medium', 'high', 'max'],
        help='Tool listing compression level (default: max)',
    )
    pm.add_argument(
        '--mode', default='compressed', dest='proxy_mode',
        choices=['compressed', 'cli', 'just_bash', 'bash'],
        help='Proxy surface mode (default: compressed)',
    )
    pm.add_argument(
        '--server-name', metavar='NAME', dest='server_name',
        help='Prefix for all backend tool names',
    )
    pm.add_argument(
        '--include-tools', metavar='TOOLS', dest='include_tools',
        help='Comma-separated whitelist of backend tool names',
    )
    pm.add_argument(
        '--exclude-tools', metavar='TOOLS', dest='exclude_tools',
        help='Comma-separated blacklist of backend tool names',
    )

    # uninstall
    pu = sub.add_parser('uninstall', help='Remove all ctx configs')
    pu.add_argument('-y', '--yes', action='store_true')

    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    dispatch = {
        'init':             cmd_init,
        'compress':         cmd_compress,
        'hook':             cmd_hook,
        'expand':           cmd_expand,
        'caveman':          cmd_caveman,
        'caveman-compress': cmd_caveman_compress,
        'caveman-stats':    cmd_caveman_stats,
        'caveman-help':     cmd_caveman_help,
        'stats':            cmd_stats,
        'gain':             cmd_gain,
        'status':           cmd_status,
        'compact':          cmd_compact,
        'mcp':              cmd_mcp,
        'uninstall':        cmd_uninstall,
    }

    if args.command is None:
        _run_proxy()
        return

    handler = dispatch.get(args.command)
    if handler:
        handler(args)
    else:
        parser.print_help()
