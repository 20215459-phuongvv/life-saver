"""
ctx — unified context optimizer for AI tools.

Combines:
  - Input compression  (sqz pipeline: 8 stages, content-aware)
  - Response style     (caveman rules: 65-75% output token reduction)
  - MCP server         (intercept file/shell tools at protocol level)
  - Session dedup      (SHA-256 cache, §ref:HASH§ tokens)
  - Zero-effort setup  (ctx init installs everything)
"""

__version__ = "1.0.0"
__all__ = ["CtxEngine"]

from .engine import CtxEngine
