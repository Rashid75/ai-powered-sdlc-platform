import json
from io import BytesIO
from typing import Any

import pytest
from docx import Document
from fastapi.testclient import TestClient
from httpx2 import Response
from openpyxl import load_workbook
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditEvent
from app.modules.requirements import contracts as requirements
from app.shared.actor import SYSTEM_ACTOR
from tests.factories import as_user, make_team
from tests.test_requirements import STORY, _item, _requirement
from tests.test_workflows import _submit, ready_req

__all__ = ["ready_req"]
pytestmark = pytest.mark.db

BA = as_user("ba@example.test")
FORMATS = ["docx", "xlsx", "pdf", "markdown", "json"]


@pytest.fixture
def team(db_session: Session) -> dict[str, Any]:
    return make_team(db_session)


def _export(client: TestClient, project: Any, ids: list[str], **body: Any) -> Response:
    return client.post(
        f"/api/v1/projects/{project}/exports",
        headers=body.pop("headers", BA),
        json={"format": "json", "requirement_ids": ids} | body,
    )


def _text(fmt: str, content: bytes) -> str:
    """Everything a reader sees, for each format."""
    if fmt == "docx":
        doc = Document(BytesIO(content))
        parts = [p.text for p in doc.paragraphs]
        parts += [c.text for t in doc.tables for row in t.rows for c in row.cells]
        parts += [p.text for s in doc.sections for p in s.header.paragraphs]
        return "\n".join(parts)
    if fmt == "xlsx":
        book = load_workbook(BytesIO(content))
        parts = [str(c) for s in book for row in s.iter_rows(values_only=True) for c in row if c]
        return "\n".join([*parts, *(str(s.oddHeader.left.text) for s in book)])
    if fmt == "pdf":
        return "\n".join(p.extract_text() for p in PdfReader(BytesIO(content)).pages)
    return content.decode("utf-8")


def _approve(client: TestClient, base: str) -> None:
    emails = {"product_owner": "po", "compliance_officer": "compliance", "security": "security"}
    for review in _submit(client, base):
        r = client.post(
            f"{base}/reviews/{review['id']}/decision",
            headers=as_user(f"{emails[review['role']]}@example.test"),
            json={"decision": "approved", "comment": "Looks right"},
        )
        assert r.status_code == 200, r.text


@pytest.mark.parametrize("fmt", FORMATS)
def test_every_format_carries_the_requirement_and_its_marks(
    db_client: TestClient, team: Any, fmt: str
) -> None:
    # Text that breaks careless writers: markup, a formula, control characters, a very long value.
    req = _requirement(
        db_client,
        team,
        description="=1+1 <b>Upload</b> & approve | pay ≥ 5\n" + "Every row is checked. " * 400,
    )
    story = _item(db_client, req, STORY)
    _item(
        db_client,
        req,
        {
            "item_type": "acceptance_criterion",
            "title": "Queued",
            "parent_id": story["id"],
            "body": {"given": "a batch", "when": "approved", "then": "it is queued"},
        },
    )
    r = _export(db_client, team["project"], [req["id"]], format=fmt)
    assert r.status_code == 200, r.text
    extension = {"markdown": "md"}.get(fmt, fmt)
    assert f'-REQ-001-v0.1-draft.{extension}"' in r.headers["content-disposition"]
    text = " ".join(_text(fmt, r.content).split())
    for expected in ("Bulk payroll upload", "<b>Upload</b> &", "US-001", "AC-001", "DRAFT"):
        assert expected in text
    assert "confidential" in text.lower()


def test_items_read_as_one_clean_sentence(db_client: TestClient, team: Any) -> None:
    req = _requirement(db_client, team)
    body = {"as_a": "maker", "i_want": "to add a payee.", "so_that": "I need no branch visit."}
    _item(db_client, req, {"item_type": "user_story", "title": "Add a payee", "body": body})
    limit = "Each company has at most 200 payees."
    _item(
        db_client,
        req,
        {"item_type": "constraint", "title": limit, "body": {"category": "data", "detail": limit}},
    )
    text = _export(db_client, team["project"], [req["id"]], format="markdown").text
    assert "As a maker, I want to add a payee, so that I need no branch visit.\n" in text
    assert f"- **CON-001 [Not confirmed yet]** {limit}\n" in text


def test_excel_keeps_formula_like_text_as_text(db_client: TestClient, team: Any) -> None:
    req = _requirement(db_client, team, description='=HYPERLINK("http://x.test","Pay now")')
    r = _export(db_client, team["project"], [req["id"]], format="xlsx")
    cell = load_workbook(BytesIO(r.content))["Requirements"]["H2"]
    assert (cell.value, cell.data_type) == ('=HYPERLINK("http://x.test","Pay now")', "s")


