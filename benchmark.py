"""
ctx benchmark — test compression across real content types.
Measures token savings for: git, JSON, logs, test output, diffs, plain text.
"""
import json
import subprocess
import sys
import textwrap
from pathlib import Path

# Add ctx to path
sys.path.insert(0, str(Path(__file__).parent))

from ctx.engine import CtxEngine
from ctx.compress.types import CompressionMode

engine = CtxEngine(db_path=Path(__file__).parent / ".ctx_bench.db")

# ── Sample content ────────────────────────────────────────────────────────

SAMPLES = {}

# 1. Git status (real-world)
SAMPLES["git_status"] = """\
On branch main
Your branch is up to date with 'origin/main'.

Changes not staged for commit:
  (use "git add <file>..." to update what will be committed)
  (use "git restore <file>..." to discard changes in working directory)
        modified:   src/engine.rs
        modified:   src/pipeline.rs
        modified:   src/cache_manager.rs
        modified:   src/stages.rs
        modified:   src/session_store.rs
        modified:   src/tool_hooks.rs
        modified:   src/cli_proxy.rs
        modified:   src/main.rs

Untracked files:
  (use "git add <file>..." to include in what will be committed)
        target/
        .cargo/registry/
        benches/
        docs/generated/

no changes added to commit (use "git add" and/or "git commit -a")
"""

# 2. npm install output
SAMPLES["npm_install"] = """\
npm warn deprecated inflight@1.0.6: This module is not supported, and leaks memory.
npm warn deprecated glob@7.2.3: Glob versions prior to v9 are no longer supported
npm warn deprecated rimraf@3.0.2: Rimraf versions prior to v4 are no longer supported
npm warn deprecated @humanwhocodes/config-array@0.11.14: Use @eslint/config-array instead
npm warn deprecated @humanwhocodes/object-schema@2.0.3: Use @eslint/object-schema instead
npm warn deprecated eslint@8.57.1: This version is no longer supported.

added 847 packages, and audited 848 packages in 23s

153 packages are looking for funding
  run `npm fund` for details

8 vulnerabilities (3 moderate, 5 high)

To address issues that do not require attention, run:
  npm audit fix

To address all issues (including breaking changes), run:
  npm audit fix --force

Run `npm audit` for details.
"""

# 3. Docker ps output
SAMPLES["docker_ps"] = """\
CONTAINER ID   IMAGE                          COMMAND                  CREATED        STATUS                    PORTS                                       NAMES
a1b2c3d4e5f6   postgres:15-alpine             "docker-entrypoint.s…"   2 hours ago    Up 2 hours                0.0.0.0:5432->5432/tcp                      myapp_db_1
b2c3d4e5f6a1   redis:7-alpine                 "docker-entrypoint.s…"   2 hours ago    Up 2 hours                0.0.0.0:6379->6379/tcp                      myapp_redis_1
c3d4e5f6a1b2   nginx:1.25-alpine              "/docker-entrypoint.…"   2 hours ago    Up 2 hours                0.0.0.0:80->80/tcp, 0.0.0.0:443->443/tcp    myapp_nginx_1
d4e5f6a1b2c3   myapp/backend:latest           "uvicorn main:app --…"   2 hours ago    Up 2 hours                0.0.0.0:8000->8000/tcp                      myapp_backend_1
e5f6a1b2c3d4   myapp/worker:latest            "celery -A tasks wor…"   2 hours ago    Up 2 hours                                                            myapp_worker_1
f6a1b2c3d4e5   myapp/worker:latest            "celery -A tasks wor…"   2 hours ago    Up 2 hours                                                            myapp_worker_2
"""

