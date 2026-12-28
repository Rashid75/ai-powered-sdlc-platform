from app.modules.exports.document import (
    Block,
    Bullets,
    Heading,
    Table,
    Text,
    cover_facts,
    overview,
    requirement_blocks,
    title,
)
from app.modules.exports.gather import Package
from app.modules.exports.text import clean


def _cell(text: str) -> str:
    return clean(text).replace("|", "\\|").replace("\n", "<br>")


def _block(block: Block) -> list[str]:
    match block:
        case Heading(level, text):
            return [f"{'#' * (level + 1)} {' '.join(clean(text).split())}"]
        case Text(text, style, lead):
            body = f"**{lead}:** {clean(text)}" if lead else clean(text)
            return [f"> {body}"] if style == "notice" else [body]
        case Bullets(items):
            lines = [f"- **{k}** {clean(v)}".replace("\n", "\n  ") for k, v in items]
            return ["\n".join(lines)]
        case Table(headers, rows, _):
            table = [headers, ["---"] * len(headers), *([_cell(c) for c in r] for r in rows)]
            return ["\n".join(f"| {' | '.join(line)} |" for line in table)]


def write(package: Package) -> bytes:
    parts = [
        f"# {title(package)}",
        f"**{package.classification} | {package.mark}**",
        "\n".join(f"- {name}: {value}" for name, value in cover_facts(package)),
    ]
    if table := overview(package):
        parts += _block(table)
    for req in package.requirements:
        for block in requirement_blocks(req, package.sections):
            parts += _block(block)
    return ("\n\n".join(parts) + "\n").encode("utf-8")
