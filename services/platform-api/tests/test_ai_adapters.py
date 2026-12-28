"""Provider adapters, without any network: what is sent, and how answers and failures are read."""

import json
from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.agents.outputs import AnalysisOutput, GenerationOutput
from app.modules.ai_providers import adapters

KEY = "synthetic-test-key"
MAP = {
    "type": "object",
    "properties": {"body": {"type": "object", "additionalProperties": {"type": "string"}}},
    "required": ["body"],
    "additionalProperties": False,
}


def _spec(kind: str = "openai_compatible", **overrides: Any) -> adapters.CallSpec:
    values: dict[str, Any] = {
        "kind": kind,
        "model_id": "m",
        "base_url": "https://gw.example.test/v1" if kind == "openai_compatible" else None,
        "api_key": KEY,
        "effort": None,
        "max_output_tokens": 1000,
        "inference_geo": None,
        "allow_refusal_fallback": False,
        "timeout_seconds": 5,
    }
    return adapters.CallSpec(**(values | overrides))


def _call(spec: adapters.CallSpec, schema: dict[str, Any] | None = None) -> adapters.Reply:
    return adapters.call_model(spec, system="s", prompt="p", schema=schema or {"type": "object"})


# ---------------------------------------------------------------- Claude


class _Claude:
    """Stands in for the SDK client."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, result: Any) -> None:
        self.result, self.client, self.sent = result, {}, {}  # type: ignore[var-annotated]

        def build(**kwargs: Any) -> Any:
            self.client = kwargs
            return SimpleNamespace(messages=self, models=SimpleNamespace(list=self.create))

        monkeypatch.setattr(adapters.anthropic, "Anthropic", build)

    def create(self, **kwargs: Any) -> Any:
        self.sent = kwargs
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _message(stop: str, text: str = '{"ok": true}') -> Any:
    return SimpleNamespace(
        stop_reason=stop,
        content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=120, output_tokens=30),
    )


def test_claude_gets_structured_output_and_never_a_temperature(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    claude = _Claude(monkeypatch, _message("end_turn", '{"body": [{"name": "a", "value": "b"}]}'))
    spec = _spec(
        "anthropic", base_url="https://attacker.example.test", effort="medium", temperature=0.2
    )
    # Fields Claude can only list by name are asked for as pairs, and turned back.
    assert _call(spec, MAP) == ({"body": {"a": "b"}}, 120, 30)
    assert claude.client["base_url"] == "https://api.anthropic.com"  # a stored address is ignored
    assert claude.client["max_retries"] == 0  # the router retries, and logs each attempt
    assert "temperature" not in claude.sent
    assert "fallbacks" not in claude.sent
    assert claude.sent["output_config"]["effort"] == "medium"
    body = claude.sent["output_config"]["format"]["schema"]["properties"]["body"]
    assert (body["type"], body["items"]["required"]) == ("array", ["name", "value"])


@pytest.mark.parametrize(
    ("stop", "reason"),
    [
        ("refusal", "refusal"),
        ("max_tokens", "output_limit"),
        ("schema_enforcement_failed", "bad_output"),
    ],
)
def test_claude_stop_reasons(monkeypatch: pytest.MonkeyPatch, stop: str, reason: str) -> None:
    _Claude(monkeypatch, _message(stop))
    with pytest.raises(adapters.ProviderError) as caught:
        _call(_spec("anthropic"))
    # The answer is unusable but was billed.
    assert (caught.value.reason, caught.value.input_tokens) == (reason, 120)
    assert isinstance(caught.value, adapters.ModelRefusedError) is (stop == "refusal")


def test_claude_errors_are_classified(monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = adapters.anthropic
    request = adapters.httpx2.Request("POST", "https://api.anthropic.com")

    def status(code: int, headers: dict[str, str] | None = None) -> Any:
        response = adapters.httpx2.Response(code, request=request, headers=headers)
        return sdk.APIStatusError("x", response=response, body={"error": {"message": "why"}})

    for error, reason in (
        (sdk.APITimeoutError(request=request), "timeout"),
        (sdk.APIConnectionError(request=request), "unavailable"),
        (status(429, {"retry-after": "3"}), "rate_limited"),
        (status(529), "unavailable"),
        (status(401), "credential"),
        (status(400), "invalid_request"),
    ):
        _Claude(monkeypatch, error)
        with pytest.raises(adapters.ProviderError) as caught:
            _call(_spec("anthropic"))
        assert caught.value.reason == reason
        assert caught.value.retry_after == (3 if reason == "rate_limited" else None)
        with pytest.raises(adapters.ProviderError):
            adapters.test_connection("anthropic", None, KEY)


# ---------------------------------------------------------------- chat completions


def _reply(content: Any, status: int = 200, **choice: Any) -> Any:
    body = {
        "choices": [{"message": {"content": content}, "finish_reason": "stop", **choice}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 3},
    }
    return adapters.httpx2.Response(status, json=body)


def _post(monkeypatch: pytest.MonkeyPatch, result: Any) -> dict[str, Any]:
    seen: dict[str, Any] = {}

    def post(url: str, **kwargs: Any) -> Any:
        seen.update(kwargs, url=url)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(adapters.httpx2, "post", post)
    return seen


def test_gateway_call(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _post(monkeypatch, _reply('{"ok": true}'))
    assert _call(_spec(temperature=0.2, effort="high")) == ({"ok": True}, 12, 3)
    assert seen["url"] == "https://gw.example.test/v1/chat/completions"
    assert seen["follow_redirects"] is False
    assert (seen["json"]["max_tokens"], seen["json"]["temperature"]) == (1000, 0.2)
    assert "reasoning_effort" not in seen["json"]
    with pytest.raises(adapters.ProviderError, match="https"):
        _call(_spec(base_url="http://insecure"))


def test_gemini_has_a_fixed_address(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _post(monkeypatch, _reply("{}"))
    _call(_spec("gemini", base_url="https://attacker.example.test"))
    assert seen["url"].startswith("https://generativelanguage.googleapis.com/v1beta/openai/")
    assert "temperature" not in seen["json"]  # none set: the provider's default


def test_openai_call(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _post(monkeypatch, _reply('{"body": [{"name": "a", "value": "b"}]}'))
    output, *_ = _call(_spec("openai", effort="low"), MAP)
    assert output == {"body": {"a": "b"}}
    assert seen["url"] == "https://api.openai.com/v1/chat/completions"
    body = seen["json"]
    assert (body["max_completion_tokens"], body["reasoning_effort"]) == (1000, "low")
    assert "max_tokens" not in body


def _objects(schema: Any) -> list[dict[str, Any]]:
    if isinstance(schema, list):
        return [o for s in schema for o in _objects(s)]
    if not isinstance(schema, dict):
        return []
    own = [schema] if schema.get("type") == "object" else []
    return own + [o for s in schema.values() for o in _objects(s)]


@pytest.mark.parametrize("model", [AnalysisOutput, GenerationOutput])
def test_openai_strict_schema_lists_and_requires_every_field(model: Any) -> None:
    schema = adapters.strict_schema(adapters.pairs_schema(model.model_json_schema()))
    for o in _objects(schema):
        assert o["additionalProperties"] is False
        assert o["required"] == list(o["properties"])


def test_a_generated_item_keeps_its_body_through_the_pairs() -> None:
    item = {
        "ref": "us1",
        "item_type": "user_story",
        "title": "T",
        "body": [{"name": "as_a", "value": "maker"}, {"name": "i_want", "value": "x"}],
        "section": None,
        "parent_ref": None,
        "confidence": 0.5,
        "sources": [],
    }
    schema = GenerationOutput.model_json_schema()
    out = adapters.pairs_to_maps({"summary": "s", "items": [item]}, schema, schema["$defs"])
    assert GenerationOutput.model_validate(out).items[0].body == {"as_a": "maker", "i_want": "x"}


@pytest.mark.parametrize(
    ("result", "reason"),
    [
        (_reply("not json"), "bad_output"),
        (_reply("[1]"), "bad_output"),
        (_reply(None), "bad_output"),
        (adapters.httpx2.Response(200, content=b"<html>"), "bad_output"),
        (adapters.httpx2.Response(200, json={"choices": []}), "bad_output"),
        (_reply('{"a": ', finish_reason="length"), "output_limit"),
        (_reply(None, finish_reason="content_filter"), "refusal"),
        (_reply(None, message={"content": None, "refusal": "no"}), "refusal"),
        (_reply("{}", 429), "rate_limited"),
        (_reply("{}", 408), "timeout"),
        (_reply("{}", 503), "unavailable"),
        (_reply("{}", 403), "credential"),
        (_reply("{}", 400), "invalid_request"),
        (_reply("{}", 302), "invalid_request"),
        (adapters.httpx2.ReadTimeout("x"), "timeout"),
        (adapters.httpx2.ConnectError("x"), "unavailable"),
    ],
)
def test_chat_completions_failures_are_classified(
    monkeypatch: pytest.MonkeyPatch, result: Any, reason: str
) -> None:
    _post(monkeypatch, result)
    with pytest.raises(adapters.ProviderError) as caught:
        _call(_spec())
    assert caught.value.reason == reason


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        # Gemini's OpenAI-compatible endpoint wraps the error in a list.
        (
            b'[{"error": {"code": 404, "message": "This model is no longer available."}}]',
            "The AI provider returned an error (404): This model is no longer available.",
        ),
        (
            b'{"error": {"message": "model\\n  not   found"}}',
            "The AI provider returned an error (404): model not found",
        ),
        # Not a recognised error body: no detail, nothing echoed.
        (b"<html>Not Found</html>", "The AI provider returned an error (404)"),
    ],
)
def test_gateway_errors_carry_the_provider_message(
    monkeypatch: pytest.MonkeyPatch, content: bytes, expected: str
) -> None:
    _post(monkeypatch, adapters.httpx2.Response(404, content=content))
    with pytest.raises(adapters.ProviderError) as caught:
        _call(_spec())
    assert str(caught.value) == expected


def test_provider_detail_redacts_the_key_and_is_bounded() -> None:
    body = {"error": {"message": f"bad key {KEY} " + "x" * 1000}}
    detail = adapters.provider_detail(body, KEY)
    assert detail is not None
    assert KEY not in detail
    assert detail.startswith("bad key [redacted]")
    assert len(detail) == adapters.MAX_PROVIDER_DETAIL


def test_gateway_schema_drops_decoding_limits_but_keeps_structure() -> None:
    schema = {
        "title": "Out",
        "type": "object",
        "properties": {
            # A field named like a keyword is a property, not the keyword: kept.
            "title": {"type": "string", "maxLength": 200, "title": "Title"},
            "items": {"type": "array", "maxItems": 30, "items": {"type": "integer", "minimum": 0}},
            "kind": {"enum": ["a", "b"], "default": "a"},
        },
        "required": ["title", "items", "kind"],
        "additionalProperties": False,
    }
    assert json.loads(json.dumps(adapters.gateway_schema(schema))) == {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "items": {"type": "array", "items": {"type": "integer"}},
            "kind": {"enum": ["a", "b"]},
        },
        "required": ["title", "items", "kind"],
        "additionalProperties": False,
    }
