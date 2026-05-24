"""
Caveman memory file compression — port of caveman-compress scripts.

Compresses natural language files (CLAUDE.md, todos, preferences) into
caveman format using Claude API or claude CLI.

Usage:
    from ctx.caveman.compress import compress_file
    success = compress_file(Path("CLAUDE.md"))

Or via CLI:
    ctx caveman-compress CLAUDE.md
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from .detect import should_compress
from .validate import validate

MAX_FILE_SIZE = 500_000  # 500 KB
MAX_RETRIES = 2

_OUTER_FENCE_RE = re.compile(
    r"\A\s*(`{3,}|~{3,})[^\n]*\n(.*)\n\1\s*\Z", re.DOTALL
)

# Sensitive file denylist — never ship to third-party API
_SENSITIVE_BASENAME_RE = re.compile(
    r"(?ix)^("
    r"\.env(\..+)?"
    r"|\.netrc"
    r"|credentials(\..+)?"
    r"|secrets?(\..+)?"
    r"|passwords?(\..+)?"
    r"|id_(rsa|dsa|ecdsa|ed25519)(\.pub)?"
    r"|authorized_keys"
    r"|known_hosts"
    r"|.*\.(pem|key|p12|pfx|crt|cer|jks|keystore|asc|gpg)"
    r")$"
)
_SENSITIVE_PATH_PARTS = frozenset({".ssh", ".aws", ".gnupg", ".kube", ".docker"})
_SENSITIVE_NAME_TOKENS = (
    "secret", "credential", "password", "passwd",
    "apikey", "accesskey", "token", "privatekey",
)


def is_sensitive_path(filepath: Path) -> bool:
    """Return True if the file looks like it contains secrets/PII."""
    name = filepath.name
    if _SENSITIVE_BASENAME_RE.match(name):
        return True
    if set(filepath.parts) & _SENSITIVE_PATH_PARTS:
        return True
    lower = re.sub(r"[_\-\s.]", "", name.lower())
    return any(tok in lower for tok in _SENSITIVE_NAME_TOKENS)


def _strip_llm_wrapper(text: str) -> str:
    """Strip outer ```markdown ... ``` fence when it wraps the entire output."""
    m = _OUTER_FENCE_RE.match(text)
    return m.group(2) if m else text


# ── Claude API calls ──────────────────────────────────────────────────────

def _call_claude(prompt: str) -> str:
    """Call Claude via SDK (if ANTHROPIC_API_KEY set) or claude CLI fallback."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if api_key:
        try:
            import anthropic
            client = anthropic.Anthropic(api_key=api_key)
            msg = client.messages.create(
                model=os.environ.get("CAVEMAN_MODEL", "claude-sonnet-4-5"),
                max_tokens=8192,
                messages=[{"role": "user", "content": prompt}],
            )
            return _strip_llm_wrapper(msg.content[0].text.strip())
        except ImportError:
            pass  # anthropic not installed, fall through to CLI

    # Fallback: claude CLI (uses desktop auth)
    try:
        result = subprocess.run(
            ["claude", "--print"],
            input=prompt,
            text=True,
            capture_output=True,
            check=True,
            timeout=120,
        )
        return _strip_llm_wrapper(result.stdout.strip())
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"Claude call failed:\n{e.stderr}") from e
    except FileNotFoundError as e:
        raise RuntimeError(
            "Neither ANTHROPIC_API_KEY nor 'claude' CLI found. "
            "Set ANTHROPIC_API_KEY or install Claude Code."
        ) from e


def _build_compress_prompt(original: str) -> str:
    return f"""Compress this markdown into caveman format.

STRICT RULES:
- Do NOT modify anything inside ``` code blocks
- Do NOT modify anything inside inline backticks
- Preserve ALL URLs exactly
- Preserve ALL headings exactly
- Preserve file paths and commands
- Return ONLY the compressed markdown body — do NOT wrap the entire output in a ```markdown fence or any other fence. Inner code blocks from the original stay as-is; do not add a new outer fence around the whole file.

Only compress natural language.

TEXT:
{original}
"""


