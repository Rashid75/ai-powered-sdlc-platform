"""The export as a sequence of blocks. Word, PDF and Markdown draw the same blocks, so the three
always say the same thing."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

from app.modules.exports.gather import ExportedRequirement, Package
from app.modules.exports.text import clean, day, humanize, item_detail, item_note, moment, titled

ITEM_SECTIONS = (
    ("business_rule", "Business rules"),
    ("functional_requirement", "Functional requirements"),
    ("user_story", "User stories"),
    ("nfr", "Non-functional requirements"),
    ("constraint", "Constraints"),
    ("edge_case", "Edge cases"),
    ("assumption", "Assumptions"),
)


@dataclass(frozen=True)
class Heading:
    level: Literal[1, 2, 3]
    text: str


@dataclass(frozen=True)
class Text:
    text: str
    style: Literal["normal", "muted", "notice"] = "normal"
    # Set in bold before the text.
    lead: str = ""


@dataclass(frozen=True)
class Bullets:
    # (bold lead, text)
    items: list[tuple[str, str]]


@dataclass(frozen=True)
class Table:
    headers: list[str]
    rows: list[list[str]]
    # Relative column widths.
    widths: list[int]


Block = Heading | Text | Bullets | Table


def title(package: Package) -> str:
    one = package.single
    return f"{one.key} {one.title}" if one else f"{package.project.name}: requirements"


def cover_facts(package: Package) -> list[tuple[str, str]]:
    one = package.single
    facts = [("Project", f"{package.project.name} ({package.project.key})")]
    if one:
        facts += [("Version", f"{one.label}, {one.mark.lower()}")]
        if one.is_baseline:
            facts += [("Approved on", day(one.version.approved_at))]
    else:
        facts += [("Requirements", str(len(package.requirements)))]
    return [
        *facts,
        ("Data level", humanize(package.project.data_classification)),
        ("Exported by", package.exported_by),
        ("Exported on", moment(package.exported_at)),
    ]


def contents_depth(package: Package) -> int:
    """One requirement lists its sections; several list the requirements only, to stay short."""
    return 2 if package.single else 1


def overview(package: Package) -> Table | None:
    """The list of requirements, when there are several."""
    if package.single:
        return None
    return Table(
        ["Key", "Requirement", "Version", "State", "Priority", "Owner"],
        [
            [r.key, r.title, r.label, r.mark.capitalize(), humanize(r.summary.priority), r.owner]
            for r in package.requirements
        ],
        [10, 34, 9, 21, 11, 15],
    )


def _items(req: ExportedRequirement) -> Iterator[Block]:
    def lead(item: dict[str, Any]) -> str:
        note = item_note(item)
        return f"{item['key']}{f' [{note}]' if note else ''}"

    def criteria(items: list[dict[str, Any]]) -> Bullets:
        return Bullets([(lead(ac), titled(ac["title"], item_detail(ac))) for ac in items])

    for item_type, name in ITEM_SECTIONS:
        group = req.of_type(item_type)
        if not group:
            continue
        yield Heading(2, name)
        if item_type != "user_story":
            yield Bullets([(lead(i), titled(i["title"], item_detail(i))) for i in group])
            continue
        for story in group:
            yield Heading(3, f"{lead(story)} {story['title']}")
            yield Text(item_detail(story))
            if found := req.criteria_of(story["key"]):
                yield Text("Acceptance criteria", "muted")
                yield criteria(found)
    if loose := req.loose_criteria():
        yield Heading(2, "Other acceptance criteria")
        yield criteria(loose)


def _changes(req: ExportedRequirement) -> Iterator[Block]:
    c = req.changes or {}
    if not c.get("since"):
        yield Text("This is the first version; there is no earlier approved version.", "muted")
        return
    if c["reason"]:
        yield Text(c["reason"], lead="Reason")
    lines = [("Changed", f"{humanize(f)} of the requirement") for f in c["details"]]
    lines += [("Added", f"{i['key']} {i['title']}") for i in c["added"]]
    for i in c["changed"]:
        was = f" (was: {i['from']})" if i["from"] != i["to"] else ""
        lines.append(("Changed", f"{i['key']} {i['to']}{was}"))
    lines += [("Removed", f"{i['key']} {i['title']}") for i in c["removed"]]
    yield Bullets(lines) if lines else Text(f"Nothing changed since v{c['since']}.", "muted")


def _quality(req: ExportedRequirement) -> Iterator[Block]:
    q = req.quality
    if q:
        yield Text(
            f"{q['score']} out of 100, checked on v{q['version']} on {day(q['checked_at'])}",
            lead="Quality score",
        )
        yield Table(
            ["Area", "Score", "Comment"],
            [
                [humanize(d.get("name")), str(d.get("score", "")), clean(d.get("comment"))]
                for d in q["dimensions"]
            ],
            [20, 10, 70],
        )
        if q["issues"]:
            yield Text("Points raised by the quality check", "muted")
            yield Bullets(
                [
                    (
                        " ".join(filter(None, [humanize(i.get("severity")), i.get("item_key")])),
                        clean(i.get("text")),
                    )
                    for i in q["issues"]
                ]
            )
    else:
        yield Text("No quality check has been run.", "muted")
    if req.open_points:
        yield Text("Gaps and risks still open", "muted")
        yield Bullets(
            [
                (
                    f"{humanize(p['kind'])}, {p['severity']}",
                    p["text"]
                    if p["text"].startswith(p["title"])
                    else titled(p["title"], p["text"]),
                )
                for p in req.open_points
            ]
        )


def requirement_blocks(req: ExportedRequirement, sections: frozenset[str]) -> Iterator[Block]:
    detail = req.snapshot["requirement"]
    yield Heading(1, f"{req.key} {req.title}")
    facts = [
        f"{req.label}, {req.mark.lower()}",
        f"Type: {humanize(detail['requirement_type'])}",
        f"Priority: {humanize(detail['priority'])}",
        f"Owner: {req.owner}",
    ]
    if detail.get("target_release"):
        facts.append(f"Target release: {detail['target_release']}")
    yield Text(" | ".join(facts), "muted")
    if req.omitted_suggestions:
        n = req.omitted_suggestions
        yield Text(
            f"{n} AI {'suggestion' if n == 1 else 'suggestions'} not confirmed by a person "
            f"{'is' if n == 1 else 'are'} left out of this export.",
            "notice",
        )
    yield Heading(2, "Description")
    yield Text(detail["description"])
    if detail.get("business_objective"):
        yield Heading(2, "Business objective")
        yield Text(detail["business_objective"])
    yield from _items(req)
    if "answers" in sections:
        yield Heading(2, "Confirmed answers")
        if not req.answers:
            yield Text("No answers have been confirmed.", "muted")
        for a in req.answers:
            yield Heading(3, f"{a['key']} {a['question']}")
            yield Text(a["answer"])
            on = f" on {day(a['confirmed_at'])}" if a["confirmed_at"] else ""
            by = f"Answered by {a['answered_by']}; confirmed by {a['confirmed_by']}{on}"
            yield Text(by, "muted")
    if "decisions" in sections:
        yield Heading(2, "Decisions")
        if not req.decisions:
            yield Text("No decisions have been recorded.", "muted")
        for d in req.decisions:
            yield Heading(3, f"{d['key']} {d['title']}")
            yield Text(d["decision"])
            if d["rationale"]:
                yield Text(d["rationale"], lead="Reason")
            if d["conflict"] and d["conflict"] != d["title"]:
                yield Text(d["conflict"], lead="Conflict settled")
            yield Text(f"Decided by {d['decided_by']} on {day(d['decided_at'])}", "muted")
    if "approvals" in sections:
        yield Heading(2, "Reviews and sign-offs")
        if req.approvals:
            yield Table(
                ["Step", "Role", "Person", "Decision", "Date", "Comment"],
                [
                    [
                        a["kind"],
                        humanize(a["role"]),
                        a["person"],
                        humanize(a["decision"]) + (" (MFA)" if a["mfa_verified"] else ""),
                        day(a["decided_at"]),
                        clean(a["comment"]),
                    ]
                    for a in req.approvals
                ],
                [11, 17, 17, 17, 13, 25],
            )
        else:
            yield Text("No reviews or sign-offs yet.", "muted")
        if req.is_baseline:
            yield Text(req.version.content_hash, "muted", lead="Content hash of this baseline")
    if "quality" in sections:
        yield Heading(2, "Quality and open points")
        yield from _quality(req)
    if "changes" in sections:
        since = (req.changes or {}).get("since")
        yield Heading(2, f"Changes since v{since}" if since else "Changes")
        yield from _changes(req)
