from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.factories import as_user, make_team
from tests.test_workflows import _submit, ready_req  # noqa: F401  (fixture reuse)

pytestmark = pytest.mark.db

BA = as_user("ba@example.test")
ADMIN = as_user("admin@example.test")
PM = as_user("pm@example.test")


def _connect(client: TestClient, project_id: str) -> None:
    r = client.put(
        f"/api/v1/projects/{project_id}/integrations/jira",
        headers=PM,
        json={"mode": "simulated", "jira_project_key": "PAY"},
    )
    assert r.status_code == 200, r.text


def _approve(client: TestClient, base: str) -> None:
    reviews = _submit(client, base)
    emails = {"product_owner": "po", "compliance_officer": "compliance", "security": "security"}
    for r in reviews:
        client.post(
            f"{base}/reviews/{r['id']}/decision",
            headers=as_user(f"{emails[r['role']]}@example.test"),
            json={"decision": "approved"},
        )


def test_live_mode_requires_https_and_secret_ref(
    db_client: TestClient, db_session: Session
) -> None:
    team = make_team(db_session)
    url = f"/api/v1/projects/{team['project']}/integrations/jira"
    r = db_client.put(
        url, headers=PM, json={"mode": "live", "jira_project_key": "PAY", "base_url": "http://x"}
    )
    assert r.status_code == 422
    r = db_client.put(url, headers=BA, json={"mode": "simulated", "jira_project_key": "PAY"})
    assert r.status_code == 403
    r = db_client.put(
        url,
        headers=PM,
        json={
            "mode": "live",
            "jira_project_key": "PAY",
            "base_url": "https://example.atlassian.net",
            "account_email": "svc@example.test",
            "secret_ref": "JIRA_TOKEN",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["secret_configured"] is False  # the token itself is never stored or returned


def test_sync_only_approved_and_idempotent(db_client: TestClient, ready_req: Any) -> None:  # noqa: F811
    base, project = ready_req["base"], ready_req["team"]["project"]
    _connect(db_client, str(project))
    assert db_client.post(f"{base}/jira-sync", headers=PM).status_code == 409  # not approved
    _approve(db_client, base)
    first = db_client.post(f"{base}/jira-sync", headers=PM)
    assert first.status_code == 201, first.text
    job = first.json()
    assert job["status"] == "succeeded"
    assert [i["external_key"] for i in job["items"]] == ["PAY-100", "PAY-101"]
    again = db_client.post(f"{base}/jira-sync", headers=PM).json()
    assert again["id"] == job["id"]
    assert again["attempts"] == 1
    links = db_client.get(f"{base}/external-links", headers=BA).json()
    assert len(links) == 2
    trace = db_client.get(f"{base}/trace-links", headers=BA).json()
    assert any(t["target_ref"] == "PAY-101" for t in trace)


def test_import_skips_duplicates(db_client: TestClient, db_session: Session) -> None:
    team = make_team(db_session)
    _connect(db_client, str(team["project"]))
    url = f"/api/v1/projects/{team['project']}/integrations/jira/import"
    issues = [
        {"key": "PAY-7", "summary": "Card freeze", "description": "Let users freeze a card."},
        {"key": "PAY-8", "summary": "Login error", "issue_type": "Bug"},
    ]
    r = db_client.post(url, headers=PM, json={"issues": issues})
    assert r.status_code == 200, r.text
    assert len(r.json()["created"]) == 2
    r = db_client.post(url, headers=PM, json={"issues": issues})
    assert r.json() == {"created": [], "skipped": ["PAY-7", "PAY-8"]}
    reqs = db_client.get(f"/api/v1/projects/{team['project']}/requirements", headers=PM).json()
    types = sorted(x["requirement_type"] for x in reqs["items"])
    assert types == ["bug_fix", "new_feature"]
