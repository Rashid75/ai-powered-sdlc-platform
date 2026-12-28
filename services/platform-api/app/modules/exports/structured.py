import json
from typing import Any

from app.modules.exports.gather import ExportedRequirement, Package


def _requirement(req: ExportedRequirement, sections: frozenset[str]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "format": "ai-sdlc.requirement-spec/v1",
        "version": req.version.label,
        "status": req.version.status,
        "mark": req.mark,
        "content_hash": req.version.content_hash if req.is_baseline else None,
        "owner": req.owner,
        "omitted_ai_suggestions": req.omitted_suggestions,
        **req.snapshot,
    }
    if "quality" in sections:
        out |= {"quality": req.quality, "open_points": req.open_points}
    for name in ("answers", "decisions", "approvals", "changes"):
        if name in sections:
            out[name] = getattr(req, name)
    return out


def write(package: Package) -> bytes:
    """One requirement keeps the shape tools already read; several are wrapped in a set."""
    about = {
        "project": {"key": package.project.key, "name": package.project.name},
        "data_level": package.project.data_classification,
        "exported_by": package.exported_by,
        "exported_at": package.exported_at,
    }
    reqs = [_requirement(r, package.sections) for r in package.requirements]
    body = (
        {**reqs[0], **about}
        if len(reqs) == 1
        else {"format": "ai-sdlc.requirement-set/v1", **about, "requirements": reqs}
    )
    text = json.dumps(body, indent=2, ensure_ascii=False, default=lambda v: v.isoformat())
    return text.encode("utf-8")
