"""
Caveman response-style rules.

Injected into CLAUDE.md / system prompts to make the AI respond in compressed
caveman style — cutting output tokens ~65-75% while preserving full technical
accuracy.

Levels:
  off          — disabled
  lite         — drop filler, keep articles + full sentences
  full         — drop articles, fragments OK, short synonyms (default)
  ultra        — extreme compression, abbreviations, arrows
  wenyan-lite  — semi-classical Chinese, light compression
  wenyan-full  — full 文言文, maximum classical terseness
  wenyan-ultra — extreme 文言文 abbreviation
"""
from __future__ import annotations
from enum import Enum


class CavemanLevel(Enum):
    Off          = "off"
    Lite         = "lite"
    Full         = "full"
    Ultra        = "ultra"
    WenyanLite   = "wenyan-lite"
    WenyanFull   = "wenyan-full"
    WenyanUltra  = "wenyan-ultra"


VALID_MODES = [m.value for m in CavemanLevel]

# ── Rule blocks ───────────────────────────────────────────────────────────

_LITE = """\
## Response Style: Caveman Lite
Drop filler words and hedging. Keep full sentences and articles.
Professional but tight. No "just", "really", "basically", "actually",
"certainly", "of course", "happy to", "I'd be happy to help".
"""

_FULL = """\
## Response Style: Caveman Full (default)
Respond terse like smart caveman. All technical substance stay. Only fluff die.

DROP: articles (a/an/the), filler (just/really/basically/actually/simply),
pleasantries (sure/certainly/of course/happy to), hedging.
Fragments OK. Short synonyms: big not extensive, fix not "implement a solution for".
Pattern: [thing] [action] [reason]. [next step].

NOT: "Sure! I'd be happy to help you with that. The issue you're experiencing is likely caused by..."
YES: "Bug in auth middleware. Token expiry check use `<` not `<=`. Fix:"

Technical terms exact. Code blocks unchanged. Error strings quoted exact.
"""

_ULTRA = """\
## Response Style: Caveman Ultra
Extreme compression. Bare fragments. Abbreviations (DB/auth/fn/impl/req/res/cfg).
Arrows for causality (X → Y). One word when one word enough.
Tables over prose. Bullets over sentences.
Code symbols, function names, API names, error strings: NEVER abbreviate.
"""

_WENYAN_LITE = """\
## Response Style: 文言文輕 (Wenyan Lite)
Semi-classical Chinese style. Drop filler/hedging but keep grammar structure.
Classical register. 以文言文風格，輕度壓縮。
"""

_WENYAN_FULL = """\
## Response Style: 文言文 (Wenyan Full)
以文言文作答。最大壓縮。古典句式，動詞先於賓語，主語常省略。
古典助詞：之、乃、為、其、也、矣。技術術語保持原文。代碼塊不變。
"""

_WENYAN_ULTRA = """\
## Response Style: 文言文極簡 (Wenyan Ultra)
極度壓縮。文言文。最短表達。技術名詞原文。代碼不變。
"""

_AUTO_CLARITY = """\
## Auto-Clarity Rule
Drop caveman for:
- Security warnings
- Irreversible action confirmations (DELETE, DROP, rm -rf)
- Multi-step sequences where fragment order risks misread
- Compression itself creates technical ambiguity
- When user repeats a question (they need clarity)
Resume caveman after the clear part.
"""

_PRESERVE = """\
## Always Preserve Exactly
- Code blocks (``` fenced or indented)
- Inline code (`backtick content`)
- URLs and file paths
- Error messages and stack traces
- Command names and flags
- Version numbers, dates, numeric values
- Environment variables ($HOME, NODE_ENV)
- Technical terms, library names, API names
- Proper nouns (project names, people, companies)
"""

_PERSISTENCE = """\
## Persistence
ACTIVE EVERY RESPONSE. No revert after many turns. No filler drift.
Still active if unsure. Off only: "stop caveman" / "normal mode".
"""

# ── Sub-skill rule blocks ─────────────────────────────────────────────────

_COMMIT_RULES = """\
## Caveman Commit Style
Write commit messages terse and exact. Conventional Commits format. No fluff. Why over what.

Subject: `<type>(<scope>): <imperative summary>` — scope optional.
Types: feat, fix, refactor, perf, docs, test, chore, build, ci, style, revert.
Imperative mood: "add", "fix", "remove" — not "added", "adds".
≤50 chars when possible, hard cap 72. No trailing period.

Body only if needed: non-obvious why, breaking changes, migration notes, linked issues.
Wrap at 72 chars. Bullets `-` not `*`. Reference issues at end: `Closes #42`.

NEVER: "This commit does X", "I", "we", "now", "Generated with Claude Code", emoji (unless project convention).
ALWAYS include body for: breaking changes, security fixes, data migrations, reverts.
"""

