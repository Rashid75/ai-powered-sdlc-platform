"""A stand-in for the AI model in tests: no network, and the same answer every time.

``install`` gives every AI task a model on a synthetic provider and answers its calls here, from
the prompt alone, like a real model would. It checks what the platform does with an answer; it
says nothing about the quality of real models. Test-only: the platform has no such engine.
"""

import json
import re
from collections.abc import Callable
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.ai_providers import service
from app.modules.ai_providers.adapters import CallSpec, Reply
from app.modules.ai_providers.models import AIModel, Provider, TaskRoute
from app.modules.ai_providers.tasks import TASKS
from app.modules.documents.extract import Block

AMBIGUOUS = {
    "fast": "Define a measurable response time (e.g. p95 < 2 s).",
    "quickly": "Define a measurable time limit.",
    "secure": "State the concrete controls (MFA, encryption, roles).",
    "user-friendly": "Describe the usability criteria to test against.",
    "easy": "Describe what 'easy' means as a testable criterion.",
    "etc": "List all cases explicitly instead of 'etc'.",
    "as needed": "State who decides and when.",
    "appropriate": "Say what is appropriate and who decides.",
    "some": "Quantify 'some'.",
    "several": "Quantify 'several'.",
    "flexible": "State which variations must be supported.",
    "real-time": "State the maximum acceptable delay.",
    "support": "State exactly what 'support' includes.",
}

SECTION_HINTS: dict[str, tuple[str, ...]] = {
    "business_objective": (
        "objective",
        "goal",
        "so that",
        "reduce",
        "increase",
        "improve",
        "because",
    ),
    "scope": ("scope", "in scope", "out of scope", "only", "excluding"),
    "user_roles": ("user", "role", "admin", "maker", "checker", "approver", "customer", "operator"),
    "approval_flow": ("approve", "approval", "maker", "checker", "authoris", "authoriz"),
    "limits": ("limit", "maximum", "minimum", "threshold", "cap", "sar", "aed", "bhd"),
    "audit_compliance": ("audit", "log", "retention", "regulat", "compliance", "sama", "pdpl"),
    "failure_handling": ("fail", "error", "retry", "reject", "timeout", "reversal", "rollback"),
    "security": ("mfa", "2fa", "otp", "encrypt", "permission", "role-based", "authentication"),
    "user_journeys": ("journey", "flow", "step", "screen", "navigate"),
    "business_rules": ("must", "rule", "shall", "only if", "cannot"),
    "nfrs": ("performance", "availability", "uptime", "response time", "latency", "throughput"),
    "interface_contract": ("api", "endpoint", "payload", "schema", "version"),
    "data_mapping": ("field", "mapping", "data", "format"),
    "regulation": ("regulation", "circular", "article", "law", "deadline"),
    "impact": ("impact", "affected", "customers"),
    "controls": ("control", "evidence", "check"),
    "screens": ("screen", "page", "button", "label", "form"),
    "accessibility": ("accessib", "arabic", "rtl", "contrast", "screen reader"),
    "current_behaviour": ("currently", "today", "steps to reproduce", "bug", "error"),
    "expected_behaviour": ("expected", "should"),
}

# Only the roles the business requirement phase needs (see stakeholders.PHASE_ROLES); other
# specialists join in later phases.
ROLE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "compliance_officer": ("regulat", "compliance", "sama", "pdpl", "aml", "kyc", "audit"),
    "security": ("security", "mfa", "otp", "password", "encrypt", "fraud", "access"),
    "solution_architect": ("api", "integration", "core banking", "architecture", "migration"),
}


def _text(ctx: dict[str, Any]) -> str:
    req = ctx["read_requirement"]
    parts = [req["title"], req["description"], req.get("business_objective") or ""]
    for item in ctx.get("read_items", []):
        parts.append(item["title"])
        parts.extend(str(v) for v in item.get("body", {}).values())
    for q in ctx.get("read_questions", []):
        if q.get("accepted_answer"):
            parts.append(q["accepted_answer"])
    return " ".join(parts).lower()


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if len(s.strip()) > 8]


