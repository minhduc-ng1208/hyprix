import pytest
from unittest.mock import AsyncMock, MagicMock
import httpx
import openai
from vnpt_harness.config import ModelRegistry, HarnessConfig
from vnpt_harness.llm_client import VNPTLLMClient, ContextOverflowError


def _make_registry():
    return ModelRegistry.from_env(
        "vnptai-hackathon-2026/v-flash,vnptai-hackathon-2026/v-swift,vnptai-hackathon-2026/v-pro"
    )


async def test_reasoning_params_per_model():
    mock_sdk = MagicMock()
    mock_resp = MagicMock()
    mock_resp.id = "chatcmpl-1"
    mock_resp.model = "vnptai-hackathon-2026/v-flash"
    mock_resp.choices = [MagicMock(finish_reason="stop", message=MagicMock(
        content="ok", reasoning_content=None, tool_calls=None,
        model_dump=lambda exclude_none=True: {"role": "assistant", "content": "ok"},
    ))]
    mock_resp.usage = MagicMock(prompt_tokens=10, completion_tokens=5, total_tokens=15)
    mock_sdk.chat.completions.create = AsyncMock(return_value=mock_resp)

    reg = _make_registry()
    llm = VNPTLLMClient("https://example.invalid/v1", "secret-key", HarnessConfig(), client=mock_sdk)

    await llm.complete(reg.get("v-flash"), [{"role": "user", "content": "hi"}], reasoning="medium")
    kwargs = mock_sdk.chat.completions.create.call_args.kwargs
    assert kwargs["extra_body"] == {"chat_template_kwargs": {"enable_thinking": True}}
    assert kwargs["max_tokens"] >= 8192
    assert kwargs["stream"] is False

    await llm.complete(reg.get("v-pro"), [{"role": "user", "content": "hi"}], reasoning="xhigh")
    kwargs = mock_sdk.chat.completions.create.call_args.kwargs
    assert kwargs["reasoning_effort"] == "xhigh"
    assert "extra_body" not in kwargs


async def test_retry_policy_and_length_truncation_recovery(monkeypatch):
    monkeypatch.setattr("vnpt_harness.llm_client.asyncio.sleep", AsyncMock())
    req = httpx.Request("POST", "https://example.invalid/v1/chat/completions")
    rate_err = openai.RateLimitError("429", response=httpx.Response(429, request=req), body={})
    truncated = MagicMock(
        id="chatcmpl-trunc", model="vnptai-hackathon-2026/v-pro",
        choices=[MagicMock(finish_reason="length", message=MagicMock(
            content=None, reasoning_content="thinking...", tool_calls=None,
            model_dump=lambda exclude_none=True: {"role": "assistant", "content": None},
        ))],
        usage=MagicMock(prompt_tokens=100, completion_tokens=8192, total_tokens=8292),
    )
    ok = MagicMock(
        id="chatcmpl-ok", model="vnptai-hackathon-2026/v-pro",
        choices=[MagicMock(finish_reason="stop", message=MagicMock(
            content="done", reasoning_content=None, tool_calls=None,
            model_dump=lambda exclude_none=True: {"role": "assistant", "content": "done"},
        ))],
        usage=MagicMock(prompt_tokens=100, completion_tokens=10, total_tokens=110),
    )
    mock_sdk = MagicMock()
    mock_sdk.chat.completions.create = AsyncMock(side_effect=[rate_err, truncated, ok])

    reg = _make_registry()
    llm = VNPTLLMClient("https://example.invalid/v1", "secret-key", HarnessConfig(), client=mock_sdk)
    res = await llm.complete(reg.get("v-pro"), [{"role": "user", "content": "solve"}], reasoning="medium")
    assert res.id == "chatcmpl-ok"
    assert res.content == "done"


async def test_bad_request_context_overflow_raises_typed_error():
    req = httpx.Request("POST", "https://example.invalid/v1/chat/completions")
    bad_req = openai.BadRequestError(
        "context length exceeded", response=httpx.Response(400, request=req),
        body={"error": {"code": "bad_request", "message": "maximum context length exceeded"}},
    )
    mock_sdk = MagicMock()
    mock_sdk.chat.completions.create = AsyncMock(side_effect=bad_req)
    llm = VNPTLLMClient("https://example.invalid/v1", "secret-key", HarnessConfig(), client=mock_sdk)
    with pytest.raises(ContextOverflowError):
        await llm.complete(_make_registry().get("v-swift"), [{"role": "user", "content": "x"}])


async def test_truncated_tool_call_retries_with_higher_max_tokens():
    trunc_tc = MagicMock(id="tc-1")
    trunc_tc.function = MagicMock(arguments='{"path": "/app/run.py"}')
    trunc_tc.function.name = "write_file"

    ok_tc = MagicMock(id="tc-2")
    ok_tc.function = MagicMock(arguments='{"path": "/app/run.py", "content": "print(1)"}')
    ok_tc.function.name = "write_file"

    trunc_resp = MagicMock(
        id="chatcmpl-trunc-tc", model="vnptai-hackathon-2026/v-swift",
        choices=[MagicMock(finish_reason="length", message=MagicMock(
            content="", reasoning_content=None, tool_calls=[trunc_tc],
            model_dump=lambda exclude_none=True: {"role": "assistant", "content": ""},
        ))],
        usage=MagicMock(prompt_tokens=100, completion_tokens=4096, total_tokens=4196),
    )
    ok_resp = MagicMock(
        id="chatcmpl-ok-tc", model="vnptai-hackathon-2026/v-swift",
        choices=[MagicMock(finish_reason="tool_calls", message=MagicMock(
            content=None, reasoning_content=None, tool_calls=[ok_tc],
            model_dump=lambda exclude_none=True: {"role": "assistant", "content": None},
        ))],
        usage=MagicMock(prompt_tokens=100, completion_tokens=50, total_tokens=150),
    )
    mock_sdk = MagicMock()
    mock_sdk.chat.completions.create = AsyncMock(side_effect=[trunc_resp, ok_resp])

    llm = VNPTLLMClient("https://example.invalid/v1", "secret-key", HarnessConfig(), client=mock_sdk)
    res = await llm.complete(_make_registry().get("v-swift"), [{"role": "user", "content": "write"}])
    assert res.id == "chatcmpl-ok-tc"
    assert mock_sdk.chat.completions.create.call_count == 2
    assert mock_sdk.chat.completions.create.call_args_list[0].kwargs["max_tokens"] == 4096
    assert mock_sdk.chat.completions.create.call_args_list[1].kwargs["max_tokens"] == 8192
