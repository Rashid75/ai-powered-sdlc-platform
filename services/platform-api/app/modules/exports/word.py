from io import BytesIO
from typing import Any

from docx import Document
from docx.document import Document as WordDocument
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_BREAK, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.section import Section
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph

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

INK = RGBColor(0x1D, 0x29, 0x39)
MUTED = RGBColor(0x66, 0x70, 0x85)
GREEN = RGBColor(0x06, 0x76, 0x47)
AMBER = RGBColor(0xB5, 0x47, 0x08)
PAGE_WIDTH = Cm(21)
MARGIN = Cm(2)
TEXT_WIDTH = PAGE_WIDTH - 2 * MARGIN


def mark_color(mark: str) -> RGBColor:
    return GREEN if mark == "APPROVED BASELINE" else AMBER


def _element(tag: str, **attributes: str) -> Any:
    element = OxmlElement(tag)
    for name, value in attributes.items():
        element.set(qn(f"w:{name}"), value)
    return element


def _field(paragraph: Paragraph, code: str) -> None:
    """A Word field such as the page number."""
    for part in ("begin", "code", "end"):
        run = paragraph.add_run()
        run.font.size, run.font.color.rgb = Pt(8), MUTED
        if part == "code":
            instruction = _element("w:instrText")
            instruction.text = code
            run._r.append(instruction)
        else:
            run._r.append(_element("w:fldChar", fldCharType=part))


def _bookmark(paragraph: Paragraph, name: str, number: int) -> None:
    paragraph._p.insert(1, _element("w:bookmarkStart", id=str(number), name=name))
    paragraph._p.append(_element("w:bookmarkEnd", id=str(number)))


def _link(paragraph: Paragraph, text: str, bookmark: str) -> None:
    link = _element("w:hyperlink", anchor=bookmark, history="1")
    run = paragraph.add_run(text)
    link.append(run._r)
    paragraph._p.append(link)


def _shade(cell: Any, fill: str) -> None:
    cell._tc.get_or_add_tcPr().append(_element("w:shd", val="clear", color="auto", fill=fill))


def _styles(doc: WordDocument) -> None:
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(10.5)
    normal.paragraph_format.space_after = Pt(6)
    for name, size, before in (("Heading 1", 18, 0), ("Heading 2", 13, 14), ("Heading 3", 11, 10)):
        style = doc.styles[name]
        style.font.name, style.font.size, style.font.color.rgb = "Calibri", Pt(size), INK
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for theme in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            fonts.attrib.pop(qn(f"w:{theme}"), None)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(4)


def _header_footer(section: Section, package: Package, name: str, mark: str) -> None:
    section.header.is_linked_to_previous = section.footer.is_linked_to_previous = False
    for part in (section.header, section.footer):
        tabs = part.paragraphs[0].paragraph_format.tab_stops
        tabs.add_tab_stop(TEXT_WIDTH, WD_TAB_ALIGNMENT.RIGHT)
        part.paragraphs[0].style = "Normal"
    top = section.header.paragraphs[0]
    for text, color in ((package.classification, INK), (f"\t{mark}", mark_color(mark))):
        run = top.add_run(text)
        run.bold, run.font.size, run.font.color.rgb = True, Pt(9), color
    bottom = section.footer.paragraphs[0]
    run = bottom.add_run(f"{name}. Exported {moment(package.exported_at)}\tPage ")
    run.font.size, run.font.color.rgb = Pt(8), MUTED
    _field(bottom, "PAGE")
    of = bottom.add_run(" of ")
    of.font.size, of.font.color.rgb = Pt(8), MUTED
    _field(bottom, "NUMPAGES")