# ---------------------------------------------------------------- requirement analyst


SYSTEM_HINTS: dict[str, tuple[str, ...]] = {
    "Core banking API": (
        "core banking",
        "account",
        "payment",
        "beneficiar",
        "transfer",
        "payroll",
        "salary",
    ),
    "Payment gateway": ("card", "gateway", "acquir"),
    "Notifications": ("notif", "sms", "email", "alert", "otp"),
    "Identity & access": ("login", "sign in", "role", "permission", "mfa", "approv"),
    "Reporting": ("report", "statement", "export", "dashboard"),
    "Jira": ("jira",),
}

SCOPE_HINTS: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (
        ("web", "mobile", "app", "api", "portal", "channel"),
        "Channels are not stated",
        "Which channels are in scope (web, mobile app, open API)?",
    ),
    (
        ("out of scope", "not in scope", "excluded", "phase 2", "later phase"),
        "Scope boundary is not stated",
        "What is explicitly out of scope for this release?",
    ),
)


def _first_sentence(text: str) -> str:
    sentences = _sentences(text)
    return sentences[0].rstrip(".") + "." if sentences else text.strip()


def analyse(ctx: dict[str, Any]) -> dict[str, Any]:
    text = _text(ctx)
    req = ctx["read_requirement"]
    template = ctx["read_template"]
    existing = {f["text"].lower() for f in ctx.get("read_findings", [])}
    bank = {q["section"]: q for q in template["question_bank"]}
    findings: list[dict[str, Any]] = []
    questions: list[dict[str, Any]] = []
    missing: list[str] = []

    def add(kind: str, title: str, msg: str, severity: str, section: str | None = None) -> bool:
        if msg.lower() in existing:
            return False
        findings.append(
            {"kind": kind, "title": title, "text": msg, "severity": severity, "section": section}
        )
        return True

    for section in template["mandatory_sections"]:
        hints = SECTION_HINTS.get(section["key"], (section["key"].replace("_", " "),))
        if any(h in text for h in hints):
            continue
        # A filled-in business objective field covers that section, whatever its wording.
        if section["key"] == "business_objective" and (req.get("business_objective") or "").strip():
            continue
        missing.append(section["title"].lower())
        detail = section.get("description") or ""
        msg = f"Mandatory section '{section['title']}' is not covered: {detail}".strip()
        if not add("gap", f"{section['title']} not defined", msg, "high", section["key"]):
            continue
        bq = bank.get(section["key"])
        questions.append(
            {
                "text": bq["text"]
                if bq
                else f"Please describe the {section['title'].lower()} for this requirement.",
                "rationale": (bq or {}).get("rationale")
                or f"Required by template {template['name']}",
                "section": section["key"],
                "suggested_role": (bq or {}).get("suggested_role"),
                "mandatory": True,
                "options": (bq or {}).get("options", []),
                "finding_index": len(findings) - 1,
            }
        )
    for word, advice in AMBIGUOUS.items():
        if re.search(rf"\b{re.escape(word)}\b", text):
            add(
                "ambiguity",
                f"'{word.capitalize()}' is not measurable",
                f"Ambiguous term '{word}'. {advice}",
                "medium",
            )
    if not re.search(r"\d", req["description"]):
        add(
            "assumption",
            "No figures given",
            "No figures (limits, volumes, timings) are given; values will be assumed until "
            "confirmed.",
            "medium",
        )
    for hints, title, question in SCOPE_HINTS:
        if not any(h in text for h in hints):
            add("scope_question", title, question, "low")
    payment = req["requirement_type"] in ("payment_workflow", "regulatory_change")
    if payment:
        add(
            "risk",
            "Regulated money movement",
            "Money movement / regulated change: confirm maker-checker, audit trail and regulator "
            "reporting impact.",
            "high",
            "audit_compliance",
        )
    _existing_system(ctx, add, findings, questions)
    _code_index(ctx, add, findings, questions)
    _open_decisions(ctx, add, findings, questions)
    systems = [name for name, hints in SYSTEM_HINTS.items() if any(h in text for h in hints)]
    impact_reason = (
        "money movement"
        if req["requirement_type"] == "payment_workflow"
        else "regulated change"
        if req["requirement_type"] == "regulatory_change"
        else "customer-facing change"
        if req["requirement_type"] in ("new_feature", "api_integration")
        else "limited change"
    )
    impact = (
        "high"
        if payment
        else "medium"
        if req["requirement_type"] in ("new_feature", "api_integration")
        else "low"
    )
    gap_text = ", ".join(missing[:5]) if missing else ""
    summary = _first_sentence(req["description"])
    summary += (
        f" The submission does not yet define {gap_text}."
        if gap_text
        else " All mandatory template sections are at least mentioned."
    )
    return {
        "summary": summary[:2000],
        "profile": {"impact": impact, "impact_reason": impact_reason, "systems": systems[:10]},
        "findings": findings[:40],
        "questions": questions[:30],
    }


