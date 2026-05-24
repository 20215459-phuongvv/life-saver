"""
Tests for mcp-compressor port:
  - CompressionEngine (tool listing formatter)
  - CompressedProxy (backend proxy)
  - server.py proxy dispatch
"""
from __future__ import annotations

import json
import threading
import sys
import pytest
from unittest.mock import MagicMock, patch

from ctx.mcp.compression import CompressionEngine, CompressionLevel, Tool
from ctx.mcp.proxy import BackendConfig, CompressedProxy, ProxyMode


# ═══════════════════════════════════════════════════════════════════════════
# CompressionEngine tests (mirrors Rust engine tests)
# ═══════════════════════════════════════════════════════════════════════════

def _fetch_tool() -> Tool:
    return Tool(
        name="fetch",
        description="Fetch a URL. Returns the raw content.",
        input_schema={
            "type": "object",
            "properties": {
                "url":     {"type": "string"},
                "timeout": {"type": "number"},
            },
            "required": ["url"],
        },
    )

def _no_desc_tool() -> Tool:
    return Tool(
        name="ping",
        description=None,
        input_schema={"type": "object", "properties": {"host": {"type": "string"}}},
    )

def _no_args_tool() -> Tool:
    return Tool(
        name="health",
        description="Check server health.",
        input_schema={"type": "object", "properties": {}},
    )

def _multiline_tool() -> Tool:
    return Tool(
        name="multiline",
        description="First line description.\nSecond line continuation.",
        input_schema={"type": "object", "properties": {"x": {"type": "string"}}},
    )


class TestCompressionEngineMax:
    def test_name_only(self):
        e = CompressionEngine(CompressionLevel.Max)
        assert e.format_tool(_fetch_tool()) == "<tool>fetch</tool>"

    def test_no_description(self):
        e = CompressionEngine(CompressionLevel.Max)
        assert e.format_tool(_no_desc_tool()) == "<tool>ping</tool>"

    def test_format_listing_returns_empty(self):
        e = CompressionEngine(CompressionLevel.Max)
        assert e.format_listing([_fetch_tool(), _no_desc_tool()]) == ""

    def test_format_listing_empty_tools(self):
        e = CompressionEngine(CompressionLevel.Max)
        assert e.format_listing([]) == ""


class TestCompressionEngineHigh:
    def test_name_and_args(self):
        e = CompressionEngine(CompressionLevel.High)
        assert e.format_tool(_fetch_tool()) == "<tool>fetch(url, timeout)</tool>"

    def test_no_args(self):
        e = CompressionEngine(CompressionLevel.High)
        assert e.format_tool(_no_args_tool()) == "<tool>health()</tool>"

    def test_listing_multiple_tools(self):
        e = CompressionEngine(CompressionLevel.High)
        listing = e.format_listing([_fetch_tool(), _no_args_tool()])
        lines = listing.splitlines()
        assert len(lines) == 2
        assert lines[0] == "<tool>fetch(url, timeout)</tool>"
        assert lines[1] == "<tool>health()</tool>"

    def test_listing_no_trailing_newline(self):
        e = CompressionEngine(CompressionLevel.High)
        assert not e.format_listing([_fetch_tool()]).endswith("\n")


class TestCompressionEngineMedium:
    def test_first_sentence(self):
        e = CompressionEngine(CompressionLevel.Medium)
        assert e.format_tool(_fetch_tool()) == "<tool>fetch(url, timeout): Fetch a URL</tool>"

    def test_first_line_of_multiline(self):
        e = CompressionEngine(CompressionLevel.Medium)
        out = e.format_tool(_multiline_tool())
        assert out == "<tool>multiline(x): First line description</tool>"

    def test_no_description(self):
        e = CompressionEngine(CompressionLevel.Medium)
        assert e.format_tool(_no_desc_tool()) == "<tool>ping(host)</tool>"

    def test_paragraph_description(self):
        tool = Tool(
            name="search",
            description="\n\nSearch the web.\n\nLonger details only at low verbosity.",
            input_schema={},
        )
        e = CompressionEngine(CompressionLevel.Medium)
        assert e.format_tool(tool) == "<tool>search(): Search the web</tool>"