def _table(doc: WordDocument, block: Table) -> None:
    table = doc.add_table(rows=1, cols=len(block.headers), style="Table Grid")
    table.autofit = False
    widths = [round(TEXT_WIDTH * w / sum(block.widths)) for w in block.widths]
    for column, width in zip(table.columns, widths, strict=True):
        column.width = width
    # The heading row repeats on every page the table runs over.
    table.rows[0]._tr.get_or_add_trPr().append(_element("w:tblHeader"))
    for n, row in enumerate([block.headers, *block.rows]):
        cells = table.rows[0].cells if n == 0 else table.add_row().cells
        for cell, text, width in zip(cells, row, widths, strict=True):
            cell.width = width
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(2)
            run = paragraph.add_run(clean(text))
            run.font.size, run.bold = Pt(9), n == 0
            if n == 0:
                _shade(cell, "F2F4F7")
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _add(doc: WordDocument, block: Block) -> Paragraph | None:
    match block:
        case Heading(level, text):
            heading: Paragraph = doc.add_heading(clean(text), level)
            return heading
        case Text(text, style, lead):
            paragraph = doc.add_paragraph()
            if lead:
                paragraph.add_run(f"{lead}: ").bold = True
            run = paragraph.add_run(clean(text))
            if style != "normal":
                run.font.size = Pt(9.5)
                run.font.color.rgb = MUTED if style == "muted" else AMBER
            return paragraph
        case Bullets(items):
            for lead, text in items:
                paragraph = doc.add_paragraph(style="List Bullet")
                paragraph.paragraph_format.space_after = Pt(3)
                paragraph.add_run(f"{clean(lead)} ").bold = True
                paragraph.add_run(clean(text))
        case Table():
            _table(doc, block)
    return None


def write(package: Package) -> bytes:
    doc = Document()
    _styles(doc)
    doc.core_properties.title = clean(title(package))
    doc.core_properties.author = clean(package.exported_by)
    doc.core_properties.comments = f"{package.classification} | {package.mark}"
    first = doc.sections[0]
    first.page_width, first.page_height = PAGE_WIDTH, Cm(29.7)
    first.left_margin = first.right_margin = MARGIN
    _header_footer(first, package, clean(title(package)), package.mark)

    # Cover
    doc.add_paragraph().paragraph_format.space_after = Pt(90)
    kind = doc.add_paragraph()
    kind.add_run("Requirements document").font.color.rgb = MUTED
    name = doc.add_paragraph()
    run = name.add_run(clean(title(package)))
    run.bold, run.font.size, run.font.color.rgb = True, Pt(26), INK
    mark = doc.add_paragraph()
    run = mark.add_run(package.mark)
    run.bold, run.font.size, run.font.color.rgb = True, Pt(13), mark_color(package.mark)
    for label, value in cover_facts(package):
        _add(doc, Text(value, lead=label))
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # Contents: links written now, so Word does not ask to update fields when the file opens.
    contents = doc.add_paragraph()
    run = contents.add_run("Contents")
    run.bold, run.font.size, run.font.color.rgb = True, Pt(18), INK
    depth = contents_depth(package)
    blocks = [list(requirement_blocks(r, package.sections)) for r in package.requirements]
    number = 0
    for group in blocks:
        for block in group:
            if isinstance(block, Heading) and block.level <= depth:
                number += 1
                entry = doc.add_paragraph()
                entry.paragraph_format.space_after = Pt(2)
                entry.paragraph_format.left_indent = Cm(0.8 * (block.level - 1))
                _link(entry, clean(block.text), f"section_{number}")
                if block.level == 1:
                    entry.paragraph_format.space_before = Pt(6)
    if table := overview(package):
        doc.add_paragraph()
        _table(doc, table)

    number = 0
    for req, group in zip(package.requirements, blocks, strict=True):
        section = doc.add_section(WD_SECTION.NEW_PAGE)
        _header_footer(section, package, f"{req.key} {req.label}", req.mark)
        for block in group:
            paragraph = _add(doc, block)
            if isinstance(block, Heading) and block.level <= depth and paragraph is not None:
                number += 1
                _bookmark(paragraph, f"section_{number}", number)
    out = BytesIO()
    doc.save(out)
    return out.getvalue()
