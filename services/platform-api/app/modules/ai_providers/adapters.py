"""Provider adapters: the only code that knows a provider's API.

Every adapter has the same interface (``Adapter``): where calls go, one structured model call,
and a connection test that sends no content.

- ``anthropic``: Claude, through the official SDK.
- ``openai`` and ``gemini``: chat completions at the provider's fixed address.
- ``openai_compatible``: any other gateway with a chat-completions API, at a configured address.

Failures are raised as ``ProviderError`` with a reason, so the router can tell what is worth a
retry or a fallback from what is not.
"""

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import anthropic
import httpx2

from app.core.errors import BusinessRuleError

logger = logging.getLogger(__name__)

# Longest provider message passed on to users; longer ones are cut.
MAX_PROVIDER_DETAIL = 300
TEST_TIMEOUT_SECONDS = 15

Reason = Literal[
    "rate_limited",
    "timeout",
    "unavailable",
    "credential",
    "invalid_request",
    "bad_output",
    "output_limit",
    "refusal",
]
# Another provider may well succeed. Anything else is a setting, a prompt or a decision by the
# model, which switching models would only hide.
RECOVERABLE: frozenset[Reason] = frozenset({"rate_limited", "timeout", "unavailable"})
# Asking the same model again may help: the above, or an answer in the wrong format.
RETRYABLE: frozenset[Reason] = RECOVERABLE | {"bad_output"}


@dataclass(frozen=True)
class CallSpec:
    kind: str
    model_id: str
    base_url: str | None
    api_key: str
    effort: str | None
    max_output_tokens: int
    inference_geo: str | None
    allow_refusal_fallback: bool
    timeout_seconds: float
    # None: not set, or the model does not take one.
    temperature: float | None = None


