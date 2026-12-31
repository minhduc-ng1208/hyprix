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
