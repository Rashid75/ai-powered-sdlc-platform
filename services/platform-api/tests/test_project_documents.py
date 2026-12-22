"""Project-level "Current system" documentation: uploaded to the project, reviewed statement by
statement, never turned into requirement items, and used by the Requirement Analyst as knowledge
of how the system works today."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditEvent
from tests.factories import as_user, make_team

pytestmark = pytest.mark.db

BA = as_user("ba@example.test")
PM = as_user("pm@example.test")
DEV = as_user("dev@example.test")

POLICY = (
    b"# Frozen cards\n"
    b"A frozen corporate card must reject every new card payment.\n"
    b"# Limits\n"
    b"The daily corporate card payment limit is SAR 20,000 per card.\n"
)


@pytest.fixture
def team(db_session: Session) -> dict[str, Any]:
    return make_team(db_session)


def _upload(client: TestClient, team: Any, data: bytes = POLICY, headers: Any = BA) -> Any:
    return client.post(
        f"/api/v1/projects/{team['project']}/documents",
        headers=headers,
        files={"file": ("card-policy.md", data, "text/markdown")},
    )


def test_current_system_documents_are_uploaded_reviewed_and_deleted(
    db_client: TestClient, db_session: Session, team: Any
) -> None:
    assert _upload(db_client, team, headers=DEV).status_code == 403
    r = _upload(db_client, team)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["requirement_id"] is None
    assert doc["status"] == "extracted"
    assert _upload(db_client, team).status_code == 409  # same file twice
    listed = db_client.get(f"/api/v1/projects/{team['project']}/documents", headers=DEV).json()
    assert [d["id"] for d in listed] == [doc["id"]]

    stmts = db_client.get(f"/api/v1/documents/{doc['id']}/statements", headers=BA).json()
    frozen = next(s for s in stmts if "frozen" in s["text"].lower())
    limit = next(s for s in stmts if "20,000" in s["text"])
    ok = db_client.post(
        f"/api/v1/documents/{doc['id']}/statements/accept",
        headers=BA,
        json={"statement_ids": [frozen["id"]]},
    )
    assert ok.json() == {"accepted": 1}
    db_client.post(
        f"/api/v1/documents/{doc['id']}/statements/reject",
        headers=BA,
        json={"statement_ids": [limit["id"]], "reason": "Out of date"},
    )
    after = {
        s["id"]: s
        for s in db_client.get(f"/api/v1/documents/{doc['id']}/statements", headers=BA).json()
    }
    # Accepted as knowledge, not as an item of some requirement.
    assert after[frozen["id"]]["status"] == "accepted"
    assert after[frozen["id"]]["item_id"] is None
    assert after[limit["id"]]["status"] == "rejected"
    counts = db_client.get(f"/api/v1/projects/{team['project']}/documents", headers=BA).json()[0]
    assert (counts["accepted"], counts["rejected"]) == (1, 1)

    # Only someone who manages the project deletes it; the deletion is audited.
    assert db_client.delete(f"/api/v1/documents/{doc['id']}", headers=BA).status_code == 403
    assert db_client.delete(f"/api/v1/documents/{doc['id']}", headers=PM).status_code == 204
    assert db_client.get(f"/api/v1/projects/{team['project']}/documents", headers=BA).json() == []
    event = db_session.scalars(
        select(AuditEvent).where(AuditEvent.action == "document.deleted")
    ).one()
    assert event.event_metadata["filename"] == "card-policy.md"


def test_requirement_documents_cannot_be_deleted(db_client: TestClient, team: Any) -> None:
    req = db_client.post(
        f"/api/v1/projects/{team['project']}/requirements",
        headers=BA,
        json={
            "title": "Card freeze",
            "description": "Freeze cards.",
            "requirement_type": "new_feature",
        },
    ).json()
    doc = db_client.post(
        f"/api/v1/requirements/{req['id']}/documents",
        headers=BA,
        files={"file": ("brd.md", POLICY, "text/markdown")},
    ).json()
    # The same file may also be project documentation: the two are separate.
    assert _upload(db_client, team).status_code == 201
    refused = db_client.delete(f"/api/v1/documents/{doc['id']}", headers=PM)
    assert refused.status_code == 409
    assert "current-system" in refused.text


def test_analyst_cites_current_system_documentation(db_client: TestClient, team: Any) -> None:
    doc = _upload(db_client, team).json()
    stmts = db_client.get(f"/api/v1/documents/{doc['id']}/statements", headers=BA).json()
    db_client.post(
        f"/api/v1/documents/{doc['id']}/statements/accept",
        headers=BA,
        json={"statement_ids": [s["id"] for s in stmts]},
    )
    req = db_client.post(
        f"/api/v1/projects/{team['project']}/requirements",
        headers=BA,
        json={
            "title": "Payments on frozen corporate cards",
            "description": "Allow a frozen corporate card to make new card payments below SAR 500.",
            "requirement_type": "new_feature",
        },
    ).json()
    run = db_client.post(
        f"/api/v1/requirements/{req['id']}/agent-runs",
        headers=BA,
        json={"agent_key": "requirement_analyst"},
    )
    assert run.status_code == 202, run.text
    view = db_client.get(f"/api/v1/requirements/{req['id']}/analysis", headers=BA).json()
    assert view["grounding"]["documents_checked"] == 1
    impact = next(f for f in view["findings"] if f["kind"] == "impact")
    cite = impact["citations"][0]
    assert cite["ref"].startswith("DOC/card-policy.md#")
    assert cite["status"] == "documentation"
    assert cite["requirement_id"] is None
    assert cite["document_id"] == doc["id"]
    assert "current-system documentation" in impact["text"]
