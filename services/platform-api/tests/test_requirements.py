from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.requirements import contracts as requirements
from app.shared.actor import SYSTEM_ACTOR
from tests.factories import as_user, make_team

pytestmark = pytest.mark.db

BA = as_user("ba@example.test")
PO = as_user("po@example.test")

STORY = {
    "item_type": "user_story",
    "title": "Approve payroll batch",
    "section": "approval_flow",
    "body": {
        "as_a": "finance approver",
        "i_want": "to approve a payroll batch",
        "so_that": "salaries are paid on time",
    },
}


@pytest.fixture
def team(db_session: Session) -> dict[str, Any]:
    return make_team(db_session)


def _requirement(client: TestClient, team: Any, **overrides: Any) -> dict[str, Any]:
    body = {
        "title": "Bulk payroll upload",
        "description": "Corporate users upload a payroll file and approve it before payment.",
        "requirement_type": "payment_workflow",
    } | overrides
    r = client.post(f"/api/v1/projects/{team['project']}/requirements", headers=BA, json=body)
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def _item(client: TestClient, req: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    r = client.post(f"/api/v1/requirements/{req['id']}/items", headers=BA, json=body)
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def test_create_requirement_assigns_key_and_template(db_client: TestClient, team: Any) -> None:
    first = _requirement(db_client, team)
    second = _requirement(db_client, team, title="Beneficiary management")
    assert (first["key"], second["key"]) == ("REQ-001", "REQ-002")
    assert first["stage"] == "intake"
    assert first["status"] == "draft"
    assert first["current_version_label"] == "0.1"
    assert first["owner_name"] == "Ba"
    listing = db_client.get(
        f"/api/v1/projects/{team['project']}/requirements?q=payroll", headers=BA
    ).json()
    assert listing["total"] == 1
    assert listing["status_counts"] == {"draft": 1}  # counts follow the search filter


def test_create_requires_permission_and_visibility(db_client: TestClient, team: Any) -> None:
    body = {"title": "Something", "description": "A thing", "requirement_type": "bug_fix"}
    url = f"/api/v1/projects/{team['project']}/requirements"
    assert db_client.post(url, headers=as_user("dev@example.test"), json=body).status_code == 403
    outsider = as_user("outsider@example.test")
    req = _requirement(db_client, team)
    assert db_client.get(f"/api/v1/requirements/{req['id']}", headers=outsider).status_code == 404


def test_item_bodies_are_validated_per_type(db_client: TestClient, team: Any) -> None:
    req = _requirement(db_client, team)
    url = f"/api/v1/requirements/{req['id']}/items"
    bad_story = STORY | {"body": {"as_a": "approver"}}
    assert db_client.post(url, headers=BA, json=bad_story).status_code == 422
    orphan_ac = {
        "item_type": "acceptance_criterion",
        "title": "Approve",
        "body": {"given": "a batch", "when": "approved", "then": "it is queued"},
    }
    assert db_client.post(url, headers=BA, json=orphan_ac).status_code == 422
    story = _item(db_client, req, STORY)
    assert story["key"] == "US-001"
    assert story["confirmation_state"] == "draft"
    ac = _item(db_client, req, orphan_ac | {"parent_id": story["id"]})
    assert ac["key"] == "AC-001"


def test_confirm_reject_and_reconfirm_after_edit(db_client: TestClient, team: Any) -> None:
    req = _requirement(db_client, team)
    story = _item(db_client, req, STORY)
    rule = _item(
        db_client,
        req,
        {"item_type": "business_rule", "title": "Maker cannot approve own batch"},
    )
    assert rule["key"] == "BR-01"
    base = f"/api/v1/requirements/{req['id']}/items"
    dev = as_user("dev@example.test")
    assert (
        db_client.post(f"{base}/confirm", headers=dev, json={"item_ids": [story["id"]]}).status_code
        == 403
    )
    r = db_client.post(f"{base}/confirm", headers=PO, json={"item_ids": [story["id"]]})
    assert r.status_code == 200
    assert r.json()[0]["confirmation_state"] == "stakeholder_confirmed"
    assert r.json()[0]["confirmed_by_name"] == "Po"
    r = db_client.post(
        f"{base}/reject", headers=PO, json={"item_ids": [rule["id"]], "reason": "Duplicate"}
    )
    assert r.json()[0]["confirmation_state"] == "rejected"
    r = db_client.patch(f"{base}/{story['id']}", headers=BA, json={"title": "Approve a batch"})
    assert r.json()["confirmation_state"] == "draft"
    detail = db_client.get(f"/api/v1/requirements/{req['id']}", headers=BA).json()
    assert detail["item_counts"] == {"user_story": 1}


def test_generated_items_are_suggestions_with_sources(
    db_client: TestClient, team: Any, db_session: Session
) -> None:
    req = _requirement(db_client, team)
    created = requirements.add_generated_items(
        db_session,
        SYSTEM_ACTOR,
        req["id"],
        [
            STORY
            | {"confidence": 0.8, "sources": [{"source_type": "document", "reference": "BRD p.3"}]},
            {
                "item_type": "acceptance_criterion",
                "title": "Queued after approval",
                "parent_ref": 0,
                "body": {"given": "a batch", "when": "approved", "then": "it is queued"},
            },
        ],
        origin="ai",
        agent_run_id=None,
    )
    assert [i.confirmation_state for i in created] == ["ai_suggestion", "ai_suggestion"]
    assert created[1].parent_id == created[0].id
    items = db_client.get(f"/api/v1/requirements/{req['id']}/items", headers=BA).json()
    assert items[1]["sources"][0]["reference"] == "BRD p.3" or items[0]["sources"]


def test_baseline_locks_and_change_reopens(
    db_client: TestClient, team: Any, db_session: Session
) -> None:
    req = _requirement(db_client, team)
    story = _item(db_client, req, STORY)
    db_client.post(
        f"/api/v1/requirements/{req['id']}/items/confirm",
        headers=PO,
        json={"item_ids": [story["id"]]},
    )
    requirements.freeze_for_approval(db_session, SYSTEM_ACTOR, req["id"])
    baseline = requirements.approve_baseline(db_session, SYSTEM_ACTOR, req["id"])
    assert baseline.label == "1.0"
    assert baseline.status == "approved"
    detail = db_client.get(f"/api/v1/requirements/{req['id']}", headers=BA).json()
    assert detail["is_locked"] is True
    blocked = db_client.post(
        f"/api/v1/requirements/{req['id']}/items",
        headers=BA,
        json={"item_type": "assumption", "title": "Files are CSV"},
    )
    assert blocked.status_code == 409
    r = db_client.post(
        f"/api/v1/requirements/{req['id']}/changes",
        headers=BA,
        json={"reason": "Add file format assumption"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["label"] == "1.1"
    _item(db_client, req, {"item_type": "assumption", "title": "Files are CSV"})
    diff = db_client.get(
        f"/api/v1/requirements/{req['id']}/versions/compare?from_label=1.0&to_label=1.1",
        headers=BA,
    ).json()
    assert [i["key"] for i in diff["added"]] == ["AS-001"]
    versions = db_client.get(f"/api/v1/requirements/{req['id']}/versions", headers=BA).json()
    assert [(v["label"], v["status"]) for v in versions] == [("1.1", "draft"), ("1.0", "approved")]


def test_changed_content_cannot_be_baselined(
    db_client: TestClient, team: Any, db_session: Session
) -> None:
    from app.core.errors import BusinessRuleError

    req = _requirement(db_client, team)
    requirements.freeze_for_approval(db_session, SYSTEM_ACTOR, req["id"])
    requirements.add_generated_items(
        db_session,
        SYSTEM_ACTOR,
        req["id"],
        [{"item_type": "assumption", "title": "Late change"}],
        origin="manual",
        agent_run_id=None,
    )
    with pytest.raises(BusinessRuleError):
        requirements.approve_baseline(db_session, SYSTEM_ACTOR, req["id"])


def test_export_and_traceability(db_client: TestClient, team: Any) -> None:
    req = _requirement(db_client, team)
    story = _item(db_client, req, STORY)
    ac = _item(
        db_client,
        req,
        {
            "item_type": "acceptance_criterion",
            "title": "Queued",
            "parent_id": story["id"],
            "body": {"given": "a batch", "when": "approved", "then": "it is queued"},
        },
    )
    _item(db_client, req, STORY | {"title": "View batch status"})
    link = db_client.post(
        f"/api/v1/requirements/{req['id']}/trace-links",
        headers=BA,
        json={"from_item_id": ac["id"], "target_kind": "test_case", "target_ref": "TC-101"},
    )
    assert link.status_code == 201, link.text
    rows = db_client.get(f"/api/v1/requirements/{req['id']}/traceability", headers=BA).json()
    assert [(r["story_key"], r["criterion_key"], r["tests"], r["gap"]) for r in rows] == [
        ("US-001", "AC-001", ["TC-101"], None),
        ("US-002", None, [], "Story has no acceptance criteria"),
    ]
    md = db_client.get(f"/api/v1/requirements/{req['id']}/export?format=markdown", headers=BA)
    assert md.status_code == 200
    assert "### US-001 — Approve payroll batch" in md.text
    assert "**AC-001** Given a batch" in md.text
    spec = db_client.get(f"/api/v1/requirements/{req['id']}/export", headers=BA).json()
    assert spec["format"] == "ai-sdlc.requirement-spec/v1"
    assert len(spec["items"]) == 3


def test_business_objective_can_be_set_changed_and_cleared_after_creation(
    db_client: TestClient, team: Any
) -> None:
    req = _requirement(db_client, team)
    url = f"/api/v1/requirements/{req['id']}"
    assert req["business_objective"] is None
    goal = "Cut lost-card calls by 50% within three months"
    set_it = db_client.patch(url, headers=BA, json={"business_objective": goal})
    assert set_it.status_code == 200, set_it.text
    assert set_it.json()["business_objective"] == goal
    # Only editors may change it.
    qa = db_client.patch(url, headers=as_user("qa@example.test"), json={"business_objective": "x"})
    assert qa.status_code == 403
    cleared = db_client.patch(url, headers=BA, json={"business_objective": None})
    assert cleared.json()["business_objective"] is None
    events = db_client.get(
        "/api/v1/audit/events?action=requirement.updated", headers=as_user("admin@example.test")
    ).json()
    rows = events["items"] if isinstance(events, dict) else events
    assert sum(1 for e in rows if e["entity_id"] == req["id"]) == 2
