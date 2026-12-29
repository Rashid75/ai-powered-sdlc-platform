"""Deterministic orchestration rules (no AI involved).

Approval gate (all must pass before submission; sign-offs complete approval):
  mandatory questions answered, no open conflicts, mandatory stakeholder roles assigned,
  no unconfirmed drafts or AI suggestions, at least one user story, every story has acceptance
  criteria, quality score >= template minimum for the current version.
Sign-off: one approved review per template approval role, by a named person holding that role,
with MFA, who is not the requirement owner (maker-checker) and signs for one role only.
"""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, ForbiddenError, NotFoundError, ValidationFailedError
from app.modules.audit.contracts import record_event
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import Permission
from app.modules.notifications import contracts as notifications
from app.modules.policies import contracts as policies
from app.modules.requirements import contracts as requirements
from app.modules.requirements.contracts import RequirementSummary
from app.modules.stakeholders import contracts as stakeholders
from app.modules.workflows.models import ChangeRequest, Handoff, Review, Transition
from app.shared.actor import Actor

STAGES = (
    "intake",
    "ai_analysis",
    "stakeholders",
    "discovery",
    "consolidation",
    "generation",
    "validation",
    "approval",
    "handoff",
)
# Stages a person can move to directly (approval and handoff have dedicated actions).
MANUAL = STAGES[:7]
STATUS_FOR_STAGE = {"discovery": "in_clarification"}


@dataclass
class Check:
    key: str
    label: str
    passed: bool
    detail: str


def _link(req_id: UUID) -> str:
    return f"/requirements/{req_id}?tab=approval"


def _log(
    session: Session,
    actor: Actor,
    req: RequirementSummary,
    to_stage: str,
    to_status: str,
    reason: str,
) -> RequirementSummary:
    session.add(
        Transition(
            requirement_id=req.id,
            from_stage=req.stage,
            to_stage=to_stage,
            from_status=req.status,
            to_status=to_status,
            reason=reason,
            created_by=actor.id,
        )
    )
    return requirements.set_stage_status(
        session, actor, req.id, stage=to_stage, status=to_status, reason=reason
    )


# ---------------------------------------------------------------- gate


def evaluate_gate(session: Session, req: RequirementSummary) -> list[Check]:
    template = policies.get_template(session, req.template_id)
    counts = stakeholders.gate_counts(session, req.id)
    items = requirements.list_items(session, req.id)
    stories = [i for i in items if i.item_type == "user_story"]
    with_ac = {i.parent_id for i in items if i.item_type == "acceptance_criterion"}
    unconfirmed = [i for i in items if i.confirmation_state in ("draft", "ai_suggestion")]
    missing_roles = sorted(set(template.mandatory_stakeholder_roles) - set(counts.assigned_roles))
    quality = requirements.latest_quality(session, req.id)
    q_ok = bool(
        quality
        and quality.version_label == req.current_version_label
        and quality.overall_score >= template.min_quality_score
    )
    q_detail = (
        "No quality check for this version yet"
        if quality is None or quality.version_label != req.current_version_label
        else f"Score {quality.overall_score} (minimum {template.min_quality_score})"
    )
    return [
        Check(
            "questions",
            "All mandatory questions answered",
            counts.mandatory_unanswered == 0,
            f"{counts.mandatory_unanswered} mandatory questions open",
        ),
        Check(
            "conflicts",
            "No open stakeholder conflicts",
            counts.open_conflicts == 0,
            f"{counts.open_conflicts} open conflicts"
            + (
                f"; {counts.open_ai_warnings} AI warnings about the answers not reviewed"
                if counts.open_ai_warnings
                else ""
            ),
        ),
        Check(
            "stakeholders",
            "Mandatory stakeholder roles assigned",
            not missing_roles,
            "Missing: " + ", ".join(missing_roles) if missing_roles else "All assigned",
        ),
        Check(
            "confirmed",
            "No unconfirmed drafts or AI suggestions",
            not unconfirmed,
            f"{len(unconfirmed)} items awaiting confirmation",
        ),
        Check("stories", "At least one user story", bool(stories), f"{len(stories)} stories"),
        Check(
            "criteria",
            "Every story has acceptance criteria",
            bool(stories) and all(s.id in with_ac for s in stories),
            f"{sum(1 for s in stories if s.id not in with_ac)} stories without criteria",
        ),
        Check("quality", "Quality score at or above the template minimum", q_ok, q_detail),
        _changes_check(session, req.id),
        _reviews_check(session, req),
    ]


