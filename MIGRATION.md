# ctx — Migration Summary

**ctx** là công cụ tích hợp all-in-one, migrate và hợp nhất ba công cụ độc lập:
**sqz-py**, **mcp-compressor**, và **caveman** vào một Python package duy nhất,
zero external dependencies, stdlib only.

---

## 1. sqz-py → `ctx/compress/`

**Nguồn gốc:** [sqz-py](../sqz-py) — Python port của sqz Rust engine.
**Mục đích:** Nén nội dung tool output (JSON, diff, log, test output, code) để giảm token.

### Port đầy đủ

| sqz-py | ctx | Ghi chú |
|--------|-----|---------|
| `sqz/stages.py` | `ctx/compress/stages.py` | Giữ nguyên 8 stages gốc |
| `sqz/pipeline.py` | `ctx/compress/pipeline.py` | Giữ nguyên routing logic |
| `sqz/detector.py` | `ctx/compress/detector.py` | Giữ nguyên patterns |
| `sqz/token_counter.py` | `ctx/compress/tokens.py` | Rename, logic giống |
| `sqz/cache.py` | `ctx/cache/dedup.py` | Refactor thành `DedupCache` |
| `sqz/store.py` | `ctx/store/db.py` | Refactor thành `Store` |
| `sqz/engine.py` | `ctx/engine.py` | Refactor thành `CtxEngine` |
| `sqz/types.py` | `ctx/compress/types.py` | Thêm `Markdown` ContentType |

### Thêm mới so với sqz-py

| Tính năng | Mô tả |
|-----------|-------|
| `TabularCollapse` stage (priority 48) | Nén output dạng bảng (`docker ps`, `kubectl get`) |
| `GitStatusCompact` stage (priority 49) | Loại bỏ verbose hints của `git status` |
| `MarkdownCompress` stage (priority 50) | Nén prose markdown (filler words, articles) |
| `ContentType.Markdown` | Route mới cho markdown content |
| `DedupCache.use_refs` flag | Shell mode trả cached text; MCP mode trả `§ref:HASH§` |
| `CompressedContent.tokens_saved` | Computed property |
| `CompressedContent.reduction_pct` | Computed property |

### Thay đổi hành vi quan trọng

**DedupCache shell mode:** sqz-py luôn trả `§ref:HASH§` khi cache hit. ctx mặc định
trả lại compressed text trực tiếp (shell-friendly). Chỉ trả ref khi `mcp_mode=True`.

**Config key đổi tên:**

| sqz-py | ctx |
|--------|-----|
| `strip_empty_collections` | `strip_empty` |
| `max_string_length` | `max_str_len` |
| `max_repeated_log_lines` | `max_log_repeat` |
| `max_context_lines` | `context_lines` |

---

## 2. mcp-compressor → `ctx/mcp/`

**Nguồn gốc:** [mcp-compressor](../mcp-compressor) — Rust + Python SDK, MCP proxy middleware.
**Mục đích:** Compress tool descriptions và responses từ backend MCP servers.

### Kiến trúc khác biệt

mcp-compressor gốc là **MCP proxy** (Rust-backed, async, HTTP bridge).
ctx/mcp là **MCP server** (pure Python, synchronous, in-process dispatch).

### Port đầy đủ

| mcp-compressor | ctx | Ghi chú |
|----------------|-----|---------|
| `compression/engine.rs` | `ctx/mcp/compression.py` | `CompressionEngine`, `Tool`, `CompressionLevel` |
| `compression/levels.rs` | `ctx/mcp/compression.py` | `CompressionLevel` enum (Low/Medium/High/Max) |
| `server/compressed.rs` | `ctx/mcp/proxy.py` | `CompressedProxy` |
| `server/backend.rs` | `ctx/mcp/backend.py` | `BackendConfig`, transport layer |
| `server/connect.rs` | `ctx/mcp/backend.py` | `ConnectedBackend`, stdio + HTTP transport |
| `sdk.rs` | `ctx/mcp/proxy.py` | `CompressedProxy.connect()` |
| Python `client.py` | `ctx/mcp/proxy.py` | `CompressedProxy` |
| Python `transforms.py` | `ctx/mcp/proxy.py` | `JustBashProviderSpec` |

### Tool surface (proxy mode)

Khi khởi động với `--backend`, ctx MCP server expose:

| Tool | Mô tả |
|------|-------|
| `{server}_get_tool_schema` | Schema đầy đủ cho một backend tool |
| `{server}_invoke_tool` | Invoke backend tool (output được compress qua ctx pipeline) |
| `{server}_list_tools` | List backend tools (chỉ ở Max level) |
| `{server}_help` | Help text (CLI mode) |
| `bash_tool` + `{server}_help` | JustBash mode |

