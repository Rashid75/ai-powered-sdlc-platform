"""What other modules may ask the code-sources module.

`code_knowledge` gives the Requirement Analyst the parts of a project's code index most relevant
to a requirement: names, routes, entities and business-rule constants, each with its repository,
file, line and commit. References only: the index never held code, so neither does this.
Deterministic and read-only, no model call: only the top `limit` passages are returned, never the
whole index, and only from the current analysis of each connected repository of the SAME project.
"""

import re
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.modules.code_sources.models import Repository, Snapshot, Symbol

# Prefer what says most about behaviour when relevance ties.
_KIND_WEIGHT = {"rule": 4, "route": 3, "entity": 3, "class": 1, "function": 1}
_STOP = frozenset(
    [
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "will",
        "should",
        "must",
        "shall",
        "have",
        "when",
        "into",
        "able",
        "each",
        "user",
        "users",
        "system",
        "data",
        "page",
        "screen",
        "value",
        "values",
        "field",
        "fields",
    ]
)
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
MAX_CANDIDATES = 3000


def words(text: str) -> set[str]:
    """Lower-case words of four letters or more, splitting camelCase, snake_case and paths, with
    simple plural folding so "transfers" matches TRANSFER."""
    split = _CAMEL.sub(" ", text)
    out = set()
    for w in re.findall(r"[A-Za-z]{4,}", split):
        w = w.lower()
        if w in _STOP:
            continue
        out.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return out


def code_knowledge(
    session: Session, project_id: UUID, text: str, *, limit: int = 15
) -> dict[str, Any]:
    current: dict[UUID, tuple[Repository, Snapshot]] = {}
    for repo, snap in session.execute(
        select(Repository, Snapshot)
        .join(Snapshot, Snapshot.repository_id == Repository.id)
        .where(
            Repository.project_id == project_id,
            Repository.status == "connected",
            Snapshot.status == "completed",
            Snapshot.superseded_at.is_(None),
            Snapshot.details_purged_at.is_(None),
        )
        .order_by(Snapshot.created_at.desc())
    ):
        current.setdefault(repo.id, (repo, snap))
    repositories = [
        {
            "repository": repo.full_name,
            "branch": snap.ref,
            "commit_sha": snap.commit_sha,
            "symbols": sum((snap.index_stats or {}).get(k, 0) for k in _KIND_WEIGHT),
        }
        for repo, snap in current.values()
    ]
    mine = words(text)
    if not current or not mine:
        return {"repositories": repositories, "symbols_checked": 0, "passages": []}
    by_snapshot = {snap.id: (repo, snap) for repo, snap in current.values()}
    probes = sorted(mine, key=len, reverse=True)[:40]
    rows = session.scalars(
        select(Symbol)
        .where(
            Symbol.snapshot_id.in_(list(by_snapshot)),
            or_(
                *[Symbol.name.ilike(f"%{w}%") for w in probes],
                *[Symbol.detail.ilike(f"%{w}%") for w in probes],
            ),
        )
        .limit(MAX_CANDIDATES)
    ).all()
    scored: list[tuple[int, int, dict[str, Any]]] = []
    for s in rows:
        overlap = len(mine & words(f"{s.name} {s.detail or ''}"))
        if overlap == 0:
            continue
        repo, snap = by_snapshot[s.snapshot_id]
        what = f"{s.kind} {s.name}" + (f" = {s.detail}" if s.kind == "rule" else "")
        if s.kind in ("route", "entity") and s.detail and s.detail != s.name:
            what += f" ({s.detail})"
        scored.append(
            (
                overlap,
                _KIND_WEIGHT.get(s.kind, 0),
                {
                    "ref": f"{repo.full_name}:{s.path}#L{s.line}",
                    "kind": "code",
                    "symbol_kind": s.kind,
                    "text": f"{what}, in {s.path} line {s.line} ({s.language})"[:400],
                    "repository": repo.full_name,
                    "repository_id": str(repo.id),
                    "snapshot_id": str(snap.id),
                    "commit_sha": snap.commit_sha,
                    "path": s.path,
                    "line": s.line,
                    "relevance": overlap,
                },
            )
        )
    scored.sort(key=lambda t: (-t[0], -t[1], t[2]["ref"]))
    passages: list[dict[str, Any]] = []
    seen: set[str] = set()
    for _o, _w, p in scored:
        if p["ref"] in seen:
            continue
        seen.add(p["ref"])
        passages.append(p)
        if len(passages) >= limit:
            break
    return {"repositories": repositories, "symbols_checked": len(rows), "passages": passages}