def latest_reviews(session: Session, req: RequirementSummary) -> list[Review]:
    """The latest review-round decision of each reviewer on the current version."""
    rows = session.scalars(
        select(Review)
        .where(
            Review.requirement_id == req.id,
            Review.kind == "review",
            Review.version_label == req.current_version_label,
            Review.decision != "cancelled",
        )
        .order_by(Review.created_at)
    )
    latest: dict[UUID, Review] = {}
    for r in rows:
        latest[r.reviewer_id] = r
    return list(latest.values())


def _changes_check(session: Session, requirement_id: UUID) -> Check:
    open_ = len(open_changes(session, requirement_id))
    return Check(
        "changes",
        "All requested changes addressed",
        open_ == 0,
        f"{open_} requested changes still open" if open_ else "None open",
    )


def _reviews_check(session: Session, req: RequirementSummary) -> Check:
    rows = latest_reviews(session, req)
    waiting = [r for r in rows if r.decision != "approved"]
    current = requirements.content_hash(session, req.id) if rows else ""
    if not rows:
        detail = "Not sent for review yet"
    elif any(r.content_hash != current for r in rows):
        return Check(
            "reviews",
            "All required reviews approved",
            False,
            "Content changed after review; send for review again",
        )
    elif waiting:
        detail = f"{len(waiting)} of {len(rows)} reviews not approved"
    else:
        detail = f"{len(rows)} of {len(rows)} approved"
    return Check("reviews", "All required reviews approved", bool(rows) and not waiting, detail)


# ---------------------------------------------------------------- transitions


def move(
    session: Session, actor: Actor, requirement_id: UUID, to_stage: str, reason: str
) -> RequirementSummary:
    req = requirements.get_requirement(session, actor, requirement_id)
    identity.require(session, actor, Permission.REQUIREMENT_EDIT, req.project_id)
    requirements.ensure_editable(session, req.id)
    if to_stage not in MANUAL:
        raise ValidationFailedError("Use submit-for-approval or handoff for those stages")
    if req.status in ("in_review", "approved", "rejected"):
        raise BusinessRuleError(f"{req.key} is {req.status.replace('_', ' ')}; it cannot be moved")
    if to_stage == "discovery" and not stakeholders.assigned_user_ids(session, req.id):
        raise BusinessRuleError("Assign stakeholders before starting discovery")
    if STAGES.index(to_stage) > STAGES.index("discovery"):
        _require_elicitation_done(session, req.id)
    if to_stage in ("validation",) and not requirements.list_items(session, req.id):
        raise BusinessRuleError("There are no requirement items to validate yet")
    status = STATUS_FOR_STAGE.get(to_stage, "draft")
    return _log(session, actor, req, to_stage, status, reason)


def _require_elicitation_done(session: Session, requirement_id: UUID) -> None:
    left = stakeholders.unconfirmed_questions(session, requirement_id)
    if left:
        raise BusinessRuleError(
            f"{left} question{'s are' if left != 1 else ' is'} not confirmed yet; "
            "confirm every elicitation answer before consolidating"
        )


