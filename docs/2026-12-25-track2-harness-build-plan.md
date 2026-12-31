# VNPT AI Track 2 Harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build, evaluate, and package a Python 3.12 Harbor `BaseAgent` harness (`vnpt_harness.agent:VNPTAgent`) that solves CLI, web-app, document/vision, and GUI desktop tasks for VNPT AI Hackathon 2026 Track 2 using the 3 VNPT AI models (`v-flash`, `v-swift`, `v-pro`), ready for both Round 1 (`track2 batch run`) and Round 2 (offline Docker `image.tar.gz` + `code.zip`).

**Architecture:** A modular async agent package (`vnpt_harness/`) sits at the workspace root (kept strictly separate from `kit/` so `.env.team` can never leak into Round 2 packaging) and is installed editable into the kit venv for Round 1. The harness wraps `AsyncOpenAI` with model-aware parameter/retry handling, compacts conversation context before 64K/128K limits, routes steps across `v-pro` (planning/verification), `v-swift` (general & vision/GUI), and `v-flash` (fast shell/code), interacts with task containers exclusively via Harbor `environment.*` APIs (and `http://gui.local:8000` for GUI tasks), and atomically writes redacted `trajectory.json` after every step.

**Tech Stack:** Python 3.12+, `harbor==0.27.0`, `openai` (`AsyncOpenAI`), `Pillow`, `pytest`, `pytest-asyncio`, Docker (`linux/amd64`, `python:3.12-slim-bookworm`).

**Spec:**
- `vnptai-track2-kit-public-100/kit/README.md`
- `VNPT-AI-Hackathon-2026_LLM-API-Integration_v1.2.pdf`
- `Tài_liệu_mô_tả_phương_thức_nộp_bài_Track_2_The_Builder_Vòng_2.pdf`

## Global Constraints

- Python `>=3.12`, `harbor==0.27.0` exact pin.
- Harness class must subclass `harbor.agents.base.BaseAgent`, set `MODEL_CONNECTION = Terminus2.MODEL_CONNECTION` and `capabilities = AgentCapabilities(base_url=True)`.
- Only use the 3 BTC models via `self.model_connection` (`resolved_base_url`, `api_key`) and `os.environ["VNPTAI_MODELS"]`: `vnptai-hackathon-2026/v-flash` (128K), `vnptai-hackathon-2026/v-swift` (64K), `vnptai-hackathon-2026/v-pro` (64K). Never hardcode gateway URL, API key, or assume `VNPTAI_MODELS` index order (Round 2 order is `v-flash, v-swift, v-pro`, which differs from Round 1 `.env.team`).
- Reasoning controls: `v-flash`/`v-swift` use `extra_body={"chat_template_kwargs": {"enable_thinking": True|False}}`; `v-pro` uses `reasoning_effort` in `{"low", "medium", "xhigh"}` (never `minimal`, `high`, `max`). When reasoning is enabled, set `max_tokens >= 8192`.
- Only interact with task containers via `environment.exec`, `environment.upload_file`, `environment.upload_dir`, `environment.download_file`, `environment.download_dir`. Never call `docker`, read host files, or access external networks.
- GUI tasks must be solved strictly via screen (`GET http://gui.local:8000/v1/screenshot` and `POST http://gui.local:8000/v1/action` with `Authorization: Bearer <token>` from `/app/.gui_token`).
- Write `self.logs_dir / "trajectory.json"` after every step (including model response content and `response.id`). Never write `VNPTAI_API_KEY` into logs, trajectory, image, or zip.
- Round 1 `batch_<id>.zip` ≤ 200 MB. Round 2 `image.tar.gz` ≤ 2 GB, `code.zip` ≤ 1 GB, `linux/amd64`, read-only FS (writable only `/tmp` 1 GB, `/work` 1 GB = `HOME`, `self.logs_dir`), `uid 65534`, 2 vCPU, 4 GB RAM, no internet, no `VOLUME`, exact file parity between `code.zip` and image `WORKDIR`.
- Never modify `track2.json`, `tasks/`, `RELEASE`, `CHECKSUMS.json`, `IMAGES.txt`, or completed job directories.

## Review Focus

