"""Run all usecases and output JSON results."""
import subprocess, sys, json, os

py = sys.executable
CTX_DIR = os.path.dirname(os.path.abspath(__file__))


def run_ctx(text, mode="default"):
    r = subprocess.run([py, "-m", "ctx", "compress", "--mode", mode],
                       input=text, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", cwd=CTX_DIR)
    return r.stdout.rstrip("\n")


def run_cmd(args, cwd=None):
    r = subprocess.run(args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", cwd=cwd or CTX_DIR)
    return (r.stdout + r.stderr).strip()


def tok(text):
    return max(1, int(len(text) / 4.0))


results = []

# ── UC1: git status ───────────────────────────────────────────────────────
b = run_cmd(["git", "status"])
a = run_ctx(b)
results.append({"id": "git_status", "cmd": "git status",
                "type": "plain", "desc": "Working tree status — verbose hints stripped",
                "before": b, "after": a})

# ── UC2: pytest 320 tests ─────────────────────────────────────────────────
b = run_cmd([py, "-m", "pytest", "tests/", "-v", "--tb=no"])
a = run_ctx(b)
results.append({"id": "pytest", "cmd": "pytest tests/ -v",
                "type": "test", "desc": "320 tests — passing lines dropped, summary kept",
                "before": b, "after": a})

# ── UC3: docker ps (tabular) ─────────────────────────────────────────────
b = (
    "CONTAINER ID   IMAGE                  COMMAND                  CREATED        STATUS         PORTS                    NAMES\n"
    "a1b2c3d4e5f6   nginx:latest           \"/docker-entrypoint\"     2 hours ago    Up 2 hours     0.0.0.0:80->80/tcp       web-proxy\n"
    "b2c3d4e5f6a1   postgres:15            \"docker-entrypoint.s\"    2 hours ago    Up 2 hours     0.0.0.0:5432->5432/tcp   db-primary\n"
    "c3d4e5f6a1b2   redis:7-alpine         \"docker-entrypoint.s\"    2 hours ago    Up 2 hours     0.0.0.0:6379->6379/tcp   cache\n"
    "d4e5f6a1b2c3   myapp:v2.1.0           \"python -m uvicorn\"      45 min ago     Up 45 min      0.0.0.0:8000->8000/tcp   api-server\n"
    "e5f6a1b2c3d4   myapp:v2.1.0           \"python -m uvicorn\"      45 min ago     Up 45 min      0.0.0.0:8001->8000/tcp   api-server-2\n"
    "f6a1b2c3d4e5   grafana/grafana:10.0   \"/run.sh\"                3 days ago     Up 3 days      0.0.0.0:3000->3000/tcp   monitoring\n"
)
a = run_ctx(b)
results.append({"id": "docker_ps", "cmd": "docker ps",
                "type": "plain", "desc": "Container list — tabular padding collapsed",
                "before": b, "after": a})

# ── UC4: JSON compact ─────────────────────────────────────────────────────
b = json.dumps({
    "users": [
        {"id": 1, "name": "Alice", "email": "alice@example.com", "role": "admin",
         "active": True, "metadata": None, "tags": [], "last_login": None, "preferences": None},
        {"id": 2, "name": "Bob", "email": "bob@example.com", "role": "user",
         "active": False, "metadata": None, "tags": [], "last_login": None, "preferences": None},
        {"id": 3, "name": "Carol", "email": "carol@example.com", "role": "user",
         "active": True, "metadata": None, "tags": ["beta"], "last_login": "2024-01-15", "preferences": None},
    ],
    "total": 3, "page": 1, "per_page": 10,
    "next_page": None, "prev_page": None,
    "errors": [], "warnings": None, "debug": None,
}, indent=2)
a = run_ctx(b)
results.append({"id": "json_compact", "cmd": "API response (JSON)",
                "type": "json", "desc": "JSON — nulls, empty arrays stripped",
                "before": b, "after": a})

# ── UC5: git diff (synthetic) ─────────────────────────────────────────────
b = "\n".join([
    "diff --git a/ctx/ctx/compress/stages.py b/ctx/ctx/compress/stages.py",
    "index abc1234..def5678 100644",
    "--- a/ctx/ctx/compress/stages.py",
    "+++ b/ctx/ctx/compress/stages.py",
    "@@ -155,12 +155,28 @@ class TestFilter(Stage):",
    "     name, priority = \"test_filter\", 45",
    "-    _PASS = re.compile(r'\\S+ \\.\\.\\.  ok\\s*$|^\\s*(ok|PASS|passed)', re.I)",
    "+    _PASS = re.compile(",
    "+        r'\\S+ \\.\\.\\. ok\\s*$'",
    "+        r'|^\\s*(ok|PASS|passed|checkmark|✔)\\s'",
    "+        r'|^tests/\\S+::.*\\s+PASSED\\s*\\[.*%\\]'",
    "+        r'|^running \\d+ test',",
    "+        re.I,",
    "+    )",
    "     _FAIL = re.compile(r'FAIL|ERROR|FAILED|panic', re.I)",
    "-    _SUM  = re.compile(r'test result:|Tests:\\s+\\d+', re.I)",
    "+    _SUM  = re.compile(",
    "+        r'test result:|Tests:\\s+\\d+|Ran \\d+ test'",
    "+        r'|\\d+ (passed|failed|skipped)'",
    "+        r'|=+ \\d+ passed'",
    "+        r'|passed in \\d',",
    "+        re.I,",
    "+    )",
    "     def process(self, t, cfg):",
    "         lines = t.splitlines(keepends=True)",
    "-        has_markers = any(re.search(r'\\.\\.\\.  (ok|FAILED)', l) for l in lines[:30])",
    "+        has_pytest = any(re.search(r'PASSED\\s*\\[.*%\\]|passed in \\d', l) for l in lines[:50])",
    "+        has_markers = any(re.search(r'\\.\\.\\.  (ok|FAILED)|test result:', l) for l in lines[:30])",
    "+        if not has_pytest and not has_markers:",
    "             return t",
    "         out, in_fail, fail_indent = [], False, 0",
    "         for line in lines:",
    "             s = line.rstrip()",
    "             if self._SUM.search(s):",
    "                 out.append(line); in_fail = False; continue",
    "             if self._FAIL.search(s):",
    "                 out.append(line); in_fail = True",
    "                 fail_indent = len(s) - len(s.lstrip()); continue",
    "             if in_fail:",
    "                 cur = len(s) - len(s.lstrip()) if s else 0",
    "                 if not s or cur > fail_indent:",
    "                     out.append(line); continue",
    "                 in_fail = False",
    "             if self._PASS.search(s):",
    "                 continue",
    "             out.append(line)",
    "         return ''.join(out)",
])
a = run_ctx(b)
results.append({"id": "git_diff", "cmd": "git diff HEAD~1 HEAD -- stages.py",
                "type": "diff", "desc": "Git diff — unchanged context lines folded",
                "before": b, "after": a})

# ── UC6: log collapse ─────────────────────────────────────────────────────
b = "\n".join([
    "2024-01-15T10:00:01 INFO  Server started on port 8080",
    "2024-01-15T10:00:02 INFO  Health check OK",
    "2024-01-15T10:00:03 INFO  Health check OK",
    "2024-01-15T10:00:04 INFO  Health check OK",
    "2024-01-15T10:00:05 INFO  Health check OK",
    "2024-01-15T10:00:06 INFO  Health check OK",
    "2024-01-15T10:00:07 ERROR Connection refused: db:5432",
    "2024-01-15T10:00:08 INFO  Health check OK",
    "2024-01-15T10:00:09 INFO  Health check OK",
    "2024-01-15T10:00:10 INFO  Health check OK",
    "2024-01-15T10:00:11 FATAL Database connection pool exhausted",
    "2024-01-15T10:00:12 INFO  Retrying connection...",
    "2024-01-15T10:00:13 INFO  Retrying connection...",
    "2024-01-15T10:00:14 INFO  Retrying connection...",
])
a = run_ctx(b)
results.append({"id": "log_collapse", "cmd": "server.log",
                "type": "log", "desc": "Log output — repeated lines collapsed, errors preserved",
                "before": b, "after": a})

# ── UC7: ctx stats ────────────────────────────────────────────────────────
b = run_cmd([py, "-m", "ctx", "stats"])
a = run_ctx(b)
results.append({"id": "ctx_stats", "cmd": "ctx stats",
                "type": "plain", "desc": "Compression statistics from SQLite store",
                "before": b, "after": a})

# ── UC8: caveman-help ─────────────────────────────────────────────────────
b = run_cmd([py, "-m", "ctx", "caveman-help"])
a = run_ctx(b)
results.append({"id": "caveman_help", "cmd": "ctx caveman-help",
                "type": "plain", "desc": "Caveman quick reference — markdown table compressed",
                "before": b, "after": a})

# ── UC9: dedup cache ──────────────────────────────────────────────────────
text = results[0]["before"]  # git status
r1 = subprocess.run([py, "-m", "ctx", "compress", "--mode", "default"],
                    input=text, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", cwd=CTX_DIR)
r2 = subprocess.run([py, "-m", "ctx", "compress", "--mode", "default"],
                    input=text, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", cwd=CTX_DIR)
results.append({"id": "dedup", "cmd": "ctx compress (2nd call, same input)",
                "type": "plain", "desc": "Dedup cache — second call returns cached compressed text",
                "before": text, "after": r2.stdout.rstrip("\n"),
                "first_out": r1.stdout.rstrip("\n")})

# ── UC10: MCP tools list JSON ─────────────────────────────────────────────
b = json.dumps({
    "tools": [
        {"name": "ctx_read_file",
         "description": "Read a file and return compressed content. Repeated reads return a ref token.",
         "inputSchema": {"type": "object", "properties": {
             "path": {"type": "string", "description": "Absolute or relative file path"},
             "no_cache": {"type": "boolean", "description": "Bypass dedup cache", "default": False}
         }, "required": ["path"]}},
        {"name": "ctx_run_command",
         "description": "Run a shell command and return compressed output.",
         "inputSchema": {"type": "object", "properties": {
             "command": {"type": "string", "description": "Shell command to run"},
             "cwd": {"type": "string", "description": "Working directory"},
             "no_cache": {"type": "boolean", "default": False}
         }, "required": ["command"]}},
        {"name": "ctx_compress",
         "description": "Compress arbitrary text through the ctx pipeline.",
         "inputSchema": {"type": "object", "properties": {
             "text": {"type": "string"},
             "mode": {"type": "string", "enum": ["safe", "default", "aggressive"], "default": "default"},
             "no_cache": {"type": "boolean", "default": False}
         }, "required": ["text"]}},
        {"name": "ctx_expand_ref",
         "description": "Expand a ref dedup token back to original content.",
         "inputSchema": {"type": "object", "properties": {
             "ref": {"type": "string", "description": "Hash prefix or full ref token"}
         }, "required": ["ref"]}},
        {"name": "ctx_stats",
         "description": "Return compression statistics for the current session.",
         "inputSchema": {"type": "object", "properties": {}}},
    ]
}, indent=2)
a = run_ctx(b)
results.append({"id": "mcp_tools", "cmd": "MCP tools/list response",
                "type": "json", "desc": "MCP tool listing — JSON compacted, nulls stripped",
                "before": b, "after": a})

# ── Compute totals ────────────────────────────────────────────────────────
for r in results:
    r["tokens_in"]    = tok(r["before"])
    r["tokens_out"]   = tok(r["after"])
    r["tokens_saved"] = max(0, r["tokens_in"] - r["tokens_out"])
    r["reduction_pct"] = round(r["tokens_saved"] / r["tokens_in"] * 100, 1) if r["tokens_in"] > 0 else 0.0

total_in    = sum(r["tokens_in"]    for r in results)
total_out   = sum(r["tokens_out"]   for r in results)
total_saved = sum(r["tokens_saved"] for r in results)
avg_pct     = round(total_saved / total_in * 100, 1) if total_in > 0 else 0.0

output = {
    "summary": {"total_in": total_in, "total_out": total_out,
                "total_saved": total_saved, "avg_pct": avg_pct, "count": len(results)},
    "results": results,
}
sys.stdout.buffer.write(json.dumps(output, ensure_ascii=True, indent=2).encode("utf-8"))
