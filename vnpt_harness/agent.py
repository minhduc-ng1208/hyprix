"""Harbor BaseAgent implementation for VNPT AI Hackathon 2026 Track 2."""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path
from typing import Any

import openai
from harbor.agents.base import AgentCapabilities, BaseAgent
from harbor.agents.terminus_2.terminus_2 import Terminus2

from vnpt_harness import __version__
from vnpt_harness.config import HarnessConfig, ModelRegistry
from vnpt_harness.context import ContextManager
from vnpt_harness.llm_client import ContextOverflowError, VNPTLLMClient
from vnpt_harness.router import ModelRouter
from vnpt_harness.tools import ToolRegistry
from vnpt_harness.tools.container import register_container_tools
from vnpt_harness.tools.gui import detect_gui_environment, register_gui_tools
from vnpt_harness.trajectory import TrajectoryLogger

_SYSTEM_PROMPT_CLI = (
    "You are an autonomous software and data engineering agent working inside an isolated Linux container.\n"
    "Operating principles:\n"
    "1. First inspect /app and read ALL attached rule/spec files (PDF/text/CSV/Excel/images) thoroughly, "
    "paying strict attention to cutoff dates, exceptions, appendices, tie-breakers, and exact output/date schemas.\n"
    "2. ALWAYS use the `inspect_image` tool for ANY image file (.png/.jpg/.jpeg/.webp) and for PDFs containing "
    "tables, checkmarks (✓/✗), strikethroughs, or scans (render via `pdftoppm -png -r 150 file.pdf /tmp/p` first). "
    "NEVER install or use tesseract/OCR.\n"
    "3. NEVER run `pip install` or `apt-get` (runtime is offline). Use Python stdlib (`zipfile` + "
    "`xml.etree.ElementTree` for .xlsx/.docx, `urllib.request`, `html.parser`, `csv`, `json`) and preinstalled tools (`pdftotext`, `pdftoppm`).\n"
    "4. Never dump large raw HTML/CSV/JSON pages to stdout, and filter index/list pages first instead of fetching "
    "thousands of irrelevant detail pages. Write one clean Python script to parse, compute, and verify.\n"
    "5. If /app/.session exists, pass its value as a Cookie header (`curl -b \"$(cat /app/.session)\"`); "
    "NEVER pass `-c /app/.session` or overwrite `/app/.session`.\n"
    "6. DRY-RUN BEFORE IRREVERSIBLE SIDE EFFECTS: Before sending emails or mutating web-app state (POST/PUT/DELETE), "
    "first print and verify all computed values, recipients, and exact date/string formats (e.g. YYYY-MM-DD vs DD/MM/YYYY) "
    "in a read-only dry-run. Execute mutating actions EXACTLY ONCE—never re-run a script that sends emails or modifies state.\n"
    "7. Do not write long prose essays—call tools directly and verify every final output file and web/email state before replying concisely."
)

_VERIFICATION_NUDGE = (
    "Before finishing, carefully audit your solution against EVERY requirement, business rule, cutoff date, "
    "exception, tie-breaker, and exact date/JSON/email format in the task instruction and attached documents. "
    "Verify the actual files in /app/output and any required web-app/email state. "
    "If anything is missing, unsubmitted, or inaccurate, fix it using tools now; "
    "otherwise reply concisely confirming all checks passed."
)

_TRUNCATION_CONTINUE_NUDGE = (
    "Your previous response hit max_tokens before calling tools. "
    "Do not write a long summary—directly call the tools needed to execute and complete the task now."
)

_WRAPUP_NUDGE = (
    "TIME/STEP BUDGET LOW: Immediately finalize and write all required output files in /app/output "
    "and submit any required web/email actions now, then verify they exist and are valid."
)


def _is_tool_failure(result: Any) -> bool:
    if not isinstance(result, str):
        return False
    if result.startswith("Error"):
        return True
    if result.startswith("exit_code=") and not result.startswith("exit_code=0"):
        return True
    return False

_SYSTEM_PROMPT_GUI = (
    "You are an autonomous desktop GUI agent. Solve the task strictly via the screen using "
    "`gui_screenshot` and `gui_action` (mouse and keyboard). Never modify GUI application backend files directly. "
    "Capture a screenshot after key actions to verify the visual state before finishing."
)


