"""Safe text extraction. Files are parsed, never executed: no macros, no external entities, no
embedded objects. File type is decided by content (magic bytes), not by name or browser header."""

import io
import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time

from app.core.errors import ValidationFailedError

MAX_PAGES = 300
MAX_STATEMENTS = 400
# Excel: a workbook is read row by row, within these limits.
MAX_SHEETS = 20
MAX_ROWS = 2000
MAX_COLUMNS = 30
# A 10 MB upload may not unpack to more than this (protects against zip bombs).
MAX_UNPACKED_BYTES = 100 * 1024 * 1024
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@dataclass
class Block:
    text: str
    page: int | None
    section: str | None


def sniff(data: bytes, filename: str) -> str:
    name = filename.lower()
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"PK\x03\x04") and name.endswith(".docx"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
        except zipfile.BadZipFile as exc:
            raise ValidationFailedError("The DOCX file is damaged") from exc
        if "word/document.xml" not in names:
            raise ValidationFailedError("The file is not a Word document")
        if any(n.lower().endswith("vbaproject.bin") for n in names):
            raise ValidationFailedError("Documents with macros are not accepted")
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if data.startswith(b"PK\x03\x04") and name.endswith(".xlsx"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                infos = z.infolist()
        except zipfile.BadZipFile as exc:
            raise ValidationFailedError("The XLSX file is damaged") from exc
        names = {i.filename.lower() for i in infos}
        if "xl/workbook.xml" not in names:
            raise ValidationFailedError("The file is not an Excel workbook")
        if any(n.endswith("vbaproject.bin") for n in names):
            raise ValidationFailedError("Workbooks with macros are not accepted")
        if any(n.startswith("xl/externallinks/") for n in names):
            raise ValidationFailedError("Workbooks linked to other files are not accepted")
        if sum(i.file_size for i in infos) > MAX_UNPACKED_BYTES:
            raise ValidationFailedError("The workbook is too large once unpacked")
        return XLSX
    if name.endswith((".txt", ".md")):
        if b"\x00" in data[:4096]:
            raise ValidationFailedError("The text file contains binary data")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationFailedError("Text files must be UTF-8") from exc
        return "text/markdown" if name.endswith(".md") else "text/plain"
    raise ValidationFailedError("Only PDF, DOCX, XLSX, TXT and MD files are accepted")


def blocks(data: bytes, content_type: str) -> tuple[list[Block], int | None]:
    if content_type == "application/pdf":
        return _pdf(data)
    if content_type.endswith("wordprocessingml.document"):
        return _docx(data), None
    if content_type == XLSX:
        return _xlsx(data)
    return _text(data.decode("utf-8")), None


def _pdf(data: bytes) -> tuple[list[Block], int]:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValidationFailedError("Password-protected PDFs are not accepted")
        if len(reader.pages) > MAX_PAGES:
            raise ValidationFailedError(f"PDFs are limited to {MAX_PAGES} pages")
        out: list[Block] = []
        section = None
        for number, page in enumerate(reader.pages, start=1):
            for line in (page.extract_text() or "").splitlines():
                line = line.strip()
                if _is_heading(line):
                    section = line[:200]
                elif line:
                    out.append(Block(line, number, section))
        return _merge(out), len(reader.pages)
    except PdfReadError as exc:
        raise ValidationFailedError("The PDF could not be read") from exc


def _docx(data: bytes) -> list[Block]:
    import docx

    document = docx.Document(io.BytesIO(data))
    out: list[Block] = []
    section = None
    for p in document.paragraphs:
        text = p.text.strip()
        if not text:
            continue
        style = (p.style.name if p.style is not None else "") or ""
        if style.lower().startswith("heading") or style.lower() == "title":
            section = text[:200]
        else:
            out.append(Block(text, None, section))
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                out.append(Block(" | ".join(dict.fromkeys(cells)), None, section))
    return out


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time() else value.isoformat(" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return " ".join(str(value).split())


def _xlsx(data: bytes) -> tuple[list[Block], None]:
    """One block per row of each visible sheet: 'Header: value; Header: value', with the sheet and
    row number as its section, so every statement points back to its cell row. The first non-empty
    row of a sheet is its header. Opened read-only with cached values only: formulas, macros and
    links are never evaluated or followed."""
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl raises many types for a malformed file
        raise ValidationFailedError("The Excel workbook could not be read") from exc
    try:
        sheets = [ws for ws in workbook.worksheets if ws.sheet_state == "visible"]
        if len(sheets) > MAX_SHEETS:
            raise ValidationFailedError(f"Workbooks are limited to {MAX_SHEETS} sheets")
        out: list[Block] = []
        rows_read = 0
        for ws in sheets:
            header: list[str] | None = None
            for number, row in enumerate(
                ws.iter_rows(max_col=MAX_COLUMNS, values_only=True), start=1
            ):
                cells = [_cell(v) for v in row]
                if not any(cells):
                    continue
                rows_read += 1
                if rows_read > MAX_ROWS:
                    raise ValidationFailedError(f"Workbooks are limited to {MAX_ROWS} rows")
                if header is None:
                    header = [c or f"Column {i}" for i, c in enumerate(cells, start=1)]
                    continue
                pairs = [
                    f"{header[i] if i < len(header) else f'Column {i + 1}'}: {c}"
                    for i, c in enumerate(cells)
                    if c
                ]
                text = "; ".join(pairs)
                if not text.endswith((".", "!", "?")):
                    text += "."
                out.append(Block(text, None, f"{ws.title}, row {number}"[:200]))
        return out, None
    finally:
        workbook.close()


def _text(text: str) -> list[Block]:
    out: list[Block] = []
    section = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#"):
            section = line.lstrip("#").strip()[:200]
        elif line:
            out.append(Block(line.lstrip("-*• ").strip(), None, section))
    return _merge(out)


def _is_heading(line: str) -> bool:
    return bool(re.match(r"^(\d+(\.\d+)*\.?\s+)[A-Z][^.]{2,80}$", line)) or (
        line.isupper() and 3 < len(line) < 80
    )


def _merge(lines: list[Block]) -> list[Block]:
    """Join wrapped lines into sentences within the same page and section."""
    out: list[Block] = []
    for b in lines:
        if (
            out
            and out[-1].page == b.page
            and out[-1].section == b.section
            and not re.search(r"[.!?:;]$", out[-1].text)
            and b.text[:1].islower()
        ):
            out[-1].text = f"{out[-1].text} {b.text}"
        else:
            out.append(Block(b.text, b.page, b.section))
    return out


def classify(text: str) -> tuple[str, float]:
    low = text.lower()
    if re.search(r"\bas an? .+\bi (want|need)\b", low):
        return "user_story", 0.85
    if re.search(r"\bgiven\b.+\bwhen\b.+\bthen\b", low):
        return "acceptance_criterion", 0.8
    if re.search(r"\b(assum|presum)", low):
        return "assumption", 0.75
    if re.search(
        r"(\d+\s*(ms|seconds?|minutes?|%|tps|rps)|uptime|availability|latency|encrypt)", low
    ):
        return "nfr", 0.7
    if re.search(r"\b(regulat|law|circular|pdpl|sama|cbuae|cbb)\b", low):
        return "constraint", 0.65
    if re.search(r"\b(must|shall|cannot|must not|only|never|required)\b", low):
        return "business_rule", 0.7
    if re.search(r"\b(should|will|can|allow|enable|support)\b", low):
        return "functional_requirement", 0.55
    return "functional_requirement", 0.3


def statements(found: list[Block]) -> list[dict[str, object]]:
    out = []
    for b in found:
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", b.text):
            sentence = sentence.strip()
            if len(sentence) < 15:
                continue
            kind, confidence = classify(sentence)
            out.append(
                {
                    "text": sentence[:2000],
                    "page": b.page,
                    "section": b.section,
                    "suggested_type": kind,
                    "confidence": confidence,
                }
            )
            if len(out) >= MAX_STATEMENTS:
                return out
    return out
