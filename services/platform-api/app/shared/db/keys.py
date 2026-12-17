"""Human-readable keys (REQ-014, US-002, Q-03) allocated safely under concurrency."""

from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import InstrumentedAttribute, Session


def next_number(
    session: Session,
    number_column: InstrumentedAttribute[int],
    scope_column: InstrumentedAttribute[Any],
    scope_value: UUID,
    lock_name: str,
    *extra_filters: Any,
) -> int:
    """Next sequence number within a scope. A transaction-level advisory lock serialises
    allocation for the same scope, so two requests can never get the same number.
    ``extra_filters`` narrow the scope further (e.g. one sequence per item type); include
    them in ``lock_name`` too."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"{lock_name}:{scope_value}"},
    )
    current = session.scalar(
        select(func.coalesce(func.max(number_column), 0)).where(
            scope_column == scope_value, *extra_filters
        )
    )
    return int(current or 0) + 1


def format_key(prefix: str, number: int, width: int = 3) -> str:
    return f"{prefix}-{number:0{width}d}"