class ProviderError(BusinessRuleError):
    """A model call that failed. Tokens are kept because a failed answer is still billed."""

    def __init__(
        self,
        message: str,
        reason: Reason,
        *,
        retry_after: float | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> None:
        super().__init__(message)
        self.reason: Reason = reason
        self.retry_after = retry_after
        self.input_tokens, self.output_tokens = input_tokens, output_tokens


class ModelRefusedError(ProviderError):
    def __init__(self, input_tokens: int = 0, output_tokens: int = 0) -> None:
        super().__init__(
            "The model declined this request",
            "refusal",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )


# output, input tokens, output tokens
Reply = tuple[dict[str, Any], int, int]


class Adapter(Protocol):
    def url(self, base_url: str | None) -> str | None:
        """Where calls, and the key, are sent."""

    def call(self, spec: CallSpec, system: str, prompt: str, schema: dict[str, Any]) -> Reply: ...

    def test(self, base_url: str | None, api_key: str) -> None:
        """Checks the address and the key without sending any content; raises ProviderError."""


# ---------------------------------------------------------------- errors


def provider_detail(body: Any, api_key: str | None) -> str | None:
    """The human-readable message from a provider's error body, safe to show users.

    Accepts the usual shapes: ``{"error": {"message": ...}}`` (OpenAI, Anthropic), a list of
    those (Gemini's OpenAI-compatible endpoint) and ``{"message": ...}``. Anything else (HTML
    pages, raw text) yields ``None`` rather than being echoed. The key is redacted should a
    provider ever echo it, whitespace and control characters are collapsed, and the result is
    cut to ``MAX_PROVIDER_DETAIL`` characters.
    """
    if isinstance(body, list) and body:
        body = body[0]
    if not isinstance(body, dict):
        return None
    error = body.get("error")
    message = error.get("message") if isinstance(error, dict) else body.get("message")
    if not isinstance(message, str):
        return None
    if api_key:
        message = message.replace(api_key, "[redacted]")
    message = re.sub(r"[\s\x00-\x1f\x7f]+", " ", message).strip()
    if not message:
        return None
    if len(message) > MAX_PROVIDER_DETAIL:
        message = message[: MAX_PROVIDER_DETAIL - 1].rstrip() + "…"
    return message


def _retry_after(headers: Any) -> float | None:
    try:
        return max(0.0, float(headers.get("retry-after")))
    except (TypeError, ValueError):
        return None


def _status_error(
    status: int, body: Any, headers: Any, api_key: str, model_id: str | None
) -> ProviderError:
    detail = provider_detail(body, api_key)
    logger.warning(
        "AI provider call failed",
        extra={"status": status, "model_id": model_id, "provider_message": detail},
    )
    if status == 429:
        return ProviderError(
            "The AI provider is rate limiting requests or its quota is used up",
            "rate_limited",
            retry_after=_retry_after(headers),
        )
    if status in (401, 403):
        return ProviderError("The AI provider rejected the configured credential", "credential")
    if status == 408:
        return _timed_out()
    text = f"The AI provider returned an error ({status})"
    return ProviderError(
        f"{text}: {detail}" if detail else text,
        "unavailable" if status >= 500 else "invalid_request",
        retry_after=_retry_after(headers),
    )


def _timed_out() -> ProviderError:
    return ProviderError("The AI provider did not answer in time", "timeout")


def _unreachable() -> ProviderError:
    return ProviderError("The AI provider could not be reached", "unavailable")


def _cut_off(inp: int, out: int) -> ProviderError:
    return ProviderError(
        "The model output was cut off; raise the output token limit of the task or the model",
        "output_limit",
        input_tokens=inp,
        output_tokens=out,
    )


def _parse(text: Any, inp: int, out: int) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        data = None
    if not isinstance(data, dict):
        raise bad_output(inp, out)
    return data


def bad_output(inp: int = 0, out: int = 0) -> ProviderError:
    return ProviderError(
        "The AI returned an answer in the wrong format",
        "bad_output",
        input_tokens=inp,
        output_tokens=out,
    )


# ---------------------------------------------------------------- schemas

# Schema keywords left out of the response format sent to chat-completions APIs. Some (e.g.
# Gemini) refuse schemas whose length / count / range limits make constrained decoding too large
# ("too many states for serving"). The router validates every output against the full model
# afterwards, so the limits are still enforced.
_DROPPED_KEYWORDS = frozenset(
    {
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "pattern",
        "format",
        "title",
        "default",
    }
)


def gateway_schema(schema: Any) -> Any:
    """``schema`` without the keywords in ``_DROPPED_KEYWORDS``.

    A keyword whose value is an object is kept: that is a property *named* like a keyword
    (e.g. a field called ``title``), not the keyword itself.
    """
    if isinstance(schema, dict):
        return {
            key: gateway_schema(value)
            for key, value in schema.items()
            if not (key in _DROPPED_KEYWORDS and not isinstance(value, dict))
        }
    if isinstance(schema, list):
        return [gateway_schema(value) for value in schema]
    return schema


def _is_map(schema: Any) -> bool:
    """An object whose field names are not listed, e.g. ``dict[str, str]``."""
    return (
        isinstance(schema, dict)
        and schema.get("type") == "object"
        and not schema.get("properties")
        and isinstance(schema.get("additionalProperties"), dict)
    )


def pairs_schema(schema: Any) -> Any:
    """Claude and OpenAI only accept objects whose fields are all listed. A map is asked for as a
    list of name/value pairs instead; ``pairs_to_maps`` turns the answer back."""
    if _is_map(schema):
        return {
            "type": "array",
            "description": "This object's fields, one name and value each",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "value": pairs_schema(schema["additionalProperties"]),
                },
                "required": ["name", "value"],
                "additionalProperties": False,
            },
        }
    if isinstance(schema, dict):
        return {key: pairs_schema(value) for key, value in schema.items()}
    if isinstance(schema, list):
        return [pairs_schema(value) for value in schema]
    return schema


