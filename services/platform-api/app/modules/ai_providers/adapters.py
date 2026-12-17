"""Model adapters. Each returns (output_dict, input_tokens, output_tokens).

- ``local_heuristic`` runs deterministic rules inside the platform: no data leaves.
- ``anthropic`` uses the official Anthropic SDK with structured outputs (JSON schema).
- ``openai_compatible`` calls a self-hosted / in-region gateway exposing a chat-completions API
  (e.g. a model hosted in a KSA or UAE region), with JSON-schema response format.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import anthropic
import httpx2

from app.core.errors import BusinessRuleError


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
        raise BusinessRuleError(f"The AI provider returned an error ({exc.status_code})") from exc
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
            "json_schema": {"name": "output", "schema": schema, "strict": True},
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
        raise BusinessRuleError(
            f"The AI provider returned an error ({exc.response.status_code})"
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
