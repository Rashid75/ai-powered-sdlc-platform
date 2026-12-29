from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.factories import as_user, make_team

pytestmark = pytest.mark.db

BA = as_user("ba@example.test")
PO = as_user("po@example.test")
SECTIONS = [
    "business_objective",
    "scope",
    "user_roles",
    "approval_flow",
    "limits",
    "audit_compliance",
    "failure_handling",
    "security",
]


@pytest.fixture
def ready_req(db_client: TestClient, db_session: Session) -> dict[str, Any]:
    """A payment-workflow requirement that meets every gate condition."""
    team = make_team(db_session)
    req = db_client.post(
        f"/api/v1/projects/{team['project']}/requirements",
        headers=BA,
        json={
            "title": "Bulk payroll upload",
            "description": "Upload and approve payroll files.",
            "requirement_type": "payment_workflow",
        },
    ).json()
    base = f"/api/v1/requirements/{req['id']}"
    db_client.post(f"{base}/stakeholders/suggestions/apply", headers=BA)
    ids = []
    for n, section in enumerate(SECTIONS, start=1):
        r = db_client.post(
            f"{base}/items",
            headers=BA,
            json={
                "item_type": "business_rule",
                "title": f"Rule {n} for {section}",
                "section": section,
            },
        )
        ids.append(r.json()["id"])
    story = db_client.post(
        f"{base}/items",
        headers=BA,
        json={
            "item_type": "user_story",
            "title": "Approve payroll batch",
            "body": {
                "as_a": "approver",
                "i_want": "to approve a batch",
                "so_that": "staff are paid",
            },
        },
    ).json()
    ac = db_client.post(
        f"{base}/items",
        headers=BA,
        json={
            "item_type": "acceptance_criterion",
            "title": "Batch queued",
            "parent_id": story["id"],
            "body": {"given": "a pending batch", "when": "approved", "then": "it is queued"},
        },
    ).json()
    ids += [story["id"], ac["id"]]
    db_client.post(
        f"{base}/trace-links",
        headers=BA,
        json={"from_item_id": ac["id"], "target_kind": "test_case", "target_ref": "TC-1"},
    )
    db_client.post(f"{base}/items/confirm", headers=PO, json={"item_ids": ids})
    return {"req": req, "base": base, "team": team}


def test_gate_requires_quality_report(db_client: TestClient, ready_req: Any) -> None:
    base = ready_req["base"]
    gate = db_client.get(f"{base}/gate", headers=BA).json()
    failing = [c["key"] for c in gate["checks"] if not c["passed"]]
    assert failing == ["quality", "reviews"]
    assert db_client.post(f"{base}/submit", headers=BA, json={}).status_code == 409
    db_client.post(f"{base}/agent-runs", headers=BA, json={"agent_key": "quality_checker"})
    _review_round(db_client, base)
    gate = db_client.get(f"{base}/gate", headers=BA).json()
    assert gate["ready"] is True, gate


REVIEWERS = {"product_owner": "po", "compliance_officer": "compliance", "security": "security"}


def _send_for_review(db_client: TestClient, base: str) -> list[dict[str, Any]]:
    r = db_client.post(f"{base}/send-for-review", headers=BA, json={"note": "Please review"})
    assert r.status_code == 201, r.text
    reviews: list[dict[str, Any]] = r.json()
    return reviews


def _review_round(db_client: TestClient, base: str) -> None:
    for rv in _send_for_review(db_client, base):
        r = db_client.post(
            f"{base}/reviews/{rv['id']}/decision",
            headers=as_user(f"{REVIEWERS[rv['role']]}@example.test", mfa=False),
            json={"decision": "approved", "checklist": ["Rules are testable"]},
        )
        assert r.status_code == 200, r.text


def _submit(db_client: TestClient, base: str) -> list[dict[str, Any]]:
    db_client.post(f"{base}/agent-runs", headers=BA, json={"agent_key": "quality_checker"})
    _review_round(db_client, base)
    r = db_client.post(f"{base}/submit", headers=BA, json={"note": "Ready"})
    assert r.status_code == 201, r.text
    reviews: list[dict[str, Any]] = r.json()
    return reviews