def _build_fix_prompt(original: str, compressed: str, errors: list[str]) -> str:
    errors_str = "\n".join(f"- {e}" for e in errors)
    return f"""You are fixing a caveman-compressed markdown file. Specific validation errors were found.

CRITICAL RULES:
- DO NOT recompress or rephrase the file
- ONLY fix the listed errors — leave everything else exactly as-is
- The ORIGINAL is provided as reference only (to restore missing content)
- Preserve caveman style in all untouched sections

ERRORS TO FIX:
{errors_str}

HOW TO FIX:
- Missing URL: find it in ORIGINAL, restore it exactly where it belongs in COMPRESSED
- Code block mismatch: find the exact code block in ORIGINAL, restore it in COMPRESSED
- Heading mismatch: restore the exact heading text from ORIGINAL into COMPRESSED
- Do not touch any section not mentioned in the errors

ORIGINAL (reference only):
{original}

COMPRESSED (fix this):
{compressed}

Return ONLY the fixed compressed file. No explanation.
"""


# ── Core logic ────────────────────────────────────────────────────────────

def compress_file(filepath: Path, verbose: bool = True) -> bool:
    """
    Compress a natural language file into caveman format.

    - Writes compressed version to filepath
    - Saves original as filepath.stem + ".original.md"
    - Validates output; retries up to MAX_RETRIES times
    - Restores original on failure

    Returns True on success, False on skip or failure.
    Raises on hard errors (file not found, too large, sensitive path).
    """
    filepath = filepath.resolve()

    if not filepath.exists():
        raise FileNotFoundError(f"File not found: {filepath}")
    if filepath.stat().st_size > MAX_FILE_SIZE:
        raise ValueError(f"File too large (max 500KB): {filepath}")
    if is_sensitive_path(filepath):
        raise ValueError(
            f"Refusing to compress {filepath}: filename looks sensitive "
            "(credentials, keys, secrets). Compression sends content to Anthropic API. "
            "Rename the file if this is a false positive."
        )

    if verbose:
        print(f"Processing: {filepath}")

    if not should_compress(filepath):
        if verbose:
            print("Skipping (not natural language)")
        return False

    original_text = filepath.read_text(encoding="utf-8", errors="ignore")
    backup_path = filepath.with_name(filepath.stem + ".original.md")

    if not original_text.strip():
        if verbose:
            print("❌ Refusing to compress: file is empty or whitespace-only.")
        return False

    if backup_path.exists():
        if verbose:
            print(f"⚠️  Backup already exists: {backup_path}")
            print("Aborting to prevent data loss. Remove backup if you want to re-compress.")
        return False

    # Step 1: Compress
    if verbose:
        print("Compressing with Claude...")
    compressed = _call_claude(_build_compress_prompt(original_text))

    if not compressed or not compressed.strip():
        if verbose:
            print("❌ Compression aborted: Claude returned empty response.")
        return False

    if compressed.strip() == original_text.strip():
        if verbose:
            print("❌ Compression aborted: output identical to input.")
        return False

    # Write backup and verify
    backup_path.write_text(original_text, encoding="utf-8")
    if backup_path.read_text(encoding="utf-8", errors="ignore") != original_text:
        if verbose:
            print(f"❌ Backup write verification failed: {backup_path}")
        try:
            backup_path.unlink()
        except OSError:
            pass
        return False

    filepath.write_text(compressed, encoding="utf-8")

    # Step 2: Validate + retry
    for attempt in range(MAX_RETRIES):
        if verbose:
            print(f"\nValidation attempt {attempt + 1}")

        result = validate(backup_path, filepath)

        if result.is_valid:
            if verbose:
                print("✅ Validation passed")
            break

        if verbose:
            print("❌ Validation failed:")
            for err in result.errors:
                print(f"   - {err}")

        if attempt == MAX_RETRIES - 1:
            # Restore original
            filepath.write_text(original_text, encoding="utf-8")
            backup_path.unlink(missing_ok=True)
            if verbose:
                print("❌ Failed after retries — original restored")
            return False

        if verbose:
            print("Fixing with Claude...")
        compressed = _call_claude(_build_fix_prompt(original_text, compressed, result.errors))
        filepath.write_text(compressed, encoding="utf-8")

    return True
