"""Deleting a project: soft, closed to everyone, audited, restorable by an administrator."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditEvent
from tests.factories import as_user, make_team

pytestmark = pytest.mark.db

P = "/api/v1/projects"
PM = as_user("pm@example.test")
BA = as_user("ba@example.test")
ADMIN = as_user("admin@example.test")
REASON = {"confirm_key": "CBP", "reason": "Created by mistake during a demo"}


@pytest.fixture
def team(db_session: Session) -> dict[str, Any]:
    return make_team(db_session)


def _requirement(client: TestClient, team: Any) -> dict[str, Any]:
    r = client.post(
        f"{P}/{team['project']}/requirements",
        headers=BA,
        json={
            "title": "Bulk payroll upload",
            "description": "Corporate users upload a payroll file and approve it before payment.",
            "requirement_type": "payment_workflow",
        },
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


def test_only_project_managers_delete_and_must_confirm_with_key_and_reason(
    db_client: TestClient, team: Any
) -> None:
    pid = team["project"]
    # An analyst cannot delete; an administrator is not a member and cannot either.
    assert db_client.post(f"{P}/{pid}/delete", headers=BA, json=REASON).status_code == 403
    assert db_client.post(f"{P}/{pid}/delete", headers=ADMIN, json=REASON).status_code == 403
    wrong = db_client.post(f"{P}/{pid}/delete", headers=PM, json={**REASON, "confirm_key": "XYZ"})
    assert wrong.status_code == 409
    assert "CBP" in wrong.text
    short = db_client.post(f"{P}/{pid}/delete", headers=PM, json={**REASON, "reason": "oops"})
    assert short.status_code == 422


def test_a_deleted_project_is_closed_to_everyone_and_restorable(
    db_client: TestClient, team: Any, db_session: Session
) -> None:
    pid = team["project"]
    req = _requirement(db_client, team)
    r = db_client.post(f"{P}/{pid}/delete", headers=PM, json=REASON)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "deleted"

    for who in (PM, BA, ADMIN):
        assert db_client.get(f"{P}/{pid}", headers=who).status_code == 404
        assert all(p["id"] != str(pid) for p in db_client.get(P, headers=who).json()["items"])
        listed = db_client.get(f"{P}?include_archived=true", headers=who).json()["items"]
        assert all(p["id"] != str(pid) for p in listed)
    # Direct links into the project are closed too.
    assert db_client.get(f"/api/v1/requirements/{req['id']}", headers=BA).status_code in (403, 404)
    assert db_client.post(
        f"{P}/{pid}/requirements",
        headers=BA,
        json={"title": "x" * 10, "description": "y" * 30, "requirement_type": "payment_workflow"},
    ).status_code in (403, 404)

    # Only administrators see deleted projects, with who deleted them and why.
    assert db_client.get(f"{P}/deleted", headers=PM).status_code == 403
    deleted = db_client.get(f"{P}/deleted", headers=ADMIN).json()
    assert [(d["key"], d["delete_reason"]) for d in deleted] == [("CBP", REASON["reason"])]
    assert deleted[0]["deleted_by_name"]

    assert db_client.post(f"{P}/{pid}/restore", headers=PM).status_code == 403
    restored = db_client.post(f"{P}/{pid}/restore", headers=ADMIN)
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "active"
    # Everything is back as it was.
    assert db_client.get(f"/api/v1/requirements/{req['id']}", headers=BA).status_code == 200
    assert db_client.get(f"{P}/deleted", headers=ADMIN).json() == []

    events = db_session.scalars(
        select(AuditEvent).where(AuditEvent.entity_id == pid).order_by(AuditEvent.occurred_at)
    ).all()
    actions = [e.action for e in events]
    assert "project.deleted" in actions
    assert "project.restored" in actions
    deleted_event = next(e for e in events if e.action == "project.deleted")
    assert deleted_event.event_metadata["reason"] == REASON["reason"]
