"""
ctx MCP server — stdio transport, JSON-RPC 2.0.

Exposes two modes:

  STANDALONE MODE (default, no --proxy flag):
    ctx_read_file   — read + compress file content
    ctx_run_command — run shell command + compress output
    ctx_compress    — compress arbitrary text
    ctx_expand_ref  — expand §ref:HASH§ token
    ctx_stats       — compression statistics

  PROXY MODE (--proxy, mirrors mcp-compressor):
    {server}_get_tool_schema  — get full schema for a backend tool
    {server}_invoke_tool      — invoke a backend tool (compressed output)
    {server}_list_tools       — list backend tools (Max level only)
    ctx_read_file / ctx_run_command / ctx_compress / ctx_expand_ref / ctx_stats
      (always available alongside proxy tools)

  CLI MODE (--mode cli):
    {server}_help  — help text for each backend server

  JUST BASH MODE (--mode just_bash):
    bash_tool + {server}_help tools

Protocol: https://spec.modelcontextprotocol.io/
Transport: stdio (stdin/stdout), one JSON object per line.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from ..engine import CtxEngine
from .compression import CompressionLevel
from .proxy import BackendConfig, CompressedProxy, ProxyMode

_ENGINE: CtxEngine | None = None
_PROXY: CompressedProxy | None = None


def _engine() -> CtxEngine:
    global _ENGINE
    if _ENGINE is None:
        # MCP mode: use §ref§ tokens — AI has ctx_expand_ref tool to resolve them
        _ENGINE = CtxEngine(mcp_mode=True)
    return _ENGINE


# ── Standalone tool definitions ───────────────────────────────────────────

_STANDALONE_TOOLS = [
    {
        "name": "ctx_read_file",
        "description": (
            "Read a file and return compressed content. "
            "Repeated reads of the same file return a §ref:HASH§ token (~13 tokens) "
            "instead of the full content."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute or relative file path"},
                "no_cache": {"type": "boolean", "description": "Bypass dedup cache", "default": False},
            },
            "required": ["path"],
        },
    },
    {
        "name": "ctx_run_command",
        "description": (
            "Run a shell command and return compressed output. "
            "Ideal for git, cargo, npm, pytest, docker, kubectl output."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Shell command to run"},
                "cwd": {"type": "string", "description": "Working directory (optional)"},
                "no_cache": {"type": "boolean", "default": False},
            },
            "required": ["command"],
        },
    },
    {
        "name": "ctx_compress",
        "description": "Compress arbitrary text through the ctx pipeline.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "mode": {
                    "type": "string",
                    "enum": ["safe", "default", "aggressive"],
                    "default": "default",
                },
                "no_cache": {"type": "boolean", "default": False},
            },
            "required": ["text"],
        },
    },
    {
        "name": "ctx_expand_ref",
        "description": "Expand a §ref:PREFIX§ dedup token back to original content.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ref": {"type": "string", "description": "Hash prefix or full §ref:…§ token"},
            },
            "required": ["ref"],
        },
    },
    {
        "name": "ctx_stats",
        "description": "Return compression statistics for the current session.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


# ── Request handlers ──────────────────────────────────────────────────────

def _handle_initialize(params: dict) -> dict:
    return {
        "protocolVersion": "2024-11-05",
        "capabilities": {"tools": {}},
        "serverInfo": {"name": "ctx", "version": "1.0.0"},
    }


def _handle_tools_list(_: dict) -> dict:
    tools = list(_STANDALONE_TOOLS)
    if _PROXY is not None:
        proxy_tools = _PROXY.list_frontend_tools()
        # Avoid duplicates if names clash
        existing = {t["name"] for t in tools}
        tools.extend(t for t in proxy_tools if t["name"] not in existing)
    return {"tools": tools}


def _handle_tool_call(params: dict) -> dict:
    name = params.get("name", "")
    args = params.get("arguments", {}) or {}
    eng = _engine()

    try:
        # ── Standalone tools ──────────────────────────────────────────────
        if name == "ctx_read_file":
            return _tool_read_file(eng, args)
        if name == "ctx_run_command":
            return _tool_run_command(eng, args)
        if name == "ctx_compress":
            return _tool_compress(eng, args)
        if name == "ctx_expand_ref":
            return _tool_expand_ref(eng, args)
        if name == "ctx_stats":
            return _tool_stats(eng)

        # ── Proxy tools ───────────────────────────────────────────────────
        if _PROXY is not None:
            return _tool_proxy_dispatch(eng, name, args)

        return _error(f"Unknown tool: {name}")
    except Exception as e:
        return _error(str(e))


# ── Standalone tool implementations ──────────────────────────────────────

def _tool_read_file(eng: CtxEngine, args: dict) -> dict:
    path = Path(args["path"])
    no_cache = args.get("no_cache", False)
    try:
        text = path.read_text(encoding='utf-8', errors='replace')
    except OSError as e:
        return _error(f"Cannot read {path}: {e}")

    out, result = eng.compress_with_cache(text, no_cache=no_cache)
    return _ok(out, _meta(result))


def _tool_run_command(eng: CtxEngine, args: dict) -> dict:
    cmd = args["command"]
    cwd = args.get("cwd")
    no_cache = args.get("no_cache", False)

    try:
        proc = subprocess.run(
            cmd, shell=True, capture_output=True, text=True,
            cwd=cwd, timeout=60,
        )
        raw = proc.stdout + proc.stderr
    except subprocess.TimeoutExpired:
        return _error("Command timed out after 60s")
    except Exception as e:
        return _error(str(e))

    cmd_label = re.split(r'\s+', cmd.strip())[0] if cmd.strip() else 'cmd'
    out, result = eng.compress_with_cache(raw, no_cache=no_cache)
    if result:
        eng.log(result, command=cmd_label)
    meta = _meta(result)
    meta["exit_code"] = proc.returncode
    return _ok(out, meta)


def _tool_compress(eng: CtxEngine, args: dict) -> dict:
    from ..compress.types import CompressionMode
    text = args["text"]
    mode_str = args.get("mode", "default")
    no_cache = args.get("no_cache", False)
    mode = {"safe": CompressionMode.Safe, "aggressive": CompressionMode.Aggressive}.get(
        mode_str, CompressionMode.Default
    )
    out, result = eng.compress_with_cache(text, mode=mode, no_cache=no_cache)
    return _ok(out, _meta(result))


def _tool_expand_ref(eng: CtxEngine, args: dict) -> dict:
    ref = args["ref"].strip().lstrip('§')
    if ref.startswith('ref:'):
        ref = ref[4:]
    ref = ref.rstrip('§').strip()
    try:
        expanded = eng.expand_ref(ref)
    except ValueError as e:
        return _error(str(e))
    if expanded is None:
        return _error(f"No cache entry for prefix '{ref}'")
    full_hash, content = expanded
    text = content.decode('utf-8', errors='replace') if isinstance(content, bytes) else content
    return _ok(text, {"full_hash": full_hash})


def _tool_stats(eng: CtxEngine) -> dict:
    s = eng.store.stats()
    return _ok(json.dumps(s, indent=2), s)


# ── Proxy tool dispatch ───────────────────────────────────────────────────

def _tool_proxy_dispatch(eng: CtxEngine, tool_name: str, args: dict) -> dict:
    """
    Dispatch a proxy tool call through CompressedProxy, then compress the output.
    """
    assert _PROXY is not None
    raw = _PROXY.dispatch(tool_name, args)
    # Compress the backend response through ctx pipeline
    out, result = eng.compress_with_cache(raw)
    if result:
        eng.log(result, command=tool_name)
    return _ok(out, _meta(result))


# ── Response helpers ──────────────────────────────────────────────────────

def _ok(text: str, meta: dict | None = None) -> dict:
    content = [{"type": "text", "text": text}]
    if meta:
        content.append({"type": "text", "text": f"\n[ctx] {json.dumps(meta)}"})
    return {"content": content}


def _error(msg: str) -> dict:
    return {"content": [{"type": "text", "text": f"[ctx error] {msg}"}], "isError": True}


def _meta(result: Any) -> dict:
    if result is None:
        return {"dedup": True, "token_cost": 13}
    return {
        "tokens_in":      result.tokens_original,
        "tokens_out":     result.tokens_compressed,
        "saved":          result.tokens_saved,
        "reduction_pct":  round(result.reduction_pct, 1),
        "stages":         result.stages_applied,
    }


# ── Main loop ─────────────────────────────────────────────────────────────

def run_mcp_server(
    proxy_backends: list[dict] | None = None,
    compression_level: str = "max",
    mode: str = ProxyMode.CompressedTools,
    server_name: str | None = None,
    include_tools: list[str] | None = None,
    exclude_tools: list[str] | None = None,
) -> None:
    """
    Run the MCP server on stdio.

    Args:
        proxy_backends:    List of backend configs [{name, command, args, url, headers, env}].
                           If provided, proxy mode is activated.
        compression_level: Tool listing compression level (low/medium/high/max).
        mode:              ProxyMode.CompressedTools | Cli | JustBash
        server_name:       Optional prefix for all backend tool names.
        include_tools:     Whitelist of backend tool names to expose.
        exclude_tools:     Blacklist of backend tool names to hide.
    """
    global _PROXY

    # ── Start proxy if backends provided ─────────────────────────────────
    if proxy_backends:
        try:
            level = CompressionLevel.from_str(compression_level)
            configs = [
                BackendConfig.from_dict(b["name"], b)
                for b in proxy_backends
            ]

            # Connect backends individually so one failure doesn't kill the rest
            from .backend import ConnectedBackend
            connected = []
            for cfg in configs:
                from .proxy import _public_name
                public_name = _public_name(cfg.name, server_name, len(configs))
                try:
                    backend = ConnectedBackend(public_name, cfg)
                    backend.connect()
                    connected.append(backend)
                    print(f"[ctx] proxy backend '{public_name}' connected ({len(backend.tools)} tools)", file=sys.stderr)
                except Exception as e:
                    print(f"[ctx] proxy backend '{public_name}' failed to connect: {e}", file=sys.stderr)

            if connected:
                _PROXY = CompressedProxy(
                    backends=connected,
                    level=level,
                    mode=mode,
                    server_name=server_name,
                )
                # Apply include/exclude filters at proxy level
                if include_tools or exclude_tools:
                    for b in connected:
                        if include_tools:
                            b.tools = [t for t in b.tools if t.name in include_tools]
                        if exclude_tools:
                            b.tools = [t for t in b.tools if t.name not in exclude_tools]
            else:
                print("[ctx] all proxy backends failed — running in standalone mode", file=sys.stderr)
                _PROXY = None

        except Exception as e:
            print(f"[ctx] proxy init failed: {e}", file=sys.stderr)
            _PROXY = None

    # ── JSON-RPC dispatch table ───────────────────────────────────────────
    _dispatch = {
        "initialize":       _handle_initialize,
        "tools/list":       _handle_tools_list,
        "tools/call":       _handle_tool_call,
        # Aliases used by some clients
        "mcp/listTools":    _handle_tools_list,
        "mcp/callTool":     _handle_tool_call,
    }

    for raw_line in sys.stdin:
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            req = json.loads(raw_line)
        except json.JSONDecodeError as e:
            _write_error(None, -32700, f"Parse error: {e}")
            continue

        req_id = req.get("id")
        method  = req.get("method", "")
        params  = req.get("params") or {}

        # Notifications have no id — acknowledge silently
        if req_id is None and method.startswith("notifications/"):
            continue

        handler = _dispatch.get(method)
        if handler is None:
            _write_error(req_id, -32601, f"Method not found: {method}")
            continue

        try:
            result = handler(params)
            _write_result(req_id, result)
        except Exception as e:
            _write_error(req_id, -32603, str(e))

    # Cleanup
    if _PROXY is not None:
        _PROXY.close()


def _write_result(req_id: Any, result: Any) -> None:
    resp = {"jsonrpc": "2.0", "id": req_id, "result": result}
    sys.stdout.write(json.dumps(resp) + "\n")
    sys.stdout.flush()


def _write_error(req_id: Any, code: int, message: str) -> None:
    resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
    sys.stdout.write(json.dumps(resp) + "\n")
    sys.stdout.flush()