def send_for_review(
    session: Session, actor: Actor, requirement_id: UUID, note: str | None
) -> list[Review]:
    """Generate -> Validate: freeze the draft and ask the kept approvers and reviewers (not the
    owner) to review it. No MFA here; signing off is a separate, later step."""
    req = requirements.get_requirement(session, actor, requirement_id)
    identity.require(session, actor, Permission.REQUIREMENT_EDIT, req.project_id)
    requirements.ensure_editable(session, req.id)
    if req.status in ("in_review", "approved", "rejected"):
        raise BusinessRuleError(f"{req.key} is {req.status.replace('_', ' ')}")
    _require_elicitation_done(session, req.id)
    pending_changes = open_changes(session, req.id)
    if pending_changes:
        raise BusinessRuleError(
            f"Tick off the {len(pending_changes)} requested changes first, noting what you changed"
        )
    if not any(i.item_type == "user_story" for i in requirements.list_items(session, req.id)):
        raise BusinessRuleError("Generate the specification (at least one user story) first")
    template = policies.get_template(session, req.template_id)
    people = [
        (uid, role)
        for uid, role in stakeholders.reviewers(session, req.id, template.approval_roles)
        if uid != req.owner_id
    ]
    if not people:
        raise BusinessRuleError(
            "Nobody can review this yet: the owner cannot review their own requirement. Add "
            "another approver or a QA engineer on the stakeholder screen, or change the owner"
        )
    version = requirements.freeze_for_approval(session, actor, req.id)
    for old in session.scalars(
        select(Review).where(Review.requirement_id == req.id, Review.decision == "pending")
    ):
        old.decision = "cancelled"
    reviews = [
        Review(
            requirement_id=req.id,
            project_id=req.project_id,
            version_label=version.label,
            content_hash=version.content_hash,
            kind="review",
            role=role,
            reviewer_id=uid,
            created_by=actor.id,
            updated_by=actor.id,
        )
        for uid, role in people
    ]
    session.add_all(reviews)
    _log(session, actor, req, "validation", "in_review", note or "Sent for review")
    session.flush()
    notifications.notify(
        session,
        actor,
        {r.reviewer_id for r in reviews},
        kind="review.requested",
        title=f"Review requested: {req.key} v{version.label}",
        link=f"/requirements/{req.id}?tab=validate",
        project_id=req.project_id,
        entity_type="requirement",
        entity_id=req.id,
    )
    return reviews


def report_missing(
    session: Session,
    actor: Actor,
    requirement_id: UUID,
    review_id: UUID,
    *,
    issue_type: str,
    what: str,
    question: str,
    owner_id: UUID,
    due: date | None,
) -> Review:
    """A reviewer reports a missing requirement: it needs a stakeholder decision, not a text
    edit. Their review is closed with the reason, one question goes to the chosen person, and the
    requirement returns to discovery for that topic. Approvals already given stay on record."""
    req = requirements.get_requirement(session, actor, requirement_id)
    review = session.get(Review, review_id)
    if review is None or review.requirement_id != req.id:
        raise NotFoundError("Review not found")
    if review.reviewer_id != actor.id:
        raise ForbiddenError("This review is assigned to another reviewer")
    if review.decision != "pending" or req.status != "in_review":
        raise BusinessRuleError("This review is no longer open")
    comment = f"[{issue_type}] {what}"
    review.decision, review.comment, review.decided_at = (
        "changes_requested",
        comment,
        datetime.now(UTC),
    )
    review.updated_by = actor.id
    session.flush()
    for r in session.scalars(
        select(Review).where(
            Review.requirement_id == req.id, Review.decision == "pending", Review.id != review.id
        )
    ):
        r.decision = "cancelled"
    requirements.reopen_draft(session, actor, req.id)
    q = stakeholders.add_reviewer_question(
        session, actor, req.id, text=question, rationale=comment, owner_id=owner_id, due=due
    )
    record_event(
        session,
        actor,
        action="review.missing_requirement",
        entity_type="review",
        entity_id=review.id,
        project_id=req.project_id,
        summary=f"{req.key}: {review.role} reported a missing requirement ({q.key})",
        metadata={"question": q.key, "issue_type": issue_type},
    )
    _log(session, actor, req, "discovery", "in_clarification", f"Sent back by review: {what}"[:500])
    notifications.notify(
        session,
        actor,
        [req.owner_id],
        kind="requirement.changes_requested",
        title=f"{req.key}: {actor.display_name} reported a missing requirement",
        link=stakeholders.question_link(req.id, q.id),
        project_id=req.project_id,
        entity_type="requirement",
        entity_id=req.id,
    )
    return review


