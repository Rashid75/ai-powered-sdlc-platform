from io import BytesIO
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    LongTable,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

from app.modules.exports.document import (
    Block,
    Bullets,
    Heading,
    Table,
    Text,
    contents_depth,
    cover_facts,
    overview,
    requirement_blocks,
    title,
)
from app.modules.exports.gather import Package
from app.modules.exports.text import clean, moment

INK, MUTED, LINE = HexColor("#1D2939"), HexColor("#667085"), HexColor("#D0D5DD")
GREEN, AMBER, SHADE = HexColor("#067647"), HexColor("#B54708"), HexColor("#F2F4F7")
MARGIN = 2 * cm
WIDTH = A4[0] - 2 * MARGIN
FONT, BOLD = "ExportSans", "ExportSans-Bold"

# The container image installs DejaVu; elsewhere ReportLab's own Vera covers Western European text.
_DEJAVU = Path("/usr/share/fonts/truetype/dejavu")
_VERA = Path(reportlab.__file__).parent / "fonts"


def _fonts() -> None:
    if FONT in pdfmetrics.getRegisteredFontNames():
        return
    found = (_DEJAVU / "DejaVuSans.ttf").exists()
    regular = _DEJAVU / "DejaVuSans.ttf" if found else _VERA / "Vera.ttf"
    bold = _DEJAVU / "DejaVuSans-Bold.ttf" if found else _VERA / "VeraBd.ttf"
    pdfmetrics.registerFont(TTFont(BOLD, str(bold)))
    pdfmetrics.registerFont(TTFont(FONT, str(regular)))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)


def _style(name: str, size: float, **options: Any) -> ParagraphStyle:
    base: dict[str, Any] = {
        "fontName": FONT,
        "fontSize": size,
        "leading": size * 1.4,
        "textColor": INK,
        "spaceAfter": 5,
        "alignment": TA_LEFT,
        # Long words (links, hashes) break instead of running off the page.
        "splitLongWords": 1,
    }
    return ParagraphStyle(name, **(base | options))


NORMAL = _style("Body", 9.5)
SMALL = _style("Muted", 8.5, textColor=MUTED)
NOTICE = _style("Notice", 8.5, textColor=AMBER)
CELL = _style("Cell", 8, spaceAfter=0)
HEAD = _style("CellHead", 8, fontName=BOLD, spaceAfter=0)
BULLET = _style("Bullet", 9.5, leftIndent=12, bulletIndent=2, spaceAfter=3)
HEADINGS = {
    1: _style("H1", 17, fontName=BOLD, spaceAfter=6),
    2: _style("H2", 12.5, fontName=BOLD, spaceBefore=12, spaceAfter=5, keepWithNext=1),
    3: _style("H3", 10, fontName=BOLD, spaceBefore=7, spaceAfter=3, keepWithNext=1),
}
CONTENTS = [
    _style("Contents1", 10, fontName=BOLD, spaceBefore=6, spaceAfter=0),
    _style("Contents2", 9, leftIndent=14, spaceAfter=0),
]


def _markup(text: str) -> str:
    return escape(clean(text)).replace("\n", "<br/>")


class _Mark(Flowable):
    """Draws nothing: tells the page furniture which requirement the page belongs to."""

    def __init__(self, name: str, mark: str) -> None:
        super().__init__()
        self.name, self.mark = name, mark

    def wrap(self, *_: Any) -> tuple[float, float]:
        return 0, 0

    def draw(self) -> None:
        self.canv.export_mark = (self.name, self.mark)  # type: ignore[attr-defined]


class _NumberedCanvas(Canvas):
    """Holds the pages back until the end, when "Page n of m" can be written."""

    package: Package
    export_mark: tuple[str, str]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._held: list[dict[str, Any]] = []

    def showPage(self) -> None:  # noqa: N802 (ReportLab's name)
        self._held.append(dict(self.__dict__))
        self._startPage()  # type: ignore[attr-defined]

    def save(self) -> None:
        for number, state in enumerate(self._held, start=1):
            self.__dict__.update(state)
            self._furniture(number, len(self._held))
            super().showPage()
        super().save()

    def _furniture(self, number: int, total: int) -> None:
        name, mark = self.export_mark
        top, bottom, right = A4[1] - 1.2 * cm, 1.1 * cm, A4[0] - MARGIN
        self.setFont(BOLD, 8)
        self.setFillColor(INK)
        self.drawString(MARGIN, top, self.package.classification)
        self.setFillColor(GREEN if mark == "APPROVED BASELINE" else AMBER)
        self.drawRightString(right, top, mark)
        self.setStrokeColor(LINE)
        self.setLineWidth(0.5)
        self.line(MARGIN, top - 5, right, top - 5)
        self.setFont(FONT, 7.5)
        self.setFillColor(MUTED)
        exported = moment(self.package.exported_at)
        self.drawString(MARGIN, bottom, f"{name[:70]}. Exported {exported}")
        self.drawRightString(right, bottom, f"Page {number} of {total}")


