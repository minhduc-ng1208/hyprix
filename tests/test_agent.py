import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock


def _install_harbor_stub_if_missing():
    try:
        import harbor.agents.base  # noqa: F401
        return
    except ModuleNotFoundError:
        pass

    harbor_mod = types.ModuleType("harbor")
    agents_mod = types.ModuleType("harbor.agents")
    base_mod = types.ModuleType("harbor.agents.base")
    t2_pkg = types.ModuleType("harbor.agents.terminus_2")
    t2_mod = types.ModuleType("harbor.agents.terminus_2.terminus_2")

    class AgentCapabilities:
        def __init__(self, base_url: bool = False, **kwargs):
            self.base_url = base_url

    class BaseAgent:
        def __init__(self, logs_dir: Path | str, **kwargs):
            self.logs_dir = Path(logs_dir)
            self._model_connection = None

        @property
        def model_connection(self):
            return self._model_connection

    class Terminus2:
        MODEL_CONNECTION = object()

    base_mod.AgentCapabilities = AgentCapabilities
    base_mod.BaseAgent = BaseAgent
    t2_mod.Terminus2 = Terminus2

    sys.modules["harbor"] = harbor_mod
    sys.modules["harbor.agents"] = agents_mod
    sys.modules["harbor.agents.base"] = base_mod
    sys.modules["harbor.agents.terminus_2"] = t2_pkg
    sys.modules["harbor.agents.terminus_2.terminus_2"] = t2_mod


_install_harbor_stub_if_missing()

from harbor.agents.base import BaseAgent  # noqa: E402
from vnpt_harness.agent import VNPTAgent  # noqa: E402
from vnpt_harness.llm_client import LLMResponse  # noqa: E402


def test_vnpt_agent_contract(tmp_path):
    assert issubclass(VNPTAgent, BaseAgent)
    assert not getattr(VNPTAgent, "__abstractmethods__", set())
    assert VNPTAgent.capabilities.base_url is True
    assert VNPTAgent.MODEL_CONNECTION is not None
    agent = VNPTAgent(logs_dir=tmp_path)
    assert agent.name() == "vnpt-harness"
    assert isinstance(agent.version(), str) and agent.version()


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


async def test_agent_continues_on_length_truncation_and_runs_vpro_verification(tmp_path, monkeypatch):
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
    calls = []

    async def fake_complete(profile, messages, **kwargs):
        calls.append((profile.key, kwargs.get("reasoning")))
        idx = len(calls)
        if idx == 1:
            return LLMResponse(
                id="r1", model=profile.name, content=None, reasoning_content=None,
                tool_calls=[{"id": "tc-1", "name": "run_shell", "arguments": '{"command": "ls"}'}],
                finish_reason="tool_calls", prompt_tokens=100, completion_tokens=20, total_tokens=120,
                raw_message={"role": "assistant", "content": None, "tool_calls": [
                    {"id": "tc-1", "type": "function", "function": {"name": "run_shell", "arguments": '{"command": "ls"}'}}
                ]},
            )
        if idx == 2:
            # Truncated prose without tool_calls -> MUST continue, not break!
            return LLMResponse(
                id="r2", model=profile.name, content="Long plan cut off...", reasoning_content=None,
                tool_calls=[], finish_reason="length", prompt_tokens=150, completion_tokens=4096, total_tokens=4246,
                raw_message={"role": "assistant", "content": "Long plan cut off..."},
            )
        if idx == 3:
            # Claims done at step=2 -> triggers one-time v-pro verification gate!
            return LLMResponse(
                id="r3", model=profile.name, content="Done.", reasoning_content=None,
                tool_calls=[], finish_reason="stop", prompt_tokens=200, completion_tokens=10, total_tokens=210,
                raw_message={"role": "assistant", "content": "Done."},
            )
        return LLMResponse(
            id="r4", model=profile.name, content="Verified all outputs.", reasoning_content=None,
            tool_calls=[], finish_reason="stop", prompt_tokens=250, completion_tokens=15, total_tokens=265,
            raw_message={"role": "assistant", "content": "Verified all outputs."},
        )

    fake_llm = MagicMock()
    fake_llm.complete = AsyncMock(side_effect=fake_complete)
    monkeypatch.setattr(agent, "_build_llm_client", lambda: fake_llm)

    env = SimpleNamespace(
        exec=AsyncMock(side_effect=[
            SimpleNamespace(return_code=1, stdout="", stderr=""),  # detect_gui_environment -> False
            SimpleNamespace(return_code=0, stdout="ok", stderr=""),  # run_shell
        ]),
        upload_file=AsyncMock(),
        download_file=AsyncMock(),
    )
    await agent.setup(env)
    await agent.run("Solve task", env, SimpleNamespace())

    assert calls == [
        ("v-pro", "low"),     # step 0
        ("v-swift", "off"),   # step 1 (truncated length)
        ("v-pro", "medium"),  # step 2 (recovered from length -> stops -> triggers verification)
        ("v-pro", "medium"),  # step 3 (verification audit -> done)
    ]
    traj = json.loads((tmp_path / "trajectory.json").read_text(encoding="utf-8"))
    assert len(traj["steps"]) == 4
    assert traj["steps"][1]["note"] == "truncated_no_tool_calls_continue"
    assert traj["steps"][2]["note"] == "verification_gate_triggered"


def test_is_tool_failure_detects_nonzero_exit_code():
    from vnpt_harness.agent import _is_tool_failure

    assert _is_tool_failure("Error: bad args") is True
    assert _is_tool_failure("exit_code=1\nstderr:\nTraceback") is True
    assert _is_tool_failure("exit_code=2\nstderr:\nsyntax") is True
    assert _is_tool_failure("exit_code=0\nstdout:\nok") is False
    assert _is_tool_failure("OK: wrote 100 chars") is False