def pairs_to_maps(data: Any, schema: Any, defs: dict[str, Any]) -> Any:
    """Undoes ``pairs_schema`` in a model's answer, following the original schema."""
    if not isinstance(schema, dict):
        return data
    if "$ref" in schema:
        return pairs_to_maps(data, defs.get(schema["$ref"].rsplit("/", 1)[-1]), defs)
    if _is_map(schema) and isinstance(data, list):
        return {
            p["name"]: pairs_to_maps(p.get("value"), schema["additionalProperties"], defs)
            for p in data
            if isinstance(p, dict) and isinstance(p.get("name"), str)
        }
    if data is not None and "anyOf" in schema:
        options = [o for o in schema["anyOf"] if o.get("type") != "null"]
        return pairs_to_maps(data, options[0], defs) if len(options) == 1 else data
    if isinstance(data, list):
        return [pairs_to_maps(item, schema.get("items"), defs) for item in data]
    if isinstance(data, dict):
        properties = schema.get("properties", {})
        return {k: pairs_to_maps(v, properties.get(k), defs) for k, v in data.items()}
    return data


def strict_schema(schema: Any) -> Any:
    """OpenAI's strict mode: every field is required and no others are allowed."""
    if isinstance(schema, dict):
        out = {key: strict_schema(value) for key, value in schema.items()}
        if out.get("type") == "object" and isinstance(out.get("properties"), dict):
            out["required"] = list(out["properties"])
            out["additionalProperties"] = False
        return out
    if isinstance(schema, list):
        return [strict_schema(value) for value in schema]
    return schema


# ---------------------------------------------------------------- Claude


class AnthropicAdapter:
    # Always the official endpoint; an Anthropic provider has no address to edit, so its key
    # cannot be redirected.
    URL = "https://api.anthropic.com"

    def url(self, base_url: str | None) -> str | None:
        return self.URL

    def _client(self, api_key: str, timeout: float) -> anthropic.Anthropic:
        # The router retries, so that each attempt is logged and the task's limits hold.
        return anthropic.Anthropic(
            api_key=api_key, base_url=self.URL, timeout=timeout, max_retries=0
        )

    @staticmethod
    def _error(exc: anthropic.APIError, api_key: str, model_id: str | None) -> ProviderError:
        if isinstance(exc, anthropic.APITimeoutError):
            return _timed_out()
        if isinstance(exc, anthropic.APIStatusError):
            return _status_error(exc.status_code, exc.body, exc.response.headers, api_key, model_id)
        return _unreachable()

    def call(self, spec: CallSpec, system: str, prompt: str, schema: dict[str, Any]) -> Reply:
        client = self._client(spec.api_key, spec.timeout_seconds)
        # Claude takes no temperature: requests that set one are refused.
        params: dict[str, Any] = {
            "model": spec.model_id,
            "max_tokens": spec.max_output_tokens,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
            "output_config": {
                "format": {
                    "type": "json_schema",
                    "schema": anthropic.transform_schema(pairs_schema(schema)),
                }
            },
        }
        if spec.effort:
            params["output_config"]["effort"] = spec.effort
        if spec.inference_geo:
            params["inference_geo"] = spec.inference_geo
        try:
            if spec.allow_refusal_fallback:
                response: Any = client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params
                )
            else:
                response = client.messages.create(**params)
        except anthropic.APIError as exc:
            raise self._error(exc, spec.api_key, spec.model_id) from exc
        inp = int(response.usage.input_tokens or 0)
        out = int(response.usage.output_tokens or 0)
        if response.stop_reason == "refusal":
            raise ModelRefusedError(inp, out)
        if response.stop_reason == "max_tokens":
            raise _cut_off(inp, out)
        if response.stop_reason == "schema_enforcement_failed":
            raise bad_output(inp, out)
        text = next((b.text for b in response.content if b.type == "text"), "")
        data = pairs_to_maps(_parse(text, inp, out), schema, schema.get("$defs", {}))
        return data, inp, out

    def test(self, base_url: str | None, api_key: str) -> None:
        try:
            self._client(api_key, TEST_TIMEOUT_SECONDS).models.list(limit=1)
        except anthropic.APIError as exc:
            raise self._error(exc, api_key, None) from exc


# ---------------------------------------------------------------- chat completions