class VNPTAgent(BaseAgent):
    """Multi-model async Harbor agent using v-pro, v-swift, and v-flash."""

    MODEL_CONNECTION = Terminus2.MODEL_CONNECTION
    capabilities = AgentCapabilities(base_url=True)

    @staticmethod
    def name() -> str:
        return "vnpt-harness"

    def version(self) -> str | None:
        return __version__

    def __init__(self, logs_dir: Path | str, **kwargs: Any) -> None:
        super().__init__(logs_dir=Path(logs_dir), **kwargs)
        self._config = HarnessConfig()
        self._router = ModelRouter()

    def _build_llm_client(self) -> VNPTLLMClient:
        conn = self.model_connection
        return VNPTLLMClient(
            base_url=conn.resolved_base_url,
            api_key=conn.api_key,
            config=self._config,
        )

    async def setup(self, environment: Any) -> None:  # noqa: ARG002
        return None

    async def run(self, instruction: str, environment: Any, context: Any) -> None:  # noqa: ARG002
        start_time = time.monotonic()
        deadline = start_time + self._config.task_time_budget_sec - self._config.safety_margin_sec

        env_models = os.environ.get("VNPTAI_MODELS", "")
        registry = ModelRegistry.from_env(env_models)
        conn = self.model_connection
        api_key = getattr(conn, "api_key", "") or ""
        trajectory = TrajectoryLogger(self.logs_dir, secrets=[api_key])
        llm = self._build_llm_client()

        is_gui = await detect_gui_environment(environment)
        system_prompt = _SYSTEM_PROMPT_GUI if is_gui else _SYSTEM_PROMPT_CLI
        ctx = ContextManager(system_prompt, instruction, self._config)

        last_prompt_tokens = 0
        last_failed = False
        has_image = is_gui
        has_verified = False
        verification_pro_steps = 0
        wrapup_warned = False
        length_continuations = 0

        with tempfile.TemporaryDirectory(prefix="vnpt_harness_") as tmp_dir_str:
            work_tmp_dir = Path(tmp_dir_str)
            tools = ToolRegistry()
            if is_gui:
                register_gui_tools(tools, environment, work_tmp_dir)
            else:
                register_container_tools(tools, environment, work_tmp_dir)
            tool_schemas = tools.schemas()

            for step in range(self._config.max_steps):
                remaining_sec = deadline - time.monotonic()
                if remaining_sec <= 0:
                    break

                if (
                    not wrapup_warned
                    and step >= 4
                    and (remaining_sec < 80.0 or step >= self._config.max_steps - 3)
                ):
                    wrapup_warned = True
                    ctx.add_user(_WRAPUP_NUDGE)
                    verification_pro_steps = max(verification_pro_steps, 2)

                is_verifying_step = verification_pro_steps > 0
                if verification_pro_steps > 0:
                    verification_pro_steps -= 1

                decision = self._router.select(
                    step,
                    is_gui=is_gui,
                    has_image=has_image,
                    is_verification=is_verifying_step,
                    last_failed=last_failed,
                )
                profile = registry.get(decision.model_key)

                response = None
                last_exc: Exception | None = None
                for candidate_key in [decision.model_key, *self._router.fallback_order(decision.model_key)]:
                    candidate = registry.get(candidate_key)
                    reasoning = (
                        decision.reasoning
                        if candidate_key == decision.model_key
                        else "off"
                    )
                    for attempt in range(2):
                        messages = ctx.build_messages(
                            candidate.context_limit, last_prompt_tokens=last_prompt_tokens
                        )
                        try:
                            response = await llm.complete(
                                candidate,
                                messages,
                                tools=tool_schemas,
                                tool_choice=decision.tool_choice,
                                reasoning=reasoning,
                            )
                            profile = candidate
                            break
                        except ContextOverflowError as exc:
                            last_exc = exc
                            ctx.force_compact(keep_recent_groups=max(1, 3 - attempt))
                            last_prompt_tokens = 0
                            continue
                        except openai.APIError as exc:
                            last_exc = exc
                            break
                    if response is not None:
                        break

                if response is None:
                    raise RuntimeError(f"All VNPT AI models failed at step {step}: {last_exc}")

                last_prompt_tokens = response.prompt_tokens
                ctx.add_assistant(response.raw_message)

                if not response.tool_calls:
                    if response.finish_reason == "length" and length_continuations < 3:
                        length_continuations += 1
                        trajectory.record_step(
                            step + 1,
                            response,
                            tool_results=[],
                            note="truncated_no_tool_calls_continue",
                        )
                        ctx.add_user(_TRUNCATION_CONTINUE_NUDGE)
                        last_failed = True
                        continue
                    if (
                        not has_verified
                        and step >= 2
                        and (deadline - time.monotonic()) > 45.0
                    ):
                        has_verified = True
                        verification_pro_steps = 4
                        trajectory.record_step(
                            step + 1,
                            response,
                            tool_results=[],
                            note="verification_gate_triggered",
                        )
                        ctx.add_user(_VERIFICATION_NUDGE)
                        last_failed = False
                        continue
                    trajectory.record_step(step + 1, response, tool_results=[])
                    break

                length_continuations = 0

                tool_results_for_log: list[dict[str, Any]] = []
                step_failed = False
                step_saw_image = False

                for tc in response.tool_calls:
                    result = await tools.dispatch(tc["name"], tc["arguments"])
                    if _is_tool_failure(result):
                        step_failed = True
                    if isinstance(result, list) and any(
                        isinstance(p, dict) and p.get("type") == "image_url" for p in result
                    ):
                        step_saw_image = True
                    ctx.add_tool_result(tc["id"], result)
                    tool_results_for_log.append(
                        {"tool_call_id": tc["id"], "name": tc["name"], "content": result}
                    )

                last_failed = step_failed
                has_image = is_gui or step_saw_image
                trajectory.record_step(step + 1, response, tool_results=tool_results_for_log)
                _ = profile