Standalone tools luôn có mặt song song:
`ctx_read_file`, `ctx_run_command`, `ctx_compress`, `ctx_expand_ref`, `ctx_stats`

### CLI proxy mode

```bash
# Single backend
ctx mcp --backend alpha:"python alpha_server.py"

# Multiple backends
ctx mcp --backend alpha:"python alpha.py" --backend remote:"https://mcp.example.com"

# From MCP config file
ctx mcp --mcp-config .kiro/settings/mcp.json --level high --mode cli

# Filter tools
ctx mcp --backend alpha:"python alpha.py" --include-tools tool1,tool2
```

### Không migrate (intentional)

| Tính năng | Lý do |
|-----------|-------|
| HTTP bridge (`/exec` endpoint) | Dispatch xảy ra in-process, không cần axum server |
| OAuth / browser auth | Requires browser interaction, out of scope |
| Async tokio runtime | Python synchronous đủ cho use case |
| Generated Python/TypeScript clients | Không cần khi dispatch in-process |

---

## 3. caveman → `ctx/caveman/`

**Nguồn gốc:** [caveman](../caveman) — JavaScript + Node.js, multi-skill toolkit.
**Mục đích:** Compress AI output tokens ~65-75% bằng cách inject caveman response style rules.

### Port đầy đủ

| caveman gốc | ctx | Ghi chú |
|-------------|-----|---------|
| `skills/caveman/SKILL.md` | `ctx/caveman/rules.py` | `CavemanRules`, tất cả 6 levels |
| `src/hooks/caveman-config.js` | `ctx/caveman/config.py` | Config resolution, 3-tier priority |
| `src/hooks/caveman-activate.js` | `ctx/caveman/tracker.py` | Session activation context |
| `src/hooks/caveman-mode-tracker.js` | `ctx/caveman/tracker.py` + `hooks/pretooluse.py` | Per-turn reinforcement |
| `skills/caveman-compress/scripts/compress.py` | `ctx/caveman/compress.py` | Memory file compression |
| `skills/caveman-compress/scripts/detect.py` | `ctx/caveman/detect.py` | File type detection |
| `skills/caveman-compress/scripts/validate.py` | `ctx/caveman/validate.py` | Compression validation |
| `src/hooks/caveman-stats.js` | `ctx/caveman/stats.py` | Token savings stats |
| `skills/caveman-commit/SKILL.md` | `ctx/caveman/rules.py` | `CavemanRules.commit_rules()` |
| `skills/caveman-review/SKILL.md` | `ctx/caveman/rules.py` | `CavemanRules.review_rules()` |
| `skills/caveman-help/SKILL.md` | `ctx/caveman/rules.py` | `CavemanRules.help_card()` |

### Modules mới

| Module | Mô tả |
|--------|-------|
| `ctx/caveman/config.py` | Config resolution: `CAVEMAN_DEFAULT_MODE` env → config file → `full` |
| `ctx/caveman/tracker.py` | Flag file `~/.ctx/.caveman-active`, prompt command detection, per-turn reminder |
| `ctx/caveman/stats.py` | Token savings từ ctx store + caveman output estimate |
| `ctx/caveman/compress.py` | Memory file compression via Claude API / claude CLI |
| `ctx/caveman/detect.py` | File type detection (natural_language / code / config) |
| `ctx/caveman/validate.py` | Validate compressed output (headings, code blocks, URLs, paths) |

### CLI commands mới

| Command | Mô tả |
|---------|-------|
| `ctx caveman [level]` | Inject rules vào CLAUDE.md + set flag file |
| `ctx caveman --set-default` | Persist level vào `~/.config/caveman/config.json` |
| `ctx caveman-compress <file>` | Compress memory file via Claude API |
| `ctx caveman-stats` | Token savings stats |
| `ctx caveman-stats --share` | One-line tweetable summary |
| `ctx caveman-help` | Quick reference card |

### Per-turn reinforcement (tích hợp vào hook)

`ctx/hooks/pretooluse.py` giờ inject caveman reminder mỗi turn khi mode active:

```
CAVEMAN MODE ACTIVE (full). Drop articles/filler/pleasantries/hedging. Fragments OK.
Code/commits/security: write normal.
```

Ngăn model drift về verbose sau nhiều turns (port của caveman-mode-tracker.js).

### Levels

| Level | Token reduction | Mô tả |
|-------|----------------|-------|
| `lite` | ~30% | Drop filler, keep articles + full sentences |
| `full` | ~65% | Drop articles, fragments OK, short synonyms (default) |
| `ultra` | ~75% | Extreme compression, abbreviations, arrows |
| `wenyan-lite` | ~50% | Semi-classical Chinese |
| `wenyan-full` | ~80% | Full 文言文, maximum classical terseness |
| `wenyan-ultra` | ~85% | Extreme 文言文 |