1. **Model order mismatch between Round 1 and Round 2:** `VNPTAI_MODELS` in Round 1 starts with `v-swift`, whereas Round 2 starts with `v-flash`. Harness must resolve models by suffix (`v-flash`, `v-swift`, `v-pro`), never by index `0/1/2` — pinned in Task 1 (`test_resolve_models_independent_of_env_order`).
2. **Orphaned `tool_calls` after context compaction:** Dropping old messages naively can leave a `role: "tool"` message without its preceding `assistant(tool_calls)` message (or vice versa), causing HTTP 400/500 from the gateway — pinned in Task 4 (`test_compaction_preserves_tool_call_pairs`).
3. **Malformed JSON or missing arguments in `tool_calls`:** Models (especially `v-flash`) can emit invalid JSON or unexpected keys in `function.arguments`. Harness must return a structured error string as the `tool` response instead of crashing the trial — pinned in Task 5 (`test_dispatch_handles_malformed_tool_arguments`).
4. **Secret leakage or zip bloat in `trajectory.json`:** Saving raw base64 screenshots or echoing `VNPTAI_API_KEY` causes `track2 submit pack` to reject the batch (>200 MB or `find_secret` hit) — pinned in Task 3 (`test_trajectory_strips_base64_and_redacts_secrets`).
5. **Reasoning truncation (`finish_reason == "length"` with `content is None`) and HTTP 500 parameter errors:** Gateway returns HTTP 500 for invalid parameters (not only server faults) and returns empty `content` when thinking exhausts `max_tokens` — pinned in Task 2 (`test_retry_policy_and_length_truncation_recovery`).

---

## File Structure

```text
vnpt_harness/
  __init__.py           # Package version & public export VNPTAgent
  config.py             # ModelRegistry (suffix lookup), ModelProfile, HarnessConfig
  llm_client.py         # AsyncOpenAI wrapper, reasoning kwargs, 429/500/length handling
  trajectory.py         # Atomic trajectory.json writer, base64 stripper, secret redactor
  context.py            # Token estimation, tool-output truncation, image pruning, pair-safe compaction
  router.py             # Task-mode detection & step-level v-pro/v-swift/v-flash routing + fallback
  tools/
    __init__.py         # Tool registry & safe JSON argument dispatcher
    container.py        # run_shell, read_file, write_file, inspect_image via Harbor environment.*
    gui.py              # gui_screenshot, gui_action via http://gui.local:8000 (/app/.gui_token)
  agent.py              # VNPTAgent(BaseAgent): setup(), run(), deadline guard, final verification
tests/
  test_config.py
  test_llm_client.py
  test_trajectory.py
  test_context.py
  test_container_tools.py
  test_gui_tools.py
  test_agent.py
scripts/
  eval_examples.py      # Runs tasks/examples/ and aggregates pass rate, latency, token usage
  verify_round2.sh      # WSL/Linux verification script matching Round 2 Section 7 checks
pyproject.toml          # Editable install for vnpt_harness + pytest config
requirements.txt        # Exact runtime pins for Round 2 Docker image (harbor==0.27.0, openai, pillow)
Dockerfile              # Hardened linux/amd64 python:3.12-slim-bookworm image for Round 2
submission.json         # {"agent_import_path": "vnpt_harness.agent:VNPTAgent"}
README.md               # Build & run instructions (required in Round 2 code.zip)
```

---

### Task 1: Project Scaffolding, Config & Model Registry

**Files:**
- Create: `pyproject.toml`
- Create: `requirements.txt`
- Create: `vnpt_harness/__init__.py`
- Create: `vnpt_harness/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Consumes: `os.environ["VNPTAI_MODELS"]`
- Produces:
  - `ModelKey = Literal["v-flash", "v-swift", "v-pro"]`
  - `ModelProfile(name: str, key: ModelKey, context_limit: int, supports_thinking_kwarg: bool, supports_reasoning_effort: bool)`
  - `ModelRegistry.from_env(env_value: str) -> ModelRegistry` with `.get(key: ModelKey) -> ModelProfile`
  - `HarnessConfig` dataclass (`request_timeout_sec=120.0`, `max_steps=40`, `safety_margin_sec=45.0`, `max_images_in_context=2`, `max_tool_output_chars=12000`)

- [ ] **Step 1: Create `pyproject.toml` and `requirements.txt`**

`pyproject.toml`: package `vnpt_harness` (`requires-python = ">=3.12"`, dependencies `harbor==0.27.0`, `openai>=1.50.0`, `pillow>=10.0.0`; dev dependencies `pytest>=8.0`, `pytest-asyncio>=0.24`; `[tool.pytest.ini_options] asyncio_mode = "auto"`).
`requirements.txt`: pin `harbor==0.27.0`, `openai`, `pillow`.

- [ ] **Step 2: Write the failing test in `tests/test_config.py`**

```python
import pytest
from vnpt_harness.config import ModelRegistry, HarnessConfig

def test_resolve_models_independent_of_env_order():
    r1 = ModelRegistry.from_env(
        "vnptai-hackathon-2026/v-swift,vnptai-hackathon-2026/v-flash,vnptai-hackathon-2026/v-pro"
    )
    r2 = ModelRegistry.from_env(
        "vnptai-hackathon-2026/v-flash,vnptai-hackathon-2026/v-swift,vnptai-hackathon-2026/v-pro"
    )
    assert r1.get("v-flash").name == "vnptai-hackathon-2026/v-flash"
    assert r2.get("v-flash").name == "vnptai-hackathon-2026/v-flash"
    assert r2.get("v-flash").context_limit == 128_000
    assert r2.get("v-swift").context_limit == 64_000
    assert r2.get("v-pro").context_limit == 64_000
    assert r2.get("v-pro").supports_reasoning_effort is True
    assert r2.get("v-flash").supports_thinking_kwarg is True