class ChatCompletionsAdapter:
    """The chat-completions API, as spoken by gateways and by Gemini's compatible endpoint."""

    def __init__(self, fixed_url: str | None = None) -> None:
        self.fixed_url = fixed_url

    def url(self, base_url: str | None) -> str | None:
        return self.fixed_url or base_url

    def _address(self, base_url: str | None) -> str:
        url = self.url(base_url)
        if not url or not url.startswith("https://"):
            raise ProviderError("The provider base URL must use https", "invalid_request")
        return url.rstrip("/")

    def body(
        self, spec: CallSpec, system: str, prompt: str, schema: dict[str, Any]
    ) -> dict[str, Any]:
        body = {
            "model": spec.model_id,
            "max_tokens": spec.max_output_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "output",
                    "schema": gateway_schema(schema),
                    "strict": True,
                },
            },
        }
        if spec.temperature is not None:
            body["temperature"] = spec.temperature
        return body

    def output(self, data: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
        return data

    @staticmethod
    def _checked(response: Any, api_key: str, model_id: str | None) -> Any:
        """The JSON of a successful response, or None when it is not JSON."""
        try:
            body = response.json()
        except ValueError:
            body = None
        # A redirect is never followed (it could carry the key to another host), so it is a
        # failure like any other status.
        if not 200 <= response.status_code < 300:
            raise _status_error(response.status_code, body, response.headers, api_key, model_id)
        return body

    def call(self, spec: CallSpec, system: str, prompt: str, schema: dict[str, Any]) -> Reply:
        try:
            r = httpx2.post(
                self._address(spec.base_url) + "/chat/completions",
                json=self.body(spec, system, prompt, schema),
                headers={"Authorization": f"Bearer {spec.api_key}"},
                timeout=spec.timeout_seconds,
                follow_redirects=False,
            )
        except httpx2.TimeoutException as exc:
            raise _timed_out() from exc
        except httpx2.HTTPError as exc:
            raise _unreachable() from exc
        data = self._checked(r, spec.api_key, spec.model_id)
        usage = (data.get("usage") if isinstance(data, dict) else None) or {}
        inp = int(usage.get("prompt_tokens") or 0)
        out = int(usage.get("completion_tokens") or 0)
        try:
            choice = data["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise bad_output(inp, out) from exc
        if message.get("refusal") or choice.get("finish_reason") == "content_filter":
            raise ModelRefusedError(inp, out)
        if choice.get("finish_reason") == "length":
            raise _cut_off(inp, out)
        return self.output(_parse(message.get("content"), inp, out), schema), inp, out

    def test(self, base_url: str | None, api_key: str) -> None:
        try:
            r = httpx2.get(
                self._address(base_url) + "/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=TEST_TIMEOUT_SECONDS,
                follow_redirects=False,
            )
        except httpx2.TimeoutException as exc:
            raise _timed_out() from exc
        except httpx2.HTTPError as exc:
            raise _unreachable() from exc
        self._checked(r, api_key, None)


class OpenAIAdapter(ChatCompletionsAdapter):
    def __init__(self) -> None:
        super().__init__("https://api.openai.com/v1")

    def body(
        self, spec: CallSpec, system: str, prompt: str, schema: dict[str, Any]
    ) -> dict[str, Any]:
        body = super().body(spec, system, prompt, strict_schema(pairs_schema(schema)))
        # OpenAI's own name for the limit; its reasoning models refuse the older one.
        body["max_completion_tokens"] = body.pop("max_tokens")
        if spec.effort:
            body["reasoning_effort"] = spec.effort
        return body

    def output(self, data: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
        maps: dict[str, Any] = pairs_to_maps(data, schema, schema.get("$defs", {}))
        return maps


ADAPTERS: dict[str, Adapter] = {
    "anthropic": AnthropicAdapter(),
    "openai": OpenAIAdapter(),
    "gemini": ChatCompletionsAdapter("https://generativelanguage.googleapis.com/v1beta/openai"),
    "openai_compatible": ChatCompletionsAdapter(),
}


def target_url(kind: str, base_url: str | None) -> str | None:
    """Where a provider's calls (and its key) are sent."""
    return ADAPTERS[kind].url(base_url)


def call_model(spec: CallSpec, *, system: str, prompt: str, schema: dict[str, Any]) -> Reply:
    return ADAPTERS[spec.kind].call(spec, system, prompt, schema)


def test_connection(kind: str, base_url: str | None, api_key: str) -> None:
    ADAPTERS[kind].test(base_url, api_key)