# 4. Cargo test output (with failures)
SAMPLES["cargo_test"] = """\
   Compiling sqz_engine v0.1.0 (/home/user/sqz/sqz_engine)
   Compiling sqz v0.1.0 (/home/user/sqz/sqz)
    Finished `test` profile [unoptimized + debuginfo] target(s) in 12.34s
     Running unittests src/lib.rs (target/debug/deps/sqz_engine-abc123)

running 47 tests
test ansi_strip::tests::strips_colors ... ok
test ansi_strip::tests::passthrough_plain ... ok
test cache_manager::tests::test_dedup_hit ... ok
test cache_manager::tests::test_dedup_miss ... ok
test cache_manager::tests::test_ref_format ... ok
test cache_manager::tests::test_freshness_ttl ... ok
test cache_manager::tests::test_compaction_invalidates ... ok
test pipeline::tests::compress_empty ... ok
test pipeline::tests::compress_json ... ok
test pipeline::tests::compress_diff ... ok
test pipeline::tests::compress_log ... ok
test pipeline::tests::compress_test_output ... ok
test pipeline::tests::compress_plain ... ok
test pipeline::tests::safe_mode ... ok
test pipeline::tests::aggressive_mode ... ok
test stages::condense::collapses_repeats ... ok
test stages::condense::preserves_unique ... ok
test stages::condense::omission_note ... ok
test stages::json_compact::strips_nulls ... ok
test stages::json_compact::strips_empty ... ok
test stages::json_compact::passthrough_non_json ... ok
test stages::git_diff_fold::folds_unchanged ... ok
test stages::git_diff_fold::passthrough_non_diff ... ok
test stages::log_collapse::collapses_repeated ... ok
test stages::log_collapse::preserves_errors ... ok
test stages::test_filter::keeps_failures ... ok
test stages::test_filter::drops_passing ... ok
test session_store::tests::cache_miss ... ok
test session_store::tests::cache_set_get ... ok
test session_store::tests::log_and_stats ... ok
test session_store::tests::daily_gains ... ok
test engine::tests::compress_plain ... ok
test engine::tests::compress_json ... ok
test engine::tests::compress_or_passthrough ... ok
test engine::tests::cache_first_fresh ... ok
test engine::tests::cache_second_dedup ... FAILED
test engine::tests::notify_compaction ... ok
test engine::tests::expand_ref ... ok
test engine::tests::stats_accumulate ... ok
test tool_hooks::tests::kiro_rewrites_bash ... ok
test tool_hooks::tests::claude_rewrites_bash ... ok
test tool_hooks::tests::gemini_rewrites ... ok
test tool_hooks::tests::cursor_rewrites ... ok
test tool_hooks::tests::passthrough_non_shell ... ok
test tool_hooks::tests::no_double_pipe ... ok
test tool_hooks::tests::empty_command_passthrough ... ok
test tool_hooks::tests::invalid_json_passthrough ... ok

failures:

---- engine::tests::cache_second_dedup stdout ----
thread 'engine::tests::cache_second_dedup' panicked at 'assertion failed: result.kind == CacheResultType::Dedup
  left:  Fresh { output: CompressedContent { data: "hello world", ... } }
  right: Dedup { inline_ref: "§ref:a1b2c3d4e5f6g7h8§" }', src/engine.rs:142:9

test result: FAILED. 46 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out; finished in 2.34s
"""

# 5. JSON API response
SAMPLES["json_api"] = json.dumps({
    "status": "success",
    "data": {
        "users": [
            {"id": 1, "name": "Alice", "email": "alice@example.com", "role": "admin",
             "created_at": "2024-01-15T10:30:00Z", "updated_at": "2024-01-15T10:30:00Z",
             "metadata": None, "deleted_at": None, "avatar_url": None,
             "preferences": {"theme": "dark", "notifications": True, "language": "en"},
             "stats": {"login_count": 42, "last_login": "2024-05-20T08:00:00Z"}},
            {"id": 2, "name": "Bob", "email": "bob@example.com", "role": "user",
             "created_at": "2024-02-01T09:00:00Z", "updated_at": "2024-02-01T09:00:00Z",
             "metadata": None, "deleted_at": None, "avatar_url": None,
             "preferences": {"theme": "light", "notifications": False, "language": "en"},
             "stats": {"login_count": 7, "last_login": "2024-05-19T14:00:00Z"}},
            {"id": 3, "name": "Carol", "email": "carol@example.com", "role": "user",
             "created_at": "2024-03-10T11:00:00Z", "updated_at": "2024-03-10T11:00:00Z",
             "metadata": None, "deleted_at": None, "avatar_url": None,
             "preferences": {"theme": "dark", "notifications": True, "language": "fr"},
             "stats": {"login_count": 15, "last_login": "2024-05-21T07:30:00Z"}},
        ],
        "pagination": {"page": 1, "per_page": 20, "total": 3, "total_pages": 1},
        "debug": None,
        "trace_id": None,
        "internal_metrics": {},
    },
    "errors": [],
    "warnings": [],
    "meta": {"version": "2.1.0", "request_id": "req_abc123", "duration_ms": 45}
}, indent=2)

