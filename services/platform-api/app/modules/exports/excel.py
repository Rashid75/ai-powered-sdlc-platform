from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.cell.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.modules.exports.document import ITEM_SECTIONS, cover_facts, title
from app.modules.exports.gather import Package
from app.modules.exports.text import clean, day, humanize, item_detail, item_note

HEAD_FILL = PatternFill("solid", fgColor="F2F4F7")
# Excel's own limit for one cell.
MAX_CELL = 32_767
STATES = {"stakeholder_confirmed": "Confirmed", "approved": "Approved"}


class _Book:
    def __init__(self, package: Package) -> None:
        self.package = package
        self.book = Workbook(write_only=True)

    def cell(self, sheet: Any, value: Any, *, bold: bool = False) -> Any:
        cell: Any = WriteOnlyCell(sheet)
        if isinstance(value, int):
            cell.value = value
        else:
            cell.value = clean(value)[:MAX_CELL]
            # Always text: an answer that starts with "=" must not run as a formula.
            cell.data_type = "s"
        cell.font = Font(name="Calibri", size=11, bold=bold)
        cell.alignment = Alignment(vertical="top", wrap_text=True)
        return cell

    def sheet(self, name: str, columns: list[tuple[str, int]], rows: list[list[Any]]) -> None:
        sheet = self.book.create_sheet(name)
        for n, (_, width) in enumerate(columns, start=1):
            sheet.column_dimensions[get_column_letter(n)].width = width
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(rows) + 1}"
        # On paper the marks are on every page, and the heading row repeats.
        sheet.print_title_rows = "1:1"
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.oddHeader.left.text = self.package.classification
        sheet.oddHeader.right.text = self.package.mark
        sheet.oddFooter.right.text = "Page &P of &N"
        heads = [self.cell(sheet, head, bold=True) for head, _ in columns]
        for head in heads:
            head.fill = HEAD_FILL
        sheet.append(heads)
        for row in rows:
            sheet.append([self.cell(sheet, value) for value in row])


def _state(item: dict[str, Any]) -> str:
    return item_note(item) or STATES.get(item["state"], humanize(item["state"]))


def _sources(item: dict[str, Any]) -> str:
    return "; ".join(s["reference"] for s in item.get("sources", []))