def _title_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", text.lower())}


def _existing_system(
    ctx: dict[str, Any],
    add: Any,
    findings: list[dict[str, Any]],
    questions: list[dict[str, Any]],
) -> None:
    """Rules-engine version of the existing-system check: another requirement with nearly the same
    title is a likely duplicate; otherwise strongly overlapping requirements are flagged as touching
    existing (approved) or in-progress behaviour. It cannot tell a real conflict apart, so it never
    reports one: the AI analyst does that."""
    knowledge = ctx.get("read_project_knowledge") or {}
    req = ctx["read_requirement"]
    mine = _title_words(req["title"])
    by_req: dict[str, list[dict[str, Any]]] = {}
    for p in knowledge.get("passages", []):
        # Project documentation has no requirement: group it by document.
        by_req.setdefault(p["requirement_key"] or p["requirement_title"], []).append(p)
    reported = 0
    for key, passages in by_req.items():
        if reported >= 3:
            break
        best = max(passages, key=lambda p: p["relevance"])
        title = passages[0]["requirement_title"]
        status = passages[0]["status"]
        documentation = status == "documentation"
        state = {"approved": "approved", "documentation": "current-system documentation"}.get(
            status, "still in progress"
        )
        theirs = set() if documentation else _title_words(title)
        common = mine & theirs
        refs = [p["ref"] for p in sorted(passages, key=lambda p: -p["relevance"])[:3]]
        citation = {"citations": refs}
        if mine and theirs and len(common) >= max(2, round(0.66 * min(len(mine), len(theirs)))):
            ok = add(
                "duplicate",
                f"May duplicate {key}",
                f"{key} '{title}' ({state}) asks for something very similar. Check whether this "
                "requirement should extend it instead.",
                "high",
            )
            role, ask = (
                "product_owner",
                (
                    f"Is this the same need as {key} '{title}', or is it different? If different, "
                    "what does this one add?"
                ),
            )
        elif best["relevance"] >= 3:
            ok = add(
                "impact",
                f"Touches {key}",
                (
                    f"This touches behaviour described in {title} ({state})."
                    if documentation
                    else f"This touches behaviour described in {key} '{title}' ({state})."
                )
                + " Confirm whether it changes how that works today.",
                "medium",
            )
            role, ask = (
                "solution_architect",
                (
                    f"Does this requirement change what {title} describes? If so, how?"
                    if documentation
                    else f"Does this requirement change how {key} '{title}' works? If so, how?"
                ),
            )
        else:
            continue
        if not ok:
            continue
        findings[-1].update(citation)
        reported += 1
        questions.append(
            {
                "text": ask,
                "rationale": f"Overlaps with {key} in the same project",
                "section": None,
                "suggested_role": role,
                "mandatory": False,
                "options": [],
                "finding_index": len(findings) - 1,
            }
        )


