"""Small text helpers shared by the file writers."""

import re
from datetime import UTC, datetime
from typing import Any

_ACRONYMS = {"qa": "QA", "ux": "UX", "ai": "AI", "api": "API", "nfr": "NFR", "nfrs": "NFRs"}
# Characters XML 1.0 does not allow: Word and Excel refuse files that contain them.
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def clean(value: Any) -> str:
    text = "" if value is None else str(value)
    return _NOT_XML.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))


def humanize(code: Any) -> str:
    """``qa_engineer`` -> ``QA engineer``."""
    words = clean(code).replace("_", " ").split(" ")
    text = " ".join(_ACRONYMS.get(w, w) for w in words)
    return text[:1].upper() + text[1:]


def day(at: datetime | None) -> str:
    return f"{at.astimezone(UTC):%d %b %Y}" if at else ""


def moment(at: datetime | None) -> str:
    return f"{at.astimezone(UTC):%d %b %Y, %H:%M} UTC" if at else ""


def item_note(item: dict[str, Any]) -> str:
    """How far the item has come, when a reader must not take it as agreed."""
    return {"ai_suggestion": "AI suggestion, not confirmed", "draft": "Not confirmed yet"}.get(
        item.get("state", ""), ""
    )


def _part(body: dict[str, Any], name: str) -> str:
    """One part of a sentence, without the full stop its writer may have ended it with."""
    return clean(body.get(name)).strip().rstrip(".")


def titled(title: str, detail: str) -> str:
    """``Title: detail``, or the detail alone when it only repeats the title."""
    title, detail = clean(title).strip(), clean(detail).strip()
    if not detail or detail.rstrip(".") == title.rstrip("."):
        return title
    return f"{title.rstrip('.:')}: {detail}"


def item_detail(item: dict[str, Any]) -> str:
    """The item's body as one readable text."""
    body = item.get("body") or {}
    kind = item["type"]
    if kind == "user_story":
        return (
            f"As a {_part(body, 'as_a')}, I want {_part(body, 'i_want')}, "
            f"so that {_part(body, 'so_that')}."
        )
    if kind == "acceptance_criterion":
        return (
            f"Given {_part(body, 'given')}, when {_part(body, 'when')}, then {_part(body, 'then')}."
        )
    if kind == "nfr":
        return f"{humanize(body.get('category', ''))}. Target: {body.get('target', '')}"
    if kind == "edge_case":
        expected = body.get("expected_behaviour")
        return f"{body.get('scenario', '')}{f' Expected: {expected}' if expected else ''}"
    return str(body.get("detail") or "")
