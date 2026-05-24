"""Content-type detector + high-risk classifier."""
from __future__ import annotations
import re
from .types import ContentType

_JSON   = re.compile(r'^\s*[\[{]')
_DIFF   = re.compile(r'^diff --git |^--- a/|^\+\+\+ b/', re.M)
_LOG_TS = re.compile(r'^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}|^\[\d{2}:\d{2}:\d{2}\]', re.M)
_TEST   = re.compile(r'\.\.\. (ok|FAILED)|test result:|pytest|cargo test|PASSED\s*\[.*%\]|passed in \d', re.I)
_CODE   = re.compile(r'^(def |class |import |from |fn |pub |let |const |function |async )', re.M)
_MD     = re.compile(r'^#{1,6} |\*\*[^*]+\*\*|^\s*[-*]\s', re.M)
_GIT_ST = re.compile(r'^(On branch|Your branch|Changes (not staged|to be committed)|Untracked files)', re.M)

_HIGH_RISK = re.compile(
    r'at [\w$.]+\(.*:\d+\)|'            # stack trace (Java/Kotlin/Scala)
    r'Traceback \(most recent call last\)|'
    r'(CREATE|ALTER|DROP) TABLE|'        # migrations
    r'-----BEGIN (RSA |EC )?PRIVATE KEY|'
    r'sk-[a-zA-Z0-9]{20,}|'             # API keys
    r'ghp_[a-zA-Z0-9]{36}|'
    r'AKIA[A-Z0-9]{16}',
)


def detect(text: str) -> ContentType:
    s = text[:4096]
    if _JSON.match(s):                              return ContentType.Json
    if _DIFF.search(s):                             return ContentType.Diff
    if len(_TEST.findall(s)) >= 2:                  return ContentType.TestOutput
    if len(_LOG_TS.findall(s)) >= 3:                return ContentType.Log
    if _GIT_ST.search(s):                           return ContentType.PlainText  # handled by git_status_compact
    if len(_CODE.findall(s)) >= 2:                  return ContentType.Code
    if len(_MD.findall(s)) >= 3:                    return ContentType.Markdown
    return ContentType.PlainText


def is_high_risk(text: str) -> bool:
    return bool(_HIGH_RISK.search(text[:2048]))
