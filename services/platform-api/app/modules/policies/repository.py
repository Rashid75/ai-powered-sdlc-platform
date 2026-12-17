from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.policies.models import Template


def get(session: Session, template_id: UUID) -> Template | None:
    return session.get(Template, template_id)


def list_active(session: Session) -> Sequence[Template]:
    return session.scalars(
        select(Template).where(Template.is_active.is_(True)).order_by(Template.name)
    ).all()


def versions(session: Session, code: str) -> Sequence[Template]:
    return session.scalars(
        select(Template).where(Template.code == code).order_by(Template.version.desc())
    ).all()


def max_version(session: Session, code: str) -> int:
    return int(session.scalar(select(func.max(Template.version)).where(Template.code == code)) or 0)


def active_for_type(session: Session, requirement_type: str) -> Template | None:
    return session.scalar(
        select(Template)
        .where(Template.requirement_type == requirement_type, Template.is_active.is_(True))
        .order_by(Template.version.desc())
        .limit(1)
    )
