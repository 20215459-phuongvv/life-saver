"""Tests for MCP server tool handlers."""
import json
import pytest
from unittest.mock import patch, MagicMock
from ctx.mcp.server import (
    _handle_initialize, _handle_tools_list, _handle_tool_call,
    _STANDALONE_TOOLS as _TOOLS,
)


class TestMcpInitialize:
    def test_returns_protocol_version(self):
        r = _handle_initialize({})
        assert r['protocolVersion'] == '2024-11-05'
        assert r['serverInfo']['name'] == 'ctx'

    def test_has_tools_capability(self):
        r = _handle_initialize({})
        assert 'tools' in r['capabilities']


class TestMcpToolsList:
    def test_returns_all_tools(self):
        r = _handle_tools_list({})
        names = {t['name'] for t in r['tools']}
        assert 'ctx_read_file' in names
        assert 'ctx_run_command' in names
        assert 'ctx_compress' in names
        assert 'ctx_expand_ref' in names
        assert 'ctx_stats' in names

    def test_tools_have_schemas(self):
        r = _handle_tools_list({})
        for tool in r['tools']:
            assert 'inputSchema' in tool
            assert 'description' in tool


class TestMcpToolCall:
    def test_unknown_tool_returns_error(self):
        r = _handle_tool_call({'name': 'nonexistent', 'arguments': {}})
        assert r.get('isError')

    def test_ctx_compress(self, tmp_path):
        from ctx.engine import CtxEngine
        eng = CtxEngine(db_path=tmp_path / 'test.db')
        with patch('ctx.mcp.server._engine', return_value=eng):
            r = _handle_tool_call({
                'name': 'ctx_compress',
                'arguments': {'text': 'hello world', 'mode': 'default'},
            })
        assert not r.get('isError')
        assert r['content'][0]['text'] == 'hello world'

    def test_ctx_read_file(self, tmp_path):
        from ctx.engine import CtxEngine
        eng = CtxEngine(db_path=tmp_path / 'test.db')
        test_file = tmp_path / 'test.txt'
        test_file.write_text('file content here')
        with patch('ctx.mcp.server._engine', return_value=eng):
            r = _handle_tool_call({
                'name': 'ctx_read_file',
                'arguments': {'path': str(test_file)},
            })
        assert not r.get('isError')
        assert 'file content here' in r['content'][0]['text']

    def test_ctx_read_file_missing(self, tmp_path):
        from ctx.engine import CtxEngine
        eng = CtxEngine(db_path=tmp_path / 'test.db')
        with patch('ctx.mcp.server._engine', return_value=eng):
            r = _handle_tool_call({
                'name': 'ctx_read_file',
                'arguments': {'path': '/nonexistent/file.txt'},
            })
        assert r.get('isError')

    def test_ctx_stats(self, tmp_path):
        from ctx.engine import CtxEngine
        eng = CtxEngine(db_path=tmp_path / 'test.db')
        with patch('ctx.mcp.server._engine', return_value=eng):
            r = _handle_tool_call({'name': 'ctx_stats', 'arguments': {}})
        assert not r.get('isError')
        data = json.loads(r['content'][0]['text'])
        assert 'total' in data