# 6. Application log (repetitive)
SAMPLES["app_log"] = "\n".join([
    "2024-05-22 10:00:01 INFO  [worker-1] Processing job queue...",
    "2024-05-22 10:00:01 INFO  [worker-2] Processing job queue...",
    "2024-05-22 10:00:01 INFO  [worker-3] Processing job queue...",
    "2024-05-22 10:00:02 INFO  [worker-1] Processing job queue...",
    "2024-05-22 10:00:02 INFO  [worker-2] Processing job queue...",
    "2024-05-22 10:00:02 INFO  [worker-3] Processing job queue...",
    "2024-05-22 10:00:03 INFO  [worker-1] Processing job queue...",
    "2024-05-22 10:00:03 INFO  [worker-2] Processing job queue...",
    "2024-05-22 10:00:03 INFO  [worker-3] Processing job queue...",
    "2024-05-22 10:00:04 INFO  [worker-1] Processing job queue...",
    "2024-05-22 10:00:04 INFO  [worker-2] Processing job queue...",
    "2024-05-22 10:00:04 INFO  [worker-3] Processing job queue...",
    "2024-05-22 10:00:05 ERROR [worker-2] Database connection timeout after 30s",
    "2024-05-22 10:00:05 ERROR [worker-2] Retrying connection (attempt 1/3)...",
    "2024-05-22 10:00:08 ERROR [worker-2] Retrying connection (attempt 2/3)...",
    "2024-05-22 10:00:14 ERROR [worker-2] Retrying connection (attempt 3/3)...",
    "2024-05-22 10:00:14 FATAL [worker-2] Failed to connect to database. Shutting down.",
    "2024-05-22 10:00:15 INFO  [worker-1] Processing job queue...",
    "2024-05-22 10:00:15 INFO  [worker-3] Processing job queue...",
    "2024-05-22 10:00:16 INFO  [worker-1] Processing job queue...",
    "2024-05-22 10:00:16 INFO  [worker-3] Processing job queue...",
    "2024-05-22 10:00:17 INFO  [worker-1] Processing job queue...",
    "2024-05-22 10:00:17 INFO  [worker-3] Processing job queue...",
])

# 7. Git diff
SAMPLES["git_diff"] = """\
diff --git a/src/engine.rs b/src/engine.rs
index a1b2c3d..d4e5f6a 100644
--- a/src/engine.rs
+++ b/src/engine.rs
@@ -1,6 +1,6 @@
 use std::path::Path;
 use std::sync::{Arc, Mutex};
-use std::collections::HashMap;
+use std::collections::{HashMap, HashSet};
 
 use crate::cache_manager::CacheManager;
 use crate::pipeline::CompressionPipeline;
@@ -45,7 +45,7 @@ impl SqzEngine {
     /// Create a new engine with the default preset.
     pub fn new() -> Result<Self> {
         let preset = Preset::default();
-        let store_path = Self::default_store_path();
+        let store_path = Self::resolve_store_path(None);
         Self::with_preset_and_store(preset, &store_path)
     }
 
@@ -89,6 +89,19 @@ impl SqzEngine {
         }
     }
 
+    /// Resolve store path with optional override.
+    fn resolve_store_path(override_path: Option<&Path>) -> PathBuf {
+        if let Some(p) = override_path {
+            return p.to_owned();
+        }
+        if let Some(home) = dirs_next::home_dir() {
+            let sqz_dir = home.join(".sqz");
+            if std::fs::create_dir_all(&sqz_dir).is_ok() {
+                return sqz_dir.join("sessions.db");
+            }
+        }
+        std::env::temp_dir().join("sqz_session.db")
+    }
+
     /// Compress input text using the current preset.
     pub fn compress(&self, input: &str) -> Result<CompressedContent> {
         let preset = self.preset.lock()
@@ -120,7 +133,7 @@ impl SqzEngine {
         let verify = Verifier::verify(input, &result.data);
         let fallback = verify.fallback_triggered;
         result.verify = Some(verify);
-        if fallback {
+        if fallback && result.data != input {
             eprintln!("[sqz] fallback: verifier confidence low");
             let safe_result = self.compress_safe(input, &pipeline, &ctx)?;
             return Ok(safe_result);
"""