def test_unconfirmed_ai_suggestions_are_left_out_or_marked(
    db_client: TestClient, team: Any, db_session: Session
) -> None:
    req = _requirement(db_client, team)
    _item(db_client, req, {"item_type": "business_rule", "title": "Written by a person"})
    requirements.add_generated_items(
        db_session,
        SYSTEM_ACTOR,
        req["id"],
        [{"item_type": "business_rule", "title": "Guessed by the model"}],
        origin="ai",
        agent_run_id=None,
    )
    db_session.commit()
    plain = _export(db_client, team["project"], [req["id"]], format="markdown").text
    assert "Written by a person" in plain
    assert "Guessed by the model" not in plain
    assert "1 AI suggestion not confirmed by a person is left out" in plain
    marked = _export(
        db_client, team["project"], [req["id"]], format="markdown", include_ai_suggestions=True
    ).text
    assert "[AI suggestion, not confirmed]** Guessed by the model" in marked


def test_approved_baseline_shows_what_was_approved(db_client: TestClient, ready_req: Any) -> None:
    req, base = ready_req["req"], ready_req["base"]
    project = ready_req["team"]["project"]
    assert _export(db_client, project, [req["id"]], version="baseline").status_code == 404
    _approve(db_client, base)
    first = _export(db_client, project, [req["id"]]).json()
    assert (first["version"], first["mark"]) == ("1.0", "APPROVED BASELINE")
    # The sign-offs were asked for on v0.1, which became v1.0 when the last one came in.
    signed = [a for a in first["approvals"] if a["kind"] == "Sign-off"]
    assert {a["role"] for a in signed} == {"product_owner", "compliance_officer", "security"}
    assert all(a["mfa_verified"] and a["decision"] == "approved" for a in signed)
    assert first["quality"]["score"] >= 0
    assert first["changes"]["since"] is None

    db_client.post(f"{base}/changes", headers=BA, json={"reason": "Add a limit"})
    added = db_client.post(
        f"{base}/items", headers=BA, json={"item_type": "business_rule", "title": "Daily limit"}
    )
    assert added.status_code == 201, added.text
    draft = _export(db_client, project, [req["id"]]).json()
    assert (draft["version"], draft["mark"]) == ("1.1", "DRAFT")
    assert draft["approvals"] == []
    assert (draft["changes"]["since"], draft["changes"]["reason"]) == ("1.0", "Add a limit")
    assert [i["title"] for i in draft["changes"]["added"]] == ["Daily limit"]
    assert draft["changes"]["changed"] == []
    # The baseline is still the approved one, by name or by number.
    for version in ("baseline", "1.0"):
        again = _export(db_client, project, [req["id"]], version=version).json()
        assert again["items"] == first["items"]
        assert len(again["approvals"]) == len(first["approvals"])


@pytest.mark.parametrize("fmt", FORMATS)
def test_several_requirements_in_one_file(db_client: TestClient, team: Any, fmt: str) -> None:
    ids = [_requirement(db_client, team, title=f"Payment kind {n}")["id"] for n in (1, 2)]
    r = _export(db_client, team["project"], ids, format=fmt)
    assert r.status_code == 200, r.text
    text = " ".join(_text(fmt, r.content).split())
    assert "Payment kind 1" in text
    assert "Payment kind 2" in text
    assert "-requirements-" in r.headers["content-disposition"]


def test_only_the_chosen_sections_are_exported(db_client: TestClient, team: Any) -> None:
    req = _requirement(db_client, team)
    r = _export(db_client, team["project"], [req["id"]], format="markdown", sections=["decisions"])
    assert "## Decisions" in r.text
    assert "Reviews and sign-offs" not in r.text
    book = _export(db_client, team["project"], [req["id"]], format="xlsx", sections=[])
    assert load_workbook(BytesIO(book.content)).sheetnames == [
        "Summary",
        "Requirements",
        "User stories",
        "Acceptance criteria",
        "Rules and constraints",
    ]


def test_export_respects_access_and_is_audited(
    db_client: TestClient, team: Any, db_session: Session
) -> None:
    ids = [_requirement(db_client, team)["id"] for _ in range(2)]
    outsider = as_user("outsider@example.test")
    assert _export(db_client, team["project"], ids, headers=outsider).status_code == 404
    # Ids must belong to the project they are exported from.
    assert _export(db_client, team["project"], [ids[0], str(team["admin"])]).status_code == 404
    assert _export(db_client, team["project"], ids, version="0.1").status_code == 422
    assert _export(db_client, team["project"], []).status_code == 422
    assert _export(db_client, team["project"], ids[:1], format="pdf").status_code == 200
    assert _export(db_client, team["project"], ids).status_code == 200
    events = db_session.scalars(
        select(AuditEvent)
        .where(AuditEvent.action == "requirement.exported")
        .order_by(AuditEvent.occurred_at)
    ).all()
    assert [(e.entity_type, e.summary) for e in events] == [
        ("requirement", "REQ-001 v0.1 exported as pdf (draft)"),
        ("project", "2 requirements exported as json (draft)"),
    ]
    assert json.dumps(events[1].event_metadata).count("REQ-") == 2
