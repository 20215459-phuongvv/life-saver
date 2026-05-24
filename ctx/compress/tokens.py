"""Approximate token counter — no external deps."""
from __future__ import annotations
import re

_CODE_PUNCT = re.compile(r'[{}\[\]();,=<>!&|^~]')


def count(text: str) -> int:
    """~1 token per 3.5 chars for code, 4 chars for prose."""
    if not text:
        return 0
    sample = text[:512]
    code_density = len(_CODE_PUNCT.findall(sample)) / max(len(sample), 1)
    chars_per_tok = 3.5 if code_density > 0.05 else 4.0
    return max(1, int(len(text) / chars_per_tok))