class TestCompressionEngineLow:
    def test_full_description(self):
        e = CompressionEngine(CompressionLevel.Low)
        assert e.format_tool(_fetch_tool()) == (
            "<tool>fetch(url, timeout): Fetch a URL. Returns the raw content.</tool>"
        )

    def test_multiline_kept(self):
        e = CompressionEngine(CompressionLevel.Low)
        out = e.format_tool(_multiline_tool())
        assert "First line description." in out
        assert "Second line continuation." in out

    def test_no_args(self):
        e = CompressionEngine(CompressionLevel.Low)
        assert e.format_tool(_no_args_tool()) == "<tool>health(): Check server health.</tool>"

    def test_low_and_medium_differ(self):
        tool = Tool(
            name="search",
            description="\n\nSearch the web.\n\nLonger details only at low verbosity.",
            input_schema={},
        )
        low = CompressionEngine(CompressionLevel.Low)
        med = CompressionEngine(CompressionLevel.Medium)
        assert "Longer details" in low.format_tool(tool)
        assert "Longer details" not in med.format_tool(tool)


class TestFormatSchemaResponse:
    def test_contains_low_description(self):
        resp = CompressionEngine.format_schema_response(_fetch_tool())
        assert "<tool>fetch(url, timeout):" in resp
        assert "Fetch a URL. Returns the raw content." in resp

    def test_contains_json_schema(self):
        resp = CompressionEngine.format_schema_response(_fetch_tool())
        assert '"properties"' in resp
        assert '"url"' in resp

    def test_blank_line_separator(self):
        resp = CompressionEngine.format_schema_response(_fetch_tool())
        assert "\n\n" in resp


class TestCompressionLevel:
    def test_from_str_all_levels(self):
        assert CompressionLevel.from_str("low")    == CompressionLevel.Low
        assert CompressionLevel.from_str("medium") == CompressionLevel.Medium
        assert CompressionLevel.from_str("high")   == CompressionLevel.High
        assert CompressionLevel.from_str("max")    == CompressionLevel.Max

    def test_from_str_case_insensitive(self):
        assert CompressionLevel.from_str("LOW")    == CompressionLevel.Low
        assert CompressionLevel.from_str("HIGH")   == CompressionLevel.High
        assert CompressionLevel.from_str("Max")    == CompressionLevel.Max

    def test_from_str_invalid(self):
        with pytest.raises(ValueError):
            CompressionLevel.from_str("invalid")

    def test_str(self):
        assert str(CompressionLevel.Low)    == "low"
        assert str(CompressionLevel.Medium) == "medium"
        assert str(CompressionLevel.High)   == "high"
        assert str(CompressionLevel.Max)    == "max"


class TestToolParamNames:
    def test_ordered_params(self):
        assert _fetch_tool().param_names() == ["url", "timeout"]

    def test_empty_schema(self):
        assert _no_args_tool().param_names() == []


# ═══════════════════════════════════════════════════════════════════════════
# BackendConfig tests
# ═══════════════════════════════════════════════════════════════════════════

class TestBackendConfig:
    def test_from_dict_command(self):
        cfg = BackendConfig.from_dict("alpha", {"command": "python", "args": ["server.py"]})
        assert cfg.name == "alpha"
        assert cfg.command_or_url == "python"
        assert cfg.args == ["server.py"]
        assert not cfg.is_http

    def test_from_dict_url(self):
        cfg = BackendConfig.from_dict("remote", {"url": "https://mcp.example.com/v1"})
        assert cfg.command_or_url == "https://mcp.example.com/v1"
        assert cfg.is_http

    def test_from_dict_missing_command_and_url(self):
        with pytest.raises(ValueError):
            BackendConfig.from_dict("bad", {"name": "bad"})

    def test_is_http_false_for_command(self):
        cfg = BackendConfig.from_dict("local", {"command": "python"})
        assert not cfg.is_http

    def test_is_http_true_for_https(self):
        cfg = BackendConfig.from_dict("remote", {"url": "https://example.com"})
        assert cfg.is_http

    def test_is_http_true_for_http(self):
        cfg = BackendConfig.from_dict("remote", {"url": "http://localhost:8080"})
        assert cfg.is_http


# ═══════════════════════════════════════════════════════════════════════════
# CompressedProxy with mock backend
# ═══════════════════════════════════════════════════════════════════════════

