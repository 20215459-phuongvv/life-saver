# ctx — unified context optimizer

```
   ██████╗████████╗██╗  ██╗
  ██╔════╝╚══██╔══╝╚██╗██╔╝
  ██║        ██║    ╚███╔╝
  ██║        ██║    ██╔██╗
  ╚██████╗   ██║   ██╔╝ ██╗
   ╚═════╝   ╚═╝   ╚═╝  ╚═╝
  context optimizer — compress · caveman · mcp
```

**All-in-one token reducer.** Combines three tools into one zero-dependency Python package:

| Layer | What it does | Token reduction |
|---|---|---|
| **Input compression** (sqz) | Compress tool output before it enters AI context | 40–90% |
| **Response style** (caveman) | Inject rules that make AI respond in compressed style | 65–75% |
| **MCP server** | Intercept file/shell tools at protocol level | 40–90% |

**Combined effect: 70–95% total token reduction** depending on content type.

---

## Install

```bash
pip install ctx-optimizer
# or from source:
pip install -e .
```

**Zero external dependencies** — stdlib only (`sqlite3`, `hashlib`, `json`, `re`, `argparse`).

---

## Quick Start

```bash
# One command installs everything
ctx init

# That's it. Now every AI tool session uses ctx automatically.
```

`ctx init` installs:
- Shell hook (`ctx_run` function in `.bashrc`/`.zshrc`/PowerShell profile)
- Kiro PreToolUse hook (`.kiro/hooks/ctx-compress.json`)
- Claude Code hook (`.claude/settings.local.json`)
- Gemini CLI hook (`.gemini/settings.json`)
- Cursor rules (`.cursor/rules/ctx.mdc`)
- Windsurf/Cline/Codex rules
- MCP server registration (`.kiro/settings/mcp.json`)
- Caveman rules injected into `CLAUDE.md`

---

## How It Works

### Layer 1 — Input Compression

Every shell command output is piped through `ctx compress` before the AI sees it:

```bash
# Shell hook auto-wraps commands:
git status 2>&1 | ctx compress --cmd git
cargo test 2>&1 | ctx compress --cmd cargo
kubectl get pods 2>&1 | ctx compress --cmd kubectl
```

**8 content-aware stages:**

| Stage | Priority | Applies to | What it does |
|---|---|---|---|
| `ansi_strip` | 5 | All | Remove ANSI escape codes |
| `whitespace_compact` | 15 | All | Strip trailing whitespace, collapse blank lines |
| `json_compact` | 20 | JSON | Strip nulls, empty collections, compact output |
| `condense` | 30 | All | Collapse repeated identical lines |
| `log_collapse` | 35 | Logs | Collapse repetitive log lines, keep errors |
| `git_diff_fold` | 40 | Diffs | Fold unchanged context lines |
| `test_filter` | 45 | Test output | Keep only failures + summary |
| `markdown_compress` | 50 | Markdown | Drop articles/filler from prose (opt-in) |

**Content-aware routing** — auto-detects JSON/Diff/Log/Test/Code/Markdown and applies the right stages.

**Session deduplication** — SHA-256 cache at `~/.ctx/ctx.db`. Repeated content returns `§ref:HASH§` (~13 tokens) instead of re-compressing.

### Layer 2 — Response Style (Caveman)

Injects rules into `CLAUDE.md` that make the AI respond in compressed style:

```bash
ctx caveman full    # default: ~65% output token reduction
ctx caveman ultra   # extreme: ~75% reduction
ctx caveman lite    # light: ~30% reduction
ctx caveman off     # disable
```

**Levels:**

| Level | Style | Reduction |
|---|---|---|
| `lite` | Drop filler/hedging, keep full sentences | ~30% |
| `full` | Drop articles, fragments OK, short synonyms | ~65% |
| `ultra` | Bare fragments, abbreviations, arrows for causality | ~75% |
| `wenyan-lite` | Classical Chinese, light compression | ~50% |
| `wenyan-full` | Full 文言文 | ~80% |
| `wenyan-ultra` | Extreme classical compression | ~85% |

Auto-clarity rule: drops to normal prose for security warnings, irreversible actions, and ambiguous multi-step sequences.

### Layer 3 — MCP Server

