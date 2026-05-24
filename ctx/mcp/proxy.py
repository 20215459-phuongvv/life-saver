"""
CompressedProxy — port of mcp-compressor CompressedServer + ToolProxyServer.

Connects to one or more backend MCP servers and exposes compressed wrapper tools:

  {server}_get_tool_schema  — return full schema for a backend tool
  {server}_invoke_tool      — invoke a backend tool (compressed output)
  {server}_list_tools       — list backend tools (only at Max level)

Also supports:
  - Cli mode:      expose {server}_help tools
  - JustBash mode: expose bash_tool + {server}_help tools

This is a pure Python, synchronous implementation.
No HTTP bridge (the Rust version uses axum for the /exec endpoint).
Tool calls are dispatched directly in-process.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .backend import BackendConfig, ConnectedBackend
from .compression import CompressionEngine, CompressionLevel, Tool


# ── Modes ─────────────────────────────────────────────────────────────────

class ProxyMode:
    CompressedTools = "compressed"
    Cli             = "cli"
    JustBash        = "just_bash"


# ── Specs ─────────────────────────────────────────────────────────────────

@dataclass
class JustBashCommandSpec:
    command_name: str
    backend_tool_name: str
    description: str | None
    input_schema: dict[str, Any]
    invoke_tool_name: str


@dataclass
class JustBashProviderSpec:
    provider_name: str
    help_tool_name: str
    tools: list[JustBashCommandSpec]


# ── CompressedProxy ───────────────────────────────────────────────────────

class CompressedProxy:
    """
    Connected compressor runtime.

    Usage:
        proxy = CompressedProxy.connect(
            backends=[BackendConfig(name="alpha", command_or_url="python alpha.py")],
            level=CompressionLevel.Max,
        )
        result = proxy.invoke_tool("alpha", "my_tool", {"arg": "value"})
        proxy.close()
    """

    def __init__(
        self,
        backends: list[ConnectedBackend],
        level: CompressionLevel = CompressionLevel.Max,
        mode: str = ProxyMode.CompressedTools,
        server_name: str | None = None,
    ) -> None:
        self._backends = backends
        self._level = level
        self._mode = mode
        self._server_name = server_name
        self._engine = CompressionEngine(level)

    @classmethod
    def connect(
        cls,
        backends: list[BackendConfig],
        level: CompressionLevel = CompressionLevel.Max,
        mode: str = ProxyMode.CompressedTools,
        server_name: str | None = None,
        include_tools: list[str] | None = None,
        exclude_tools: list[str] | None = None,
    ) -> "CompressedProxy":
        """Connect to all backends and return a ready proxy."""
        connected: list[ConnectedBackend] = []
        for cfg in backends:
            # Apply global include/exclude on top of per-backend filters
            if include_tools:
                cfg.include_tools = list(set(cfg.include_tools) | set(include_tools)) if cfg.include_tools else include_tools
            if exclude_tools:
                cfg.exclude_tools = list(set(cfg.exclude_tools) | set(exclude_tools)) if cfg.exclude_tools else exclude_tools

            public_name = _public_name(cfg.name, server_name, len(backends))
            backend = ConnectedBackend(public_name, cfg)
            backend.connect()
            connected.append(backend)
        return cls(connected, level=level, mode=mode, server_name=server_name)

    # ── Frontend tool surface ─────────────────────────────────────────────

    def list_frontend_tools(self) -> list[dict]:
        """Return the MCP tool definitions exposed to the AI client."""
        if self._mode == ProxyMode.JustBash:
            return self._just_bash_tools()
        if self._mode == ProxyMode.Cli:
            return self._cli_help_tools()
        # CompressedTools mode
        tools = []
        for backend in self._backends:
            prefix = self._wrapper_prefix(backend)
            tools.append(_wrapper_tool(
                f"{prefix}get_tool_schema",
                self._get_tool_schema_description(backend),
            ))
            tools.append(_wrapper_tool(
                f"{prefix}invoke_tool",
                self._invoke_tool_description(backend),
            ))
            if self._level == CompressionLevel.Max:
                tools.append(_wrapper_tool(
                    f"{prefix}list_tools",
                    "List compressed backend tools.",
                ))
        return tools

    def backend_tools(self) -> list[Tool]:
        """All backend tools across all connected backends."""
        return [t for b in self._backends for t in b.tools]

    def backend_tools_by_server(self) -> list[tuple[str, Tool]]:
        return [(b.public_name, t) for b in self._backends for t in b.tools]

    def just_bash_provider_specs(self) -> list[JustBashProviderSpec]:
        specs = []
        for backend in self._backends:
            invoke_name = f"{self._wrapper_prefix(backend)}invoke_tool"
            specs.append(JustBashProviderSpec(
                provider_name=backend.public_name,
                help_tool_name=f"{backend.public_name}_help",
                tools=[
                    JustBashCommandSpec(
                        command_name=_tool_name_to_subcommand(t.name),
                        backend_tool_name=t.name,
                        description=t.description,
                        input_schema=t.input_schema,
                        invoke_tool_name=invoke_name,
                    )
                    for t in backend.tools
                ],
            ))
        return specs

    def default_server_name(self) -> str | None:
        if self._server_name:
            return self._server_name
        if len(self._backends) == 1:
            return self._backends[0].public_name
        return None

    # ── Tool dispatch ─────────────────────────────────────────────────────

    def dispatch(self, tool_name: str, arguments: dict[str, Any]) -> str:
        """
        Dispatch a frontend tool call.
        Returns the text result (may be compressed).
        """
        # get_tool_schema
        if tool_name.endswith("_get_tool_schema") or tool_name == "get_tool_schema":
            backend = self._backend_for_wrapper(tool_name)
            backend_tool_name = arguments.get("tool_name", "")
            return self._get_tool_schema(backend, backend_tool_name)

        # list_tools
        if tool_name.endswith("_list_tools") or tool_name == "list_tools":
            backend = self._backend_for_wrapper(tool_name)
            return self._list_tools(backend)

        # invoke_tool
        if tool_name.endswith("_invoke_tool") or tool_name == "invoke_tool":
            backend = self._backend_for_wrapper(tool_name)
            backend_tool_name = arguments.get("tool_name", "")
            tool_input = arguments.get("tool_input", {})
            return self._invoke_tool(backend, backend_tool_name, tool_input)

        # Direct backend tool call (just_bash / generated client mode)
        return self._invoke_single_backend_tool(tool_name, arguments)

    def _get_tool_schema(self, backend: ConnectedBackend, tool_name: str) -> str:
        tool = next((t for t in backend.tools if t.name == tool_name), None)
        if tool is None:
            raise ValueError(f"Tool not found: {tool_name!r}")
        return CompressionEngine.format_schema_response(tool)

    def _list_tools(self, backend: ConnectedBackend) -> str:
        engine = CompressionEngine(CompressionLevel.High)
        listing = engine.format_listing(backend.tools)
        return "\n".join(listing.splitlines())

    def _invoke_tool(
        self,
        backend: ConnectedBackend,
        tool_name: str,
        tool_input: dict[str, Any],
    ) -> str:
        raw = backend.call_tool(tool_name, tool_input)
        return raw  # Caller (server.py) applies ctx compression on top

    def _invoke_single_backend_tool(self, tool_name: str, tool_input: dict[str, Any]) -> str:
        """Direct invocation — used by just_bash / generated clients."""
        if len(self._backends) != 1:
            raise ValueError("Direct tool invocation requires exactly one backend")
        return self._backends[0].call_tool(tool_name, tool_input)

    # ── Descriptions ──────────────────────────────────────────────────────

    def _get_tool_schema_description(self, backend: ConnectedBackend) -> str:
        listing = self._engine.format_listing(backend.tools)
        if not listing:
            # Max level — list tool names only
            listing = "\n".join(f"<tool>{t.name}</tool>" for t in backend.tools)
        return (
            f"Get the input schema for a specific tool from the {backend.public_name} toolset.\n\n"
            f"Available tools are:\n{listing}"
        )

    def _invoke_tool_description(self, backend: ConnectedBackend) -> str:
        return (
            f"Invoke a tool from the {backend.public_name} toolset. "
            f"Use get_tool_schema first when you need the full input schema."
        )

    # ── CLI / JustBash tools ──────────────────────────────────────────────

    def _cli_help_tools(self) -> list[dict]:
        return [
            _wrapper_tool(
                f"{b.public_name}_help",
                _format_backend_help(b),
            )
            for b in self._backends
        ]

    def _just_bash_tools(self) -> list[dict]:
        names = ", ".join(b.public_name for b in self._backends)
        tools = [_wrapper_tool(
            "bash_tool",
            (
                f"Register backend MCP tools as custom commands in a language-hosted "
                f"just-bash instance. Providers: {names}. When relevant, prefer TOON "
                f"output for compact representation."
            ),
            extra_schema={
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "Command text interpreted by the host language's just-bash implementation",
                    }
                },
                "required": ["command"],
            },
        )]
        tools.extend(self._cli_help_tools())
        return tools

    # ── Routing helpers ───────────────────────────────────────────────────

    def _wrapper_prefix(self, backend: ConnectedBackend) -> str:
        if not backend.public_name:
            return ""
        return f"{backend.public_name}_"

    def _backend_for_wrapper(self, wrapper_tool_name: str) -> ConnectedBackend:
        if len(self._backends) == 1 and not self._backends[0].public_name:
            return self._backends[0]
        for backend in self._backends:
            prefix = self._wrapper_prefix(backend)
            if wrapper_tool_name.startswith(prefix):
                return backend
        raise ValueError(f"No backend found for wrapper tool: {wrapper_tool_name!r}")

    # ── Lifecycle ─────────────────────────────────────────────────────────

    def close(self) -> None:
        for backend in self._backends:
            backend.close()

    def __enter__(self) -> "CompressedProxy":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


# ── Helpers ───────────────────────────────────────────────────────────────

def _wrapper_tool(name: str, description: str, extra_schema: dict | None = None) -> dict:
    # Determine inputSchema based on tool type
    if name.endswith("_get_tool_schema") or name == "get_tool_schema":
        schema: dict = {
            "type": "object",
            "properties": {
                "tool_name": {
                    "type": "string",
                    "description": "Name of the backend tool to get the schema for",
                },
            },
            "required": ["tool_name"],
        }
    elif name.endswith("_invoke_tool") or name == "invoke_tool":
        schema = {
            "type": "object",
            "properties": {
                "tool_name": {
                    "type": "string",
                    "description": "Name of the backend tool to invoke",
                },
                "tool_input": {
                    "type": "object",
                    "description": "Input arguments for the backend tool (get schema first)",
                    "default": {},
                },
            },
            "required": ["tool_name"],
        }
    else:
        schema = {"type": "object", "properties": {}}

    if extra_schema:
        schema.update(extra_schema)
    return {
        "name": name,
        "description": description,
        "inputSchema": schema,
    }


def _format_backend_help(backend: ConnectedBackend) -> str:
    lines = [
        f"{backend.public_name} - the {backend.public_name} toolset",
        "",
        "When relevant, outputs from this CLI will prefer using the TOON format "
        "for more efficient representation of data.",
        "",
        "SUBCOMMANDS:",
    ]
    for tool in backend.tools:
        subcommand = _tool_name_to_subcommand(tool.name)
        desc = tool.description or ""
        lines.append(f"  {subcommand:<35} {desc}")
    return "\n".join(lines)


def _tool_name_to_subcommand(name: str) -> str:
    """Convert tool_name to kebab-case subcommand (mirrors Rust cli::mapping)."""
    return name.replace("_", "-")


def _public_name(
    backend_name: str,
    suite_prefix: str | None,
    total_backends: int,
) -> str:
    """Compute the public name for a backend (mirrors CompressedServer::connect_multi_stdio)."""
    if suite_prefix:
        return f"{suite_prefix}_{backend_name}"
    return backend_name
