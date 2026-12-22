from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.requirements.models import (
    Finding,
    ItemSource,
    QualityReport,
    Requirement,
    RequirementItem,
    RequirementVersion,
    TraceLink,
)


def get(session: Session, requirement_id: UUID) -> Requirement | None:
    """A live requirement; a deleted one counts as missing everywhere."""
    req = session.get(Requirement, requirement_id)
    return None if req is None or req.deleted_at is not None else req


def get_deleted(session: Session, requirement_id: UUID) -> Requirement | None:
    req = session.get(Requirement, requirement_id)
    return req if req is not None and req.deleted_at is not None else None


def list_deleted(session: Session, project_id: UUID) -> Sequence[Requirement]:
    return session.scalars(
        select(Requirement)
        .where(Requirement.project_id == project_id, Requirement.deleted_at.is_not(None))
        .order_by(Requirement.deleted_at.desc())
    ).all()


def list_for_project(
    session: Session,
    project_id: UUID,
    *,
    stage: str | None,
    status: str | None,
    requirement_type: str | None,
    owner_id: UUID | None,
    q: str | None,
    limit: int,
    offset: int,
) -> tuple[Sequence[Requirement], int, dict[str, int]]:
    base = select(Requirement).where(
        Requirement.project_id == project_id, Requirement.deleted_at.is_(None)
    )
    if stage:
        base = base.where(Requirement.stage == stage)
    if requirement_type:
        base = base.where(Requirement.requirement_type == requirement_type)
    if owner_id:
        base = base.where(Requirement.owner_id == owner_id)
    if q:
        like = f"%{q.lower()}%"
        base = base.where(
            or_(func.lower(Requirement.title).like(like), func.lower(Requirement.key).like(like))
        )
    sub = base.subquery()
    count_rows = session.execute(select(sub.c.status, func.count()).group_by(sub.c.status)).all()
    counts = {str(status_): int(n) for status_, n in count_rows}
    stmt = base.where(Requirement.status == status) if status else base
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(
        stmt.order_by(Requirement.number.desc()).limit(limit).offset(offset)
    ).all()
    return rows, total, counts


def items(
    session: Session,
    requirement_id: UUID,
    item_type: str | None = None,
    include_rejected: bool = True,
) -> Sequence[RequirementItem]:
    stmt = select(RequirementItem).where(RequirementItem.requirement_id == requirement_id)
    if item_type:
        stmt = stmt.where(RequirementItem.item_type == item_type)
    if not include_rejected:
        stmt = stmt.where(RequirementItem.confirmation_state != "rejected")
    return session.scalars(
        stmt.order_by(RequirementItem.item_type, RequirementItem.sort_order, RequirementItem.number)
    ).all()


def get_item(session: Session, item_id: UUID) -> RequirementItem | None:
    return session.get(RequirementItem, item_id)


def sources_for(session: Session, item_ids: Sequence[UUID]) -> dict[UUID, list[ItemSource]]:
    out: dict[UUID, list[ItemSource]] = {}
    if not item_ids:
        return out
    for src in session.scalars(
        select(ItemSource)
        .where(ItemSource.item_id.in_(list(item_ids)))
        .order_by(ItemSource.created_at)
    ):
        out.setdefault(src.item_id, []).append(src)
    return out


def item_counts(session: Session, requirement_ids: Sequence[UUID]) -> dict[UUID, dict[str, int]]:
    out: dict[UUID, dict[str, int]] = {}
    if not requirement_ids:
        return out
    rows = session.execute(
        select(RequirementItem.requirement_id, RequirementItem.item_type, func.count())
        .where(
            RequirementItem.requirement_id.in_(list(requirement_ids)),
            RequirementItem.confirmation_state != "rejected",
        )
        .group_by(RequirementItem.requirement_id, RequirementItem.item_type)
    ).all()
    for rid, itype, count in rows:
        out.setdefault(rid, {})[itype] = int(count)
    return out


def findings(session: Session, requirement_id: UUID) -> Sequence[Finding]:
    return session.scalars(
        select(Finding).where(Finding.requirement_id == requirement_id).order_by(Finding.created_at)
    ).all()


def versions(session: Session, requirement_id: UUID) -> Sequence[RequirementVersion]:
    return session.scalars(
        select(RequirementVersion)
        .where(RequirementVersion.requirement_id == requirement_id)
        .order_by(RequirementVersion.major.desc(), RequirementVersion.minor.desc())
    ).all()


def version_by_label(
    session: Session, requirement_id: UUID, label: str
) -> RequirementVersion | None:
    return session.scalar(
        select(RequirementVersion).where(
            RequirementVersion.requirement_id == requirement_id, RequirementVersion.label == label
        )
    )


def trace_links(session: Session, requirement_id: UUID) -> Sequence[TraceLink]:
    return session.scalars(
        select(TraceLink)
        .where(TraceLink.requirement_id == requirement_id)
        .order_by(TraceLink.created_at)
    ).all()


def quality_reports(session: Session, requirement_id: UUID) -> Sequence[QualityReport]:
    return session.scalars(
        select(QualityReport)
        .where(QualityReport.requirement_id == requirement_id)
        .order_by(QualityReport.created_at.desc())
    ).all()
