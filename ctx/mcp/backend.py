"""
Backend MCP server connection — pure Python port of mcp-compressor backend layer.

Supports:
  - stdio backends  (spawn subprocess, speak MCP over stdin/stdout)
  - HTTP backends   (streamable HTTP MCP endpoint, with static headers)

No OAuth support (requires browser interaction — out of scope for pure Python).
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib import error as urllib_error, request as urllib_request

from .compression import Tool


# ── Backend config ────────────────────────────────────────────────────────

@dataclass
class BackendConfig:
    """Configuration for one upstream MCP server."""
    name: str
    command_or_url: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    timeout: float = 30.0
    include_tools: list[str] = field(default_factory=list)
    exclude_tools: list[str] = field(default_factory=list)

    @property
    def is_http(self) -> bool:
        return self.command_or_url.startswith(("http://", "https://"))

    @classmethod
    def from_dict(cls, name: str, d: dict[str, Any]) -> "BackendConfig":
        """Parse from SDK-style dict: {command, args, url, headers, env}."""
        if "url" in d:
            headers = {}
            for h in d.get("args", []):
                # parse -H name=value style
                if isinstance(h, str) and "=" in h:
                    k, _, v = h.partition("=")
                    headers[k.strip()] = _interpolate_env(v.strip())
            return cls(
                name=name,
                command_or_url=str(d["url"]),
                headers={**headers, **{k: _interpolate_env(v) for k, v in d.get("headers", {}).items()}},
                timeout=float(d.get("timeout", 30.0)),
            )
        if "command" in d:
            return cls(
                name=name,
                command_or_url=str(d["command"]),
                args=[str(a) for a in d.get("args", [])],
                env={k: _interpolate_env(str(v)) for k, v in d.get("env", {}).items()},
                timeout=float(d.get("timeout", 30.0)),
            )
        raise ValueError(f"Backend {name!r} must define 'command' or 'url'")


# ── Connected backend ─────────────────────────────────────────────────────

class ConnectedBackend:
    """
    Live connection to one upstream MCP server.

    Provides:
      - tools: list[Tool]  — discovered at connect time
      - call_tool(name, input) -> str
    """

    def __init__(self, public_name: str, config: BackendConfig) -> None:
        self.public_name = public_name
        self._config = config
        self.tools: list[Tool] = []
        self._transport: _Transport | None = None

    def connect(self) -> None:
        """Connect to backend and discover tools."""
        if self._config.is_http:
            self._transport = _HttpTransport(self._config)
        else:
            self._transport = _StdioTransport(self._config)
        self._transport.start()

        # Discover tools
        raw_tools = self._transport.list_tools()
        tools = [Tool.from_dict(t) for t in raw_tools]

        # Apply include/exclude filters
        if self._config.include_tools:
            tools = [t for t in tools if t.name in self._config.include_tools]
        if self._config.exclude_tools:
            tools = [t for t in tools if t.name not in self._config.exclude_tools]

        self.tools = tools

    def call_tool(self, tool_name: str, tool_input: dict[str, Any]) -> str:
        """Invoke a backend tool and return the text result."""
        if self._transport is None:
            raise RuntimeError("Backend not connected")
        if not any(t.name == tool_name for t in self.tools):
            raise ValueError(f"Tool not found: {tool_name!r}")
        return self._transport.call_tool(tool_name, tool_input)

    def close(self) -> None:
        if self._transport:
            self._transport.stop()
            self._transport = None


# ── Transport layer ───────────────────────────────────────────────────────

class _Transport:
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def list_tools(self) -> list[dict]: ...
    def call_tool(self, name: str, input: dict) -> str: ...


class _StdioTransport(_Transport):
    """
    Speak JSON-RPC 2.0 MCP over subprocess stdin/stdout.
    One request at a time (synchronous).
    """

    def __init__(self, config: BackendConfig) -> None:
        self._config = config
        self._proc: subprocess.Popen | None = None
        self._req_id = 0
        self._lock = threading.Lock()

    def start(self) -> None:
        env = {**os.environ, **self._config.env}
        cmd = self._config.command_or_url

        # On Windows, .cmd/.bat wrappers (npx, npm, yarn, etc.) must be
        # invoked via cmd.exe /c — subprocess.Popen won't find them otherwise
        # because CreateProcess doesn't resolve PATHEXT extensions.
        if os.name == 'nt' and not cmd.lower().endswith(('.exe', '.com')):
            full_args = ['cmd.exe', '/c', cmd, *self._config.args]
        else:
            full_args = [cmd, *self._config.args]

        self._proc = subprocess.Popen(
            full_args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        # Initialize
        self._send("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "ctx-proxy", "version": "1.0.0"},
        })
        # Send initialized notification
        self._notify("notifications/initialized", {})

    def stop(self) -> None:
        if self._proc:
            try:
                self._proc.stdin.close()  # type: ignore[union-attr]
                self._proc.wait(timeout=3)
            except Exception:
                self._proc.kill()
            self._proc = None

    def list_tools(self) -> list[dict]:
        result = self._send("tools/list", {})
        return result.get("tools", [])

    def call_tool(self, name: str, input: dict) -> str:
        result = self._send("tools/call", {"name": name, "arguments": input})
        return _extract_content(result)

    def _send(self, method: str, params: dict) -> dict:
        with self._lock:
            self._req_id += 1
            req_id = self._req_id
            req = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
            assert self._proc and self._proc.stdin and self._proc.stdout
            self._proc.stdin.write(req + "\n")
            self._proc.stdin.flush()
            # Read response lines until we get one with matching id
            deadline = time.monotonic() + self._config.timeout
            while time.monotonic() < deadline:
                line = self._proc.stdout.readline()
                if not line:
                    raise RuntimeError(f"Backend process closed unexpectedly (method={method})")
                line = line.strip()
                if not line:
                    continue
                try:
                    resp = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if resp.get("id") == req_id:
                    if "error" in resp:
                        raise RuntimeError(f"Backend error: {resp['error']}")
                    return resp.get("result", {})
            raise TimeoutError(f"Backend timed out on {method!r}")

    def _notify(self, method: str, params: dict) -> None:
        """Send a JSON-RPC notification (no id, no response expected)."""
        if self._proc and self._proc.stdin:
            notif = json.dumps({"jsonrpc": "2.0", "method": method, "params": params})
            self._proc.stdin.write(notif + "\n")
            self._proc.stdin.flush()


class _HttpTransport(_Transport):
    """
    Streamable HTTP MCP transport.
    Sends POST requests to the backend URL.
    """

    def __init__(self, config: BackendConfig) -> None:
        self._config = config
        self._req_id = 0
        self._session_id: str | None = None

    def start(self) -> None:
        # Initialize session
        result = self._send("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "ctx-proxy", "version": "1.0.0"},
        })
        # Some servers return a session ID
        self._session_id = result.get("sessionId")

    def stop(self) -> None:
        pass  # HTTP is stateless

    def list_tools(self) -> list[dict]:
        result = self._send("tools/list", {})
        return result.get("tools", [])

    def call_tool(self, name: str, input: dict) -> str:
        result = self._send("tools/call", {"name": name, "arguments": input})
        return _extract_content(result)

    def _send(self, method: str, params: dict) -> dict:
        self._req_id += 1
        body = json.dumps({
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": method,
            "params": params,
        }).encode("utf-8")

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            **self._config.headers,
        }
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id

        req = urllib_request.Request(
            self._config.command_or_url,
            data=body,
            headers=headers,
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=self._config.timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib_error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {e.code} from backend: {detail}") from e

        # Handle SSE (text/event-stream) — extract data: lines
        content_type = ""
        if hasattr(resp, "headers"):
            content_type = resp.headers.get("Content-Type", "")  # type: ignore[union-attr]
        if "text/event-stream" in content_type:
            raw = _parse_sse(raw)

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Invalid JSON from backend: {raw[:200]}") from e

        if "error" in data:
            raise RuntimeError(f"Backend error: {data['error']}")
        return data.get("result", {})


# ── Helpers ───────────────────────────────────────────────────────────────

def _extract_content(result: dict) -> str:
    """Extract text from a tools/call result (mirrors Rust call_tool_result_to_string)."""
    # Structured content takes priority
    if "structuredContent" in result:
        sc = result["structuredContent"]
        if isinstance(sc, str):
            return sc
        if isinstance(sc, dict) and len(sc) == 1 and "result" in sc:
            v = sc["result"]
            return v if isinstance(v, str) else json.dumps(v)
        return json.dumps(sc)

    content = result.get("content", [])
    parts: list[str] = []
    for item in content:
        t = item.get("type", "")
        if t == "text":
            parts.append(item.get("text", ""))
        elif t == "image":
            parts.append(item.get("data", ""))
        elif t == "resource":
            resource = item.get("resource", {})
            parts.append(resource.get("text") or resource.get("blob") or "")
        else:
            parts.append(str(item))
    return "\n".join(parts)


def _parse_sse(raw: str) -> str:
    """Extract the last complete JSON object from an SSE stream."""
    last_data = ""
    for line in raw.splitlines():
        if line.startswith("data:"):
            last_data = line[5:].strip()
    return last_data or raw


def _interpolate_env(value: str) -> str:
    """Expand ${VAR} references in header/env values."""
    import re
    def replace(m: re.Match) -> str:
        return os.environ.get(m.group(1), m.group(0))
    return re.sub(r"\$\{([^}]+)\}", replace, value)