class _Template(BaseDocTemplate):
    contents_depth = 2

    def beforeDocument(self) -> None:  # noqa: N802 (ReportLab's name)
        self._headings = 0

    def afterFlowable(self, flowable: Any) -> None:  # noqa: N802 (ReportLab's name)
        level = {"H1": 0, "H2": 1}.get(getattr(getattr(flowable, "style", None), "name", ""))
        if level is None:
            return
        self._headings += 1
        key, text = f"h{self._headings}", flowable.getPlainText()
        self.canv.bookmarkPage(key)
        self.canv.addOutlineEntry(text, key, level, closed=level == 0)
        if level < self.contents_depth:
            self.notify("TOCEntry", (level, escape(text), self.page, key))


def _table(block: Table) -> list[Any]:
    rows = [[Paragraph(_markup(h), HEAD) for h in block.headers]]
    rows += [[Paragraph(_markup(c), CELL) for c in row] for row in block.rows]
    table = LongTable(
        rows,
        colWidths=[WIDTH * w / sum(block.widths) for w in block.widths],
        repeatRows=1,
        # A cell longer than a page continues on the next one.
        splitInRow=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SHADE),
                ("GRID", (0, 0), (-1, -1), 0.5, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return [table, Spacer(1, 8)]


def _flow(block: Block) -> list[Any]:
    match block:
        case Heading(level, text):
            return [Paragraph(_markup(text), HEADINGS[level])]
        case Text(text, style, lead):
            body = f"<b>{_markup(lead)}:</b> {_markup(text)}" if lead else _markup(text)
            return [Paragraph(body, {"muted": SMALL, "notice": NOTICE}.get(style, NORMAL))]
        case Bullets(items):
            return [
                Paragraph(f"<b>{_markup(k)}</b> {_markup(v)}", BULLET, bulletText="\u2022")
                for k, v in items
            ]
        case Table():
            return _table(block)


def write(package: Package) -> bytes:
    _fonts()
    out = BytesIO()
    doc = _Template(
        out,
        pagesize=A4,
        title=clean(title(package)),
        author=clean(package.exported_by),
        subject=f"{package.classification} | {package.mark}",
    )
    doc.contents_depth = contents_depth(package)
    frame = Frame(MARGIN, 1.8 * cm, WIDTH, A4[1] - 4 * cm, leftPadding=0, rightPadding=0, id="page")
    doc.addPageTemplates(PageTemplate(id="page", frames=[frame]))
    mark = _style(
        "CoverMark",
        12,
        fontName=BOLD,
        spaceAfter=14,
        textColor=GREEN if package.mark == "APPROVED BASELINE" else AMBER,
    )
    contents = TableOfContents(levelStyles=[*CONTENTS], dotsMinLevel=0)
    story: list[Any] = [
        _Mark(clean(title(package)), package.mark),
        Spacer(1, 5 * cm),
        Paragraph("Requirements document", _style("Kind", 10, textColor=MUTED)),
        Paragraph(_markup(title(package)), _style("Title", 24, fontName=BOLD, spaceAfter=10)),
        Paragraph(package.mark, mark),
        *(f for name, value in cover_facts(package) for f in _flow(Text(value, lead=name))),
        PageBreak(),
        Paragraph("Contents", _style("ContentsTitle", 17, fontName=BOLD, spaceAfter=8)),
        contents,
    ]
    if table := overview(package):
        story += [Spacer(1, 14), *_table(table)]
    for req in package.requirements:
        story += [PageBreak(), _Mark(f"{req.key} {req.label}", req.mark)]
        for block in requirement_blocks(req, package.sections):
            story += _flow(block)
    canvas = type("Canvas", (_NumberedCanvas,), {"package": package})
    doc.multiBuild(story, canvasmaker=canvas)
    return out.getvalue()
