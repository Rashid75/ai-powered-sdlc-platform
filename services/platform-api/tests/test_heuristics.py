"""Unit tests for the built-in (no external model) requirement analyst."""

from typing import Any

from app.modules.agents import heuristics

TEMPLATE: dict[str, Any] = {
    "name": "Payment / payroll workflow",
    "mandatory_sections": [
        {"key": "business_objective", "title": "Business objective", "description": "Why"},
        {"key": "user_roles", "title": "User roles", "description": "Who"},
    ],
    "question_bank": [],
}


def _ctx(objective: str | None, description: str = "Users manage beneficiaries.") -> dict[str, Any]:
    return {
        "read_requirement": {
            "title": "Corporate beneficiary management",
            "description": description,
            "business_objective": objective,
            "requirement_type": "payment_workflow",
        },
        "read_template": TEMPLATE,
        "read_items": [],
        "read_findings": [],
        "read_questions": [],
    }


def test_filled_objective_field_covers_the_section() -> None:
    with_objective = heuristics.analyse(_ctx("Pay new suppliers without calling the branch"))
    without = heuristics.analyse(_ctx(None))

    def gaps(out: dict[str, Any]) -> set[str]:
        return {f["section"] for f in out["findings"] if f["kind"] == "gap"}

    assert "business_objective" not in gaps(with_objective)
    assert "business_objective" in gaps(without)


def test_output_has_titles_summary_and_profile() -> None:
    out = heuristics.analyse(_ctx(None, "Corporate users create beneficiaries for payments."))
    assert all(f["title"] for f in out["findings"])
    assert out["summary"].startswith("Corporate users create beneficiaries for payments.")
    assert "does not yet define" in out["summary"]
    assert out["profile"] == {
        "impact": "high",
        "impact_reason": "money movement",
        "systems": ["Core banking API"],
    }
    assert {"gap", "assumption", "scope_question", "risk"} <= {f["kind"] for f in out["findings"]}