def test_full_approval_with_mfa_and_maker_checker(db_client: TestClient, ready_req: Any) -> None:
    base = ready_req["base"]
    reviews = _submit(db_client, base)
    assert {r["role"] for r in reviews} == {"product_owner", "compliance_officer", "security"}
    req = db_client.get(base, headers=BA).json()
    assert (req["stage"], req["status"]) == ("approval", "in_review")
    # Editing during sign-off is blocked.
    blocked = db_client.post(
        f"{base}/items", headers=BA, json={"item_type": "assumption", "title": "Late change"}
    )
    assert blocked.status_code == 409

    by_role = {r["role"]: r for r in reviews}
    url = f"{base}/reviews/{{}}/decision"
    po_review = by_role["product_owner"]["id"]
    no_mfa = db_client.post(
        url.format(po_review),
        headers=as_user("po@example.test", mfa=False),
        json={"decision": "approved"},
    )
    assert no_mfa.status_code == 403
    assert (
        db_client.post(url.format(po_review), headers=BA, json={"decision": "approved"}).status_code
        == 403
    )
    assert (
        db_client.post(url.format(po_review), headers=PO, json={"decision": "approved"}).status_code
        == 200
    )
    req = db_client.get(base, headers=BA).json()
    assert req["status"] == "in_review"  # still waiting for the other roles

    for role, email in (("compliance_officer", "compliance"), ("security", "security")):
        r = db_client.post(
            url.format(by_role[role]["id"]),
            headers=as_user(f"{email}@example.test"),
            json={"decision": "approved", "comment": "OK"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["mfa_verified"] is True

    req = db_client.get(base, headers=BA).json()
    assert (req["status"], req["is_locked"], req["current_version_label"]) == (
        "approved",
        True,
        "1.0",
    )
    items = db_client.get(f"{base}/items", headers=BA).json()
    assert all(i["confirmation_state"] == "approved" for i in items)

    h = db_client.post(f"{base}/handoff", headers=BA, json={"notes": "To architecture"})
    assert h.status_code == 201, h.text
    assert db_client.get(base, headers=BA).json()["stage"] == "handoff"
    history = db_client.get(f"{base}/transitions", headers=BA).json()
    assert [t["to_stage"] for t in history][-5:] == [
        "validation",
        "approval",
        "approval",
        "approval",
        "handoff",
    ]
    assert [t["to_status"] for t in history][-3:] == ["in_review", "approved", "approved"]
    tasks = db_client.get(
        "/api/v1/me/notifications", headers=as_user("architect@example.test")
    ).json()
    assert any("ready for design" in n["title"] for n in tasks["items"])


def test_request_changes_reopens(db_client: TestClient, ready_req: Any) -> None:
    base = ready_req["base"]
    reviews = _submit(db_client, base)
    sec = next(r for r in reviews if r["role"] == "security")
    url = f"{base}/reviews/{sec['id']}/decision"
    sec_h = as_user("security@example.test")
    assert (
        db_client.post(url, headers=sec_h, json={"decision": "changes_requested"}).status_code
        == 422
    )
    r = db_client.post(
        url, headers=sec_h, json={"decision": "changes_requested", "comment": "Add MFA rule"}
    )
    assert r.status_code == 200
    req = db_client.get(base, headers=BA).json()
    assert (req["stage"], req["status"]) == ("consolidation", "changes_requested")
    remaining = [
        r for r in db_client.get(f"{base}/reviews", headers=BA).json() if r["kind"] == "signoff"
    ]
    assert {r["decision"] for r in remaining} == {"changes_requested", "cancelled"}
    # Editing is possible again.
    ok = db_client.post(
        f"{base}/items", headers=BA, json={"item_type": "assumption", "title": "MFA via OTP"}
    )
    assert ok.status_code == 201


def test_manual_transitions(db_client: TestClient, ready_req: Any) -> None:
    base = ready_req["base"]
    r = db_client.post(
        f"{base}/transitions", headers=BA, json={"to_stage": "discovery", "reason": "Kick-off"}
    )
    assert r.json() == {"stage": "discovery", "status": "in_clarification"}
    bad = db_client.post(
        f"{base}/transitions", headers=BA, json={"to_stage": "approval", "reason": "Skip"}
    )
    assert bad.status_code == 422
    dev = db_client.post(
        f"{base}/transitions",
        headers=as_user("dev@example.test"),
        json={"to_stage": "generation", "reason": "x y z"},
    )
    assert dev.status_code == 403


def test_inbox_and_dashboard(db_client: TestClient, ready_req: Any) -> None:
    base = ready_req["base"]
    _submit(db_client, base)
    tasks = db_client.get("/api/v1/me/tasks", headers=PO).json()
    assert [t["kind"] for t in tasks["items"]] == ["sign_off"]
    title = db_client.get(base, headers=PO).json()["title"]
    assert tasks["items"][0]["requirement_title"] == title
    dash = db_client.get("/api/v1/dashboard", headers=BA).json()
    assert dash["awaiting_sign_off"] == 1
    assert dash["recent"][0]["quality"] is not None
    outsider = db_client.get("/api/v1/dashboard", headers=as_user("outsider@example.test")).json()
    assert outsider["total"] == 0


def test_review_round(db_client: TestClient, ready_req: Any, db_session: Session) -> None:
    base = ready_req["base"]
    reviews = _send_for_review(db_client, base)
    # Approvers kept on the stakeholder screen review; the owner (BA) does not.
    assert {r["role"] for r in reviews} == set(REVIEWERS)
    assert all(r["kind"] == "review" for r in reviews)
    req = db_client.get(base, headers=BA).json()
    assert (req["stage"], req["status"]) == ("validation", "in_review")
    # Content is frozen while it is reviewed.
    blocked = db_client.post(
        f"{base}/items", headers=BA, json={"item_type": "assumption", "title": "Late"}
    )
    assert blocked.status_code == 409
    tasks = db_client.get("/api/v1/me/tasks", headers=PO).json()
    assert [t["kind"] for t in tasks["items"]] == ["review"]
    by_role = {r["role"]: r for r in reviews}
    url = f"{base}/reviews/{{}}/decision"
    # Only the assigned reviewer decides; a review needs no MFA but changes need a comment.
    po = by_role["product_owner"]["id"]
    assert (
        db_client.post(url.format(po), headers=BA, json={"decision": "approved"}).status_code == 403
    )
    sec_h = as_user("security@example.test", mfa=False)
    sec = by_role["security"]["id"]
    assert (
        db_client.post(
            url.format(sec), headers=sec_h, json={"decision": "rejected", "comment": "x"}
        ).status_code
        == 422
    )
    ok = db_client.post(
        url.format(po),
        headers=as_user("po@example.test", mfa=False),
        json={"decision": "approved", "checklist": ["Scope is right"]},
    )
    assert ok.json()["checklist"] == ["Scope is right"]
    r = db_client.post(
        url.format(sec), headers=sec_h, json={"decision": "changes_requested", "comment": "AC 2"}
    )
    assert r.status_code == 200
    req = db_client.get(base, headers=BA).json()
    assert (req["stage"], req["status"]) == ("generation", "changes_requested")
    pending = [
        r for r in db_client.get(f"{base}/reviews", headers=BA).json() if r["decision"] == "pending"
    ]
    assert pending == []


def test_report_missing_requirement(db_client: TestClient, ready_req: Any) -> None:
    base = ready_req["base"]
    team = ready_req["team"]
    reviews = _send_for_review(db_client, base)
    comp = next(r for r in reviews if r["role"] == "compliance_officer")
    body = {
        "issue_type": "missing_requirement",
        "what": "No rule for files submitted after the payroll cut-off",
        "question": "What happens to a payroll file submitted after the cut-off time?",
        "owner_id": str(team["po"]),
    }
    url = f"{base}/reviews/{comp['id']}/missing"
    assert db_client.post(url, headers=PO, json=body).status_code == 403
    r = db_client.post(url, headers=as_user("compliance@example.test", mfa=False), json=body)
    assert r.status_code == 200, r.text
    req = db_client.get(base, headers=BA).json()
    assert (req["stage"], req["status"]) == ("discovery", "in_clarification")
    decisions = {
        r["role"]: r["decision"] for r in db_client.get(f"{base}/reviews", headers=BA).json()
    }
    assert decisions["compliance_officer"] == "changes_requested"
    assert decisions["security"] == "cancelled"
    qs = db_client.get(f"{base}/questions", headers=BA).json()
    raised = [q for q in qs if "cut-off time" in q["text"]]
    assert len(raised) == 1
    assert (raised[0]["status"], raised[0]["is_mandatory"]) == ("open", True)
    # The question was sent to the chosen person.
    titles = [
        n["title"] for n in db_client.get("/api/v1/me/notifications", headers=PO).json()["items"]
    ]
    assert any(raised[0]["key"] in t for t in titles)
    # The requirement owner is told too, and the link opens the new question.
    notes = db_client.get("/api/v1/me/notifications", headers=BA).json()["items"]
    told = next(n for n in notes if "reported a missing requirement" in n["title"])
    assert told["link"].endswith(f"?tab=questions&q={raised[0]['id']}")
    # Elicitation is not done until the new question is confirmed: no consolidating, no review.
    move = {"to_stage": "consolidation", "reason": "Consolidating"}
    blocked = db_client.post(f"{base}/transitions", headers=BA, json=move)
    assert blocked.status_code == 409, blocked.text
    assert "1 question is not confirmed yet" in blocked.text
    assert db_client.post(f"{base}/send-for-review", headers=BA, json={}).status_code == 409
    qurl = f"{base}/questions/{raised[0]['id']}"
    ans = db_client.post(f"{qurl}/answers", headers=PO, json={"body": "Held to the next run"})
    assert ans.status_code in (200, 201), ans.text
    assert db_client.post(f"{qurl}/send-for-review", headers=PO).status_code == 200
    assert db_client.post(f"{base}/transitions", headers=BA, json=move).status_code == 409
    # The reviewer who raised it confirms it, not the requirement owner (the BA here).
    comp_user = as_user("compliance@example.test", mfa=False)
    raised_q = next(
        q
        for q in db_client.get(f"{base}/questions", headers=BA).json()
        if q["id"] == raised[0]["id"]
    )
    assert (raised_q["raised_in_review"], raised_q["confirmer_id"]) == (
        True,
        str(team["compliance"]),
    )
    assert db_client.post(f"{qurl}/final-answer/draft", headers=BA).status_code == 403
    assert db_client.post(f"{qurl}/final-answer/draft", headers=comp_user).status_code == 200
    assert db_client.post(f"{qurl}/confirm-question", headers=BA, json={}).status_code == 403
    ok = db_client.post(f"{qurl}/confirm-question", headers=comp_user, json={})
    assert ok.status_code == 200, ok.text
    r = db_client.post(f"{base}/transitions", headers=BA, json=move)
    assert r.status_code == 200, r.text


def test_requested_changes_become_a_checklist(db_client: TestClient, ready_req: Any) -> None:
    base = ready_req["base"]
    reviews = _send_for_review(db_client, base)
    sec = next(r for r in reviews if r["role"] == "security")
    sec_h = as_user("security@example.test", mfa=False)
    r = db_client.post(
        f"{base}/reviews/{sec['id']}/decision",
        headers=sec_h,
        json={
            "decision": "changes_requested",
            "comment": "- Add an MFA rule\n\n2. Name the OTP channel",
        },
    )
    assert r.status_code == 200
    changes = db_client.get(f"{base}/change-requests", headers=BA).json()
    assert [(c["text"], c["status"], c["stage"]) for c in changes] == [
        ("Add an MFA rule", "open", "review"),
        ("Name the OTP channel", "open", "review"),
    ]
    assert changes[0]["requested_by_name"]
    gate = db_client.get(f"{base}/gate", headers=BA).json()
    check = next(c for c in gate["checks"] if c["key"] == "changes")
    assert (check["passed"], check["detail"]) == (False, "2 requested changes still open")
    # Not back to review until every change is ticked off.
    blocked = db_client.post(f"{base}/send-for-review", headers=BA, json={})
    assert blocked.status_code == 409
    assert "requested changes" in blocked.json()["error"]["message"]
    url = f"{base}/change-requests/{{}}"
    first, second = changes[0]["id"], changes[1]["id"]
    assert db_client.post(url.format(first), headers=BA, json={"done": True}).status_code == 422
    other = db_client.post(
        url.format(first), headers=as_user("dev@example.test"), json={"resolution": "Did it"}
    )
    assert other.status_code == 403
    # A product owner may edit the requirement, but only its owner marks the changes done.
    reviewer = db_client.post(url.format(first), headers=PO, json={"resolution": "Did it"})
    assert reviewer.status_code == 403
    assert "owner" in reviewer.json()["error"]["message"]
    tasks = db_client.get("/api/v1/me/tasks", headers=BA).json()["items"]
    fix = next(t for t in tasks if t["kind"] == "fix_changes")
    assert fix["link"].endswith("?tab=generate")
    done = db_client.post(url.format(first), headers=BA, json={"resolution": "Added BR-09"})
    assert done.status_code == 200
    body = done.json()
    assert (body["status"], body["resolution"]) == ("done", "Added BR-09")
    assert body["resolved_by_name"]
    # Unticking opens it again.
    undo = db_client.post(url.format(first), headers=BA, json={"done": False})
    assert (undo.json()["status"], undo.json()["resolution"]) == ("open", None)
    for cid in (first, second):
        db_client.post(url.format(cid), headers=BA, json={"resolution": "Updated the rules"})
    again = db_client.post(f"{base}/send-for-review", headers=BA, json={})
    assert again.status_code == 201, again.text


def test_split_changes() -> None:
    from app.modules.workflows.service import split_changes

    assert split_changes("* one\n\n  • two \n3) three\nplain") == ["one", "two", "three", "plain"]


def test_requested_changes_are_frozen_once_back_in_review(
    db_client: TestClient, ready_req: Any
) -> None:
    base = ready_req["base"]
    reviews = _send_for_review(db_client, base)
    sec = next(r for r in reviews if r["role"] == "security")
    db_client.post(
        f"{base}/reviews/{sec['id']}/decision",
        headers=as_user("security@example.test", mfa=False),
        json={"decision": "changes_requested", "comment": "Add an MFA rule"},
    )
    (change,) = db_client.get(f"{base}/change-requests", headers=BA).json()
    url = f"{base}/change-requests/{change['id']}"
    db_client.post(url, headers=BA, json={"resolution": "Added BR-09"})
    _send_for_review(db_client, base)
    for body in ({"done": False}, {"resolution": "Changed my mind"}):
        r = db_client.post(url, headers=PO, json=body)
        assert r.status_code == 409, r.text
    (kept,) = db_client.get(f"{base}/change-requests", headers=BA).json()
    assert (kept["status"], kept["resolution"]) == ("done", "Added BR-09")


def test_rejecting_tells_the_owner_why(db_client: TestClient, ready_req: Any) -> None:
    base = ready_req["base"]
    reviews = _submit(db_client, base)
    sec = next(r for r in reviews if r["role"] == "security")
    r = db_client.post(
        f"{base}/reviews/{sec['id']}/decision",
        headers=as_user("security@example.test"),
        json={"decision": "rejected", "comment": "Out of scope for 2027\nReplaced by REQ-004"},
    )
    assert r.status_code == 200, r.text
    assert db_client.get(base, headers=BA).json()["status"] == "rejected"
    notes = db_client.get("/api/v1/me/notifications", headers=BA).json()["items"]
    rejected = next(n for n in notes if "rejected by" in n["title"])
    assert rejected["body"] == "Out of scope for 2027\nReplaced by REQ-004"
    # Rejecting is final: it leaves no checklist to work through.
    assert db_client.get(f"{base}/change-requests", headers=BA).json() == []


def test_owner_who_is_the_only_approver_cannot_be_reviewed_until_the_owner_changes(
    db_client: TestClient, ready_req: Any
) -> None:
    base, team = ready_req["base"], ready_req["team"]
    for a in db_client.get(f"{base}/stakeholders", headers=BA).json()["assignments"]:
        if a["role"] != "product_owner":
            db_client.delete(f"{base}/stakeholders/{a['id']}", headers=BA)
    r = db_client.patch(base, headers=BA, json={"owner_id": str(team["po"])})
    assert r.status_code == 200, r.text
    told = db_client.get("/api/v1/me/notifications", headers=PO).json()["items"]
    assert any(n["title"].startswith("You now own ") for n in told)

    blocked = db_client.post(f"{base}/send-for-review", headers=BA, json={})
    assert blocked.status_code == 409
    assert "change the owner" in blocked.json()["error"]["message"]

    db_client.patch(base, headers=PO, json={"owner_id": str(team["ba"])})
    [review] = _send_for_review(db_client, base)
    assert review["reviewer_id"] == str(team["po"])