def test_missing_model_raises_value_error():
    with pytest.raises(ValueError, match="v-pro"):
        ModelRegistry.from_env("vnptai-hackathon-2026/v-flash,vnptai-hackathon-2026/v-swift")
```

- [ ] **Step 3: Run test to verify it fails**

Run: `pytest tests/test_config.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'vnpt_harness'`

- [ ] **Step 4: Implement `vnpt_harness/config.py` and `vnpt_harness/__init__.py`**

Implement `ModelProfile`, `ModelRegistry.from_env(env_value: str) -> ModelRegistry` (splitting by comma, indexing by `name.split("/")[-1]`, validating all three keys `v-flash`, `v-swift`, `v-pro` are present), and `HarnessConfig`.

- [ ] **Step 5: Run test to verify it passes**

Run: `pytest tests/test_config.py -v`
Expected: PASS (2 passed)

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml requirements.txt vnpt_harness/__init__.py vnpt_harness/config.py tests/test_config.py
git commit -m "feat: add vnpt_harness scaffolding, config, and model registry"
```

---

### Task 2: Resilient Async LLM Client

**Files:**
- Create: `vnpt_harness/llm_client.py`
- Test: `tests/test_llm_client.py`

**Interfaces:**
- Consumes: `ModelProfile`, `HarnessConfig` from `vnpt_harness.config`
- Produces:
  - `ContextOverflowError(Exception)`
  - `LLMResponse(id: str, model: str, content: str | None, reasoning_content: str | None, tool_calls: list[dict], finish_reason: str, prompt_tokens: int, completion_tokens: int, total_tokens: int, raw_message: dict)`
  - `VNPTLLMClient(base_url: str, api_key: str, config: HarnessConfig, client: AsyncOpenAI | None = None)`
  - `async VNPTLLMClient.complete(profile: ModelProfile, messages: list[dict], *, tools: list[dict] | None = None, tool_choice: str | dict | None = None, reasoning: Literal["off", "low", "medium", "xhigh"] = "off", max_tokens: int | None = None) -> LLMResponse`

- [ ] **Step 1: Write the failing tests in `tests/test_llm_client.py`**

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_llm_client.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'vnpt_harness.llm_client'`

- [ ] **Step 3: Implement `vnpt_harness/llm_client.py`**

Implement `VNPTLLMClient` using `AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=config.request_timeout_sec, max_retries=0)`:
- Always pass `stream=False`.
- Map `reasoning`: for `v-flash`/`v-swift` set `extra_body={"chat_template_kwargs": {"enable_thinking": reasoning != "off"}}`; for `v-pro`, if `reasoning != "off"`, validate `reasoning in {"low", "medium", "xhigh"}` and pass `reasoning_effort=reasoning`.
- Set `max_tokens = max(max_tokens or 8192, 8192)` when reasoning is on, else `max_tokens or 2048`.
- On `RateLimitError`: sleep with Retry-After header or exponential backoff (15s, 30s, 60s) up to 3 retries.
- On `InternalServerError` (HTTP 500): inspect `str(exc)` for parameter/schema errors (do not blindly retry bad params); retry transient server/connection/503 errors with backoff.
- On `BadRequestError` mentioning context/token length: raise `ContextOverflowError`.
- If `finish_reason == "length"` and `content is None` and no `tool_calls`: automatically retry once with reasoning downgraded (`xhigh -> low -> off`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_llm_client.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add vnpt_harness/llm_client.py tests/test_llm_client.py
git commit -m "feat: add resilient async VNPT LLM client with reasoning and retry controls"
```

---

### Task 3: Incremental Trajectory Logger (Size-Safe & Secret-Safe)

**Files:**
- Create: `vnpt_harness/trajectory.py`
- Test: `tests/test_trajectory.py`

**Interfaces:**
- Consumes: `LLMResponse` from `vnpt_harness.llm_client`
- Produces:
  - `TrajectoryLogger(logs_dir: Path, secrets: list[str] | None = None)`
  - `TrajectoryLogger.record_step(step: int, response: LLMResponse, tool_results: list[dict] | None = None, note: str | None = None) -> Path` (atomically writes `logs_dir / "trajectory.json"` via temp file + `os.replace`)

- [ ] **Step 1: Write the failing test in `tests/test_trajectory.py`**

