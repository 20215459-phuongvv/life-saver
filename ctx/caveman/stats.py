"""
Caveman stats — port of caveman-stats.js.

Reads the ctx compression store (SQLite) for token savings data.
Also estimates caveman output-token savings based on benchmark ratios.

Unlike the JS version (which reads Claude Code session JSONL),
ctx tracks compression events in its own SQLite store, so we read from there.
For caveman output savings, we use the same benchmark ratio (65% for 'full').
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .tracker import read_active_mode

# Mean per-task savings from benchmarks (avg 65% for 'full' mode)
COMPRESSION_RATIOS: dict[str, float] = {
    "full":  0.65,
    "ultra": 0.75,   # estimated — no benchmark yet
    "lite":  0.30,   # estimated
}

# Approximate Anthropic output-token pricing, USD per million
MODEL_OUTPUT_PRICE_PER_M: list[tuple[str, float]] = [
    ("claude-opus-4",     75.00),
    ("claude-sonnet-4",   15.00),
    ("claude-haiku-4",     4.00),
    ("claude-3-5-sonnet", 15.00),
    ("claude-3-5-haiku",   4.00),
    ("claude-3-opus",     75.00),
]


def price_for_model(model: str | None) -> float | None:
    if not model:
        return None
    for prefix, price in MODEL_OUTPUT_PRICE_PER_M:
        if model.startswith(prefix):
            return price
    return None


def format_usd(amount: float) -> str:
    if amount >= 1:
        return f"${amount:.2f}"
    if amount >= 0.01:
        return f"${amount:.3f}"
    return f"${amount:.4f}"


def humanize_tokens(n: int) -> str:
    if n <= 0:
        return "0"
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}k"
    return str(n)


def find_compressed_pairs(dirs: list[Path]) -> list[dict]:
    """
    Detect *.original.md / *.md pairs left by caveman-compress.
    Returns list of {name, dir, original_size, compressed_size}.
    """
    pairs = []
    for d in dirs:
        try:
            entries = list(d.iterdir())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_file() or not entry.name.endswith(".original.md"):
                continue
            base = entry.name[: -len(".original.md")]
            compressed_path = d / f"{base}.md"
            try:
                o_size = entry.stat().st_size
                c_size = compressed_path.stat().st_size
            except OSError:
                continue
            if o_size <= c_size:
                continue
            pairs.append({
                "name": base,
                "dir": str(d),
                "original_size": o_size,
                "compressed_size": c_size,
            })
    return pairs


def summarize_compressed(pairs: list[dict]) -> dict | None:
    if not pairs:
        return None
    total_orig = sum(p["original_size"] for p in pairs)
    total_comp = sum(p["compressed_size"] for p in pairs)
    bytes_saved = total_orig - total_comp
    # ~4 chars per token for English prose
    tokens_saved = round(bytes_saved / 4)
    return {"count": len(pairs), "bytes_saved": bytes_saved, "tokens_saved": tokens_saved}


def get_ctx_stats(project: str | None = None) -> dict:
    """Read compression stats from ctx SQLite store."""
    try:
        from ..store.db import Store, default_db_path
        store = Store(default_db_path())
        return store.stats(project)
    except Exception:
        return {"total": 0, "tokens_in": 0, "tokens_out": 0, "tokens_saved": 0, "avg_reduction_pct": 0.0}


def format_stats(
    ctx_stats: dict,
    mode: str | None,
    model: str | None = None,
    compressed_pairs: dict | None = None,
    project: str | None = None,
) -> str:
    """Format the stats output (mirrors caveman-stats.js formatStats)."""
    sep = "──────────────────────────────────"
    ratio = COMPRESSION_RATIOS.get(mode or "", None) if mode else None
    price = price_for_model(model)

    tokens_in  = ctx_stats.get("tokens_in", 0)
    tokens_out = ctx_stats.get("tokens_out", 0)
    saved      = ctx_stats.get("tokens_saved", 0)
    total      = ctx_stats.get("total", 0)
    pct        = ctx_stats.get("avg_reduction_pct", 0.0)

    lines = [
        "",
        "Caveman + ctx Stats",
        sep,
    ]
    if project:
        lines.append(f"Project:  {project}")

    lines += [
        f"Compressions:          {total}",
        sep,
        f"Input tokens:          {tokens_in:,}",
        f"Output tokens:         {tokens_out:,}",
        f"Tokens saved (ctx):    {saved:,} ({pct:.1f}%)",
        sep,
    ]

    # Caveman output savings estimate
    if ratio is not None and tokens_out > 0:
        est_normal = round(tokens_out / (1 - ratio))
        est_saved  = est_normal - tokens_out
        usd_line   = ""
        if price is not None:
            usd = (est_saved / 1_000_000) * price
            usd_line = f"\nEst. saved (USD):      ~{format_usd(usd)}"
        lines.append(
            f"Caveman mode:          {mode}\n"
            f"Est. without caveman:  {est_normal:,}\n"
            f"Est. tokens saved:     {est_saved:,} (~{round(ratio*100)}%)"
            + usd_line
        )
        lines.append(sep)
        lines.append("Savings est. from benchmarks/ (mean per-task). Actual varies by task.")
    elif mode and mode != "off":
        lines.append(f"Caveman mode: {mode} — no benchmark data for this level yet.")
        lines.append(sep)
    else:
        lines.append("Caveman not active.")
        lines.append(sep)

    # Memory compression pairs
    if compressed_pairs and compressed_pairs.get("count", 0) > 0:
        n = compressed_pairs["count"]
        t = compressed_pairs["tokens_saved"]
        lines.append(
            f"\nMemory compressed:     {n} file{'s' if n != 1 else ''}, "
            f"~{t:,} tokens saved per session start (approx)"
        )

    return "\n".join(lines) + "\n"


def format_share(ctx_stats: dict, mode: str | None) -> str:
    """Single-line tweetable summary."""
    total = ctx_stats.get("total", 0)
    saved = ctx_stats.get("tokens_saved", 0)
    if total == 0:
        return "🪨 ctx armed but no compressions yet — ctx compress to start"
    return (
        f"🪨 Saved {saved:,} tokens across {total} compressions "
        f"(mode: {mode or 'none'}) — ctx"
    )


def cmd_stats(
    project: str | None = None,
    mode: str | None = None,
    model: str | None = None,
    share: bool = False,
    scan_dirs: list[Path] | None = None,
) -> str:
    """Main entry point for `ctx caveman-stats`."""
    active_mode = mode or read_active_mode()
    ctx_stats = get_ctx_stats(project)

    if share:
        return format_share(ctx_stats, active_mode)

    dirs = scan_dirs or [Path.home() / ".ctx", Path.cwd()]
    pairs = find_compressed_pairs(dirs)
    compressed = summarize_compressed(pairs)

    return format_stats(ctx_stats, active_mode, model, compressed, project)