def submit(session: Session, actor: Actor, requirement_id: UUID, note: str | None) -> list[Review]:
    req = requirements.get_requirement(session, actor, requirement_id)
    identity.require(session, actor, Permission.REQUIREMENT_EDIT, req.project_id)
    requirements.ensure_editable(session, req.id)
    failed = [c for c in evaluate_gate(session, req) if not c.passed]
    if failed:
        raise BusinessRuleError(
            "The approval gate is not met: " + "; ".join(c.label for c in failed),
            details=[c.__dict__ for c in failed],
        )
    template = policies.get_template(session, req.template_id)
    version = requirements.freeze_for_approval(session, actor, req.id)
    for old in session.scalars(
        select(Review).where(Review.requirement_id == req.id, Review.decision == "pending")
    ):
        old.decision = "cancelled"
    reviews: list[Review] = []
    for role in template.approval_roles:
        # Only someone who holds the role can sign, and never the owner. The assigned ones are
        # asked; when the owner is the only one assigned, the project's other holders are.
        holders = [
            u.id
            for u in identity.users_with_project_role(session, req.project_id, role)
            if u.id != req.owner_id
        ]
        assigned = set(stakeholders.assigned_user_ids(session, req.id, [role]))
        candidates = [h for h in holders if h in assigned] or holders
        if not candidates:
            raise BusinessRuleError(
                f"No eligible approver holds the role {role} (the owner cannot approve)"
            )
        for reviewer in candidates:
            reviews.append(
                Review(
                    requirement_id=req.id,
                    project_id=req.project_id,
                    version_label=version.label,
                    content_hash=version.content_hash,
                    kind="signoff",
                    role=role,
                    reviewer_id=reviewer,
                    created_by=actor.id,
                    updated_by=actor.id,
                )
            )
    session.add_all(reviews)
    _log(session, actor, req, "approval", "in_review", note or "Submitted for approval")
    session.flush()
    notifications.notify(
        session,
        actor,
        {r.reviewer_id for r in reviews},
        kind="review.requested",
        title=f"Sign-off requested: {req.key} v{version.label}",
        link=_link(req.id),
        project_id=req.project_id,
        entity_type="requirement",
        entity_id=req.id,
    )
    return reviews


def decide(
    session: Session,
    actor: Actor,
    requirement_id: UUID,
    review_id: UUID,
    decision: str,
    comment: str | None,
    checklist: list[str] | None = None,
) -> Review:
    req = requirements.get_requirement(session, actor, requirement_id)
    review = session.get(Review, review_id)
    if review is None or review.requirement_id != req.id:
        raise NotFoundError("Review not found")
    if review.reviewer_id != actor.id:
        raise ForbiddenError("This sign-off is assigned to another reviewer")
    if review.decision != "pending":
        raise BusinessRuleError("This review was already decided or cancelled")
    if req.status != "in_review":
        raise BusinessRuleError(f"{req.key} is not awaiting sign-off")
    review.checklist = list(checklist or [])
    if review.kind == "review":
        return _decide_review(session, actor, req, review, decision, comment)
    if decision == "approved":
        identity.require(session, actor, Permission.REQUIREMENT_APPROVE, req.project_id)
        if not actor.mfa_verified:
            raise ForbiddenError("Approval requires multi-factor authentication")
        if review.role not in identity.project_roles(session, actor, req.project_id):
            raise ForbiddenError(f"You no longer hold the role {review.role}")
        if actor.id == req.owner_id:
            raise ForbiddenError("The requirement owner cannot approve it (maker-checker)")
        other_role = session.scalar(
            select(Review).where(
                Review.requirement_id == req.id,
                Review.version_label == review.version_label,
                Review.kind == "signoff",
                Review.reviewer_id == actor.id,
                Review.decision == "approved",
                Review.role != review.role,
            )
        )
        if other_role is not None:
            raise BusinessRuleError("One person can sign off for one approval role only")
    elif not comment:
        raise ValidationFailedError("A comment is required when requesting changes or rejecting")
    review.decision, review.comment, review.decided_at = decision, comment, datetime.now(UTC)
    review.mfa_verified, review.auth_method, review.updated_by = (
        actor.mfa_verified,
        actor.auth_method,
        actor.id,
    )
    session.flush()
    record_event(
        session,
        actor,
        action=f"review.{decision}",
        entity_type="review",
        entity_id=review.id,
        project_id=req.project_id,
        summary=f"{req.key} v{review.version_label}: {review.role} {decision.replace('_', ' ')}",
        metadata={
            "mfa_verified": actor.mfa_verified,
            "auth_method": actor.auth_method,
            "content_hash": review.content_hash,
            "comment": comment,
        },
    )
    if decision == "approved":
        _maybe_complete(session, actor, req)
    else:
        if decision == "changes_requested":
            _record_changes(session, actor, req, review, comment or "")
        _close_round(session, actor, req, decision, comment or "")
    return review


