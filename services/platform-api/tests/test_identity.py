import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.errors import ForbiddenError, UnauthorizedError
from app.modules.identity.auth import authenticate_oidc
from tests import db_support
from tests.factories import as_user, make_team, make_user

pytestmark = pytest.mark.db

ISSUER = "https://idp.example.test"
AUDIENCE = "ai-sdlc"


@pytest.fixture
def admin(db_session: Session) -> Any:
    return make_user(db_session, "admin@example.test", name="Alex Admin", roles=["administrator"])


def test_unknown_dev_user_is_rejected(db_client: TestClient) -> None:
    r = db_client.get("/api/v1/me", headers=as_user("nobody@example.test"))
    assert r.status_code == 401


def test_me_returns_profile_and_permissions(db_client: TestClient, admin: Any) -> None:
    r = db_client.get("/api/v1/me", headers=as_user("admin@example.test"))
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["email"] == "admin@example.test"
    assert "user.manage" in body["permissions"]
    assert body["mfa_verified"] is True


def test_auth_config_lists_dev_users_in_local_mode(db_client: TestClient, admin: Any) -> None:
    body = db_client.get("/api/v1/auth/config").json()
    assert body["mode"] == "local"
    assert any(u["email"] == "admin@example.test" for u in body["dev_users"])


def test_dev_user_list_offers_a_platform_project_manager_without_a_project(
    db_client: TestClient, db_session: Session
) -> None:
    make_user(db_session, "newpm@example.test", roles=["project_manager"])
    make_user(db_session, "nobody@example.test")
    emails = {u["email"] for u in db_client.get("/api/v1/auth/config").json()["dev_users"]}
    assert "newpm@example.test" in emails
    assert "nobody@example.test" not in emails


def test_dev_user_list_shows_only_requirement_phase_roles_and_managers(
    db_client: TestClient, db_session: Session
) -> None:
    make_team(db_session)
    emails = {u["email"] for u in db_client.get("/api/v1/auth/config").json()["dev_users"]}
    assert emails == {
        "admin@example.test",
        "pm@example.test",
        "po@example.test",
        "ba@example.test",
        "architect@example.test",
        "qa@example.test",
        "security@example.test",
        "compliance@example.test",
    }


def test_admin_creates_and_updates_users(db_client: TestClient, admin: Any) -> None:
    h = as_user("admin@example.test")
    r = db_client.post(
        "/api/v1/users",
        headers=h,
        json={
            "email": "New.Person@Example.test",
            "display_name": "New Person",
            "global_roles": ["compliance_officer"],
        },
    )
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["email"] == "new.person@example.test"

    dup = db_client.post(
        "/api/v1/users", headers=h, json={"email": "new.person@example.test", "display_name": "Dup"}
    )
    assert dup.status_code == 409

    r = db_client.patch(f"/api/v1/users/{created['id']}", headers=h, json={"is_active": False})
    assert r.status_code == 200
    assert r.json()["is_active"] is False


def test_invalid_role_rejected(db_client: TestClient, admin: Any) -> None:
    r = db_client.post(
        "/api/v1/users",
        headers=as_user("admin@example.test"),
        json={"email": "x@example.test", "display_name": "X", "global_roles": ["superuser"]},
    )
    assert r.status_code == 422


def test_non_admin_cannot_manage_users(db_client: TestClient, db_session: Session) -> None:
    make_user(db_session, "ba@example.test")
    r = db_client.post(
        "/api/v1/users",
        headers=as_user("ba@example.test"),
        json={"email": "y@example.test", "display_name": "Y"},
    )
    assert r.status_code == 403


def test_admin_cannot_lock_themselves_out(db_client: TestClient, admin: Any) -> None:
    h = as_user("admin@example.test")
    assert (
        db_client.patch(
            f"/api/v1/users/{admin.id}", headers=h, json={"is_active": False}
        ).status_code
        == 409
    )
    assert (
        db_client.patch(
            f"/api/v1/users/{admin.id}", headers=h, json={"global_roles": []}
        ).status_code
        == 409
    )


def test_deactivated_user_cannot_sign_in(db_client: TestClient, db_session: Session) -> None:
    make_user(db_session, "gone@example.test", active=False)
    assert db_client.get("/api/v1/me", headers=as_user("gone@example.test")).status_code == 403


def test_directory_is_visible_to_any_user(db_client: TestClient, db_session: Session) -> None:
    make_user(db_session, "ba@example.test", name="Bilal Analyst")
    r = db_client.get("/api/v1/users/directory?q=bilal", headers=as_user("ba@example.test"))
    assert r.status_code == 200
    assert [u["display_name"] for u in r.json()["items"]] == ["Bilal Analyst"]