Registers `ctx` as an MCP server with compressed tool alternatives:

```json
// .kiro/settings/mcp.json (auto-created by ctx init)
{
  "mcpServers": {
    "ctx": {
      "command": "ctx",
      "args": ["mcp"]
    }
  }
}
```

**MCP tools:**

| Tool | Description |
|---|---|
| `ctx_read_file` | Read + compress file. Repeated reads → `§ref§` |
| `ctx_run_command` | Run shell command + compress output |
| `ctx_compress` | Compress arbitrary text |
| `ctx_expand_ref` | Expand `§ref:HASH§` token to original |
| `ctx_stats` | Compression statistics |

---

## Commands

```
ctx init [--yes] [--global] [--only TOOLS] [--skip TOOLS]
         [--caveman LEVEL] [--no-mcp]

    Install everything. --global applies Claude Code hook to all projects.
    --only kiro,claude  install only specific tools
    --caveman ultra     set caveman level (default: full)

ctx compress [TEXT] [--mode safe|default|aggressive] [--no-cache] [--cmd NAME]

    Compress text. Reads stdin if TEXT omitted.
    --mode safe:       ANSI strip + condense only (for stack traces, migrations)
    --mode aggressive: all stages
    --no-cache:        bypass dedup (also: CTX_NO_DEDUP=1)
    --cmd NAME:        label for stats (also: CTX_CMD=NAME)

ctx hook kiro|claude|gemini|cursor|precompact

    Process PreToolUse hook from stdin. Used by AI tool hook configs.
    precompact: mark all cached refs stale.

ctx expand PREFIX

    Expand §ref:PREFIX§ token to original content.

ctx caveman [LEVEL] [--file FILE]

    Inject/update caveman rules in CLAUDE.md (or --file).
    Levels: off|lite|full|ultra|wenyan-lite|wenyan-full|wenyan-ultra

ctx stats [--project DIR] [--breakdown] [--json]
ctx gain  [--days N] [--project DIR]
ctx status [--json]
ctx compact
ctx mcp                  # run MCP server (stdio)
ctx uninstall [--yes]
```

---

## Configuration

`~/.ctx/config.toml` (auto-created by `ctx init`):

```toml
[compression]
max_repeated_lines = 3
max_log_repeat     = 2
context_lines      = 2
max_str_len        = 0
compress_markdown  = false

[cache]
ttl_minutes = 30

[caveman]
level = "full"
```

## Environment Variables

| Variable | Effect |
|---|---|
| `CTX_NO_DEDUP=1` | Bypass dedup cache |
| `CTX_CMD=NAME` | Label for stats |
| `SQZ_CMD=NAME` | Legacy alias for CTX_CMD |

---

## Architecture

```
ctx/
├── engine.py          ← CtxEngine facade
├── compress/
│   ├── pipeline.py    ← Stage orchestration + content routing
│   ├── stages.py      ← 8 compression stages
│   ├── detector.py    ← Content-type detection + high-risk classifier
│   ├── tokens.py      ← Approximate token counter
│   └── types.py       ← CompressedContent, CompressionMode, ContentType
├── cache/
│   └── dedup.py       ← SHA-256 L1+L2 dedup cache
├── store/
│   └── db.py          ← SQLite backend (~/.ctx/ctx.db)
├── caveman/
│   ├── rules.py       ← Caveman instruction blocks per level
│   └── injector.py    ← CLAUDE.md injection/update
├── hooks/
│   └── pretooluse.py  ← PreToolUse hook for Kiro/Claude/Gemini/Cursor
├── mcp/
│   └── server.py      ← MCP server (stdio, JSON-RPC 2.0)
├── install/
│   ├── shell.py       ← Shell hook installation
│   └── tools.py       ← AI tool config installation
└── cli.py             ← All CLI commands
```

## Delivery

For users with minimal setup effort:

```bash
# Option 1: pip (recommended)
pip install ctx-optimizer
ctx init

# Option 2: pipx (isolated, no venv needed)
pipx install ctx-optimizer
ctx init

# Option 3: uvx (no install at all)
uvx ctx-optimizer init

# Option 4: from source
git clone <repo>
pip install -e .
ctx init
```

All options result in the same `ctx` command available globally.