def _decide_review(
    session: Session,
    actor: Actor,
    req: RequirementSummary,
    review: Review,
    decision: str,
    comment: str | None,
) -> Review:
    """Review round (Validate): approve, or request changes (back to Generate). No MFA: this is a
    check of the content, not a sign-off."""
    identity.require(session, actor, Permission.REVIEW_SUBMIT, req.project_id)
    if decision != "approved" and not comment:
        raise ValidationFailedError("A comment is required when requesting changes")
    if decision == "rejected":
        raise ValidationFailedError("Reviewers approve or request changes; only sign-off rejects")
    review.decision, review.comment, review.decided_at = decision, comment, datetime.now(UTC)
    review.mfa_verified, review.auth_method, review.updated_by = (
        actor.mfa_verified,
        actor.auth_method,
        actor.id,
    )
    session.flush()
    record_event(
        session,
        actor,
        action=f"review.{decision}",
        entity_type="review",
        entity_id=review.id,
        project_id=req.project_id,
        summary=(
            f"{req.key} v{review.version_label}: {review.role} review {decision.replace('_', ' ')}"
        ),
        metadata={"kind": "review", "checklist": review.checklist, "comment": comment},
    )
    if decision == "approved":
        if all(r.decision == "approved" for r in latest_reviews(session, req)):
            _log(session, actor, req, "approval", "draft", "All reviews approved")
            notifications.notify(
                session,
                actor,
                [req.owner_id],
                kind="review.completed",
                title=f"{req.key}: all reviews approved; request sign-off",
                link=f"/requirements/{req.id}?tab=approve",
                project_id=req.project_id,
                entity_type="requirement",
                entity_id=req.id,
            )
        return review
    for r in session.scalars(
        select(Review).where(Review.requirement_id == req.id, Review.decision == "pending")
    ):
        r.decision = "cancelled"
    _record_changes(session, actor, req, review, comment or "")
    requirements.reopen_draft(session, actor, req.id)
    _log(session, actor, req, "generation", "changes_requested", comment or "Changes requested")
    notifications.notify(
        session,
        actor,
        [req.owner_id],
        kind="requirement.changes_requested",
        title=f"{req.key}: changes requested by {actor.display_name}",
        body=comment or None,
        link=f"/requirements/{req.id}?tab=generate",
        project_id=req.project_id,
        entity_type="requirement",
        entity_id=req.id,
    )
    return review


def _maybe_complete(session: Session, actor: Actor, req: RequirementSummary) -> None:
    template = policies.get_template(session, req.template_id)
    rows = list(
        session.scalars(
            select(Review).where(
                Review.requirement_id == req.id,
                Review.kind == "signoff",
                Review.version_label == req.current_version_label,
            )
        )
    )
    approved_roles = {r.role for r in rows if r.decision == "approved"}
    if not set(template.approval_roles) <= approved_roles:
        return
    for r in rows:
        if r.decision == "pending":
            r.decision = "cancelled"
    version = requirements.approve_baseline(session, actor, req.id)
    _log(
        session,
        actor,
        requirements.load_requirement(session, req.id),
        "approval",
        "approved",
        f"All sign-offs collected for v{version.label}",
    )
    notifications.notify(
        session,
        actor,
        {req.owner_id, *[r.reviewer_id for r in rows]},
        kind="requirement.approved",
        title=f"{req.key} v{version.label} approved",
        link=_link(req.id),
        project_id=req.project_id,
        entity_type="requirement",
        entity_id=req.id,
    )


def _close_round(
    session: Session, actor: Actor, req: RequirementSummary, decision: str, comment: str
) -> None:
    for r in session.scalars(
        select(Review).where(Review.requirement_id == req.id, Review.decision == "pending")
    ):
        r.decision = "cancelled"
    if decision == "rejected":
        _log(session, actor, req, req.stage, "rejected", comment)
    else:
        requirements.reopen_draft(session, actor, req.id)
        _log(session, actor, req, "consolidation", "changes_requested", comment)
    notifications.notify(
        session,
        actor,
        [req.owner_id],
        kind=f"requirement.{decision}",
        title=f"{req.key}: {decision.replace('_', ' ')} by {actor.display_name}",
        body=comment or None,
        link=_link(req.id),
        project_id=req.project_id,
        entity_type="requirement",
        entity_id=req.id,
    )


