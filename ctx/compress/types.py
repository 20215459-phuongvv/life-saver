"""Core types for compression."""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class ContentType(Enum):
    PlainText  = "plain"
    Json       = "json"
    Code       = "code"
    Log        = "log"
    Diff       = "diff"
    TestOutput = "test"
    Markdown   = "markdown"


class CompressionMode(Enum):
    Safe       = "safe"       # ANSI strip + condense only
    Default    = "default"    # content-aware pipeline
    Aggressive = "aggressive" # all stages + comment strip


@dataclass
class CompressedContent:
    data: str
    tokens_original: int
    tokens_compressed: int
    stages_applied: list[str]
    compression_ratio: float
    content_type: ContentType = ContentType.PlainText

    @property
    def tokens_saved(self) -> int:
        return max(0, self.tokens_original - self.tokens_compressed)

    @property
    def reduction_pct(self) -> float:
        if self.tokens_original == 0:
            return 0.0
        return (1.0 - self.compression_ratio) * 100.0
