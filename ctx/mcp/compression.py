"""
Tool listing compression engine — port of mcp-compressor Rust core.

Formats MCP tool listings at 4 verbosity levels:

  Level   Output shape
  ------  -------------------------------------------------------
  low     <tool>name(arg1, arg2): Full description</tool>
  medium  <tool>name(arg1, arg2): First sentence of description</tool>
  high    <tool>name(arg1, arg2)</tool>
  max     <tool>name</tool>  (+ a list_tools MCP tool is added)

At 'max', format_listing() returns '' — the frontend server exposes
a dedicated list_tools wrapper tool instead.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class CompressionLevel(Enum):
    Low    = "low"
    Medium = "medium"
    High   = "high"
    Max    = "max"

    @classmethod
    def from_str(cls, s: str) -> "CompressionLevel":
        s = s.strip().lower()
        for member in cls:
            if member.value == s:
                return member
        raise ValueError(f"Unknown compression level: {s!r}. Valid: low, medium, high, max")

    def __str__(self) -> str:
        return self.value


@dataclass
class Tool:
    """Single MCP tool as seen by the compression engine."""
    name: str
    description: str | None
    input_schema: dict[str, Any]

    def param_names(self) -> list[str]:
        """Return ordered parameter names from input_schema.properties."""
        props = self.input_schema.get("properties", {})
        if isinstance(props, dict):
            return list(props.keys())
        return []

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Tool":
        return cls(
            name=str(d.get("name", "")),
            description=d.get("description"),
            input_schema=d.get("inputSchema") or d.get("input_schema") or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


class CompressionEngine:
    """
    Stateless tool listing formatter.

    Mirrors mcp-compressor-core/src/compression/engine.rs.
    """

    def __init__(self, level: CompressionLevel = CompressionLevel.Medium) -> None:
        self.level = level

    # ── Public API ────────────────────────────────────────────────────────

    def format_listing(self, tools: list[Tool]) -> str:
        """
        Format all tools at the configured level.
        Returns '' at Max — caller should expose a list_tools wrapper instead.
        """
        if self.level == CompressionLevel.Max:
            return ""
        return "\n".join(self._format_tool(t) for t in tools)

    def format_tool(self, tool: Tool) -> str:
        return self._format_tool(tool)

    @staticmethod
    def format_schema_response(tool: Tool) -> str:
        """
        Full schema response for get_tool_schema.
        Always uses Low verbosity + pretty-printed JSON schema.
        """
        low_engine = CompressionEngine(CompressionLevel.Low)
        description = low_engine._format_tool(tool)
        schema_json = json.dumps(tool.input_schema, indent=2, ensure_ascii=False)
        return f"{description}\n\n{schema_json}"

    # ── Internal ──────────────────────────────────────────────────────────

    def _format_tool(self, tool: Tool) -> str:
        level = self.level
        if level == CompressionLevel.Max:
            return f"<tool>{tool.name}</tool>"
        if level == CompressionLevel.High:
            return f"<tool>{tool.name}({_format_args(tool)})</tool>"
        if level == CompressionLevel.Medium:
            return _format_with_description(tool, _first_sentence(tool))
        # Low
        return _format_with_description(tool, tool.description)


# ── Helpers ───────────────────────────────────────────────────────────────

def _format_args(tool: Tool) -> str:
    return ", ".join(tool.param_names())


def _format_with_description(tool: Tool, description: str | None) -> str:
    signature = f"{tool.name}({_format_args(tool)})"
    desc = (description or "").strip()
    if desc:
        return f"<tool>{signature}: {desc}</tool>"
    return f"<tool>{signature}</tool>"


def _first_sentence(tool: Tool) -> str | None:
    """Extract first sentence from description (mirrors Rust first_sentence_description)."""
    if not tool.description:
        return None
    text = tool.description.strip()
    # Find first non-empty paragraph
    first_para = next(
        (p.strip() for p in text.split("\n\n") if p.strip()),
        text,
    )
    # Find first non-empty line
    first_line = next(
        (l.strip() for l in first_para.splitlines() if l.strip()),
        first_para,
    )
    # Split on '.' and take first part
    sentence = first_line.split(".")[0].strip()
    return sentence or None