```python
import json
from vnpt_harness.llm_client import LLMResponse
from vnpt_harness.trajectory import TrajectoryLogger

def test_trajectory_strips_base64_and_redacts_secrets(tmp_path):
    secret = "vnpt-super-secret-key-999"
    logger = TrajectoryLogger(tmp_path, secrets=[secret])
    resp = LLMResponse(
        id="chatcmpl-42",
        model="vnptai-hackathon-2026/v-swift",
        content=f"Using key {secret}",
        reasoning_content=None,
        tool_calls=[{"id": "call_1", "name": "gui_screenshot", "arguments": "{}"}],
        finish_reason="tool_calls",
        prompt_tokens=200,
        completion_tokens=30,
        total_tokens=230,
        raw_message={"role": "assistant", "content": f"Using key {secret}"},
    )
    tool_results = [{
        "tool_call_id": "call_1",
        "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 5000}},
            {"type": "text", "text": f"stdout with {secret}"},
        ],
    }]
    out = logger.record_step(1, resp, tool_results=tool_results)
    raw = out.read_text(encoding="utf-8")
    assert secret not in raw
    assert "A" * 100 not in raw
    data = json.loads(raw)
    assert data["steps"][0]["response_id"] == "chatcmpl-42"
    assert data["total_tokens"] == 230
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_trajectory.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'vnpt_harness.trajectory'`

- [ ] **Step 3: Implement `vnpt_harness/trajectory.py`**

Implement `TrajectoryLogger` that:
- Recursively sanitizes `data:image/...;base64,...` strings to `[IMAGE_OMITTED:<len>chars]` and truncates individual tool outputs > 4000 chars in the log.
- Replaces any non-empty secret string with `[REDACTED]`.
- Writes atomically (`trajectory.json.tmp` -> `os.replace` to `logs_dir / "trajectory.json"`) after every `record_step`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_trajectory.py -v`
Expected: PASS (1 passed)

- [ ] **Step 5: Commit**

```bash
git add vnpt_harness/trajectory.py tests/test_trajectory.py
git commit -m "feat: add atomic trajectory logger with base64 stripping and secret redaction"
```

---

### Task 4: Context Manager & Pair-Safe Compaction

**Files:**
- Create: `vnpt_harness/context.py`
- Test: `tests/test_context.py`

**Interfaces:**
- Consumes: `HarnessConfig` from `vnpt_harness.config`
- Produces:
  - `ContextManager(system_prompt: str, user_instruction: str, config: HarnessConfig)`
  - `ContextManager.add_assistant(raw_message: dict) -> None`
  - `ContextManager.add_tool_result(tool_call_id: str, content: str | list[dict]) -> None`
  - `ContextManager.add_user(content: str | list[dict]) -> None`
  - `ContextManager.build_messages(context_limit: int, last_prompt_tokens: int = 0) -> list[dict]`
  - `ContextManager.force_compact(keep_recent_groups: int = 4) -> None`

- [ ] **Step 1: Write the failing tests in `tests/test_context.py`**

```python
from vnpt_harness.config import HarnessConfig
from vnpt_harness.context import ContextManager

def test_compaction_preserves_tool_call_pairs():
    cm = ContextManager("sys", "solve task", HarnessConfig(max_images_in_context=1))
    for i in range(10):
        cm.add_assistant({
            "role": "assistant",
            "content": f"step {i}",
            "tool_calls": [{"id": f"call_{i}", "type": "function", "function": {"name": "run_shell", "arguments": "{}"}}],
        })
        cm.add_tool_result(f"call_{i}", "x" * 2000)

    cm.force_compact(keep_recent_groups=3)
    msgs = cm.build_messages(context_limit=64_000)
    assert msgs[0]["role"] == "system"
    assert msgs[1]["role"] == "user"
    # Verify every tool message has a matching preceding assistant tool_call_id
    seen_ids = set()
    for m in msgs:
        if m["role"] == "assistant" and m.get("tool_calls"):
            for tc in m["tool_calls"]:
                seen_ids.add(tc["id"])
        if m["role"] == "tool":
            assert m["tool_call_id"] in seen_ids

