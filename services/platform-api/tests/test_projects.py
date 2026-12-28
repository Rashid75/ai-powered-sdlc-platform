from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.factories import as_user, make_user

pytestmark = pytest.mark.db


@pytest.fixture
def people(db_session: Session) -> dict[str, Any]:
    return {
        "admin": make_user(db_session, "admin@example.test", roles=["administrator"]),
        "pm": make_user(db_session, "pm@example.test", roles=["project_manager"]),
        "ba": make_user(db_session, "ba@example.test"),
        "outsider": make_user(db_session, "outsider@example.test"),
    }


def _create(client: TestClient, key: str = "CBP") -> dict[str, Any]:
    r = client.post(
        "/api/v1/projects",
        headers=as_user("pm@example.test"),
        json={"key": key, "name": "Corporate Banking Portal"},
    )
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def test_create_project_makes_creator_manager(db_client: TestClient, people: Any) -> None:
    project = _create(db_client)
    assert project["key"] == "CBP"
    assert project["data_classification"] == "confidential"
    assert project["my_roles"] == ["project_manager"]


def test_duplicate_key_rejected(db_client: TestClient, people: Any) -> None:
    _create(db_client)
    r = db_client.post(
        "/api/v1/projects",
        headers=as_user("pm@example.test"),
        json={"key": "cbp", "name": "Another"},
    )
    assert r.status_code == 409


def test_key_format_validated(db_client: TestClient, people: Any) -> None:
    r = db_client.post(
        "/api/v1/projects", headers=as_user("pm@example.test"), json={"key": "1-bad", "name": "Bad"}
    )
    assert r.status_code == 422


def test_user_without_role_cannot_create(db_client: TestClient, people: Any) -> None:
    r = db_client.post(
        "/api/v1/projects", headers=as_user("ba@example.test"), json={"key": "XYZ", "name": "Nope"}
    )
    assert r.status_code == 403


def test_non_members_cannot_see_project(db_client: TestClient, people: Any) -> None:
    project = _create(db_client)
    h = as_user("outsider@example.test")
    assert db_client.get(f"/api/v1/projects/{project['id']}", headers=h).status_code == 404
    assert db_client.get("/api/v1/projects", headers=h).json()["total"] == 0
    # Administrators have oversight of every project.
    admin = as_user("admin@example.test")
    assert db_client.get(f"/api/v1/projects/{project['id']}", headers=admin).status_code == 200


def test_membership_management(db_client: TestClient, people: Any) -> None:
    project = _create(db_client)
    pm = as_user("pm@example.test")
    url = f"/api/v1/projects/{project['id']}/members"
    r = db_client.put(
        url,
        headers=pm,
        json={"user_id": str(people["ba"].id), "project_roles": ["business_analyst"]},
    )
    assert r.status_code == 200
    assert {m["email"] for m in r.json()} == {"pm@example.test", "ba@example.test"}

    # The BA can now see the project but cannot manage members.
    ba = as_user("ba@example.test")
    assert db_client.get(f"/api/v1/projects/{project['id']}", headers=ba).status_code == 200
    r = db_client.put(
        url,
        headers=ba,
        json={"user_id": str(people["outsider"].id), "project_roles": ["stakeholder"]},
    )
    assert r.status_code == 403

    bad = db_client.put(
        url,
        headers=pm,
        json={"user_id": str(people["outsider"].id), "project_roles": ["administrator"]},
    )
    assert bad.status_code == 422

    # Last manager cannot be removed, nor lose the manager role.
    assert db_client.delete(f"{url}/{people['pm'].id}", headers=pm).status_code == 409
    demote = {"user_id": str(people["pm"].id), "project_roles": ["business_analyst"]}
    assert db_client.put(url, headers=pm, json=demote).status_code == 409
    assert db_client.delete(f"{url}/{people['ba'].id}", headers=pm).status_code == 200


def test_add_several_members_at_once(
    db_client: TestClient, db_session: Session, people: Any
) -> None:
    project = _create(db_client)
    pm = as_user("pm@example.test")
    url = f"/api/v1/projects/{project['id']}/members"
    gone = make_user(db_session, "gone@example.test", active=False)

    def add(*rows: tuple[Any, list[str]], who: dict[str, str] = pm) -> Any:
        body = {"members": [{"user_id": str(u.id), "project_roles": roles} for u, roles in rows]}
        return db_client.post(url, headers=who, json=body)

    def emails() -> set[str]:
        return {m["email"] for m in db_client.get(url, headers=pm).json()}

    ba, outsider = people["ba"], people["outsider"]
    # One person who cannot be added stops the whole request.
    assert add((ba, ["business_analyst"]), (gone, ["qa_engineer"])).status_code == 409
    assert add((ba, ["business_analyst"]), (outsider, ["administrator"])).status_code == 422
    assert add((ba, ["business_analyst"]), (ba, ["security"])).status_code == 422
    assert add((ba, [])).status_code == 422
    assert add().status_code == 422
    assert emails() == {"pm@example.test"}

    r = add((ba, ["business_analyst"]), (outsider, ["product_owner", "security"]))
    assert r.status_code == 201, r.text
    roles = {m["email"]: m["project_roles"] for m in r.json()}
    assert roles["ba@example.test"] == ["business_analyst"]
    assert roles["outsider@example.test"] == ["product_owner", "security"]

    # An existing member's roles are not replaced, and only managers may add people.
    again = add((ba, ["security"]))
    assert again.status_code == 409
    assert "Already in this project" in again.json()["error"]["message"]
    assert add((people["admin"], ["security"]), who=as_user("ba@example.test")).status_code == 403


def test_update_and_archive(db_client: TestClient, people: Any) -> None:
    project = _create(db_client)
    pm = as_user("pm@example.test")
    r = db_client.patch(
        f"/api/v1/projects/{project['id']}",
        headers=pm,
        json={"description": "Beneficiary management", "data_classification": "restricted"},
    )
    assert r.status_code == 200
    assert r.json()["data_classification"] == "restricted"
    assert (
        db_client.post(f"/api/v1/projects/{project['id']}/archive", headers=pm).json()["status"]
        == "archived"
    )
    assert (
        db_client.patch(
            f"/api/v1/projects/{project['id']}", headers=pm, json={"name": "Renamed"}
        ).status_code
        == 409
    )
    events = db_client.get(f"/api/v1/audit/events?project_id={project['id']}", headers=pm).json()
    assert {"project.created", "project.updated", "project.archived"} <= {
        e["action"] for e in events["items"]
    }