# ---------------------------------------------------------------- OIDC


@pytest.fixture
def rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _token(key: rsa.RSAPrivateKey, **claims: Any) -> str:
    now = int(time.time())
    payload = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "subject-1",
        "iat": now,
        "exp": now + 300,
        "email": "oidc.user@example.test",
        "email_verified": True,
        "amr": ["pwd", "mfa"],
    }
    payload.update(claims)
    return jwt.encode(payload, key, algorithm="RS256")


def _oidc_settings() -> Any:
    return db_support.test_settings(
        env="production",
        auth_mode="oidc",
        oidc_issuer=ISSUER,
        oidc_audience=AUDIENCE,
        oidc_jwks_url="https://idp.example.test/jwks",
    )


def test_oidc_links_provisioned_user_and_reads_mfa(db_session: Session, rsa_key: Any) -> None:
    user = make_user(db_session, "oidc.user@example.test")
    headers = {"authorization": f"Bearer {_token(rsa_key)}"}
    actor = authenticate_oidc(db_session, headers, _oidc_settings(), key=rsa_key.public_key())
    assert actor.id == user.id
    assert actor.mfa_verified
    assert actor.auth_method == "oidc"
    assert user.external_subject == "subject-1"


def test_oidc_without_mfa_claim(db_session: Session, rsa_key: Any) -> None:
    make_user(db_session, "oidc.user@example.test")
    headers = {"authorization": f"Bearer {_token(rsa_key, amr=['pwd'])}"}
    actor = authenticate_oidc(db_session, headers, _oidc_settings(), key=rsa_key.public_key())
    assert actor.mfa_verified is False


@pytest.mark.parametrize(
    "claims",
    [{"aud": "other-app"}, {"iss": "https://evil.example.test"}, {"exp": int(time.time()) - 600}],
)
def test_oidc_rejects_bad_tokens(db_session: Session, rsa_key: Any, claims: dict[str, Any]) -> None:
    make_user(db_session, "oidc.user@example.test")
    headers = {"authorization": f"Bearer {_token(rsa_key, **claims)}"}
    with pytest.raises(UnauthorizedError):
        authenticate_oidc(db_session, headers, _oidc_settings(), key=rsa_key.public_key())


def test_oidc_rejects_token_signed_by_another_key(db_session: Session, rsa_key: Any) -> None:
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    headers = {"authorization": f"Bearer {_token(other)}"}
    with pytest.raises(UnauthorizedError):
        authenticate_oidc(db_session, headers, _oidc_settings(), key=rsa_key.public_key())


def test_oidc_requires_provisioned_account(db_session: Session, rsa_key: Any) -> None:
    headers = {"authorization": f"Bearer {_token(rsa_key)}"}
    with pytest.raises(ForbiddenError):
        authenticate_oidc(db_session, headers, _oidc_settings(), key=rsa_key.public_key())


def test_oidc_does_not_link_unverified_email(db_session: Session, rsa_key: Any) -> None:
    make_user(db_session, "oidc.user@example.test")
    headers = {"authorization": f"Bearer {_token(rsa_key, email_verified=False)}"}
    with pytest.raises(ForbiddenError):
        authenticate_oidc(db_session, headers, _oidc_settings(), key=rsa_key.public_key())


# ---------------------------------------------------------------- audit


def test_audit_chain_records_and_verifies(db_client: TestClient, admin: Any) -> None:
    h = as_user("admin@example.test")
    db_client.post(
        "/api/v1/users", headers=h, json={"email": "a1@example.test", "display_name": "A1"}
    )
    events = db_client.get("/api/v1/audit/events?action=user.created", headers=h).json()
    assert events["total"] >= 1
    assert events["items"][0]["actor_name"] == "Alex Admin"
    verify = db_client.get("/api/v1/audit/verify", headers=h).json()
    assert verify["valid"] is True
    assert verify["events_checked"] >= 1


def test_audit_events_cannot_be_changed(
    db_client: TestClient, admin: Any, db_session: Session
) -> None:
    db_client.post(
        "/api/v1/users",
        headers=as_user("admin@example.test"),
        json={"email": "a2@example.test", "display_name": "A2"},
    )
    with pytest.raises(DBAPIError), db_session.begin_nested():
        db_session.execute(text("UPDATE audit.events SET summary = 'tampered'"))
    with pytest.raises(DBAPIError), db_session.begin_nested():
        db_session.execute(text("DELETE FROM audit.events"))


def test_audit_view_requires_permission(db_client: TestClient, db_session: Session) -> None:
    make_user(db_session, "dev@example.test")
    assert (
        db_client.get("/api/v1/audit/events", headers=as_user("dev@example.test")).status_code
        == 403
    )