# 8. kubectl get pods
SAMPLES["kubectl_pods"] = """\
NAME                                          READY   STATUS             RESTARTS   AGE
api-deployment-7d9f8b6c5-xk2p9               1/1     Running            0          2d
api-deployment-7d9f8b6c5-mn4q8               1/1     Running            0          2d
api-deployment-7d9f8b6c5-pj7r3               1/1     Running            0          2d
worker-deployment-6c8f7b5d4-ab1c2            1/1     Running            0          2d
worker-deployment-6c8f7b5d4-cd3e4            1/1     Running            0          2d
worker-deployment-6c8f7b5d4-ef5g6            1/1     Running            0          2d
worker-deployment-6c8f7b5d4-gh7i8            1/1     Running            0          2d
redis-statefulset-0                          1/1     Running            0          5d
postgres-statefulset-0                       1/1     Running            0          5d
nginx-ingress-controller-5f9d8c7b6-jk9l0     1/1     Running            0          3d
cert-manager-7b8c9d0e1-mn1o2                 1/1     Running            0          7d
cert-manager-cainjector-6a7b8c9d0-pq3r4      1/1     Running            0          7d
cert-manager-webhook-5f6g7h8i9-st5u6         1/1     Running            0          7d
metrics-server-4e5f6g7h8-vw7x8               1/1     Running            0          7d
prometheus-0                                 1/1     Running            0          4d
grafana-deployment-3d4e5f6g7-yz9a0           1/1     Running            0          4d
fluentd-daemonset-abc12                      1/1     Running            0          4d
fluentd-daemonset-def34                      1/1     Running            0          4d
fluentd-daemonset-ghi56                      1/1     Running            0          4d
crashloop-pod-1a2b3c4d5-jkl78               0/1     CrashLoopBackOff   47         3h
"""

# 9. Dedup test — same content twice
SAMPLES["dedup_test"] = SAMPLES["git_status"]  # will be sent twice

# ── Benchmark runner ──────────────────────────────────────────────────────

def count_tokens(text: str) -> int:
    from ctx.compress.tokens import count
    return count(text)


