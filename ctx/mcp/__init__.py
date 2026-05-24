"""MCP server — standalone tools + optional proxy mode (mcp-compressor port)."""
from .server import run_mcp_server
from .compression import CompressionEngine, CompressionLevel, Tool
from .proxy import BackendConfig, CompressedProxy, ProxyMode, JustBashProviderSpec

__all__ = [
    "run_mcp_server",
    "CompressionEngine",
    "CompressionLevel",
    "Tool",
    "BackendConfig",
    "CompressedProxy",
    "ProxyMode",
    "JustBashProviderSpec",
]
