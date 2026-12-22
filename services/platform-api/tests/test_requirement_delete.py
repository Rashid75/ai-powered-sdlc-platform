"""Deleting a requirement: soft, project managers only, audited, restorable."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditEvent
from app.modules.requirements.models import Requirement
from tests.factories import as_user, make_team

pytestmark = pytest.mark.db

P = "/api/v1/projects"
R = "/api/v1/requirements"
PM = as_user("pm@example.test")
BA = as_user("ba@example.test")
REASON = "Duplicate of an earlier request, raised twice"


@pytest.fixture
def team(db_session: Session) -> dict[str, Any]:
    return make_team(db_session)


def _requirement(client: TestClient, team: Any, title: str = "Bulk payroll upload") -> Any:
    r = client.post(
        f"{P}/{team['project']}/requirements",
        headers=BA,
        json={
            "title": title,
            "description": "Corporate users upload a payroll file and approve it before payment.",
            "requirement_type": "payment_workflow",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_only_project_managers_delete_with_key_and_reason(db_client: TestClient, team: Any) -> None:
    req = _requirement(db_client, team)
    body = {"confirm_key": req["key"], "reason": REASON}
    assert db_client.post(f"{R}/{req['id']}/delete", headers=BA, json=body).status_code == 403
    wrong = db_client.post(
        f"{R}/{req['id']}/delete", headers=PM, json={**body, "confirm_key": "REQ-999"}
    )
    assert wrong.status_code == 409
    assert req["key"] in wrong.text
    short = db_client.post(f"{R}/{req['id']}/delete", headers=PM, json={**body, "reason": "x"})
    assert short.status_code == 422
    assert db_client.get(f"{R}/{req['id']}", headers=BA).status_code == 200


def test_deleted_requirement_is_hidden_audited_and_restorable(
    db_client: TestClient, team: Any, db_session: Session
) -> None:
    pid = team["project"]
    keep = _requirement(db_client, team, "Payroll approval limits")
    req = _requirement(db_client, team)
    r = db_client.post(
        f"{R}/{req['id']}/delete", headers=PM, json={"confirm_key": req["key"], "reason": REASON}
    )
    assert r.status_code == 204, r.text

    # Gone from the list, its counts and direct links; nothing can be done to it.
    listed = db_client.get(f"{P}/{pid}/requirements", headers=PM).json()
    assert [i["id"] for i in listed["items"]] == [keep["id"]]
    assert listed["total"] == 1
    assert sum(listed["status_counts"].values()) == 1
    assert db_client.get(f"{R}/{req['id']}", headers=PM).status_code == 404
    assert (
        db_client.patch(f"{R}/{req['id']}", headers=PM, json={"title": "Renamed title"}).status_code
        == 404
    )
    # Kept in the database with who, when and why; and in the audit trail.
    row = db_session.get(Requirement, req["id"])
    assert row is not None
    assert row.deleted_at is not None
    assert row.delete_reason == REASON
    event = db_session.scalar(select(AuditEvent).where(AuditEvent.action == "requirement.deleted"))
    assert event is not None
    assert event.event_metadata["reason"] == REASON

    # Project managers see it among deleted requirements and can restore it as it was.
    assert db_client.get(f"{P}/{pid}/requirements/deleted", headers=BA).status_code == 403
    deleted = db_client.get(f"{P}/{pid}/requirements/deleted", headers=PM).json()
    assert [(d["key"], d["delete_reason"]) for d in deleted] == [(req["key"], REASON)]
    assert deleted[0]["deleted_by_name"]
    assert db_client.post(f"{R}/{req['id']}/restore", headers=BA).status_code == 403
    back = db_client.post(f"{R}/{req['id']}/restore", headers=PM)
    assert back.status_code == 200, back.text
    assert (back.json()["key"], back.json()["status"]) == (req["key"], "draft")
    assert db_client.get(f"{P}/{pid}/requirements/deleted", headers=PM).json() == []
    assert db_client.post(f"{R}/{req['id']}/restore", headers=PM).status_code == 404
    assert db_session.scalar(select(AuditEvent).where(AuditEvent.action == "requirement.restored"))
    # A new requirement never reuses a deleted one's key.
    assert _requirement(db_client, team, "Payroll file format")["key"] not in {
        keep["key"],
        req["key"],
    }


def test_approved_or_in_review_requirements_cannot_be_deleted(
    db_client: TestClient, team: Any, db_session: Session
) -> None:
    req = _requirement(db_client, team)
    row = db_session.get(Requirement, req["id"])
    assert row is not None
    body = {"confirm_key": req["key"], "reason": REASON}
    for status_ in ("in_review", "approved"):
        row.status = status_
        db_session.flush()
        r = db_client.post(f"{R}/{req['id']}/delete", headers=PM, json=body)
        assert r.status_code == 409, r.text
        assert "cannot be deleted" in r.text