def test_prunes_old_images_keeping_only_latest():
    cm = ContextManager("sys", "gui task", HarnessConfig(max_images_in_context=2))
    for i in range(4):
        cm.add_assistant({
            "role": "assistant", "content": None,
            "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": "gui_screenshot", "arguments": "{}"}}],
        })
        cm.add_tool_result(f"c{i}", [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,IMG{i}"}},
            {"type": "text", "text": f"shot {i}"},
        ])
    msgs = cm.build_messages(context_limit=64_000)
    img_urls = [
        p["image_url"]["url"]
        for m in msgs if isinstance(m.get("content"), list)
        for p in m["content"] if p.get("type") == "image_url"
    ]
    assert img_urls == ["data:image/png;base64,IMG2", "data:image/png;base64,IMG3"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_context.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'vnpt_harness.context'`

- [ ] **Step 3: Implement `vnpt_harness/context.py`**

Implement `ContextManager`:
- Keep exactly one `system` message at index 0 and the original `user` instruction at index 1.
- Truncate oversized string tool results to head (60%) + tail (30%) when exceeding `config.max_tool_output_chars`.
- Group turns into atomic units (`assistant(tool_calls)` + all its `tool` replies) so compaction NEVER splits a tool-call pair.
- When `last_prompt_tokens > int(context_limit * 0.72)` or `force_compact()` is called, summarize dropped older groups into a compact single `user` note and retain the newest `keep_recent_groups`.
- Prune older `image_url` blocks so at most `config.max_images_in_context` images remain (replacing older images with `[previous screenshot omitted]`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_context.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add vnpt_harness/context.py tests/test_context.py
git commit -m "feat: add pair-safe context manager with image pruning and compaction"
```

---

### Task 5: Container Tools (Shell, Files & Vision Image Inspection)

**Files:**
- Create: `vnpt_harness/tools/__init__.py`
- Create: `vnpt_harness/tools/container.py`
- Test: `tests/test_container_tools.py`

**Interfaces:**
- Consumes: Harbor `BaseEnvironment` (`exec`, `upload_file`, `download_file`)
- Produces:
  - `ToolRegistry` with `.schemas() -> list[dict]` and `async .dispatch(name: str, raw_arguments: str) -> str | list[dict]`
  - `register_container_tools(registry: ToolRegistry, environment, work_tmp_dir: Path) -> None` registering:
    - `run_shell(command: str, timeout_sec: int = 60)`
    - `read_file(path: str, start_line: int = 1, max_lines: int = 200)`
    - `write_file(path: str, content: str)`
    - `inspect_image(path: str, crop_box: list[int] | None = None, max_width: int = 1280)` (downloads image into `work_tmp_dir`, crops/resizes with Pillow, returns `[{"type": "image_url", ...}, {"type": "text", ...}]`)

- [ ] **Step 1: Write the failing tests in `tests/test_container_tools.py`**

```python
from types import SimpleNamespace
from unittest.mock import AsyncMock
from PIL import Image
from vnpt_harness.tools import ToolRegistry
from vnpt_harness.tools.container import register_container_tools

async def test_dispatch_handles_malformed_tool_arguments(tmp_path):
    env = SimpleNamespace(exec=AsyncMock(), upload_file=AsyncMock(), download_file=AsyncMock())
    reg = ToolRegistry()
    register_container_tools(reg, env, tmp_path)

    res = await reg.dispatch("run_shell", "{not valid json")
    assert "error" in res.lower()
    res2 = await reg.dispatch("run_shell", '{"wrong_param": "ls"}')
    assert "error" in res2.lower() or "missing" in res2.lower()

async def test_inspect_image_resizes_and_returns_base64_part(tmp_path):
    async def fake_download(src, dst):
        Image.new("RGB", (2560, 1440), color="white").save(dst, format="PNG")

    env = SimpleNamespace(exec=AsyncMock(), upload_file=AsyncMock(), download_file=AsyncMock(side_effect=fake_download))
    reg = ToolRegistry()
    register_container_tools(reg, env, tmp_path)

    parts = await reg.dispatch("inspect_image", '{"path": "/app/files/hd.png", "max_width": 1024}')
    assert isinstance(parts, list)
    assert parts[0]["type"] == "image_url"
    assert parts[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert "1024x576" in parts[1]["text"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_container_tools.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'vnpt_harness.tools'`

- [ ] **Step 3: Implement `vnpt_harness/tools/__init__.py` and `vnpt_harness/tools/container.py`**

Implement `ToolRegistry` (validating JSON syntax, required keys, and catching tool exceptions into clean error strings) and the 4 container tools using ONLY `environment.exec`, `environment.upload_file`, `environment.download_file`. For `write_file`, write to a temp file in `work_tmp_dir` and call `environment.upload_file` (avoids shell escaping bugs on UTF-8 Vietnamese/JSON content).

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_container_tools.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add vnpt_harness/tools/__init__.py vnpt_harness/tools/container.py tests/test_container_tools.py
git commit -m "feat: add Harbor container tools and safe tool argument dispatcher"
```

---

### Task 6: GUI Desktop Automation Tool (`http://gui.local:8000`)

**Files:**
- Create: `vnpt_harness/tools/gui.py`
- Test: `tests/test_gui_tools.py`

**Interfaces:**
- Consumes: `ToolRegistry` from `vnpt_harness.tools`, Harbor `environment`
- Produces:
  - `async detect_gui_environment(environment) -> bool` (checks if `/app/.gui_token` exists in task container)
  - `register_gui_tools(registry: ToolRegistry, environment, work_tmp_dir: Path) -> None` registering:
    - `gui_screenshot(crop_box: list[int] | None = None, grid: bool = True)` (fetches `GET http://gui.local:8000/v1/screenshot` inside container with `Authorization: Bearer $(cat /app/.gui_token)`, downloads PNG, optionally overlays subtle 100px coordinate ticks or crops to reduce tokens, returns multimodal `image_url`)
    - `gui_action(action: dict)` (validates `type` in `{"click", "double_click", "drag", "type", "key", "scroll", "wait"}`, posts JSON to `POST http://gui.local:8000/v1/action` inside container, waits briefly, and returns status)

- [ ] **Step 1: Write the failing tests in `tests/test_gui_tools.py`**

```python
from types import SimpleNamespace
from unittest.mock import AsyncMock
from PIL import Image
from vnpt_harness.tools import ToolRegistry
from vnpt_harness.tools.gui import detect_gui_environment, register_gui_tools

async def test_detect_gui_environment():
    env = SimpleNamespace(exec=AsyncMock(return_value=SimpleNamespace(return_code=0, stdout="yes\n", stderr="")))
    assert await detect_gui_environment(env) is True

async def test_gui_action_validates_action_type(tmp_path):
    env = SimpleNamespace(
        exec=AsyncMock(return_value=SimpleNamespace(return_code=0, stdout='{"ok": true}', stderr="")),
        download_file=AsyncMock(),
    )
    reg = ToolRegistry()
    register_gui_tools(reg, env, tmp_path)

    bad = await reg.dispatch("gui_action", '{"type": "hack_dom"}')
    assert "error" in bad.lower()
    good = await reg.dispatch("gui_action", '{"type": "click", "x": 640, "y": 360}')
    assert "ok" in good.lower()

async def test_gui_screenshot_returns_image_part(tmp_path):
    async def fake_download(src, dst):
        Image.new("RGB", (1280, 720), color="white").save(dst, format="PNG")

    env = SimpleNamespace(
        exec=AsyncMock(return_value=SimpleNamespace(return_code=0, stdout="200", stderr="")),
        download_file=AsyncMock(side_effect=fake_download),
    )
    reg = ToolRegistry()
    register_gui_tools(reg, env, tmp_path)
    parts = await reg.dispatch("gui_screenshot", '{"grid": true}')
    assert isinstance(parts, list)
    assert parts[0]["type"] == "image_url"
    assert "1280x720" in parts[1]["text"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_gui_tools.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'vnpt_harness.tools.gui'`

- [ ] **Step 3: Implement `vnpt_harness/tools/gui.py`**

Implement `detect_gui_environment` and `register_gui_tools`. Use `curl` or `python3 -c` inside `environment.exec` to call `http://gui.local:8000` with token read from `/app/.gui_token` (so token is never hardcoded or logged). Draw lightweight coordinate axis markers on a copy of the screenshot when `grid=True` to improve VLM click accuracy on 1280x720 screens.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_gui_tools.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add vnpt_harness/tools/gui.py tests/test_gui_tools.py
git commit -m "feat: add GUI desktop screenshot and action tools for gui.local"
```

---

### Task 7: Multi-Model Router & `VNPTAgent(BaseAgent)` Orchestrator

**Files:**
- Create: `vnpt_harness/router.py`
- Create: `vnpt_harness/agent.py`
- Modify: `vnpt_harness/__init__.py`
- Test: `tests/test_agent.py`

**Interfaces:**
- Consumes: `ModelRegistry`, `HarnessConfig`, `VNPTLLMClient`, `ContextOverflowError`, `TrajectoryLogger`, `ContextManager`, `ToolRegistry`, `register_container_tools`, `detect_gui_environment`, `register_gui_tools`
- Produces:
  - `RouteDecision(model_key: ModelKey, reasoning: Literal["off", "low", "medium", "xhigh"], tool_choice: str)`
  - `ModelRouter.select(step: int, *, is_gui: bool, has_image: bool, is_verification: bool, last_failed: bool) -> RouteDecision`
  - `VNPTAgent(BaseAgent)` with `MODEL_CONNECTION = Terminus2.MODEL_CONNECTION`, `capabilities = AgentCapabilities(base_url=True)`, `name() -> str`, `async setup(environment)`, `async run(instruction, environment, context)`

- [ ] **Step 1: Write the failing tests in `tests/test_agent.py`**

```python
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from harbor.agents.base import BaseAgent
from vnpt_harness.agent import VNPTAgent
from vnpt_harness.llm_client import LLMResponse

def test_vnpt_agent_contract():
    assert issubclass(VNPTAgent, BaseAgent)
    assert VNPTAgent.capabilities.base_url is True
    assert VNPTAgent.MODEL_CONNECTION is not None

async def test_agent_loop_executes_tool_and_writes_trajectory(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "VNPTAI_MODELS",
        "vnptai-hackathon-2026/v-flash,vnptai-hackathon-2026/v-swift,vnptai-hackathon-2026/v-pro",
    )
    agent = VNPTAgent(logs_dir=tmp_path)
    agent._model_connection = SimpleNamespace(
        resolved_base_url="https://example.invalid/v1",
        api_key="secret-test-key",
        model_id="vnptai-hackathon-2026/v-flash",
    )
    fake_llm = MagicMock()
    fake_llm.complete = AsyncMock(side_effect=[
        LLMResponse(
            id="resp-1", model="vnptai-hackathon-2026/v-pro", content=None, reasoning_content=None,
            tool_calls=[{"id": "tc-1", "name": "run_shell", "arguments": '{"command": "echo ok > /app/output/out.txt"}'}],
            finish_reason="tool_calls", prompt_tokens=100, completion_tokens=20, total_tokens=120,
            raw_message={"role": "assistant", "content": None, "tool_calls": [
                {"id": "tc-1", "type": "function", "function": {"name": "run_shell", "arguments": '{"command": "echo ok > /app/output/out.txt"}'}}
            ]},
        ),
        LLMResponse(
            id="resp-2", model="vnptai-hackathon-2026/v-swift", content="Hoàn tất ghi /app/output/out.txt.",
            reasoning_content=None, tool_calls=[], finish_reason="stop",
            prompt_tokens=140, completion_tokens=15, total_tokens=155,
            raw_message={"role": "assistant", "content": "Hoàn tất ghi /app/output/out.txt."},
        ),
    ])
    monkeypatch.setattr(agent, "_build_llm_client", lambda: fake_llm)

    env = SimpleNamespace(
        exec=AsyncMock(side_effect=[
            SimpleNamespace(return_code=1, stdout="", stderr=""),  # detect_gui_environment -> False
            SimpleNamespace(return_code=0, stdout="", stderr=""),  # run_shell
        ]),
        upload_file=AsyncMock(),
        download_file=AsyncMock(),
    )
    ctx = SimpleNamespace()
    await agent.setup(env)
    await agent.run("Ghi ok vào /app/output/out.txt", env, ctx)

    traj = json.loads((tmp_path / "trajectory.json").read_text(encoding="utf-8"))
    assert len(traj["steps"]) == 2
    assert traj["steps"][0]["response_id"] == "resp-1"
    assert "secret-test-key" not in (tmp_path / "trajectory.json").read_text(encoding="utf-8")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_agent.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'vnpt_harness.agent'`

- [ ] **Step 3: Implement `vnpt_harness/router.py` and `vnpt_harness/agent.py`**

- `ModelRouter`:
  - Step 0 (planning / initial inspection) or `is_verification=True` or `last_failed=True`: `v-pro` (`reasoning="medium"`).
  - GUI steps (`is_gui=True`) or image-heavy steps (`has_image=True`): `v-swift` (`reasoning="off"` for fast visual grounding, escalating to `v-pro` on failure).
  - Standard shell/file/data execution steps: `v-swift` or `v-flash` (`tool_choice="auto"`, using `v-flash` for simple formatting/script edits).
- `VNPTAgent`:
  - Uses `/tmp` (via `tempfile.TemporaryDirectory`) for scratch image downloads (Round 2 read-only FS compliant!).
  - On `ContextOverflowError`: calls `context.force_compact()` and retries the step instead of crashing.
  - Enforces wall-clock deadline (`config.max_steps` and time budget) so `trajectory.json` is always cleanly saved before Harbor timeout.
  - Records every step to `TrajectoryLogger` immediately after each model + tool cycle.

- [ ] **Step 4: Run full unit test suite**

Run: `pytest tests/ -v`
Expected: PASS (all unit tests green)

- [ ] **Step 5: Commit**

```bash
git add vnpt_harness/router.py vnpt_harness/agent.py vnpt_harness/__init__.py tests/test_agent.py
git commit -m "feat: implement multi-model router and VNPTAgent Harbor harness"
```

---

### Task 8: Local Eval Harness & Example Benchmark Loop (EDD)

**Files:**
- Create: `scripts/eval_examples.py`

**Interfaces:**
- Consumes: `track2` CLI (`vnptai-track2-kit-public-100/kit`), `vnpt_harness.agent:VNPTAgent`
- Produces:
  - `scripts/eval_examples.py`: CLI that inspects a Harbor job directory (`jobs/<job_name>`) and prints + saves `eval_report.json` with per-task reward (`0.0–1.0`), step count, total tokens, latency, and error class across all 6 example domains (`d1`–`d6`).

- [ ] **Step 1: Install `vnpt_harness` editable in the kit virtualenv and verify `track2 doctor`**

Run (in WSL/Linux venv inside `vnptai-track2-kit-public-100/kit`):
```bash
pip install -e ../..
track2 doctor
```
Expected: All rows `OK` (`harbor 0.27.0`, `docker`, `docker compose`, `docker buildx`, base images, gateway, all 3 models, 100 public tasks).

- [ ] **Step 2: Sanity-check verifier with `oracle` on one example task**

Run: `track2 run -p tasks/examples/d1.tra-cuu-doanh-so.s0001 -a oracle`
Expected: Exit code `0`, reward `1.0`.

- [ ] **Step 3: Write `scripts/eval_examples.py`**

Parse `<job_dir>/*/result.json` and `<job_dir>/*/agent/trajectory.json`, compute pass rate, mean reward, total/mean tokens, p95 duration, and failure breakdown by domain (`d1`–`d6`), outputting a markdown table + `eval_report.json`.

- [ ] **Step 4: Run baseline eval on all 6 example tasks with `VNPTAgent`**

Run:
```bash
track2 run -p tasks/examples --agent-import-path vnpt_harness.agent:VNPTAgent -n 2 --job-name eval_v0
python scripts/eval_examples.py vnptai-track2-kit-public-100/kit/jobs/eval_v0
```
Expected: All 6 example tasks complete with valid `agent/trajectory.json` and no unhandled exceptions; baseline score + token usage recorded in `eval_report.json`. Iterate on prompts/tools/routing using `eval-harness` and `systematic-debugging` until ≥ 5/6 examples score `1.0`, then run official Round 1 batch (`track2 batch run --batch-id b0001 --agent-import-path vnpt_harness.agent:VNPTAgent -n 2` + `track2 submit pack b0001`).

- [ ] **Step 5: Commit**

```bash
git add scripts/eval_examples.py
git commit -m "feat: add local eval report aggregator for Track 2 examples"
```

---

### Task 9: Round 2 Hardened Docker Image, `code.zip` & Technical Report

**Files:**
- Create: `Dockerfile`
- Create: `submission.json`
- Create: `README.md`
- Create: `scripts/verify_round2.sh`
- Create: `bao_cao_ky_thuat.pdf` (≤ 5 pages, using `pdf` skill)

**Interfaces:**
- Consumes: `vnpt_harness/`, `requirements.txt`, Round 1 public score
- Produces:
  - `Dockerfile` (`FROM --platform=linux/amd64 python:3.12-slim-bookworm`, installs `requirements.txt`, `WORKDIR /harness`, `COPY vnpt_harness /harness/vnpt_harness`, `chmod -R a+rX /harness`, no `VOLUME`, no `.env.team`)
  - `submission.json`: `{"agent_import_path": "vnpt_harness.agent:VNPTAgent"}`
  - `image.tar.gz` (≤ 2 GB) and `code.zip` (≤ 1 GB) + `sha256sum`

- [ ] **Step 1: Create `Dockerfile`, `submission.json`, `README.md`, and `scripts/verify_round2.sh`**

`scripts/verify_round2.sh` must run in WSL/Ubuntu:
1. `docker build --platform linux/amd64 -t vnpt-harness:v1 .`
2. Exact BTC Round 2 Section 7 read-only/offline/non-root (`uid 65534`, 2 vCPU, 4 GB RAM, `--network none --read-only`) import & `issubclass(cls, BaseAgent)` check.
3. `docker image inspect -f '{{.Architecture}} {{.Config.WorkingDir}}' vnpt-harness:v1` -> verify `amd64 /harness`.
4. Verify no `.env.team` or `VNPTAI_API_KEY` exists in image or `code.zip`, and verify file-by-file SHA-256 parity of `vnpt_harness/` between `code.zip` and the Docker image.
5. `docker save vnpt-harness:v1 | gzip > image.tar.gz` and assert `image.tar.gz <= 2 GB` and `code.zip <= 1 GB`.
6. Print `sha256sum image.tar.gz code.zip`.

- [ ] **Step 2: Run Round 2 verification script in WSL (Ubuntu)**

Run: `bash scripts/verify_round2.sh`
Expected: `OK 3.12.x harbor 0.27.0`, `amd64 /harness`, file parity OK, sizes within limits, SHA-256 hashes printed.

- [ ] **Step 3: Generate `bao_cao_ky_thuat.pdf` (≤ 5 pages)**

Using the `pdf` skill, generate `bao_cao_ky_thuat.pdf` at repo root with all 5 required sections from Round 2 Section 4:
1. Thông tin đội (email đăng ký, tên đội, thành viên)
2. Tổng quan harness (kiến trúc, luồng xử lý, multi-model routing, CLI/file/vision/GUI)
3. Thành phần bên ngoài (tên, phiên bản, giấy phép, phần đội tự phát triển)
4. Kết quả vòng 1 (điểm vòng public)
5. Cam kết (chỉ dùng 3 mô hình BTC qua gateway BTC, không dùng AI khác, không ghi sẵn đáp án)

- [ ] **Step 4: Build final `code.zip` and re-run `scripts/verify_round2.sh`**

Include strictly: `submission.json`, `vnpt_harness/`, `Dockerfile`, `requirements.txt`, `README.md`, `bao_cao_ky_thuat.pdf`.
Run: `bash scripts/verify_round2.sh`
Expected: All checks PASS and final `sha256sum` values ready for Google Drive + portal submission.

- [ ] **Step 5: Commit**

```bash
git add Dockerfile submission.json README.md scripts/verify_round2.sh
git commit -m "chore: add Round 2 Docker packaging and verification scripts"
```
