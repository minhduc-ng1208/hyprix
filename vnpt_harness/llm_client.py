"""Resilient async client wrapping OpenAI SDK for the VNPT AI gateway."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any, Literal

import openai
from openai import AsyncOpenAI

from vnpt_harness.config import HarnessConfig, ModelProfile

ReasoningLevel = Literal["off", "low", "medium", "xhigh"]

_VALID_PRO_EFFORTS = frozenset({"low", "medium", "xhigh"})
_RATE_LIMIT_BACKOFF_SEC = (15.0, 30.0, 60.0)
_TRANSIENT_BACKOFF_SEC = (2.0, 5.0, 10.0)
_CONTEXT_KEYWORDS = ("context", "maximum context", "too many tokens", "token limit", "length exceeded")
_PARAM_ERROR_KEYWORDS = (
    "invalid parameter",
    "unsupported",
    "unknown parameter",
    "validation error",
    "bad parameter",
    "schema",
    "not supported",
    "extra_body",
    "reasoning_effort",
)


class ContextOverflowError(Exception):
    """Raised when the gateway rejects a request for exceeding context limits."""


@dataclass
class LLMResponse:
    """Normalized chat completion response recorded in trajectory.json."""

    id: str
    model: str
    content: str | None
    reasoning_content: str | None
    tool_calls: list[dict[str, Any]]
    finish_reason: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    raw_message: dict[str, Any]


def _downgrade_reasoning(level: ReasoningLevel) -> ReasoningLevel:
    if level == "xhigh":
        return "low"
    if level in {"medium", "low"}:
        return "off"
    return "off"


def _parse_retry_after(exc: openai.APIStatusError) -> float | None:
    response = getattr(exc, "response", None)
    if response is None:
        return None
    header = response.headers.get("retry-after") or response.headers.get("Retry-After")
    if not header:
        return None
    try:
        val = float(header)
        return max(0.0, min(val, 90.0))
    except ValueError:
        return None


def _is_context_overflow(exc: openai.BadRequestError) -> bool:
    text = f"{exc} {getattr(exc, 'body', '')}".lower()
    return any(kw in text for kw in _CONTEXT_KEYWORDS)


def _is_param_error(exc: openai.InternalServerError) -> bool:
    text = f"{exc} {getattr(exc, 'body', '')}".lower()
    return any(kw in text for kw in _PARAM_ERROR_KEYWORDS)


def _has_truncated_tool_call(response: LLMResponse) -> bool:
    if response.finish_reason != "length" or not response.tool_calls:
        return False
    for tc in response.tool_calls:
        args_raw = tc.get("arguments")
        if not isinstance(args_raw, str):
            return True
        try:
            parsed = json.loads(args_raw)
        except json.JSONDecodeError:
            return True
        if not isinstance(parsed, dict) or not parsed:
            return True
        if tc.get("name") == "write_file" and "content" not in parsed:
            return True
        if tc.get("name") == "run_shell" and "command" not in parsed:
            return True
    return False


def _normalize_response(resp: Any, fallback_model: str) -> LLMResponse:
    choice = resp.choices[0]
    msg = choice.message
    raw_tool_calls = getattr(msg, "tool_calls", None) or []
    tool_calls: list[dict[str, Any]] = []
    for tc in raw_tool_calls:
        fn = tc.function
        tool_calls.append(
            {
                "id": tc.id,
                "name": fn.name,
                "arguments": fn.arguments,
            }
        )
    usage = getattr(resp, "usage", None)
    prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    total_tokens = int(getattr(usage, "total_tokens", 0) or (prompt_tokens + completion_tokens))
    raw_message = (
        msg.model_dump(exclude_none=True)
        if hasattr(msg, "model_dump")
        else {"role": "assistant", "content": getattr(msg, "content", None)}
    )
    return LLMResponse(
        id=str(getattr(resp, "id", "") or ""),
        model=str(getattr(resp, "model", fallback_model) or fallback_model),
        content=getattr(msg, "content", None),
        reasoning_content=getattr(msg, "reasoning_content", None),
        tool_calls=tool_calls,
        finish_reason=str(getattr(choice, "finish_reason", "") or ""),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        raw_message=raw_message,
    )


class VNPTLLMClient:
    """Async chat completions client with per-model reasoning and retry logic."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        config: HarnessConfig,
        client: AsyncOpenAI | None = None,
    ) -> None:
        self._config = config
        self._client = client or AsyncOpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=config.request_timeout_sec,
            max_retries=0,
        )

    def _build_kwargs(
        self,
        profile: ModelProfile,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None,
        tool_choice: str | dict[str, Any] | None,
        reasoning: ReasoningLevel,
        max_tokens: int | None,
    ) -> dict[str, Any]:
        reasoning_on = reasoning != "off"
        resolved_max_tokens = (
            max(max_tokens or 8192, 8192) if reasoning_on else (max_tokens or 4096)
        )
        kwargs: dict[str, Any] = {
            "model": profile.name,
            "messages": messages,
            "max_tokens": resolved_max_tokens,
            "stream": False,
        }
        if tools:
            kwargs["tools"] = tools
            if tool_choice is not None:
                kwargs["tool_choice"] = tool_choice

        if profile.supports_thinking_kwarg:
            kwargs["extra_body"] = {
                "chat_template_kwargs": {"enable_thinking": reasoning_on}
            }
        elif profile.supports_reasoning_effort and reasoning_on:
            if reasoning not in _VALID_PRO_EFFORTS:
                raise ValueError(
                    f"Unsupported reasoning_effort '{reasoning}' for {profile.key}; "
                    f"expected one of {sorted(_VALID_PRO_EFFORTS)}"
                )
            kwargs["reasoning_effort"] = reasoning
        return kwargs

    async def complete(
        self,
        profile: ModelProfile,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        reasoning: ReasoningLevel = "off",
        max_tokens: int | None = None,
    ) -> LLMResponse:
        current_reasoning: ReasoningLevel = reasoning
        current_max_tokens: int | None = max_tokens
        truncated_retried = False

        while True:
            kwargs = self._build_kwargs(
                profile,
                messages,
                tools=tools,
                tool_choice=tool_choice,
                reasoning=current_reasoning,
                max_tokens=current_max_tokens,
            )
            response = await self._call_with_retries(kwargs, profile.name)
            if not truncated_retried and response.finish_reason == "length":
                if (
                    not response.content
                    and not response.tool_calls
                    and current_reasoning != "off"
                ):
                    truncated_retried = True
                    current_reasoning = _downgrade_reasoning(current_reasoning)
                    continue
                if _has_truncated_tool_call(response):
                    truncated_retried = True
                    current_max_tokens = max(current_max_tokens or 4096, 8192)
                    if current_reasoning != "off":
                        current_reasoning = _downgrade_reasoning(current_reasoning)
                    continue
            return response

    async def _call_with_retries(
        self, kwargs: dict[str, Any], fallback_model: str
    ) -> LLMResponse:
        rate_attempts = 0
        transient_attempts = 0

        while True:
            try:
                raw = await self._client.chat.completions.create(**kwargs)
                return _normalize_response(raw, fallback_model)
            except openai.BadRequestError as exc:
                if _is_context_overflow(exc):
                    raise ContextOverflowError(str(exc)) from exc
                raise
            except openai.RateLimitError as exc:
                if rate_attempts >= self._config.max_rate_limit_retries:
                    raise
                delay = _parse_retry_after(exc)
                if delay is None:
                    delay = _RATE_LIMIT_BACKOFF_SEC[
                        min(rate_attempts, len(_RATE_LIMIT_BACKOFF_SEC) - 1)
                    ]
                rate_attempts += 1
                await asyncio.sleep(delay)
            except openai.InternalServerError as exc:
                if _is_param_error(exc) or transient_attempts >= self._config.max_transient_retries:
                    raise
                delay = _TRANSIENT_BACKOFF_SEC[
                    min(transient_attempts, len(_TRANSIENT_BACKOFF_SEC) - 1)
                ]
                transient_attempts += 1
                await asyncio.sleep(delay)
            except (openai.APIConnectionError, openai.APITimeoutError):
                if transient_attempts >= self._config.max_transient_retries:
                    raise
                delay = _TRANSIENT_BACKOFF_SEC[
                    min(transient_attempts, len(_TRANSIENT_BACKOFF_SEC) - 1)
                ]
                transient_attempts += 1
                await asyncio.sleep(delay)
            except openai.APIStatusError as exc:
                if (
                    exc.status_code == 503
                    and transient_attempts < self._config.max_transient_retries
                ):
                    delay = _parse_retry_after(exc) or _TRANSIENT_BACKOFF_SEC[
                        min(transient_attempts, len(_TRANSIENT_BACKOFF_SEC) - 1)
                    ]
                    transient_attempts += 1
                    await asyncio.sleep(delay)
                    continue
                raise