### Không migrate (intentional)

| Tính năng | Lý do |
|-----------|-------|
| `caveman-stats` session JSONL parsing | ctx dùng SQLite store riêng, không đọc Claude Code session log |
| Statusline badge (`⛏ 12.4k`) | Requires shell integration ngoài scope |
| `caveman-shrink` MCP middleware | Đã được cover bởi ctx/mcp proxy mode |
| `cavecrew-*` subagents | Separate concern, không thuộc ctx |

---

## Cấu trúc tổng thể ctx

```
ctx/
├── engine.py              # CtxEngine — facade chính
├── cli.py                 # CLI entry point (ctx compress/hook/mcp/caveman/...)
├── __init__.py
├── __main__.py
│
├── compress/              # sqz-py port
│   ├── stages.py          # 10 compression stages
│   ├── pipeline.py        # Content-aware routing
│   ├── detector.py        # Content type detection
│   ├── tokens.py          # Token counter
│   └── types.py           # ContentType, CompressionMode, CompressedContent
│
├── cache/
│   └── dedup.py           # SHA-256 dedup cache (L1 memory + L2 SQLite)
│
├── store/
│   └── db.py              # SQLite store (~/.ctx/ctx.db)
│
├── mcp/                   # mcp-compressor port
│   ├── server.py          # MCP server (stdio, JSON-RPC 2.0)
│   ├── compression.py     # CompressionEngine, Tool, CompressionLevel
│   ├── proxy.py           # CompressedProxy (backend connection + dispatch)
│   └── backend.py         # BackendConfig, ConnectedBackend, stdio/HTTP transport
│
├── caveman/               # caveman port
│   ├── rules.py           # CavemanRules, CavemanLevel, rule text blocks
│   ├── injector.py        # Inject/update block in CLAUDE.md
│   ├── config.py          # Config resolution (env → file → default)
│   ├── tracker.py         # Flag file, per-turn reinforcement, prompt detection
│   ├── stats.py           # Token savings stats
│   ├── compress.py        # Memory file compression via Claude API
│   ├── detect.py          # File type detection
│   └── validate.py        # Compression validation
│
├── hooks/
│   └── pretooluse.py      # PreToolUse hook (shell rewrite + caveman reminder)
│
└── install/
    ├── shell.py           # Shell hook installation
    └── tools.py           # AI tool hook installation (Kiro/Claude/Gemini/...)
```

---

## Test coverage

```
320 tests, 0 failures, 2.1s
```

| Test file | Tests | Covers |
|-----------|-------|--------|
| `test_compress.py` | 40 | sqz stages, pipeline, detector |
| `test_cache.py` | 11 | DedupCache, ref helpers |
| `test_store.py` | 12 | SQLite store, stats, daily gains |
| `test_engine.py` | 11 | CtxEngine facade |
| `test_hooks.py` | 10 | PreToolUse hook (original) |
| `test_hooks_full.py` | 15 | Caveman reminder in hook, all platforms |
| `test_mcp.py` | 9 | MCP server standalone tools |
| `test_mcp_proxy.py` | 48 | CompressionEngine, CompressedProxy, proxy dispatch |
| `test_caveman.py` | 12 | CavemanRules, injector (original) |
| `test_caveman_full.py` | 118 | rules extended, config, tracker, detect, validate, stats, compress |
| `test_install.py` | 34 | ToolFilter, all installers, batch install/uninstall |
| **Total** | **320** | |

---

## Sử dụng

### Cài đặt

```bash
pip install -e .
ctx init
```

### Compress tool output

```bash
# Shell pipe
git log --oneline -20 | ctx compress

# Với label
cargo test 2>&1 | ctx compress --cmd cargo

# Modes
cat large.json | ctx compress --mode aggressive
```

### MCP server

```bash
# Standalone (ctx tools only)
ctx mcp

# Proxy mode (wrap backend MCP servers)
ctx mcp --backend myserver:"python myserver.py" --level max

# From config file
ctx mcp --mcp-config .kiro/settings/mcp.json
```

### Caveman

```bash
# Inject rules vào CLAUDE.md
ctx caveman full

# Compress memory file
ctx caveman-compress CLAUDE.md

# Stats
ctx caveman-stats
ctx caveman-stats --share

# Help
ctx caveman-help
```

### Hook (PreToolUse)

```bash
# Kiro
ctx hook kiro

# Claude Code
ctx hook claude

# Gemini CLI
ctx hook gemini
```