def _plain(number: str) -> str:
    """2.50 and 2.5 are the same value; 20000 keeps its zeros."""
    return number.rstrip("0").rstrip(".") if "." in number else number


def _code_index(
    ctx: dict[str, Any],
    add: Any,
    findings: list[dict[str, Any]],
    questions: list[dict[str, Any]],
) -> None:
    """Rules-engine version of the code check: a business-rule constant about the same thing with
    a value the requirement does not mention, and existing routes or entities that strongly
    overlap, are flagged for a person to confirm. Like the requirement check it never reports a
    conflict (it cannot tell one apart from a coincidence); every flag cites its file and line."""
    code = ctx.get("read_code_index") or {}
    passages = code.get("passages") or []
    if not passages:
        return
    numbers = {_plain(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", _text(ctx))}
    reported = 0
    for p in passages:
        if reported >= 3:
            break
        kind = p.get("symbol_kind")
        where = f"{p['path']} line {p['line']} ({p['repository']} at {p['commit_sha'][:7]})"
        if kind == "rule" and numbers:
            name, _, value = p["text"].partition(" = ")
            value = value.split(",", 1)[0].strip()
            if not re.fullmatch(r"-?\d+(?:\.\d+)?", value) or _plain(value) in numbers:
                continue
            ok = add(
                "impact",
                f"Existing rule {name.removeprefix('rule ')}",
                f"The current code sets {name.removeprefix('rule ')} = {value} in {where}, a "
                "value this requirement does not mention. Confirm whether it changes.",
                "high",
            )
            ask = (
                f"The code currently uses {name.removeprefix('rule ')} = {value}. Should this "
                "requirement change that value, and to what?"
            )
        elif kind in ("route", "entity") and p.get("relevance", 0) >= 2:
            label = "API route" if kind == "route" else "data entity"
            ok = add(
                "impact",
                f"Existing {label} in the code",
                f"The current code already has the {label} {p['text'].split(', in ')[0]} in "
                f"{where}. Confirm whether this requirement changes or reuses it.",
                "medium",
            )
            ask = f"Does this requirement change or reuse the existing {label} in {p['path']}?"
        else:
            continue
        if not ok:
            continue
        findings[-1]["citations"] = [p["ref"]]
        reported += 1
        questions.append(
            {
                "text": ask,
                "rationale": "Found in the code of the current system",
                "section": None,
                "suggested_role": "solution_architect",
                "mandatory": False,
                "options": [],
                "finding_index": len(findings) - 1,
            }
        )


def _open_decisions(
    ctx: dict[str, Any],
    add: Any,
    findings: list[dict[str, Any]],
    questions: list[dict[str, Any]],
) -> None:
    """Business choices left open in the requirement or a confirmed answer ('to be agreed')."""
    req = ctx["read_requirement"]
    texts = [
        (
            req.get("key") or "the requirement",
            f"{req['description']} {req.get('business_objective') or ''}",
        )
    ]
    texts += [(a["question_key"], a["answer"]) for a in ctx.get("read_confirmed_answers", [])]
    for where, text in texts:
        for sentence in _sentences(text):
            if not UNDECIDED.search(sentence):
                continue
            quote = sentence[:200]
            if add(
                "decision",
                f"Open decision in {where}",
                f"'{quote}' leaves a business decision open.",
                "medium",
            ):
                questions.append(
                    {
                        "text": f"Please decide: '{quote}'. What is the agreed value or rule?",
                        "rationale": f"Left open in {where}",
                        "section": None,
                        "suggested_role": "product_owner",
                        "mandatory": True,
                        "options": [],
                        "finding_index": len(findings) - 1,
                    }
                )
            break


# ---------------------------------------------------------------- answer checker

UNDECIDED = re.compile(
    r"\b(tbd|tbc|to be (agreed|confirmed|decided|defined|determined)|not (yet )?decided|"
    r"undecided|will (check|confirm|decide)|let me check|not sure)\b",
    re.IGNORECASE,
)


def check_answers(ctx: dict[str, Any]) -> dict[str, Any]:
    """Offline: only finds wording that puts a decision off. Comparing what answers mean needs
    a model, so no conflicts are claimed."""
    undecided = [
        {
            "title": f"{a['question_key']} leaves a decision open",
            "description": f"The answer says: {a['answer'][:500]}",
            "question_key": a["question_key"],
            "follow_up_question": f"What is the final decision on: {a['question'][:500]}",
        }
        for a in ctx["read_confirmed_answers"]
        if UNDECIDED.search(a["answer"])
    ][:10]
    return {
        "summary": "Offline check: looked for undecided wording only; contradictions between "
        "answers were not checked.",
        "conflicts": [],
        "undecided": undecided,
    }


# ---------------------------------------------------------------- requirement engineer


def _actor(text: str) -> str:
    for word in (
        "approver",
        "maker",
        "checker",
        "admin",
        "operator",
        "customer",
        "corporate user",
        "finance",
        "user",
    ):
        if word in text.lower():
            return word
    return "business user"


def generate(ctx: dict[str, Any]) -> dict[str, Any]:
    req = ctx["read_requirement"]
    template = ctx["read_template"]
    existing_titles = {i["title"].lower() for i in ctx.get("read_items", [])}
    items: list[dict[str, Any]] = []

    def add(item: dict[str, Any]) -> None:
        if item["title"].lower() not in existing_titles:
            existing_titles.add(item["title"].lower())
            items.append(item)

    src_desc = [{"source_type": "manual", "reference": f"{req['key']} description"}]
    actor = _actor(req["description"])
    statements = _sentences(req["description"])
    for n, s in enumerate(statements[:8], start=1):
        low = s.lower()
        if any(w in low for w in ("must", "shall", "cannot", "only", "never")):
            add(
                {
                    "ref": f"br{n}",
                    "item_type": "business_rule",
                    "title": s[:300],
                    "body": {},
                    "section": "business_rules",
                    "parent_ref": None,
                    "confidence": 0.6,
                    "sources": src_desc,
                }
            )
        else:
            add(
                {
                    "ref": f"fr{n}",
                    "item_type": "functional_requirement",
                    "title": s[:300],
                    "body": {},
                    "section": None,
                    "parent_ref": "us1" if req["title"].lower() not in existing_titles else None,
                    "confidence": 0.5,
                    "sources": src_desc,
                }
            )
    story_ref = "us1"
    add(
        {
            "ref": story_ref,
            "item_type": "user_story",
            "title": req["title"][:300],
            "body": {
                "as_a": actor,
                "i_want": req["title"].lower(),
                "so_that": (req.get("business_objective") or "the business objective is met"),
            },
            "section": "user_journeys",
            "parent_ref": None,
            "confidence": 0.6,
            "sources": src_desc,
        }
    )
    if any(i["ref"] == story_ref for i in items):
        add(
            {
                "ref": "ac1",
                "item_type": "acceptance_criterion",
                "title": "Happy path completes",
                "body": {
                    "given": f"an authorised {actor}",
                    "when": f"they {req['title'].lower()}",
                    "then": "the request is completed and recorded in the audit trail",
                },
                "section": None,
                "parent_ref": story_ref,
                "confidence": 0.6,
                "sources": src_desc,
            }
        )
        add(
            {
                "ref": "ac2",
                "item_type": "acceptance_criterion",
                "title": "Unauthorised user is refused",
                "body": {
                    "given": "a user without the required role",
                    "when": "they attempt the action",
                    "then": "the action is refused and the attempt is logged",
                },
                "section": "security",
                "parent_ref": story_ref,
                "confidence": 0.7,
                "sources": src_desc,
            }
        )
    for q in ctx.get("read_questions", []):
        answer = q.get("accepted_answer")
        if q.get("status") == "confirmed" and answer:
            add(
                {
                    "ref": f"ans{q['key']}",
                    "item_type": "business_rule",
                    "title": f"{answer[:250]}",
                    "body": {"detail": f"Answer to {q['key']}: {q['text'][:500]}"},
                    "section": None,
                    "parent_ref": None,
                    "confidence": 0.8,
                    "sources": [
                        {"source_type": "answer", "reference": f"{q['key']} (confirmed answer)"}
                    ],
                }
            )
    for d in ctx.get("read_decisions", []):
        add(
            {
                "ref": f"dec{d['key']}",
                "item_type": "business_rule",
                "title": d["title"][:300],
                "body": {"detail": d["decision"][:2000]},
                "section": None,
                "parent_ref": None,
                "confidence": 0.9,
                "sources": [{"source_type": "decision", "reference": d["key"]}],
            }
        )
    nfrs = [
        ("security", "Approval actions require MFA step-up", "100% of approval actions"),
        (
            "audit",
            "All state changes are written to an append-only audit trail",
            "Retained for at least 10 years or per policy",
        ),
        ("performance", "Interactive pages respond quickly", "p95 < 2 s at expected peak load"),
        ("availability", "Service availability during business hours", ">= 99.9% monthly"),
    ]
    for n, (cat, title, target) in enumerate(nfrs, start=1):
        add(
            {
                "ref": f"nfr{n}",
                "item_type": "nfr",
                "title": title,
                "body": {"category": cat, "target": target},
                "section": "nfrs",
                "parent_ref": None,
                "confidence": 0.5,
                "sources": [
                    {"source_type": "manual", "reference": f"Template {template['code']} defaults"}
                ],
            }
        )
    add(
        {
            "ref": "con1",
            "item_type": "constraint",
            "title": "Personal and financial data stays in approved jurisdictions",
            "body": {
                "category": "regulatory",
                "detail": "PDPL / SAMA CSF data residency; "
                "cross-border transfer only with an approved legal basis.",
            },
            "section": "audit_compliance",
            "parent_ref": None,
            "confidence": 0.7,
            "sources": src_desc,
        }
    )
    if template["requirement_type"] in ("payment_workflow", "api_integration"):
        for n, scenario in enumerate(
            (
                "The request is submitted twice (duplicate)",
                "A downstream system times out mid-processing",
                "The value exceeds the configured limit",
            ),
            start=1,
        ):
            add(
                {
                    "ref": f"ec{n}",
                    "item_type": "edge_case",
                    "title": scenario,
                    "body": {"scenario": scenario, "expected_behaviour": "To be confirmed"},
                    "section": "failure_handling",
                    "parent_ref": None,
                    "confidence": 0.6,
                    "sources": src_desc,
                }
            )
    return {"summary": f"{len(items)} draft items generated for review.", "items": items[:80]}


# ---------------------------------------------------------------- quality checker


def quality(ctx: dict[str, Any]) -> dict[str, Any]:
    items = [i for i in ctx.get("read_items", []) if i["state"] != "rejected"]
    template = ctx["read_template"]
    links = ctx.get("read_trace_links", [])
    issues: list[dict[str, Any]] = []
    sections = {s["key"] for s in template["mandatory_sections"]}
    covered = {
        i["section"]
        for i in items
        if i["section"] and i["state"] in ("stakeholder_confirmed", "approved")
    }
    completeness = round(100 * len(covered & sections) / len(sections)) if sections else 100
    for s in sorted(sections - covered):
        issues.append(
            {
                "severity": "high",
                "item_key": None,
                "text": f"No confirmed item covers mandatory section '{s}'",
            }
        )
    text_items = [i for i in items if i["type"] != "acceptance_criterion"]
    vague = [
        i
        for i in items
        if any(
            re.search(
                rf"\b{re.escape(w)}\b",
                (i["title"] + " " + " ".join(map(str, i["body"].values()))).lower(),
            )
            for w in AMBIGUOUS
        )
    ]
    for i in vague:
        issues.append(
            {"severity": "medium", "item_key": i["key"], "text": "Contains an ambiguous term"}
        )
    clarity = 100 - round(100 * len(vague) / len(items)) if items else 0
    stories = [i for i in items if i["type"] == "user_story"]
    criteria = [i for i in items if i["type"] == "acceptance_criterion"]
    with_ac = {c["parent_id"] for c in criteria}
    for s in stories:
        if s["id"] not in with_ac:
            issues.append(
                {
                    "severity": "high",
                    "item_key": s["key"],
                    "text": "Story has no acceptance criteria",
                }
            )
    testability = (
        round(100 * sum(1 for s in stories if s["id"] in with_ac) / len(stories)) if stories else 0
    )
    titles = [i["title"].strip().lower() for i in text_items]
    dupes = {t for t in titles if titles.count(t) > 1}
    for t in dupes:
        issues.append(
            {"severity": "medium", "item_key": None, "text": f"Duplicate item: '{t[:80]}'"}
        )
    consistency = 100 - min(100, 20 * len(dupes))
    # In the requirement phase an item is traced when it cites a source (answer, decision,
    # document) and, for an acceptance criterion, hangs under its story. Links to tests or delivery
    # issues only exist after handoff, so they are not expected here.
    traced = [
        i
        for i in items
        if (i.get("source_count") or 0) > 0
        and (i["type"] != "acceptance_criterion" or i.get("parent_id"))
    ]
    for i in items:
        if i not in traced:
            issues.append(
                {"severity": "low", "item_key": i["key"], "text": "Cites no source or story"}
            )
    traceability = round(100 * len(traced) / len(items)) if items else 0
    linked = {link["from_item_id"] for link in links}
    unconfirmed = [i for i in items if i["state"] in ("ai_suggestion", "draft")]
    for i in unconfirmed:
        issues.append(
            {
                "severity": "medium",
                "item_key": i["key"],
                "text": "Not yet confirmed by a stakeholder",
            }
        )
    confirmation = 100 - round(100 * len(unconfirmed) / len(items)) if items else 0
    dims = {
        "completeness": completeness,
        "clarity": clarity,
        "testability": testability,
        "consistency": consistency,
        "traceability": traceability,
        "confirmation": confirmation,
    }
    weights = {
        "completeness": 25,
        "clarity": 15,
        "testability": 20,
        "consistency": 10,
        "traceability": 10,
        "confirmation": 20,
    }
    overall = round(sum(dims[k] * w for k, w in weights.items()) / 100)
    stories_ok = sum(1 for s in stories if s["id"] in with_ac)
    comments = {
        "completeness": f"{len(covered & sections)}/{len(sections)} mandatory sections confirmed",
        "clarity": f"{len(vague)} items with ambiguous terms",
        "testability": f"{stories_ok}/{len(stories)} stories have criteria",
        "consistency": f"{len(dupes)} duplicates",
        "traceability": f"{len(traced)}/{len(items)} items cite their source"
        + (f"; {len(linked)} linked downstream" if linked else ""),
        "confirmation": f"{len(unconfirmed)} items awaiting confirmation",
    }
    return {
        "summary": f"Quality score {overall} (template minimum {template['min_quality_score']}).",
        "overall_score": overall,
        "dimensions": [{"name": k, "score": v, "comment": comments[k]} for k, v in dims.items()],
        "issues": issues[:60],
    }


# ---------------------------------------------------------------- stakeholder answers


def assist(prompt: str) -> dict[str, Any]:
    notes = prompt.split("The person's notes: ", 1)[1].rsplit("\n</context>", 1)[0]
    if notes != "(none)":
        return {"answer": notes, "needs_your_input": []}
    # Leaves the listing of the gap out, as models sometimes do.
    return {"answer": "[confirm: your answer]", "needs_your_input": []}


def final_answer(prompt: str) -> dict[str, Any]:
    given = re.findall(r"^Answer \d+ by [^:]*: (.*)$", prompt, flags=re.M)
    return {"final_answer": "\n\n".join(given), "open_points": [], "contradictions": []}


# ---------------------------------------------------------------- document extraction


def extraction(prompt: str) -> dict[str, Any]:
    found = []
    for line in prompt.splitlines():
        m = re.match(r"\[p([^\]]*)\]\[([^\]]*)\] (.*)", line)
        if m:
            page, section, text = m.groups()
            found.append(
                Block(text, None if page == "-" else int(page), None if section == "-" else section)
            )
    return {"statements": statements(found)}


def classify(text: str) -> tuple[str, float]:
    low = text.lower()
    if re.search(r"\bas an? .+\bi (want|need)\b", low):
        return "user_story", 0.85
    if re.search(r"\bgiven\b.+\bwhen\b.+\bthen\b", low):
        return "acceptance_criterion", 0.8
    if re.search(r"\b(assum|presum)", low):
        return "assumption", 0.75
    if re.search(
        r"(\d+\s*(ms|seconds?|minutes?|%|tps|rps)|uptime|availability|latency|encrypt)", low
    ):
        return "nfr", 0.7
    if re.search(r"\b(regulat|law|circular|pdpl|sama|cbuae|cbb)\b", low):
        return "constraint", 0.65
    if re.search(r"\b(must|shall|cannot|must not|only|never|required)\b", low):
        return "business_rule", 0.7
    if re.search(r"\b(should|will|can|allow|enable|support)\b", low):
        return "functional_requirement", 0.55
    return "functional_requirement", 0.3


def statements(found: list[Block]) -> list[dict[str, object]]:
    out = []
    for b in found:
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", b.text):
            sentence = sentence.strip()
            if len(sentence) < 15:
                continue
            kind, confidence = classify(sentence)
            out.append(
                {
                    "text": sentence[:2000],
                    "page": b.page,
                    "section": b.section,
                    "suggested_type": kind,
                    "confidence": confidence,
                }
            )
            if len(out) >= 400:
                return out
    return out


# ---------------------------------------------------------------- the provider

MODEL_ID = "fake-model"
SYSTEM = UUID(int=0)


def _context(prompt: str) -> Any:
    return json.loads(prompt.removeprefix("<context>\n").removesuffix("\n</context>"))


# Which answer, by the name of the output the caller asked for.
ANSWERS: dict[str, Callable[[str], dict[str, Any]]] = {
    "AnalysisOutput": lambda p: analyse(_context(p)),
    "AnswerCheckOutput": lambda p: check_answers(_context(p)),
    "GenerationOutput": lambda p: generate(_context(p)),
    "QualityOutput": lambda p: quality(_context(p)),
    "ExtractionOutput": extraction,
    "AnswerAssistAI": assist,
    "FinalAnswerAI": final_answer,
}


def call_model(spec: CallSpec, *, system: str, prompt: str, schema: dict[str, Any]) -> Reply:
    return ANSWERS[schema["title"]](prompt), 100, 20


def install(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_SECRET_AI_FAKE", "synthetic-test-key")
    monkeypatch.setenv("APP_SECRET_HOSTS_AI_FAKE", "ai.example.test")
    monkeypatch.setattr(service, "call_model", call_model)
    by = {"created_by": SYSTEM, "updated_by": SYSTEM}
    provider = Provider(
        name="Fake AI (test)",
        kind="openai_compatible",
        base_url="https://ai.example.test/v1",
        secret_ref="AI_FAKE",  # noqa: S106 - a name, not a value
        data_residency="Nowhere",
        max_classification="restricted",
        is_enabled=True,
        **by,
    )
    session.add(provider)
    session.flush()
    model = AIModel(
        provider_id=provider.id, model_id=MODEL_ID, display_name="Fake model", is_enabled=True, **by
    )
    session.add(model)
    session.flush()
    session.add_all(TaskRoute(task=key, model_pk=model.id, retry_count=0, **by) for key in TASKS)
    session.flush()


def route(session: Session, task: str) -> TaskRoute:
    return session.scalars(select(TaskRoute).where(TaskRoute.task == task)).one()
