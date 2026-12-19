"""Model adapters. Each returns (output_dict, input_tokens, output_tokens).

- ``local_heuristic`` runs deterministic rules inside the platform: no data leaves.
- ``anthropic`` uses the official Anthropic SDK with structured outputs (JSON schema).
- ``openai_compatible`` calls a self-hosted / in-region gateway exposing a chat-completions API
  (e.g. a model hosted in a KSA or UAE region), with JSON-schema response format.
"""

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import anthropic
import httpx2

from app.core.errors import BusinessRuleError

logger = logging.getLogger(__name__)

# Longest provider message passed on to users; longer ones are cut.
MAX_PROVIDER_DETAIL = 300


@dataclass(frozen=True)
class CallSpec:
    kind: str
    model_id: str
    base_url: str | None
    api_key: str | None
    effort: str | None
    max_output_tokens: int
    inference_geo: str | None
    allow_refusal_fallback: bool
    timeout_seconds: int


class ModelRefusedError(BusinessRuleError):
    pass


# Anthropic calls always go to the official endpoint; an Anthropic provider has no address to
# edit, so its key cannot be redirected.
ANTHROPIC_URL = "https://api.anthropic.com"


def target_url(kind: str, base_url: str | None) -> str | None:
    """Where a provider's calls (and its key) are sent."""
    if kind == "anthropic":
        return ANTHROPIC_URL
    if kind == "openai_compatible":
        return base_url
    return None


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


# Schema keywords left out of the response format sent to OpenAI-compatible gateways. Some
# (e.g. Gemini) refuse schemas whose length / count / range limits make constrained decoding
# too large ("too many states for serving"). Callers validate every output against the full
# model afterwards (agents.runner, documents.service), so the limits are still enforced.
_GATEWAY_DROPPED_KEYWORDS = frozenset(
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
    """``schema`` without the keywords in ``_GATEWAY_DROPPED_KEYWORDS``.

    A keyword whose value is an object is kept: that is a property *named* like a keyword
    (e.g. a field called ``title``), not the keyword itself.
    """
    if isinstance(schema, dict):
        return {
            key: gateway_schema(value)
            for key, value in schema.items()
            if not (key in _GATEWAY_DROPPED_KEYWORDS and not isinstance(value, dict))
        }
    if isinstance(schema, list):
        return [gateway_schema(value) for value in schema]
    return schema


def _status_error(status: int, body: Any, api_key: str | None, model_id: str) -> BusinessRuleError:
    detail = provider_detail(body, api_key)
    logger.warning(
        "AI provider call failed",
        extra={"status": status, "model_id": model_id, "provider_message": detail},
    )
    text = f"The AI provider returned an error ({status})"
    return BusinessRuleError(f"{text}: {detail}" if detail else text)


def _json_or_none(response: Any) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def call_model(
    spec: CallSpec,
    *,
    system: str,
    prompt: str,
    schema: dict[str, Any],
    heuristic: Callable[[], dict[str, Any]],
) -> tuple[dict[str, Any], int, int]:
    if spec.kind == "local_heuristic":
        return heuristic(), 0, 0
    if spec.kind == "anthropic":
        return _anthropic(spec, system, prompt, schema)
    if spec.kind == "openai_compatible":
        return _openai_compatible(spec, system, prompt, schema)
    raise BusinessRuleError(f"Unsupported provider kind {spec.kind}")


def _anthropic(
    spec: CallSpec, system: str, prompt: str, schema: dict[str, Any]
) -> tuple[dict[str, Any], int, int]:
    client = anthropic.Anthropic(
        api_key=spec.api_key, base_url=ANTHROPIC_URL, timeout=spec.timeout_seconds
    )
    params: dict[str, Any] = {
        "model": spec.model_id,
        "max_tokens": spec.max_output_tokens,
        "system": system,
        "messages": [{"role": "user", "content": prompt}],
        "output_config": {"format": {"type": "json_schema", "schema": schema}},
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
    except anthropic.AuthenticationError as exc:
        raise BusinessRuleError("The AI provider rejected the configured credential") from exc
    except anthropic.RateLimitError as exc:
        raise BusinessRuleError(
            "The AI provider is rate limiting requests; try again later"
        ) from exc
    except anthropic.APIStatusError as exc:
        raise _status_error(exc.status_code, exc.body, spec.api_key, spec.model_id) from exc
    except anthropic.APIConnectionError as exc:
        raise BusinessRuleError("The AI provider could not be reached") from exc
    usage = response.usage
    if response.stop_reason == "refusal":
        raise ModelRefusedError("The model declined this request")
    if response.stop_reason == "max_tokens":
        raise BusinessRuleError("The model output was cut off (max_tokens); raise the model limit")
    text = next((b.text for b in response.content if b.type == "text"), "")
    return json.loads(text), int(usage.input_tokens or 0), int(usage.output_tokens or 0)


def _openai_compatible(
    spec: CallSpec, system: str, prompt: str, schema: dict[str, Any]
) -> tuple[dict[str, Any], int, int]:
    if not spec.base_url or not spec.base_url.startswith("https://"):
        raise BusinessRuleError("The provider base URL must use https")
    body = {
        "model": spec.model_id,
        "max_tokens": spec.max_output_tokens,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "output", "schema": gateway_schema(schema), "strict": True},
        },
    }
    try:
        r = httpx2.post(
            spec.base_url.rstrip("/") + "/chat/completions",
            json=body,
            headers={"Authorization": f"Bearer {spec.api_key}"},
            timeout=spec.timeout_seconds,
            # A redirect could carry the key to another host: never follow one.
            follow_redirects=False,
        )
        r.raise_for_status()
    except httpx2.HTTPStatusError as exc:
        raise _status_error(
            exc.response.status_code, _json_or_none(exc.response), spec.api_key, spec.model_id
        ) from exc
    except httpx2.HTTPError as exc:
        raise BusinessRuleError("The AI provider could not be reached") from exc
    data = r.json()
    usage = data.get("usage") or {}
    content = data["choices"][0]["message"]["content"]
    return (
        json.loads(content),
        int(usage.get("prompt_tokens", 0)),
        int(usage.get("completion_tokens", 0)),
    )