def write(package: Package) -> bytes:
    out = _Book(package)
    reqs, sections = package.requirements, package.sections
    key = ("Requirement", 14)
    out.sheet(
        "Summary",
        [("Export", 24), ("Value", 70)],
        [
            ["Title", title(package)],
            ["State", package.mark],
            *([name, value] for name, value in cover_facts(package)),
            [
                "AI suggestions left out",
                sum(r.omitted_suggestions for r in reqs),
            ],
        ],
    )
    out.sheet(
        "Requirements",
        [
            key,
            ("Title", 36),
            ("Version", 10),
            ("State", 24),
            ("Type", 20),
            ("Priority", 11),
            ("Owner", 20),
            ("Description", 70),
            ("Business objective", 50),
            ("Target release", 16),
            ("Approved on", 14),
        ],
        [
            [
                r.key,
                r.title,
                r.label,
                r.mark.capitalize(),
                humanize(r.snapshot["requirement"]["requirement_type"]),
                humanize(r.snapshot["requirement"]["priority"]),
                r.owner,
                r.snapshot["requirement"]["description"],
                r.snapshot["requirement"].get("business_objective"),
                r.snapshot["requirement"].get("target_release"),
                day(r.version.approved_at),
            ]
            for r in reqs
        ],
    )
    out.sheet(
        "User stories",
        [
            key,
            ("Story", 12),
            ("Title", 36),
            ("As a", 22),
            ("I want", 45),
            ("So that", 45),
            ("Priority", 11),
            ("State", 24),
            ("Sources", 36),
        ],
        [
            [
                r.key,
                s["key"],
                s["title"],
                *((s.get("body") or {}).get(k) for k in ("as_a", "i_want", "so_that")),
                humanize(s.get("priority")),
                _state(s),
                _sources(s),
            ]
            for r in reqs
            for s in r.of_type("user_story")
        ],
    )
    out.sheet(
        "Acceptance criteria",
        [
            key,
            ("Story", 12),
            ("Criterion", 12),
            ("Title", 36),
            ("Given", 40),
            ("When", 40),
            ("Then", 40),
            ("State", 24),
        ],
        [
            [
                r.key,
                a.get("parent"),
                a["key"],
                a["title"],
                *((a.get("body") or {}).get(k) for k in ("given", "when", "then")),
                _state(a),
            ]
            for r in reqs
            for a in r.of_type("acceptance_criterion")
        ],
    )
    out.sheet(
        "Rules and constraints",
        [
            key,
            ("Kind", 24),
            ("Item", 12),
            ("Title", 50),
            ("Detail", 70),
            ("State", 24),
            ("Sources", 36),
        ],
        [
            [r.key, name, i["key"], i["title"], item_detail(i), _state(i), _sources(i)]
            for r in reqs
            for item_type, name in ITEM_SECTIONS
            if item_type != "user_story"
            for i in r.of_type(item_type)
        ],
    )
    if "answers" in sections:
        out.sheet(
            "Questions and answers",
            [
                key,
                ("Question", 12),
                ("Topic", 20),
                ("Asked", 55),
                ("Confirmed answer", 70),
                ("Answered by", 20),
                ("Confirmed by", 20),
                ("Confirmed on", 14),
            ],
            [
                [
                    r.key,
                    a["key"],
                    humanize(a["section"]),
                    a["question"],
                    a["answer"],
                    a["answered_by"],
                    a["confirmed_by"],
                    day(a["confirmed_at"]),
                ]
                for r in reqs
                for a in r.answers
            ],
        )
    if "decisions" in sections:
        out.sheet(
            "Decisions",
            [
                key,
                ("Decision", 12),
                ("Title", 36),
                ("What was decided", 60),
                ("Reason", 50),
                ("Conflict settled", 36),
                ("Decided by", 20),
                ("Decided on", 14),
            ],
            [
                [
                    r.key,
                    d["key"],
                    d["title"],
                    d["decision"],
                    d["rationale"],
                    d["conflict"],
                    d["decided_by"],
                    day(d["decided_at"]),
                ]
                for r in reqs
                for d in r.decisions
            ],
        )
    if "approvals" in sections:
        out.sheet(
            "Sign-offs",
            [
                key,
                ("Version", 10),
                ("Step", 12),
                ("Role", 22),
                ("Person", 22),
                ("Decision", 20),
                ("With MFA", 11),
                ("Date", 14),
                ("Comment", 60),
            ],
            [
                [
                    r.key,
                    r.label,
                    a["kind"],
                    humanize(a["role"]),
                    a["person"],
                    humanize(a["decision"]),
                    "Yes" if a["mfa_verified"] else "No",
                    day(a["decided_at"]),
                    a["comment"],
                ]
                for r in reqs
                for a in r.approvals
            ],
        )
    if "quality" in sections:
        rows: list[list[Any]] = []
        for r in reqs:
            if q := r.quality:
                rows.append([r.key, "Score", "Overall", q["score"], f"Checked on v{q['version']}"])
                rows += [
                    [r.key, "Score", humanize(d.get("name")), d.get("score", ""), d.get("comment")]
                    for d in q["dimensions"]
                ]
                rows += [
                    [r.key, "Issue", i.get("item_key"), humanize(i.get("severity")), i.get("text")]
                    for i in q["issues"]
                ]
            rows += [
                [r.key, "Open point", humanize(p["kind"]), humanize(p["severity"]), p["text"]]
                for p in r.open_points
            ]
        out.sheet(
            "Quality",
            [key, ("Kind", 14), ("About", 20), ("Score or severity", 18), ("Detail", 90)],
            rows,
        )
    if "changes" in sections:
        rows = []
        for r in reqs:
            c = r.changes or {}
            if not c.get("since"):
                continue
            since = f"v{c['since']}"
            rows += [[r.key, since, "Changed", humanize(f), ""] for f in c["details"]]
            rows += [[r.key, since, "Added", i["key"], i["title"]] for i in c["added"]]
            rows += [[r.key, since, "Changed", i["key"], i["to"]] for i in c["changed"]]
            rows += [[r.key, since, "Removed", i["key"], i["title"]] for i in c["removed"]]
        out.sheet(
            "Changes",
            [key, ("Since", 10), ("Change", 12), ("Item", 20), ("Title", 70)],
            rows,
        )
    book = BytesIO()
    out.book.save(book)
    return book.getvalue()