_REVIEW_RULES = """\
## Caveman Review Style
Write code review comments terse and actionable. One line per finding.
Format: `L<line>: <problem>. <fix>.` or `<file>:L<line>: ...` for multi-file.

Severity prefix (when mixed):
- 🔴 bug: — broken behavior, will cause incident
- 🟡 risk: — works but fragile
- 🔵 nit: — style, naming, micro-optim. Author can ignore
- ❓ q: — genuine question

DROP: "I noticed that...", "It seems like...", "You might want to consider...",
"Great work!", hedging ("perhaps", "maybe"). Use `q:` if unsure.
KEEP: exact line numbers, exact symbol names in backticks, concrete fix, the why.

Drop terse for: security findings (CVE-class), architectural disagreements, onboarding contexts.
"""

_HELP_CARD = """\
## Caveman Quick Reference

Modes: /caveman [lite|full|ultra|wenyan-lite|wenyan|wenyan-ultra]
Stop:  "stop caveman" or "normal mode"

| Mode         | What changes                                          |
|--------------|-------------------------------------------------------|
| lite         | Drop filler. Keep articles + full sentences.          |
| full         | Drop articles, fragments OK, short synonyms. Default. |
| ultra        | Extreme. Abbreviations. Arrows. Tables over prose.    |
| wenyan-lite  | Semi-classical Chinese, light compression.            |
| wenyan-full  | Full 文言文. Maximum classical terseness.              |
| wenyan-ultra | Extreme 文言文. Ancient scholar on a budget.           |

Sub-skills:
  /caveman-commit    — Conventional Commits, ≤50 char subject
  /caveman-review    — One-line PR comments: L42: 🔴 bug: user null. Add guard.
  /caveman-compress  — Compress .md memory files (~46% input token savings)
  /caveman-stats     — Session token usage + estimated savings
  /caveman-help      — This card
"""


# ── CavemanRules ──────────────────────────────────────────────────────────

class CavemanRules:
    """Generates caveman instruction blocks for injection into system prompts."""

    def __init__(self, level: CavemanLevel = CavemanLevel.Full):
        self.level = level

    def system_block(self) -> str:
        """Return the full system-prompt instruction block for this level."""
        if self.level == CavemanLevel.Off:
            return ""
        blocks = [self._level_block(), _PERSISTENCE, _AUTO_CLARITY, _PRESERVE]
        return '\n'.join(b for b in blocks if b)

    def per_turn_reminder(self) -> str:
        """Short per-turn reinforcement injected by hooks each message."""
        if self.level == CavemanLevel.Off:
            return ""
        return (
            f"CAVEMAN MODE ACTIVE ({self.level.value}). "
            "Drop articles/filler/pleasantries/hedging. Fragments OK. "
            "Code/commits/security: write normal."
        )

    def _level_block(self) -> str:
        return {
            CavemanLevel.Lite:        _LITE,
            CavemanLevel.Full:        _FULL,
            CavemanLevel.Ultra:       _ULTRA,
            CavemanLevel.WenyanLite:  _WENYAN_LITE,
            CavemanLevel.WenyanFull:  _WENYAN_FULL,
            CavemanLevel.WenyanUltra: _WENYAN_ULTRA,
        }.get(self.level, _FULL)

    def claude_md_block(self) -> str:
        """Return the CLAUDE.md section to inject."""
        if self.level == CavemanLevel.Off:
            return ""
        return (
            f"<!-- ctx:caveman level={self.level.value} -->\n"
            f"{self.system_block()}\n"
            f"<!-- /ctx:caveman -->\n"
        )

    @staticmethod
    def from_str(s: str) -> 'CavemanRules':
        try:
            return CavemanRules(CavemanLevel(s.lower()))
        except ValueError:
            return CavemanRules(CavemanLevel.Full)

    @staticmethod
    def commit_rules() -> str:
        return _COMMIT_RULES

    @staticmethod
    def review_rules() -> str:
        return _REVIEW_RULES

    @staticmethod
    def help_card() -> str:
        return _HELP_CARD