def _make_mock_backend(name: str, tools: list[Tool]) -> MagicMock:
    """Create a mock ConnectedBackend."""
    from ctx.mcp.proxy import ConnectedBackend
    backend = MagicMock(spec=ConnectedBackend)
    backend.public_name = name
    backend.tools = tools
    return backend


class TestCompressedProxyFrontendTools:
    def test_compressed_mode_exposes_wrapper_tools(self):
        backend = _make_mock_backend("alpha", [_fetch_tool()])
        proxy = CompressedProxy([backend], level=CompressionLevel.Max)
        tools = proxy.list_frontend_tools()
        names = {t["name"] for t in tools}
        assert "alpha_get_tool_schema" in names
        assert "alpha_invoke_tool" in names
        assert "alpha_list_tools" in names  # Max level adds list_tools

    def test_compressed_mode_no_list_tools_below_max(self):
        backend = _make_mock_backend("alpha", [_fetch_tool()])
        proxy = CompressedProxy([backend], level=CompressionLevel.High)
        tools = proxy.list_frontend_tools()
        names = {t["name"] for t in tools}
        assert "alpha_get_tool_schema" in names
        assert "alpha_invoke_tool" in names
        assert "alpha_list_tools" not in names

    def test_cli_mode_exposes_help_tool(self):
        backend = _make_mock_backend("alpha", [_fetch_tool()])
        proxy = CompressedProxy([backend], mode=ProxyMode.Cli)
        tools = proxy.list_frontend_tools()
        names = {t["name"] for t in tools}
        assert "alpha_help" in names
        assert "alpha_invoke_tool" not in names

    def test_just_bash_mode_exposes_bash_tool_and_help(self):
        backend = _make_mock_backend("alpha", [_fetch_tool()])
        proxy = CompressedProxy([backend], mode=ProxyMode.JustBash)
        tools = proxy.list_frontend_tools()
        names = {t["name"] for t in tools}
        assert "bash_tool" in names
        assert "alpha_help" in names

    def test_multi_backend_prefixes(self):
        alpha = _make_mock_backend("alpha", [_fetch_tool()])
        beta  = _make_mock_backend("beta",  [_no_args_tool()])
        proxy = CompressedProxy([alpha, beta], level=CompressionLevel.Max)
        tools = proxy.list_frontend_tools()
        names = {t["name"] for t in tools}
        assert "alpha_invoke_tool" in names
        assert "beta_invoke_tool" in names


class TestCompressedProxyDispatch:
    def test_get_tool_schema(self):
        backend = _make_mock_backend("alpha", [_fetch_tool()])
        proxy = CompressedProxy([backend], level=CompressionLevel.Max)
        result = proxy.dispatch("alpha_get_tool_schema", {"tool_name": "fetch"})
        assert "<tool>fetch" in result
        assert '"properties"' in result

    def test_get_tool_schema_unknown_tool(self):
        backend = _make_mock_backend("alpha", [_fetch_tool()])
        proxy = CompressedProxy([backend], level=CompressionLevel.Max)
        with pytest.raises(ValueError, match="Tool not found"):
            proxy.dispatch("alpha_get_tool_schema", {"tool_name": "nonexistent"})

    def test_list_tools(self):
        backend = _make_mock_backend("alpha", [_fetch_tool(), _no_args_tool()])
        proxy = CompressedProxy([backend], level=CompressionLevel.Max)
        result = proxy.dispatch("alpha_list_tools", {})
        assert "fetch" in result
        assert "health" in result

    def test_invoke_tool(self):
        backend = _make_mock_backend("alpha", [_fetch_tool()])
        backend.call_tool.return_value = "fetched content"
        proxy = CompressedProxy([backend], level=CompressionLevel.Max)
        result = proxy.dispatch("alpha_invoke_tool", {
            "tool_name": "fetch",
            "tool_input": {"url": "https://example.com"},
        })
        assert result == "fetched content"
        backend.call_tool.assert_called_once_with("fetch", {"url": "https://example.com"})

    def test_backend_tools(self):
        alpha = _make_mock_backend("alpha", [_fetch_tool()])
        beta  = _make_mock_backend("beta",  [_no_args_tool()])
        proxy = CompressedProxy([alpha, beta])
        tools = proxy.backend_tools()
        names = {t.name for t in tools}
        assert "fetch" in names
        assert "health" in names

    def test_backend_tools_by_server(self):
        alpha = _make_mock_backend("alpha", [_fetch_tool()])
        beta  = _make_mock_backend("beta",  [_no_args_tool()])
        proxy = CompressedProxy([alpha, beta])
        by_server = proxy.backend_tools_by_server()
        assert ("alpha", _fetch_tool().name) in [(s, t.name) for s, t in by_server]
        assert ("beta", _no_args_tool().name) in [(s, t.name) for s, t in by_server]

    def test_just_bash_provider_specs(self):
        backend = _make_mock_backend("alpha", [_fetch_tool()])
        proxy = CompressedProxy([backend], level=CompressionLevel.Max)
        specs = proxy.just_bash_provider_specs()
        assert len(specs) == 1
        spec = specs[0]
        assert spec.provider_name == "alpha"
        assert spec.help_tool_name == "alpha_help"
        assert any(c.backend_tool_name == "fetch" for c in spec.tools)
        assert any(c.command_name == "fetch" for c in spec.tools)  # no underscores to convert

    def test_default_server_name_single_backend(self):
        backend = _make_mock_backend("alpha", [])
        proxy = CompressedProxy([backend])
        assert proxy.default_server_name() == "alpha"

    def test_default_server_name_multi_backend(self):
        alpha = _make_mock_backend("alpha", [])
        beta  = _make_mock_backend("beta",  [])
        proxy = CompressedProxy([alpha, beta])
        assert proxy.default_server_name() is None