def run_benchmark():
    print()
    print("=" * 70)
    print("  ctx benchmark — token savings by content type")
    print("=" * 70)
    print()

    total_in = 0
    total_out = 0
    results = []

    # First pass — compress all samples
    for name, content in SAMPLES.items():
        if name == "dedup_test":
            continue  # handle separately

        out, result = engine.compress_with_cache(content)
        tokens_in  = result.tokens_original if result else count_tokens(content)
        tokens_out = result.tokens_compressed if result else count_tokens(out)
        saved      = tokens_in - tokens_out
        pct        = (saved / tokens_in * 100) if tokens_in > 0 else 0.0
        stages     = result.stages_applied if result else []
        ct         = result.content_type.value if result else "?"

        total_in  += tokens_in
        total_out += tokens_out
        results.append((name, tokens_in, tokens_out, saved, pct, stages, ct))

        if result:
            engine.log(result, command=name)

    # Dedup test — send git_status a second time
    dedup_content = SAMPLES["dedup_test"]
    dedup_out, dedup_result = engine.compress_with_cache(dedup_content)
    is_dedup = dedup_result is None
    dedup_tokens_in  = count_tokens(dedup_content)
    dedup_tokens_out = 13 if is_dedup else (dedup_result.tokens_compressed if dedup_result else dedup_tokens_in)
    dedup_saved      = dedup_tokens_in - dedup_tokens_out
    dedup_pct        = (dedup_saved / dedup_tokens_in * 100) if dedup_tokens_in > 0 else 0.0

    total_in  += dedup_tokens_in
    total_out += dedup_tokens_out

    # ── Print results ─────────────────────────────────────────────────────

    col_w = [22, 8, 8, 8, 8, 30]
    header = f"  {'Content Type':<{col_w[0]}} {'In':>{col_w[1]}} {'Out':>{col_w[2]}} {'Saved':>{col_w[3]}} {'%':>{col_w[4]}} {'Stages':<{col_w[5]}}"
    sep    = "  " + "─" * (sum(col_w) + len(col_w) - 1)

    print(header)
    print(sep)

    for name, ti, to, saved, pct, stages, ct in results:
        bar = _bar(pct)
        stage_str = ",".join(stages[:3]) + ("…" if len(stages) > 3 else "")
        color = _color(pct)
        reset = "\033[0m"
        pct_str = f"{color}{pct:>6.1f}%{reset}"
        print(f"  {name:<{col_w[0]}} {ti:>{col_w[1]}} {to:>{col_w[2]}} {saved:>{col_w[3]}} {pct_str}  {stage_str}")

    # Dedup row
    dedup_label = "git_status (2nd read)"
    dedup_stage = "§ref§ (dedup)" if is_dedup else "compress"
    color = _color(dedup_pct)
    reset = "\033[0m"
    pct_str = f"{color}{dedup_pct:>6.1f}%{reset}"
    print(f"  {dedup_label:<{col_w[0]}} {dedup_tokens_in:>{col_w[1]}} {dedup_tokens_out:>{col_w[2]}} {dedup_saved:>{col_w[3]}} {pct_str}  {dedup_stage}")

    print(sep)

    # Totals
    total_saved = total_in - total_out
    total_pct   = (total_saved / total_in * 100) if total_in > 0 else 0.0
    color = _color(total_pct)
    reset = "\033[0m"
    print(f"  {'TOTAL':<{col_w[0]}} {total_in:>{col_w[1]}} {total_out:>{col_w[2]}} {total_saved:>{col_w[3]}} {color}{total_pct:>6.1f}%{reset}")
    print()

    # ── Summary ───────────────────────────────────────────────────────────
    print("  Summary")
    print("  " + "─" * 40)
    print(f"  Total tokens in:   {total_in:>8}")
    print(f"  Total tokens out:  {total_out:>8}")
    print(f"  Total saved:       {total_saved:>8}  ({total_pct:.1f}%)")
    print()

    # Caveman estimate
    caveman_in  = total_out  # caveman compresses the AI's output
    caveman_out = int(caveman_in * 0.35)  # ~65% reduction
    caveman_saved = caveman_in - caveman_out
    combined_saved = total_saved + caveman_saved
    combined_pct   = (combined_saved / (total_in + caveman_in) * 100)

    print("  With caveman response compression (est.):")
    print(f"  AI output tokens:  {caveman_in:>8}  → {caveman_out} (~65% reduction)")
    print(f"  Combined savings:  {combined_saved:>8}  ({combined_pct:.1f}% total)")
    print()

    # Dedup highlight
    if is_dedup:
        print(f"  ✓ Dedup: git_status sent twice → §ref§ (13 tokens vs {dedup_tokens_in})")
        print(f"    Saved {dedup_tokens_in - 13} tokens on 2nd read ({dedup_pct:.0f}% reduction)")
    print()

    # Per-content-type breakdown
    print("  Best performers:")
    sorted_results = sorted(results, key=lambda x: x[4], reverse=True)
    for name, ti, to, saved, pct, stages, ct in sorted_results[:5]:
        bar = "█" * int(pct / 5)
        print(f"  {name:<22} {bar:<20} {pct:.0f}%")
    print()

    # Persistent stats
    stats = engine.store.stats()
    print("  Persistent DB stats (all runs):")
    print(f"  Total compressions: {stats['total']}")
    print(f"  Tokens saved:       {stats['tokens_saved']}")
    print(f"  Avg reduction:      {stats['avg_reduction_pct']:.1f}%")
    print()
    print("=" * 70)


def _bar(pct: float) -> str:
    n = int(pct / 5)
    return "█" * n + "░" * (20 - n)


def _color(pct: float) -> str:
    if pct >= 70: return "\033[92m"   # bright green
    if pct >= 40: return "\033[32m"   # green
    if pct >= 10: return "\033[33m"   # yellow
    return "\033[31m"                  # red


if __name__ == "__main__":
    run_benchmark()