def handoff(session: Session, actor: Actor, requirement_id: UUID, notes: str | None) -> Handoff:
    req = requirements.get_requirement(session, actor, requirement_id)
    identity.require(session, actor, Permission.REQUIREMENT_EDIT, req.project_id)
    if req.status != "approved" or not req.is_locked:
        raise BusinessRuleError("Only an approved, locked baseline can be handed off")
    version = requirements.current_version(session, req.id)
    h = Handoff(
        requirement_id=req.id,
        project_id=req.project_id,
        version_label=version.label,
        content_hash=version.content_hash,
        notes=notes,
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(h)
    _log(session, actor, req, "handoff", "approved", notes or f"Handed off v{version.label}")
    session.flush()
    receivers = [
        u.id
        for role in ("solution_architect", "tech_lead", "qa_engineer")
        for u in identity.users_with_project_role(session, req.project_id, role)
    ]
    notifications.notify(
        session,
        actor,
        receivers,
        kind="requirement.handoff",
        title=f"{req.key} v{version.label} is ready for design and delivery",
        link=f"/requirements/{req.id}",
        project_id=req.project_id,
        entity_type="requirement",
        entity_id=req.id,
    )
    return h


def reviews_for(session: Session, requirement_id: UUID) -> list[Review]:
    return list(
        session.scalars(
            select(Review)
            .where(Review.requirement_id == requirement_id)
            .order_by(Review.created_at.desc())
        )
    )


def pending_reviews_for_user(session: Session, user_id: UUID) -> list[Review]:
    return list(
        session.scalars(
            select(Review).where(Review.reviewer_id == user_id, Review.decision == "pending")
        )
    )


# ---------------------------------------------------------------- requested changes

_REVIEWED_STAGES = ("validation", "approval", "handoff")
_BULLET = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)])\s*")


def split_changes(comment: str) -> list[str]:
    """One checklist item per line of the comment; bullets and numbering are dropped."""
    lines = [_BULLET.sub("", line).strip() for line in comment.splitlines()]
    return [line for line in lines if line][:20]


def _record_changes(
    session: Session, actor: Actor, req: RequirementSummary, review: Review, comment: str
) -> None:
    session.add_all(
        ChangeRequest(
            requirement_id=req.id,
            project_id=req.project_id,
            review_id=review.id,
            version_label=review.version_label,
            stage=review.kind,
            text=text,
            created_by=actor.id,
            updated_by=actor.id,
        )
        for text in split_changes(comment)
    )
    session.flush()


def change_requests(session: Session, requirement_id: UUID) -> list[ChangeRequest]:
    return list(
        session.scalars(
            select(ChangeRequest)
            .where(ChangeRequest.requirement_id == requirement_id)
            .order_by(ChangeRequest.created_at, ChangeRequest.id)
        )
    )


def open_changes(session: Session, requirement_id: UUID) -> list[ChangeRequest]:
    return [c for c in change_requests(session, requirement_id) if c.status == "open"]


def resolve_change(
    session: Session,
    actor: Actor,
    requirement_id: UUID,
    change_id: UUID,
    *,
    done: bool,
    resolution: str | None,
) -> ChangeRequest:
    """The requirement's owner ticks a requested change off (with what was changed) or opens it
    again. Nobody else may, so whoever asked for a change never declares it done themselves."""
    req = requirements.get_requirement(session, actor, requirement_id)
    identity.require(session, actor, Permission.REQUIREMENT_EDIT, req.project_id)
    requirements.ensure_editable(session, req.id)
    if req.stage in _REVIEWED_STAGES:
        # Once sent back for review the checklist is the record reviewers checked: frozen.
        raise BusinessRuleError(
            "Requested changes can only be ticked off while the requirement is being reworked"
        )
    if req.owner_id != actor.id:
        raise ForbiddenError("Only the requirement's owner can mark requested changes as done")
    change = session.get(ChangeRequest, change_id)
    if change is None or change.requirement_id != req.id:
        raise NotFoundError("Requested change not found")
    note = (resolution or "").strip()
    if done and len(note) < 3:
        raise ValidationFailedError("Say what you changed to address it")
    if done:
        change.status, change.resolution = "done", note
        change.resolved_by, change.resolved_at = actor.id, datetime.now(UTC)
    else:
        change.status, change.resolution, change.resolved_by, change.resolved_at = (
            "open",
            None,
            None,
            None,
        )
    change.updated_by = actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="change_request.done" if done else "change_request.reopened",
        entity_type="change_request",
        entity_id=change.id,
        project_id=req.project_id,
        summary=f"{req.key}: requested change {'addressed' if done else 'reopened'}",
        metadata={"text": change.text, "resolution": change.resolution},
    )
    return change