# ═══════════════════════════════════════════════════════════════════════════
# MCP server proxy integration
# ═══════════════════════════════════════════════════════════════════════════

class TestMcpServerProxyIntegration:
    """Test that server.py correctly routes proxy tool calls."""

    def test_tools_list_includes_proxy_tools(self, tmp_path):
        from ctx.engine import CtxEngine
        import ctx.mcp.server as srv

        backend = _make_mock_backend("alpha", [_fetch_tool()])
        proxy = CompressedProxy([backend], level=CompressionLevel.Max)

        orig_proxy = srv._PROXY
        orig_engine = srv._ENGINE
        try:
            srv._PROXY = proxy
            srv._ENGINE = CtxEngine(db_path=tmp_path / "test.db")
            result = srv._handle_tools_list({})
            names = {t["name"] for t in result["tools"]}
            # Standalone tools still present
            assert "ctx_read_file" in names
            assert "ctx_compress" in names
            # Proxy tools added
            assert "alpha_invoke_tool" in names
            assert "alpha_get_tool_schema" in names
        finally:
            srv._PROXY = orig_proxy
            srv._ENGINE = orig_engine

    def test_proxy_tool_call_dispatched(self, tmp_path):
        from ctx.engine import CtxEngine
        import ctx.mcp.server as srv

        backend = _make_mock_backend("alpha", [_fetch_tool()])
        backend.call_tool.return_value = "result from alpha"
        proxy = CompressedProxy([backend], level=CompressionLevel.Max)

        orig_proxy = srv._PROXY
        orig_engine = srv._ENGINE
        try:
            srv._PROXY = proxy
            srv._ENGINE = CtxEngine(db_path=tmp_path / "test.db")
            result = srv._handle_tool_call({
                "name": "alpha_invoke_tool",
                "arguments": {"tool_name": "fetch", "tool_input": {"url": "https://x.com"}},
            })
            assert not result.get("isError"), result
            assert "result from alpha" in result["content"][0]["text"]
        finally:
            srv._PROXY = orig_proxy
            srv._ENGINE = orig_engine

    def test_unknown_tool_without_proxy_returns_error(self, tmp_path):
        from ctx.engine import CtxEngine
        import ctx.mcp.server as srv

        orig_proxy = srv._PROXY
        orig_engine = srv._ENGINE
        try:
            srv._PROXY = None
            srv._ENGINE = CtxEngine(db_path=tmp_path / "test.db")
            result = srv._handle_tool_call({"name": "alpha_invoke_tool", "arguments": {}})
            assert result.get("isError")
        finally:
            srv._PROXY = orig_proxy
            srv._ENGINE = orig_engine
