"""Secret and financial-identifier redaction for stored source code.

Every kept file passes through here before it is stored, so neither the database nor any later
AI call sees the value. Each finding is replaced with ``[REDACTED:<kind>]``; only the kinds and
counts are recorded, never the values. Pattern-based scanning reduces risk, it does not remove it:
the rules are reviewed by the security team (see docs/implementation/code-sources.md)."""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----", re.DOTALL
)
# Whole-token secrets with a recognisable shape.
_TOKENS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("slack_token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{32,}")),
    ("stripe_key", re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{20,}")),
    ("azure_storage_key", re.compile(r"AccountKey=[A-Za-z0-9+/=]{40,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
)
# user:password@ inside a URL / connection string: only the password is replaced.
_URL_PASSWORD = re.compile(r"(?P<pre>\b[a-zA-Z][a-zA-Z0-9+.\-]*://[^:/\s@\"']+:)[^@\s/\"']+(?=@)")
# password = "value", apiKey: 'value' ...: only the quoted value is replaced.
_ASSIGNMENT = re.compile(
    r"(?P<pre>(?i:\b[\w.\-]*(?:password|passwd|pwd|secret|api[_\-]?key|access[_\-]?key|"
    r"access[_\-]?token|auth[_\-]?token|client[_\-]?secret|private[_\-]?key|"
    r"connection[_\-]?string)[\w\-]*)\"?'?\s*[:=]\s*(?P<q>[\"']))"
    r"(?P<value>[^\"'\s]{6,})(?P=q)"
)
_PLACEHOLDER = re.compile(
    r"^(?:\$\{.*\}|\{\{.*\}\}|<.*>|%\(.*\)s|changeme|change_me|example|xxx+|\*+|"
    r"your[_\-].*|process\.env\..*|os\.environ.*|null|none|true|false)$",
    re.IGNORECASE,
)
# Financial identifiers of the region (never needed to understand code).
_IBAN = re.compile(r"\b(?:SA\d{22}|AE\d{21}|BH\d{2}[A-Z]{4}[A-Z0-9]{14})\b")
_EMIRATES_ID = re.compile(r"\b784-?\d{4}-?\d{7}-?\d\b")
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


@dataclass
class Result:
    text: str
    found: Counter[str] = field(default_factory=Counter)

    @property
    def count(self) -> int:
        return sum(self.found.values())


def redact(text: str) -> Result:
    found: Counter[str] = Counter()

    def mark(kind: str) -> str:
        found[kind] += 1
        return f"[REDACTED:{kind}]"

    def whole(kind: str) -> Callable[[re.Match[str]], str]:
        return lambda _m: mark(kind)

    text = _PRIVATE_KEY.sub(whole("private_key"), text)
    for kind, pattern in _TOKENS:
        text = pattern.sub(whole(kind), text)
    text = _URL_PASSWORD.sub(lambda m: m.group("pre") + mark("url_password"), text)

    def assignment(m: re.Match[str]) -> str:
        value = m.group("value")
        if value.startswith("[REDACTED:") or _PLACEHOLDER.match(value):
            return m.group(0)
        return f"{m.group('pre')}{mark('assigned_secret')}{m.group('q')}"

    text = _ASSIGNMENT.sub(assignment, text)
    text = _IBAN.sub(whole("iban"), text)
    text = _EMIRATES_ID.sub(whole("national_id"), text)

    def card(m: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits) and len(set(digits)) > 1:
            return mark("card_number")
        return m.group(0)

    text = _CARD.sub(card, text)
    return Result(text, found)
