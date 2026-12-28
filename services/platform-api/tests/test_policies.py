from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditEvent
from app.modules.policies.models import Template
from tests.factories import as_user, make_team

pytestmark = pytest.mark.db


@pytest.fixture
def team(db_session: Session) -> dict[str, Any]:
    return make_team(db_session)


def test_templates_are_listed(db_client: TestClient, team: Any) -> None:
    r = db_client.get("/api/v1/templates", headers=as_user("dev@example.test"))
    assert r.status_code == 200
    codes = {t["code"] for t in r.json()}
    assert {
        "payment_workflow",
        "new_feature",
        "api_integration",
        "ui_enhancement",
        "bug_fix",
    } <= codes
    assert "regulatory_change" not in codes
    payment = next(t for t in r.json() if t["code"] == "payment_workflow")
    assert set(payment["approval_roles"]) == {"product_owner", "compliance_officer", "security"}
    assert payment["ai_authority"]["auto_stage_transition"] is False
    assert payment["ai_authority"]["auto_assign_reviewers"] is False


def test_retired_templates_are_kept_but_not_active(db_engine: Engine) -> None:
    """As migrated, before the test session switches one on again."""
    with db_engine.connect() as connection:
        rows = connection.execute(select(Template.code, Template.is_active)).all()
    assert {"payment_workflow", "regulatory_change"} <= {code for code, _ in rows}
    assert {code for code, active in rows if active} == {
        "new_feature",
        "api_integration",
        "ui_enhancement",
        "bug_fix",
    }


def test_a_retired_type_is_refused_for_a_new_requirement(db_client: TestClient, team: Any) -> None:
    r = db_client.post(
        f"/api/v1/projects/{team['project']}/requirements",
        headers=as_user("ba@example.test"),
        json={
            "title": "New reporting rule",
            "description": "Report large transfers to the regulator every month.",
            "requirement_type": "regulatory_change",
        },
    )
    assert r.status_code == 422
    assert "No active template" in r.text


def _template_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Card controls",
        "requirement_type": "new_feature",
        "mandatory_sections": [{"key": "business_objective", "title": "Business objective"}],
        "approval_roles": ["product_owner"],
        "min_quality_score": 80,
    }
    return body | overrides


def test_only_admins_manage_templates(db_client: TestClient, team: Any) -> None:
    body = _template_body(code="card_controls")
    r = db_client.post("/api/v1/templates", headers=as_user("pm@example.test"), json=body)
    assert r.status_code == 403
    r = db_client.post("/api/v1/templates", headers=as_user("admin@example.test"), json=body)
    assert r.status_code == 201, r.text
    assert r.json()["version"] == 1


def test_new_version_deactivates_previous(db_client: TestClient, team: Any) -> None:
    h = as_user("admin@example.test")
    first = db_client.post(
        "/api/v1/templates", headers=h, json=_template_body(code="card_controls")
    ).json()
    r = db_client.post(
        f"/api/v1/templates/{first['id']}/versions",
        headers=h,
        json=_template_body(min_quality_score=90),
    )
    assert r.status_code == 422  # a new version must say why it changed
    r = db_client.post(
        f"/api/v1/templates/{first['id']}/versions",
        headers=h,
        json={**_template_body(min_quality_score=90), "change_note": "Raise the quality bar"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["version"] == 2
    versions = db_client.get(f"/api/v1/templates/{first['id']}/versions", headers=h).json()
    assert [(v["version"], v["is_active"]) for v in versions] == [(2, True), (1, False)]


def test_template_validation(db_client: TestClient, team: Any) -> None:
    h = as_user("admin@example.test")
    bad_role = _template_body(code="x_bad", approval_roles=["chief_wizard"])
    assert db_client.post("/api/v1/templates", headers=h, json=bad_role).status_code == 422
    no_approvers = _template_body(code="x_none", approval_roles=[])
    assert db_client.post("/api/v1/templates", headers=h, json=no_approvers).status_code == 422
    unknown_flag = _template_body(code="x_flag", ai_authority={"approve_requirements": True})
    assert db_client.post("/api/v1/templates", headers=h, json=unknown_flag).status_code == 422


def test_changing_who_is_involved_is_a_new_audited_version(
    db_client: TestClient, team: Any, db_session: Session
) -> None:
    admin = as_user("admin@example.test")
    first = db_client.post(
        "/api/v1/templates", headers=admin, json=_template_body(code="card_controls")
    ).json()
    body = {
        **_template_body(
            mandatory_stakeholder_roles=["security", "business_analyst"],
            approval_roles=["product_owner", "compliance_officer"],
        ),
        "change_note": "Card changes need security input and compliance sign-off",
    }
    url = f"/api/v1/templates/{first['id']}/versions"
    assert db_client.post(url, headers=as_user("pm@example.test"), json=body).status_code == 403
    nobody = {**body, "approval_roles": []}
    assert db_client.post(url, headers=admin, json=nobody).status_code == 422
    unknown = {**body, "mandatory_stakeholder_roles": ["intern"]}
    assert db_client.post(url, headers=admin, json=unknown).status_code == 422

    r = db_client.post(url, headers=admin, json=body)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["mandatory_stakeholder_roles"] == ["business_analyst", "security"]
    assert out["approval_roles"] == ["compliance_officer", "product_owner"]
    event = db_session.scalar(
        select(AuditEvent).where(AuditEvent.action == "template.version_published")
    )
    assert event is not None
    assert event.event_metadata["change_note"] == body["change_note"]
    assert event.changes["mandatory_stakeholder_roles"]["to"] == ["business_analyst", "security"]
