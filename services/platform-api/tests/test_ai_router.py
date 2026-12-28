"""The model router: task settings, retries, fallback, limits and the execution log."""

from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, ValidationFailedError
from app.modules.ai_providers import adapters, service
from app.modules.ai_providers.contracts import execute
from app.modules.ai_providers.models import AIModel, Budget, Provider, UsageRecord
from app.shared.actor import Actor
from tests import fake_ai
from tests.db_support import test_settings as db_settings
from tests.factories import as_user, make_team

pytestmark = pytest.mark.db

ADMIN = as_user("admin@example.test")


class Out(BaseModel):
    text: str


GOOD = ({"text": "hi"}, 1000, 200)


def _fail(reason: Any, **kwargs: Any) -> adapters.ProviderError:
    return adapters.ProviderError("It failed", reason, **kwargs)


class Model:
    """Plays a list of answers and failures, and remembers what it was asked."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.plays: list[Any] = []
        self.calls: list[adapters.CallSpec] = []
        self.waits: list[float] = []
        monkeypatch.setattr(service, "call_model", self)
        monkeypatch.setattr(service.time, "sleep", self.waits.append)

    def __call__(self, spec: adapters.CallSpec, **_: Any) -> Any:
        self.calls.append(spec)
        play = self.plays.pop(0)
        if isinstance(play, Exception):
            raise play
        return play


@pytest.fixture
def model(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Model:
    return Model(monkeypatch)


@pytest.fixture
def fallback(db_session: Session) -> AIModel:
    """A second model on its own provider, set as the fallback for Quality Checking."""
    main = db_session.scalars(select(Provider)).one()
    values = {c: getattr(main, c) for c in ("kind", "base_url", "secret_ref", "is_enabled")}
    by = {"created_by": fake_ai.SYSTEM, "updated_by": fake_ai.SYSTEM}
    other = Provider(
        name="Backup", data_residency="x", max_classification="internal", **values, **by
    )
    db_session.add(other)
    db_session.flush()
    m = AIModel(provider_id=other.id, model_id="backup", display_name="Backup", **by)
    db_session.add(m)
    db_session.flush()
    fake_ai.route(db_session, "quality_checking").fallback_model_pk = m.id
    db_session.flush()
    return m


def _run(session: Session, classification: str = "internal", **settings: Any) -> Any:
    return execute(
        session,
        db_settings(**settings),
        Actor(id=fake_ai.SYSTEM, email="x@example.test", display_name="X", roles=frozenset()),
        task_key="quality_checking",
        step="quality_check",
        agent_key="quality_checker",
        project_id=None,
        classification=classification,
        system="s",
        prompt="p",
        output_model=Out,
    )


def _log(session: Session) -> list[UsageRecord]:
    session.expire_all()
    return list(session.scalars(select(UsageRecord).order_by(UsageRecord.attempt)))


def test_the_task_settings_are_used_and_the_call_is_logged(
    db_session: Session, model: Model
) -> None:
    m = db_session.scalars(select(AIModel)).one()
    m.input_cost_per_mtok, m.output_cost_per_mtok = Decimal(2), Decimal(10)
    route = fake_ai.route(db_session, "quality_checking")
    route.temperature, route.max_output_tokens, route.timeout_seconds = Decimal("0.3"), 500, 20
    db_session.flush()
    model.plays = [GOOD, GOOD]
    result = _run(db_session)
    assert (result.output, result.fallback_used) == ({"text": "hi"}, False)
    assert result.cost_usd == Decimal("0.004")
    [spec] = model.calls
    assert (spec.max_output_tokens, spec.timeout_seconds) == (500, 20)
    assert spec.temperature is None  # this model is not registered as taking one
    [row] = _log(db_session)
    assert (row.task, row.step, row.agent_key) == (
        "quality_checking",
        "quality_check",
        "quality_checker",
    )
    assert (row.provider_name, row.model_id, row.status) == ("Fake AI (test)", "fake-model", "ok")

    # A change applies to the next call, with nothing restarted.
    m.capabilities = ["structured_output", "temperature"]
    m.model_id = "renamed"
    db_session.flush()
    _run(db_session)
    assert (model.calls[1].model_id, model.calls[1].temperature) == ("renamed", 0.3)


def test_no_model_or_a_task_switched_off_is_a_clear_error(
    db_session: Session, model: Model
) -> None:
    route = fake_ai.route(db_session, "quality_checking")
    route.is_enabled = False
    db_session.flush()
    with pytest.raises(BusinessRuleError, match="Quality Checking is switched off"):
        _run(db_session)
    route.model_pk = None
    db_session.flush()
    with pytest.raises(BusinessRuleError, match="No AI model is set for Quality Checking"):
        _run(db_session)
    assert model.calls == []


def test_temporary_failures_are_retried_within_the_limit(db_session: Session, model: Model) -> None:
    fake_ai.route(db_session, "quality_checking").retry_count = 2
    db_session.flush()
    model.plays = [_fail("unavailable"), ({"wrong": 1}, 50, 5), GOOD]
    assert _run(db_session).output == {"text": "hi"}
    assert model.waits == [0.5, 1.0]
    rows = _log(db_session)
    assert [(r.attempt, r.status, r.error_code) for r in rows] == [
        (1, "error", "unavailable"),
        (2, "error", "bad_output"),
        (3, "ok", None),
    ]
    assert rows[1].input_tokens == 50  # a wrong answer was still billed
    assert len({r.execution_id for r in rows}) == 1

    model.plays = [_fail("rate_limited", retry_after=4), _fail("rate_limited", retry_after=60)]
    with pytest.raises(BusinessRuleError, match="no fallback model is set for Quality Checking"):
        _run(db_session)
    assert model.waits[2:] == [4]  # a minute is too long to wait
    assert model.plays == []


@pytest.mark.parametrize("reason", ["rate_limited", "timeout", "unavailable"])
def test_the_fallback_answers_when_the_main_model_is_down(
    db_session: Session, model: Model, fallback: AIModel, reason: str
) -> None:
    model.plays = [_fail(reason), GOOD]
    result = _run(db_session)
    assert (result.model_id, result.provider_name, result.fallback_used) == (
        "backup",
        "Backup",
        True,
    )
    assert [(r.model_id, r.is_fallback, r.status) for r in _log(db_session)] == [
        ("fake-model", False, "error"),
        ("backup", True, "ok"),
    ]


@pytest.mark.parametrize(
    "failure",
    [
        _fail("invalid_request"),
        _fail("credential"),
        _fail("bad_output"),
        _fail("output_limit"),
        adapters.ModelRefusedError(),
    ],
)
def test_other_failures_never_reach_the_fallback(
    db_session: Session, model: Model, fallback: AIModel, failure: adapters.ProviderError
) -> None:
    model.plays = [failure]
    with pytest.raises(adapters.ProviderError) as caught:
        _run(db_session)
    assert caught.value is failure
    [row] = _log(db_session)
    assert row.status == ("refused" if failure.reason == "refusal" else "error")


def test_the_fallback_is_tried_once_and_a_slow_main_model_is_not_retried(
    db_session: Session, model: Model, fallback: AIModel
) -> None:
    fake_ai.route(db_session, "quality_checking").retry_count = 3
    db_session.flush()
    model.plays = [_fail("timeout"), _fail("unavailable")]
    with pytest.raises(BusinessRuleError, match="fallback model could not be used either"):
        _run(db_session)
    assert [c.model_id for c in model.calls] == ["fake-model", "backup"]


def test_the_fallback_must_be_approved_for_the_data(
    db_session: Session, model: Model, fallback: AIModel
) -> None:
    model.plays = [_fail("unavailable")]
    with pytest.raises(BusinessRuleError, match="Backup is approved only up to 'internal'"):
        _run(db_session, "confidential")
    assert len(model.calls) == 1
    assert [(r.status, r.error_code) for r in _log(db_session)] == [
        ("error", "unavailable"),
        ("blocked", "classification"),
    ]


def test_all_attempts_share_one_time_limit(
    db_session: Session, model: Model, fallback: AIModel
) -> None:
    fake_ai.route(db_session, "quality_checking").timeout_seconds = 100
    db_session.flush()
    model.plays = [GOOD]
    _run(db_session, ai_total_timeout_seconds=10)
    assert model.calls[0].timeout_seconds <= 10
    model.plays = [_fail("timeout")]
    with pytest.raises(BusinessRuleError, match="Try again later"):
        _run(db_session, ai_total_timeout_seconds=0)
    assert model.plays == []


def test_checks_before_sending(db_session: Session, model: Model, fallback: AIModel) -> None:
    """None of these is solved by another model, so the fallback is not used either."""
    m = db_session.scalars(select(AIModel).where(AIModel.model_id == "fake-model")).one()
    with pytest.raises(ValidationFailedError, match="larger than the AI input limit"):
        _run(db_session, ai_max_input_chars=1)
    by = {"created_by": fake_ai.SYSTEM, "updated_by": fake_ai.SYSTEM}
    budget = Budget(project_id=None, monthly_token_limit=0, **by)
    db_session.add(budget)
    db_session.flush()
    with pytest.raises(BusinessRuleError, match="budget for this platform is used up"):
        _run(db_session)
    db_session.delete(budget)
    m.is_enabled = False
    db_session.flush()
    with pytest.raises(BusinessRuleError, match="is switched off"):
        _run(db_session)
    assert model.calls == []
    codes = {r.error_code for r in _log(db_session)}
    assert codes == {"input_too_large", "budget", "provider_disabled"}


def test_monitoring_counts_requests_not_attempts(
    db_session: Session, model: Model, fallback: AIModel, db_client: TestClient
) -> None:
    make_team(db_session)
    m = db_session.scalars(select(AIModel).where(AIModel.model_id == "backup")).one()
    m.input_cost_per_mtok, m.output_cost_per_mtok = Decimal(2), Decimal(10)
    db_session.flush()
    model.plays = [_fail("unavailable"), GOOD, GOOD, _fail("invalid_request")]
    _run(db_session)
    _run(db_session)
    with pytest.raises(adapters.ProviderError):
        _run(db_session)
    r = db_client.get("/api/v1/admin/ai/usage", headers=ADMIN)
    assert r.status_code == 200, r.text
    u = r.json()
    assert (u["executions"], u["succeeded"], u["failed"], u["used_fallback"]) == (3, 2, 1, 1)
    assert u["avg_duration_ms"] is not None
    rows = {row["model_id"]: row for row in u["rows"]}
    assert (rows["fake-model"]["calls"], rows["fake-model"]["failed"]) == (3, 2)
    # Tokens on a model without a price are reported as such, not as free.
    assert rows["fake-model"]["unpriced_calls"] == 1
    assert Decimal(rows["backup"]["cost_usd"]) == Decimal("0.004")
    assert rows["backup"]["fallback_calls"] == 1


def test_a_failure_stays_in_the_log_when_the_request_is_rolled_back(
    db_session: Session, model: Model
) -> None:
    """The log is written in a transaction of its own (on the same connection in tests)."""
    committed: list[UUID] = []
    real = service.Session

    class Spy(real):  # type: ignore[misc, valid-type]
        def commit(self) -> None:
            committed.extend(o.execution_id for o in self.new)
            super().commit()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(service, "Session", Spy)
        model.plays = [_fail("invalid_request")]
        with pytest.raises(adapters.ProviderError):
            _run(db_session)
    assert len(committed) == 1
